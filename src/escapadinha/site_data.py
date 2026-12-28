"""Website data contract v1 (D27): the JSON files the Astro site (#13) is built from.

The schemas live in `contract/site/v1/*.schema.json`; this module writes data that
matches them, from the database and the detector's rules:

    meta.json            build metadata (contract version, generated_at, run id, settings)
    labels.json          pt-PT names the site cannot derive (airlines, airports, disclosure)
    origins.json         Portuguese departure airports
    routes.json          every route: rules, status, monthly typical lows and averages, cheapest,
                         calendar of the cheapest fresh offer per departure date
    destinations.json    destination hubs (city, airports, routes from Portugal, photo and its credit)
    promotions.json      approved deals, live and recently expired (paths, images, links)
    low-prices/XXX.json  one origin's low prices at date level, compact rows (explorer)
    pontes.json          the Portuguese long weekends of the holiday calendar (D31), page paths
    affiliates.json      affiliate blocks (D37): configured programmes, links per article

Values are raw (ISO dates, UTC timestamps, euros as numbers); pt-PT formatting stays on
the site, from `labels.json`. Every price sits next to what it traces to: an observation
id, a route key (typical lows, recomputable from stored observations) or a deal id (D2).
Booking links only come from the partner links API (`pipeline.low_price_links`,
`pipeline.website_links`, `pipeline.article_links`); the export never builds a URL itself.

Files are deterministic (sorted keys and rows, one array element per line, no other
whitespace): stable diffs, gzip-friendly. `generate_fixtures` derives the committed
fixtures from a read-only copy of the real database.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from collections import defaultdict
from dataclasses import asdict, dataclass, replace
from datetime import date, datetime, timedelta
from pathlib import Path

from escapadinha import articles, detector, i18n_pt, pipeline, pontes, price_drops, routes, school_holidays
from escapadinha.collector import ryanair
from escapadinha.collector.ryanair import AIRLINE_SOURCES
from escapadinha.recheck import NO_MATCH, rise_reason, unchecked_expiry
from escapadinha.config import DESTINATION_PROGRAMMES, PROGRAMMES, Context
from escapadinha.models import Deal, Observation, Route
from escapadinha.presentation import (
    BLOCK_DISCLOSURE, DIRECT_DISCLOSURE, DISCLOSURE, SITE_DISCLOSURE, seller_label, source_label,
)
from escapadinha.storage import db
from escapadinha.website import (
    DESTINATION_KEY, DESTINATIONS, LIVE, deal_image_paths, destination_image_paths,
    destination_path, destination_slugs, node, origin_months_path, origin_slug, ponte_path,
    promo_slug, promotion_path, public_deal_rows, redirects, route_slug, school_holiday_path,
)
from escapadinha.website.images import focus_y

VERSION = 1
TOP_FILES = ("meta.json", "labels.json", "origins.json", "routes.json", "destinations.json",
             "promotions.json", "pontes.json", "school-holidays.json", "affiliates.json")
HOLIDAYS_SOURCE = ("Código do Trabalho, art. 234.º (feriados obrigatórios) e art. 235.º "
                   "(Terça-Feira de Carnaval, facultativo), na redação da Lei n.º 8/2016")
LOW_COLS = ["obs", "dest", "price", "dep", "ret", "found", "fetched", "airline", "stops",
            "airport", "typical", "link", "baggage", "found_at", "link_kind"]
# A promotion's post link on the site (D36): only an Instagram post (the publisher's permalink or
# one given by hand with `deal published --url`); anything else stays off the page.
INSTAGRAM_POST = re.compile(r"^https://(www\.)?instagram\.com/")
ROW_BUDGET_BYTES = 160       # average bytes per low-price row (D27); tested
FIXTURE_LINK = "https://example.com/parceiro/"   # fixtures never hold a real partner link
FIXTURE_PHOTOGRAPHER = "Fotógrafo de exemplo"     # nor a person's name


# --- serialisation ----------------------------------------------------------------------

def _compact(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def dumps(doc: dict) -> str:
    """Compact JSON with sorted keys; each element of a top-level list on its own line."""
    parts = []
    for key in sorted(doc):
        value = doc[key]
        if isinstance(value, list) and value and isinstance(value[0], (dict, list)):
            body = "[\n" + ",\n".join(_compact(v) for v in value) + "\n]"
        else:
            body = _compact(value)
        parts.append(f"{_compact(key)}:{body}")
    return "{" + ",".join(parts) + "}\n"


def _eur(value: float) -> float | int:
    cents = i18n_pt.euro_cents(value)
    return cents // 100 if cents % 100 == 0 else cents / 100


def _day(d) -> str | None:
    return d.isoformat() if d else None


def _code(value: str | None) -> str | None:
    return value.upper() if value else None


# --- the export ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Export:
    files: dict[str, dict]       # relative path -> document

    def write(self, out: Path) -> None:
        """Replace the contract's files in `out` (other files there are left alone)."""
        out.mkdir(parents=True, exist_ok=True)
        stale = [out / name for name in TOP_FILES] + list(out.glob("low-prices/*.json"))
        for old in stale:
            old.unlink(missing_ok=True)
        for rel, doc in sorted(self.files.items()):
            path = out / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(dumps(doc), encoding="utf-8", newline="\n")

    @property
    def counts(self) -> dict:
        return self.files["meta.json"]["counts"]

    @property
    def generated_at(self) -> datetime:
        """The `now` the export was made for (UTC, to the second)."""
        return datetime.fromisoformat(self.files["meta.json"]["generated_at"].replace("Z", "+00:00"))


# --- what a page shows (the full path's fingerprint, D35) -----------------------------------

# Fields that change on every collection run although no page shows them: the run's own
# bookkeeping. `shown` leaves them out, so the fingerprint `run_path` stores after a full path
# only moves when a page would. Paths: "file" (`low-prices/*` for each origin's file), then the
# field, `[]` for every element of a list. Any field a new run changes must be listed here or
# shown (a test exports twice with the same offers and fails on any other difference), and no
# page may render one of them (`tests/test_web_build.py` checks the web sources).
PER_RUN: dict[str, tuple[str, ...]] = {
    "meta.json": ("generated_at", "run.id"),  # run.finished_at drives the stale-price warning
    "low-prices/*": ("generated_at", "run"),
    # A route's observation count, and its last-seen time beyond the day (a dormant route page
    # shows the date, so the day stays in).
    "routes.json": ("routes[].counts.observations", "routes[].last_observed_at"),
}


def shown(rel: str, doc: dict) -> dict:
    """An export document without its `PER_RUN` fields (`last_observed_at` kept to the day)."""
    doc = dict(doc)
    if rel == "meta.json":
        doc.pop("generated_at", None)
        if doc.get("run") is not None:
            doc["run"] = {k: v for k, v in doc["run"].items() if k != "id"}
    elif rel.startswith("low-prices/"):
        doc.pop("generated_at", None)
        doc.pop("run", None)
    if rel == "routes.json":
        doc["routes"] = [{**r, "counts": {k: v for k, v in r["counts"].items() if k != "observations"},
                          "last_observed_at": (r["last_observed_at"] or "")[:10]}
                         for r in doc["routes"]]
    return doc


def shown_digest(export: Export) -> str:
    """A short hash of what the pages built from `export` show (`shown` of every file)."""
    value = {rel: shown(rel, doc) for rel, doc in export.files.items()}
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()[:16]


def default_dir(ctx: Context) -> Path:
    return ctx.root / ctx.config.site.data_dir


def export_site_data(ctx: Context, conn: sqlite3.Connection, out: Path | None = None,
                     now: datetime | None = None, *, new_links: bool = True,
                     prices: RoutePrices | None = None) -> Export:
    """Export the website data into `out` (default `site.data_dir`).

    `new_links=False`: only links already stored are used (no partner API request). Records
    the destination hubs' paths in the `site.paths` history (`record_destination_paths`).
    `prices`: as in `build_export`.
    """
    export = build_export(ctx, conn, now, new_links=new_links, prices=prices)
    export.write(out or default_dir(ctx))
    record_destination_paths(ctx, conn, export)
    return export


def published_destination_slugs(ctx: Context, conn: sqlite3.Connection) -> dict[str, list[str]]:
    """Code -> every slug its hub was exported at (oldest first), from the `site.paths` history."""
    return {key.removeprefix(DESTINATION_KEY): [p.removeprefix(DESTINATIONS).strip("/")
                                                for p in paths if p.startswith(DESTINATIONS)]
            for key, paths in pipeline.site_paths(ctx, conn).items()
            if key.startswith(DESTINATION_KEY)}


def record_destination_paths(ctx: Context, conn: sqlite3.Connection, export: Export) -> None:
    """Remember every destination hub's path (D30): the next export keeps each hub at its slug
    (`destination_slugs`), and a path that ever changes keeps a 301 from the old one
    (`website.redirects`, keys `destination:<code>` in `site.paths`, like every page's)."""
    pages = {f"{DESTINATION_KEY}{d['code']}": d["path"]
             for d in export.files["destinations.json"]["destinations"]}
    pipeline.save_site_paths(conn, redirects.update_history(pipeline.site_paths(ctx, conn), pages))


@dataclass(frozen=True)
class RoutePrices:
    """What the stored prices say of each route: the half of an export that reads the whole
    history (D115). A full path reads it once, for its decision and for its export."""

    at: datetime
    runs: tuple                                        # `db.newest_run` when it was read
    run_id: int | None
    routes: list[Route]
    months: dict[str, list[dict]]                      # typical lows
    cheapest: dict[str, Observation | None]
    calendars: dict[str, list[Observation]]            # the cheapest fresh offer per departure date
    drops: dict[str, price_drops.Drop]
    lows: dict[str, list[detector.LowPrice]]           # origin -> low prices

    def still_true(self, conn: sqlite3.Connection, now: datetime) -> bool:
        """Nothing stored a price since (every step that does has a run row), it is the same
        Lisbon day, and the ages of the offers moved by minutes only."""
        return (self.runs == db.newest_run(conn) and timedelta() <= now - self.at <= PRICES_LAST
                and _today(now) == _today(self.at))


PRICES_LAST = timedelta(minutes=15)     # a full path's render and approvals take fewer


def _today(now: datetime) -> date:
    return now.astimezone(i18n_pt.LISBON).date()   # the export's "today" (calendar): Lisbon's


def route_prices(ctx: Context, conn: sqlite3.Connection, now: datetime,
                 only_routes: set[str] | None = None) -> RoutePrices:
    today, cfg, runs = _today(now), ctx.config, db.newest_run(conn)
    run_id, run_offers = pipeline.latest_offers(ctx, conn, now, recover_failed=True)
    by_route: dict[str, list[Observation]] = defaultdict(list)
    for o in pipeline.comparable(run_offers):      # a comparison source is not a route's price (D48)
        by_route[o.route_key].append(o)
    all_routes = sorted((r for r in routes.all_routes(conn, cfg.routes)
                         if only_routes is None or r.key in only_routes), key=lambda r: r.key)
    months: dict[str, list[dict]] = {}
    cheapest: dict[str, Observation | None] = {}
    calendars: dict[str, list[Observation]] = {}
    drops: dict[str, price_drops.Drop] = {}
    lows: dict[str, list[detector.LowPrice]] = defaultdict(list)
    for route in all_routes:
        history = pipeline.route_history(ctx, conn, route, now)
        baselines = detector.month_baselines(history, cfg.detector, now, route.rules)
        months[route.key] = [_month(m, b, cfg.detector) for m, b in sorted(baselines.items())]
        offers = by_route.get(route.key, [])
        fresh = [o for o in detector.eligible(offers, route.rules)
                 if detector.is_fresh(o, cfg.detector, now)]
        cheapest[route.key] = detector.cheapest_fresh(offers, cfg.detector, now, route.rules)
        calendars[route.key] = _calendar(fresh, today)
        if route.status == "active" and calendars[route.key]:
            earlier = db.earlier_confirmations(
                conn, route.origin, route.destination,
                before=now - timedelta(days=cfg.detector.lookback_days),
                seen_since=now - timedelta(days=price_drops.REFERENCE_DAYS + 2))
            matches = price_drops.find(calendars[route.key], history + earlier, baselines, cfg.detector,
                                       now, route.rules)
            if matches:
                drops[route.key] = matches[0]
        # An airline's own offer (D47) is a row like the cache's (D70): the rule keeps one
        # offer per trip, the cheapest, and the row says its link kind (`_low_row`).
        lows[route.origin] += detector.low_prices(offers, history, cfg.detector, now,
                                                  route.rules, baselines)
    return RoutePrices(now, runs, run_id, all_routes, months, cheapest, calendars, drops, lows)


def build_export(ctx: Context, conn: sqlite3.Connection, now: datetime | None = None, *,
                 new_links: bool = True, only_routes: set[str] | None = None,
                 fixture: bool = False, prices: RoutePrices | None = None) -> Export:
    """Every contract file as a document. Creates missing partner links when `new_links`
    (from the run's link budget, `pipeline.link_budget`, D24); writes nothing else. `prices`:
    those already read, used while `still_true`."""
    now = now or db.utcnow()
    cfg = ctx.config
    if prices is None or only_routes is not None or not prices.still_true(conn, now):
        prices = route_prices(ctx, conn, now, only_routes)
    run_id, all_routes, months, cheapest, calendars, drops, lows = (
        prices.run_id, prices.routes, prices.months, prices.cheapest, prices.calendars, prices.drops,
        prices.lows)
    keys = {r.key for r in all_routes}
    observed = db.observation_counts(conn)

    # Per-origin row cap (size budget): biggest discounts kept.
    cap = cfg.site.max_low_prices_per_origin
    kept: dict[str, list[detector.LowPrice]] = {}
    truncated: dict[str, int] = {}
    for origin, items in lows.items():
        items = sorted(items, key=lambda lp: (-lp.discount_pct, lp.observation.price,
                                              lp.observation.id))
        kept[origin], truncated[origin] = items[:cap], max(0, len(items) - cap)
    # Tracked partner links for the cache's rows only: an airline's row links to the airline's
    # own page, the observation's link, as its promotions do (D47, no partner API).
    partner_lows = [lp for v in kept.values() for lp in v if not _direct(lp.observation)]
    low_links = pipeline.low_price_links(ctx, conn, partner_lows, now, create=new_links).urls

    deals = exported_deals(ctx, conn, now, keys)
    route_by_key = {r.key: r for r in all_routes}
    live = [(d, o) for d, o in deals if d.status in LIVE]
    deal_links = pipeline.website_links(ctx, conn, live, create=new_links) if live else {}

    low_count = defaultdict(int)
    for items in kept.values():
        for lp in items:
            low_count[lp.observation.route_key] += 1
    # Promotions per route (D53): a group of dates counts once, an ungrouped deal counts itself.
    promo_sets: dict[str, tuple[set, set]] = defaultdict(lambda: (set(), set()))
    for d, o in deals:
        promo_sets[o.route_key][0 if d.status in LIVE else 1].add(d.promotion_id or f"deal:{d.id}")
    promo_count = defaultdict(lambda: [0, 0])
    for key, (live_set, expired_set) in promo_sets.items():
        promo_count[key] = [len(live_set), len(expired_set - live_set)]
    groups = _promotion_groups(ctx, conn, deals, route_by_key)

    origin_codes = list(dict.fromkeys(
        [o for o in cfg.routes.origins if any(r.origin == o for r in all_routes)]
        + sorted({r.origin for r in all_routes})))
    files: dict[str, dict] = {}
    demand_months = db.route_demand_months(conn)
    files["destinations.json"] = {"version": VERSION, "destinations": _destinations(
        conn, all_routes, published_destination_slugs(ctx, conn), ctx.config.destinations_article)}
    files["affiliates.json"] = _affiliates(ctx, conn, new_links, fixture,
                                           files["destinations.json"]["destinations"])
    calendar_links = pipeline.calendar_partner_links(
        ctx, conn, [o for r in all_routes if r.status == "active" for o in calendars[r.key]],
        {lp.observation.id for lp in partner_lows}, now, create=new_links)
    files["routes.json"] = {"version": VERSION, "routes": [
        _route(ctx, r, months[r.key], cheapest[r.key], calendars[r.key], observed.get(r.key, 0),
               low_count[r.key], *promo_count[r.key], demand=_demand(r, demand_months.get(r.key, [])),
               drop=drops.get(r.key), partner_links=calendar_links)
        for r in all_routes]}
    files["origins.json"] = {"version": VERSION, "origins": [
        _origin(ctx, code, all_routes, low_count, promo_count) for code in origin_codes]}
    promotions = sorted(deals, key=lambda p: (p[0].detected_at, p[0].id), reverse=True)
    files["promotions.json"] = {"version": VERSION, "promotions": [
        _promotion(ctx, conn, d, o, route_by_key[o.route_key], deal_links.get(d.id),
                   now=now, group=groups.get(d.promotion_id))
        for d, o in promotions],
        "outcomes": _published(ctx, conn, now)}
    for code in origin_codes:
        files[f"low-prices/{code}.json"] = {
            "version": VERSION, "origin": code, "generated_at": db.utc_iso(now), "run": run_id,
            "cols": LOW_COLS, "truncated": truncated.get(code, 0),
            "rows": [_low_row(lp, low_links.get(lp.observation.id))
                     for lp in sorted(kept.get(code, []), key=_row_order)]}
    files["labels.json"] = _labels(all_routes)
    files["pontes.json"] = _pontes(ctx, origin_codes)
    files["school-holidays.json"] = _school_holidays(ctx, origin_codes)
    files["meta.json"] = _meta(ctx, conn, now, run_id, fixture, origin_codes, files)
    return Export(files)


# --- committed fixtures ---------------------------------------------------------------------

def fixtures_dir(ctx: Context) -> Path:
    return ctx.root / "contract" / "site" / "v1" / "fixtures"


def generate_fixtures(ctx: Context, db_path: Path, out: Path | None = None) -> Export:
    """The committed fixture set: a small, anonymous export of the real database.

    The database file is opened read-only and copied into memory; nothing is written to it
    and no API is called. On that copy only: when no human approved a deal yet, the newest
    deal is marked live and another expired one as approved before it expired, so the site
    can test both states (prices stay the deals' real observations). The windows are those
    of the latest run (`now` = when it finished). A few routes are kept (`fixture_routes`)
    and every booking link becomes a placeholder (`anonymize`).
    """
    source = sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True)
    conn = sqlite3.connect(":memory:")
    source.backup(conn)
    source.close()
    conn.row_factory = sqlite3.Row
    db.init(conn)                                    # migrate the copy, never the file
    routes.sync(conn, ctx.config.routes, db.utcnow())
    _fixture_promotions(conn)
    run_id = db.latest_completed_run_id(conn)
    now = (db.run_finished_at(conn, run_id) if run_id else None) or db.utcnow()
    full = build_export(ctx, conn, now, new_links=False, fixture=True)
    export = anonymize(build_export(ctx, conn, now, new_links=False, fixture=True,
                                    only_routes=fixture_routes(full)))
    export.write(out or fixtures_dir(ctx))
    return export


def _fixture_promotions(conn: sqlite3.Connection) -> None:
    public = public_deal_rows(conn)
    newest_first = [(deal_id, status) for deal_id, status, _ in reversed(db.deal_states(conn))]
    used = {d.id for d, _ in public}
    if newest_first and not any(d.status in LIVE for d, _ in public):
        pick = next((i for i, _ in newest_first if i not in used), None)
        if pick:
            db.fixture_mark_live(conn, pick)
            used.add(pick)
    if not any(d.status == "expired" for d, _ in public):
        pick = next((i for i, s in newest_first if i not in used and s == "expired"), None)
        if pick:
            db.fixture_mark_reviewed(conn, pick)


def fixture_routes(export: Export, origins: int = 3, per_origin: int = 3) -> set[str]:
    """A few routes that show every state: the busiest origins' routes with promotions, low
    prices and prices first, plus a long-haul, a domestic, a dormant route and one without
    a typical low yet, when the data has them."""
    files = export.files
    all_routes = files["routes.json"]["routes"]
    promoted = {p["route"] for p in files["promotions.json"]["promotions"]}

    def score(r: dict):
        return (r["key"] in promoted, r["counts"]["low_prices"], r["cheapest"] is not None,
                r["counts"]["observations"], r["key"])

    totals = defaultdict(int)
    for r in all_routes:
        totals[r["origin"]] += r["counts"]["observations"]
    busiest = sorted(totals, key=lambda o: (-totals[o], o))[:origins]
    keys = set(promoted)
    for origin in busiest:
        mine = sorted((r for r in all_routes if r["origin"] == origin), key=score, reverse=True)
        keys |= {r["key"] for r in mine[:per_origin]}
    extras = [
        lambda r: r["kind"] == "long_haul", lambda r: r["kind"] == "domestic",
        lambda r: r["status"] == "dormant",
        lambda r: not any(m["typical_low"] for m in r["months"]),
    ]
    for wanted in extras:
        if not any(wanted(r) for r in all_routes if r["key"] in keys):
            found = sorted((r for r in all_routes if wanted(r)), key=score, reverse=True)
            keys |= {r["key"] for r in found[:1]}
    return keys


def anonymize(export: Export) -> Export:
    """Placeholder links (`FIXTURE_LINK` + the sub_id the pipeline would use) in place of real
    partner links, on every live promotion and every low price, so the fixtures show the
    tracked-link state without account data; photographers' names become a placeholder."""
    files = json.loads(json.dumps(export.files))
    for route in files["routes.json"]["routes"]:
        for day in route["calendar"]:
            if "partner_link" in day:
                day["partner_link"] = f"{FIXTURE_LINK}site-calendar-{day['obs']}"
    for p in files["promotions.json"]["promotions"]:
        p["booking_link"] = f"{FIXTURE_LINK}site-deal-{p['id']}" if p["live"] else None
    for d in files["destinations.json"]["destinations"]:
        if d["photo"]:
            d["photo"] |= {"photographer": FIXTURE_PHOTOGRAPHER,
                           "photographer_url": "https://pixabay.com/users/exemplo/"}
    link = LOW_COLS.index("link")
    for rel, doc in files.items():
        if rel.startswith("low-prices/"):
            for row in doc["rows"]:
                row[link] = f"{FIXTURE_LINK}site-low-{row[0]}"
    # D61: the networks' official texts are public, but a fixture carries no real link at all.
    for n in files["school-holidays.json"]["networks"]:
        n["source"] = f"{FIXTURE_LINK}fonte-{n['key']}"
    return Export(files)


# --- documents ---------------------------------------------------------------------------

def _month(month: detector.Month, base: detector.Baseline, cfg) -> dict:
    mature = detector.is_mature(base, cfg)
    return {"month": f"{month[0]:04d}-{month[1]:02d}", "days": base.sample_size,
            "typical_low": _eur(base.median) if mature else None,
            "average": _eur(base.mean) if mature else None,
            # D58: the verdict needs medium or high; `low` below the maturity gate (D44).
            "confidence": detector.confidence(base, cfg)}


def _departure_times(o: Observation) -> dict:
    """The two departure clocks as quoted by the airline, never the scrape time.

    The cache carries UTC instants and no time zones for the two airports.
    Converting both to Lisbon time would move a passenger's return flight.
    Leave the pair absent unless both published timestamps agree with the dates.
    """
    if o.source != ryanair.SOURCE:
        return {}
    times = []
    for day, value in ((o.departure_date, o.departure_at), (o.return_date, o.return_at)):
        if not value or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2})?", value):
            return {}
        try:
            stamp = datetime.fromisoformat(value)
        except ValueError:
            return {}
        if stamp.date() != day:
            return {}
        times.append(stamp.strftime("%H:%M"))
    return {"times": times}


def _offer(o: Observation) -> dict:
    return {"obs": o.id, "route": o.route_key, "price": _eur(o.price),
            "departure": _day(o.departure_date), "return": _day(o.return_date),
            "nights": o.nights, "airline": _code(o.airline), "transfers": o.transfers,
            "return_transfers": o.return_transfers,
            "arrival_airport": _code(o.destination_airport),
            **_departure_times(o),
            "found_date": _day(o.found_date), "fetched_at": db.utc_iso(o.fetched_at),
            "baggage": o.with_baggage,          # the GraphQL match (D43) or the airline's own fare (D81)
            # D59: the exact time a traveller found it (GraphQL, D43; the airline's own, D47),
            # null when only the day is known. The page prints the hour and the browser "há x h".
            "found_at": db.utc_iso(o.found_at)}


def _calendar(fresh: list[Observation], today: date) -> list[Observation]:
    """The cheapest of `fresh` per departure date from `today` (Lisbon) on, by date (ties: lower
    id)."""
    best: dict = {}
    for o in sorted(fresh, key=lambda o: (o.price, o.id)):
        if o.departure_date >= today:
            best.setdefault(o.departure_date, o)
    return [best[d] for d in sorted(best)]


def _demand(r: Route, months: list[tuple[str, int]]) -> dict | None:
    """routes.json `demand` (D45): passengers per month (a count, never a price), the last
    month the dataset has and each month's passengers; null without Eurostat data."""
    if r.demand_pax_month is None or r.demand_period is None:
        return None
    return {"pax_month": int(round(r.demand_pax_month)), "period": r.demand_period,
            "months": [{"month": m, "pax": pax} for m, pax in months]}


def _calendar_day(o: Observation, active: bool, partner_link: str | None = None) -> dict:
    """Keep the exact fare and dates together. Never turn a partner quote into an airline link."""
    day = {"dep": _day(o.departure_date), "ret": _day(o.return_date), "obs": o.id,
           "price": _eur(o.price), "stops": _stops(o), "airline": _code(o.airline),
           "arrival_airport": _code(o.destination_airport), "baggage": o.with_baggage,
           "found_date": _day(o.found_date), "found_at": db.utc_iso(o.found_at),
           **_departure_times(o)}
    if active and o.source == ryanair.SOURCE and o.destination_airport:
        day["airline_link"] = ryanair.booking_url(o.origin, o.destination_airport,
                                                  o.departure_date, o.return_date)
    elif active and partner_link:
        day["partner_link"] = partner_link
    return day


def _price_drop(drop: price_drops.Drop) -> dict:
    o = drop.current
    week = [
        {"day": point.day.isoformat(), "quote": None if point.observation is None else {
            "obs": point.observation.id, "price": _eur(point.observation.price),
            "seen_at": db.utc_iso(point.seen_at)}}
        for point in drop.week
    ]
    return {"current": _offer(o), "previous": _offer(drop.previous), "days": drop.days,
            **({"week": week} if week else {}),
            "previous_seen_at": db.utc_iso(drop.reference_at or drop.previous.fetched_at),
            "percent": drop.percent, "source": o.source,
            "seen_at": db.utc_iso(o.last_seen_at or o.fetched_at),
            "booking_link": ryanair.booking_url(o.origin, o.destination_airport,
                                                o.departure_date, o.return_date)}


def _route(ctx: Context, r: Route, months: list[dict], cheapest: Observation | None,
           calendar: list[Observation], observations: int, low_prices: int, live: int,
           expired: int, *, demand: dict | None, drop: price_drops.Drop | None = None,
           partner_links: dict[int, str] | None = None) -> dict:
    origin_city = ctx.config.origin_name(r.origin)
    return {
        "key": r.key, "origin": r.origin, "destination": r.destination, "city": r.city_pt,
        "city_en": r.city_en, "kind": r.kind, "status": r.status,
        "airports": sorted(a for a in (r.destination_airports or "").split(",") if a),
        "rules": r.rules.to_json(),
        "path": f"/voos/{route_slug(origin_city, r.city_pt)}/", "months": months,
        "cheapest": _offer(cheapest) if cheapest else None,
        **({"drop": _price_drop(drop)} if drop else {}),
        "calendar": [_calendar_day(o, r.status == "active", (partner_links or {}).get(o.id))
                     for o in calendar],
        "counts": {"observations": observations, "low_prices": low_prices,
                   "promotions_live": live, "promotions_expired": expired},
        "discovered_at": db.utc_iso(r.discovered_at), "last_observed_at": db.utc_iso(r.last_observed_at),
        "demand": demand,
    }


def _origin(ctx: Context, code: str, all_routes: list[Route], low_count, promo_count) -> dict:
    mine = [r for r in all_routes if r.origin == code]
    name = ctx.config.origin_name(code)
    slug = origin_slug(name)
    return {"iata": code, "name": name, "article": ctx.config.origin_article(code), "slug": slug,
            "path": f"/partidas/{slug}/", "months_path": origin_months_path(name),
            "routes": {"active": sum(r.status == "active" for r in mine),
                       "dormant": sum(r.status == "dormant" for r in mine)},
            "low_prices": sum(low_count[r.key] for r in mine),
            "promotions_live": sum(promo_count[r.key][0] for r in mine)}


def _destinations(conn: sqlite3.Connection, all_routes: list[Route],
                  published: dict[str, list[str]], article_of: dict[str, str]) -> list[dict]:
    """One hub per destination city; `article` from config `destinations_article` (D66)."""
    grouped: dict[str, list[Route]] = defaultdict(list)
    for r in all_routes:
        grouped[r.destination].append(r)
    slugs = destination_slugs({code: rs[0].city_pt for code, rs in grouped.items()}, published)
    out = []
    for code, rs in sorted(grouped.items()):
        first = rs[0]
        photo = db.get_photo(conn, code)
        out.append({
            "code": code, "city": first.city_pt, "article": article_of.get(code),
            "city_en": next((r.city_en for r in rs if r.city_en), None),
            "slug": slugs[code], "path": destination_path(slugs[code]),
            "kinds": sorted({r.kind for r in rs}),
            "airports": sorted({a for r in rs for a in (r.destination_airports or "").split(",")
                                if a}),
            "routes": sorted(r.key for r in rs),
            "photo": None if photo is None else {
                "file": photo.file_path, "photographer": photo.photographer,
                "photographer_url": photo.photographer_url, "source": photo.source.capitalize(),
                "source_url": photo.source_url, "license": photo.license,
                "focus_y": focus_y(photo.source_url), "images": destination_image_paths(slugs[code])},
        })
    return out


def exported_deals(ctx: Context, conn: sqlite3.Connection, now: datetime,
                   keys: set[str] | None = None) -> list[tuple[Deal, Observation]]:
    """The public deals `promotions.json` carries: live ones, and expired ones inside
    `site.expired_promotions_days`, on the routes `keys` (default every route). The full path
    renders again those whose slides show another price than their page (D66)."""
    keys = {r.key for r in routes.all_routes(conn, ctx.config.routes)} if keys is None else keys
    days = ctx.config.site.expired_promotions_days
    exported = []
    for d, o in public_deal_rows(conn):
        if o.route_key not in keys:
            continue
        if d.status in LIVE and (expired := unchecked_expiry(d, o, ctx.config.detector, now)):
            at, reason = expired
            d = replace(d, status="expired", expired_reason=reason, expired_at=at, expired_kind="rules")
        elif d.status in LIVE and pipeline.missing_checked_fare(conn, d, o):
            d = replace(d, status="expired", expired_reason="deixámos de conseguir confirmar esta tarifa",
                        expired_at=d.last_checked_at or d.detected_at, expired_kind="rules")
        if _in_window(d, now, days):
            exported.append((d, o))
    return exported


def _in_window(deal: Deal, now: datetime, days: int) -> bool:
    """Live promotions always; expired ones until `days` after they expired: `expired_at` (D56,
    every expiry writes it; a re-evaluation's has its own time, later than the deal's last
    check), with the pre-v19 fallbacks the backfill used."""
    if deal.status in LIVE:
        return True
    expired_at = deal.expired_at or deal.last_checked_at or deal.detected_at
    return now - expired_at <= timedelta(days=days)


def _latest_seen(conn: sqlite3.Connection, deal: Deal, o: Observation) -> dict | None:
    """Keep the live fare's dates, bag and found time with its actual observation.
    Expired records need only a price reference for the historical expiry reason."""
    seen = pipeline.latest_seen(conn, deal, o)
    if seen and deal.status in LIVE:
        return _offer(seen)
    return {"obs": seen.id, "price": _eur(seen.price)} if seen else None


def _published(ctx: Context, conn: sqlite3.Connection, now: datetime) -> dict | None:
    """`promotions.json` `outcomes` (#79, D56): one line for every live promotion page, from the
    outcomes report: a count, a rate and hours, never a price. Null below
    `review.outcomes_min_n`. Not per run: it moves only when a deal is approved or expires, or
    a day drops out of the window."""
    published = pipeline.site_survival(ctx, conn, now)
    return asdict(published) if published else None


def _promotion_groups(ctx: Context, conn: sqlite3.Connection,
                      deals: list[tuple[Deal, Observation]], routes: dict[str, Route]) -> dict:
    """D53: promotion id -> its page path, its lead (the cheapest live date, else the cheapest
    exported date) and the ids of its live dates, cheapest first, among the exported deals."""
    members: dict[int, list[tuple[Deal, Observation]]] = defaultdict(list)
    for d, o in deals:
        if d.promotion_id is not None:
            members[d.promotion_id].append((d, o))
    groups = {}
    for pid, pairs in members.items():
        by_price = sorted(pairs, key=lambda pair: pipeline.promotion_order(conn, pair))
        live, trips = [], set()
        for pair in by_price:                 # one date per trip: its cheapest live deal
            trip = (pair[1].departure_date, pair[1].return_date)
            if pair[0].status in LIVE and trip not in trips:
                trips.add(trip)
                live.append(pair)
        lead, o = (live or by_price)[0]
        route = routes[o.route_key]
        groups[pid] = {"id": pid,
                       "path": promotion_path(ctx, conn, pid, ctx.config.origin_name(o.origin),
                                              route.city_pt),
                       "lead": lead.id, "dates": [d.id for d, _ in live]}
    return groups


def _public_reason(d: Deal, latest: dict | None) -> str | None:
    """Keep the original internally. Historical explanations can also quote a
    different airport, a pruned observation or a rule instead of a fare."""
    reason = d.expired_reason
    if reason == "a viagem já não aparece nos preços mais recentes":
        return NO_MATCH
    if not reason or not re.search(r"€|\bEUR\b", reason, re.IGNORECASE):
        return reason
    if not latest:
        return "deixámos de conseguir confirmar esta tarifa"
    if reason in (rise_reason(latest["price"]), rise_reason(latest["price"], d.baseline_median)):
        return reason
    return "a tarifa deixou de cumprir os critérios da promoção"


def _promotion(ctx: Context, conn: sqlite3.Connection, d: Deal, o: Observation, route: Route,
               link: str | None, *, now: datetime, group: dict | None = None) -> dict:
    live = d.status in LIVE
    latest = _latest_seen(conn, d, o)
    reason = None if live else _public_reason(d, latest)
    # A failed render must not leave the old price in a slide or social preview.
    shown_id = latest["obs"] if live and latest else o.id
    rendered_id = d.rendered_observation_id or d.observation_id
    images = deal_image_paths(ctx, d) if rendered_id == shown_id else None
    own_path = f"/promos/{promo_slug(d.id, ctx.config.origin_name(o.origin), route.city_pt)}/"
    return {
        "id": d.id, "route": o.route_key, "status": d.status, "live": live,
        # D53: a grouped date shows on its promotion's page (its own old URL redirects there).
        "path": group["path"] if group else own_path,
        "promotion": None if group is None else {
            "id": group["id"], "path": group["path"], "lead": d.id == group["lead"],
            "dates": list(group["dates"])},
        "offer": _offer(o),
        "typical_low": None if d.baseline_median is None else _eur(d.baseline_median),
        "baseline_days": d.sample_size, "rule": d.rule,
        "discount_pct": None if d.discount_pct is None else round(d.discount_pct, 4),
        "detected_at": db.utc_iso(d.detected_at), "approved_at": db.utc_iso(d.reviewed_at),
        "published_at": db.utc_iso(d.published_at),
        "checked_at": db.utc_iso(d.last_checked_at or o.fetched_at),
        "booking_link": link if live else None,
        # D47: where the price and the link come from, and the newest price of the same trip at
        # every other source (each on its observation): a comparison the page shows as such.
        "source": o.source,
        "link_kind": "airline" if o.source in AIRLINE_SOURCES else "partner",
        "seller": source_label(o.source),
        "also_seen": [{"source": a.source, "label": seller_label(a), "obs": a.id, "eur": _eur(a.price),
                       "seen_at": db.utc_iso(a.last_seen_at or a.fetched_at)}
                      for a in pipeline.also_seen(conn, o, now)] if live else [],
        "post_url": d.post_url if d.post_url and INSTAGRAM_POST.match(d.post_url) else None,
        # D53: the last recheck's price while live (within the tolerance of the detected one),
        # on its own stored observation: the page shows it instead of the detected price.
        "latest": latest if live else None,
        "expired": None if live else {"reason": reason, "latest": latest},
        "images": None if images is None else dict(zip(("slides", "thumb", "og"), images)),
    }


def _is_lead(p: dict) -> bool:
    """An item that is a page of its own: ungrouped, or the lead of its promotion (D53)."""
    return p.get("promotion") is None or p["promotion"]["lead"]


def _row_order(lp: detector.LowPrice):
    o = lp.observation
    return (o.departure_date, o.return_date, o.destination, o.price, o.id)


def _stops(o: Observation) -> int | None:
    if o.transfers is None or o.return_transfers is None:
        return None
    return max(o.transfers, o.return_transfers)


def _direct(o: Observation) -> bool:
    """An airline's own offer (D47): its link is the airline's page, not a partner link."""
    return o.source in AIRLINE_SOURCES


def _low_row(lp: detector.LowPrice, link: str | None) -> list:
    """`link`: the stored partner link of a cache row. An airline's row (D70) carries the
    airline's own page for the dates (the observation's link, https only) and says so in
    `link_kind`, so the site prints the direct disclosure next to its button."""
    o = lp.observation
    if _direct(o):
        link = o.deep_link if (o.deep_link or "").startswith("https://") else None
    return [o.id, o.destination, _eur(o.price), _day(o.departure_date), _day(o.return_date),
            _day(o.found_date), db.utc_iso(o.fetched_at, minutes=True), _code(o.airline), _stops(o),
            _code(o.destination_airport), _eur(lp.baseline.median), link, o.with_baggage,
            db.utc_iso(o.found_at, minutes=True),      # D59: the exact found time, to the minute
            "airline" if _direct(o) else "partner"]


def _labels(all_routes: list[Route]) -> dict:
    # Calendar cards only receive a label map. Extend D66's sole-airport fallback to
    # that map only if *every* route listing this code agrees on one city and airport.
    # Never label a second airport, e.g. SDU, with the name of the first one (GIG).
    airports = dict(i18n_pt.AIRPORTS)
    cities: dict[str, set[str | None]] = defaultdict(set)
    for r in all_routes:
        codes = (r.destination_airports or "").split(",")
        for code in codes:
            if code and code not in airports:
                cities[code].add(r.city_pt if codes == [r.destination] else None)
    for code, names in cities.items():
        if len(names) == 1 and (name := next(iter(names))):
            airports[code] = name
    return {
        "version": VERSION, "airlines": dict(i18n_pt.AIRLINES),
        "airports": {code: {"name": name, "remote": code in i18n_pt.REMOTE_AIRPORTS}
                     for code, name in airports.items()},
        "kinds": dict(i18n_pt.ROUTE_KIND), "route_status": dict(i18n_pt.ROUTE_STATUS),
        "months": list(i18n_pt.MONTHS), "months_short": list(i18n_pt.MONTHS_SHORT),
        "weekdays_short": list(i18n_pt.WEEKDAYS_SHORT),
        "disclosure": {"site": SITE_DISCLOSURE, "post": DISCLOSURE, "affiliate": BLOCK_DISCLOSURE,
                       "direct": DIRECT_DISCLOSURE},
    }


def _pontes(ctx: Context, origin_codes: list[str]) -> dict:
    """Every long weekend of the calendar, past ones too (their pages stay, D31), with one page
    path per origin. Which are past is the site's call, from meta.generated_at."""
    items = []
    for p in pontes.pontes(pontes.load_calendar(ctx.holidays_file)):
        h = p.holiday
        items.append({
            "slug": p.slug, "name": p.name,
            "holiday": {"date": _day(h.day), "name": h.name, "optional": h.optional},
            "days_off": {"first": _day(p.first_off), "last": _day(p.last_off)},
            "bridge": _day(p.bridge), "window": {"start": _day(p.start), "end": _day(p.end)},
            "origins": [{"iata": code, "path": ponte_path(p.slug, ctx.config.origin_name(code))}
                        for code in origin_codes],
        })
    return {"version": VERSION, "source": HOLIDAYS_SOURCE, "pontes": items}


def _school_holidays(ctx: Context, origin_codes: list[str]) -> dict:
    """The school breaks of the calendar (D61), past ones too, each with its travel window and
    one page path per origin; none until a human reviewed the file (`published`). The networks
    and their official sources always, so the page can cite them."""
    cal = school_holidays.load_calendar(ctx.school_holidays_file)
    return {
        "version": VERSION, "reviewed": cal.reviewed, "last_checked": _day(cal.last_checked),
        "networks": [{"key": n.key, "name": n.name, "source": n.source, "source_name": n.source_name}
                     for n in cal.networks],
        "breaks": [{
            "slug": b.page_slug, "name": b.name, "network": b.network.key,
            "start": _day(b.start), "end": _day(b.end),
            "window": {"start": _day(b.window_start), "end": _day(b.window_end)},
            "origins": [{"iata": code, "path": school_holiday_path(b.page_slug, ctx.config.origin_name(code))}
                        for code in origin_codes],
        } for b in cal.published],
    }


def _affiliates(ctx: Context, conn: sqlite3.Connection, new_links: bool, fixture: bool,
                hubs: list[dict]) -> dict:
    """The affiliate blocks' data (D37): every programme (its brand, null while not configured)
    and a tracked link per (published article, configured programme it lists). Fixture data
    links the test-only articles (`fixture: true`) only, to a placeholder each: the committed
    fixtures depend on the test content, never on which real articles are approved (a fixture
    build still builds those, their blocks render nothing and warn). `destinations` (D73):
    a tracked link per (destination hub, configured destination programme), placeholders
    in fixture data too."""
    aff = ctx.config.affiliate
    published = articles.published(node.web_dir(ctx), fixture=fixture)
    if fixture:
        test_only = [a for a in published if a.fixture]
        links = {pair: f"{FIXTURE_LINK}{a.sub_id}"
                 for pair, (a, _) in pipeline.block_targets(ctx, test_only).items()}
        stays = {pair: f"{FIXTURE_LINK}{sub_id}"
                 for pair, (_, sub_id) in pipeline.destination_targets(ctx, hubs).items()}
    else:
        links = pipeline.article_links(ctx, conn, published, create=new_links)
        stays = pipeline.destination_links(ctx, conn, hubs, create=new_links)
    return {
        "version": VERSION,
        "programmes": {p: ({"brand": c.brand} if (c := aff.programme(p)) else None)
                       for p in PROGRAMMES + DESTINATION_PROGRAMMES},
        "links": [{"article": key, "programme": p, "url": url}
                  for (key, p), url in sorted(links.items())],
        "destinations": [{"destination": code, "programme": p, "url": url}
                         for (code, p), url in sorted(stays.items())],
    }


def _meta(ctx: Context, conn: sqlite3.Connection, now: datetime, run_id: int | None,
          fixture: bool, origin_codes: list[str], files: dict[str, dict]) -> dict:
    det = ctx.config.detector
    run = None
    if run_id is not None:
        run = {"id": run_id, "finished_at": db.utc_iso(db.run_finished_at(conn, run_id))}
    promotions = files["promotions.json"]["promotions"]
    return {
        "version": VERSION, "generated_at": db.utc_iso(now), "fixture": fixture, "run": run,
        "currency": "EUR", "base_url": ctx.config.site.base_url,
        # Third-party scripts the site may load (D34); a fixture build never gets them.
        "analytics_token": None if fixture else ctx.config.site.analytics_token,
        "search_widget": None if fixture else ctx.search_widget(),   # Project + marker checked
        "instagram_handle": ctx.config.brand.handle,
        "detector": {"low_threshold": det.low_threshold, "threshold": det.threshold,
                     "min_saving_eur": det.min_saving_eur,
                     "high_margin": ctx.config.site.price_insight.high_margin,     # D58
                     "min_baseline_days": det.min_baseline_days,
                     "min_dates_per_day": det.min_dates_per_day,
                     "max_offer_age_days": det.max_offer_age_days,
                     "max_unchecked_hours": det.max_unchecked_hours,
                     "lookback_days": det.lookback_days},
        # Route demand (D45): below this many passengers a month, a route without a price says
        # "rota com pouca procura" (a count, never a price).
        "demand": {"thin_pax_month": ctx.config.demand.thin_pax_month},
        # D60: how the home page and /promos/ show expired promotions (config site.*).
        "home_expired_max": ctx.config.site.home_expired_max,
        "expired_promotions_days": ctx.config.site.expired_promotions_days,
        "files": {"origins": "origins.json", "routes": "routes.json",
                  "destinations": "destinations.json", "promotions": "promotions.json",
                  "labels": "labels.json", "pontes": "pontes.json",
                  "school_holidays": "school-holidays.json",      # D61
                  "affiliates": "affiliates.json",
                  "low_prices": {c: f"low-prices/{c}.json" for c in origin_codes}},
        "counts": {"origins": len(origin_codes),
                   "routes": len(files["routes.json"]["routes"]),
                   "destinations": len(files["destinations.json"]["destinations"]),
                   "promotions_live": sum(p["live"] for p in promotions if _is_lead(p)),
                   "promotions_expired": sum(not p["live"] for p in promotions if _is_lead(p)),
                   "low_prices": sum(len(files[f"low-prices/{c}.json"]["rows"])
                                     for c in origin_codes)},
    }
