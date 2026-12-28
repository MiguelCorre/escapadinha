"""Website data contract v1 (D27): the JSON export validates against the schemas in
contract/site/v1, every price in it traces to stored data, the per-origin low-price files
stay inside their size budget, and the committed fixtures validate too."""

from __future__ import annotations

import gzip
import json
import re
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest
import respx
from jsonschema import Draft202012Validator
from referencing import Registry, Resource
from typer.testing import CliRunner

from escapadinha import cli, detector, pipeline, routes, site_data
from escapadinha.models import Photo
from escapadinha.storage import db
from test_pipeline import ctx, mock_links, seed_history  # noqa: F401
from test_traceability import (
    Refs, build_scenario, cents, history, offer, store_run, untraceable,
)

REPO = Path(__file__).resolve().parents[1]
CONTRACT = REPO / "contract" / "site" / "v1"


@pytest.mark.parametrize("value, expected", [
    (111.955, 111.96), (123.805, 123.80), (139.695, 139.70), (40.001, 40),
])
def test_export_rounds_fractional_cent_statistics_once(value, expected):
    price = site_data._eur(value)
    assert price == expected
    assert cents(price) == cents(value)


def registry() -> Registry:
    resources = []
    for path in sorted(CONTRACT.glob("*.schema.json")):
        schema = json.loads(path.read_text("utf-8"))
        resources.append((schema["$id"], Resource.from_contents(schema)))
    return Registry().with_resources(resources)


def schema_for(rel: str) -> dict:
    name = "low-prices" if rel.startswith("low-prices/") else rel.removesuffix(".json")
    return json.loads((CONTRACT / f"{name}.schema.json").read_text("utf-8"))


def validation_errors(out: Path) -> list[str]:
    reg, errors = registry(), []
    for path in sorted(out.rglob("*.json")):
        rel = path.relative_to(out).as_posix()
        validator = Draft202012Validator(schema_for(rel), registry=reg)
        errors += [f"{rel} {list(e.absolute_path)}: {e.message}"
                   for e in validator.iter_errors(json.loads(path.read_text("utf-8")))]
    return errors


def read(out: Path, rel: str):
    return json.loads((out / rel).read_text("utf-8"))


@pytest.fixture
def exported(ctx, tmp_path):  # noqa: F811
    """The traceability scenario's database exported (partner links API mocked)."""
    with respx.mock:
        mock_links()
        conn = pipeline.open_db(ctx)
        scenario = build_scenario(ctx, conn)
        out = tmp_path / "site-data"
        summary = site_data.export_site_data(ctx, conn, out)
        yield ctx, conn, scenario, out, summary


def test_export_validates_against_the_v1_schemas(exported):
    ctx, conn, _, out, _ = exported
    meta = read(out, "meta.json")
    assert meta["version"] == 1 and meta["fixture"] is False
    assert meta["run"]["id"] == db.latest_completed_run_id(conn)
    listed = {v for v in meta["files"].values() if isinstance(v, str)}
    listed |= set(meta["files"]["low_prices"].values()) | {"meta.json"}
    assert {p.relative_to(out).as_posix() for p in out.rglob("*.json")} == listed
    assert validation_errors(out) == []


def test_validation_catches_a_broken_document(exported):
    """Guard against a vacuous schema check."""
    _, _, _, out, _ = exported
    doc = read(out, "routes.json")
    doc["routes"][0]["months"].append({"month": "2026-13", "typical_low": -1})
    (out / "routes.json").write_text(json.dumps(doc), "utf-8")
    assert len(validation_errors(out)) >= 2


# --- traceability (D2): every price in the export maps to stored data ------------------------

def price_fields(node, path=""):
    """(path, 'eur' | 'offer') for every price-typed field of a schema (`*` = any element)."""
    if not isinstance(node, dict):
        return
    ref = node.get("$ref", "")
    if ref.endswith("#/$defs/eur"):
        yield path, "eur"
    if ref.endswith("#/$defs/offer"):
        yield path, "offer"
    for key, sub in node.items():
        if key == "properties":
            for name, prop in sub.items():
                yield from price_fields(prop, f"{path}/{name}")
        elif key == "items":
            yield from price_fields(sub, f"{path}/*")
        elif key == "prefixItems":
            for i, item in enumerate(sub):
                yield from price_fields(item, f"{path}/{i}")
        elif key in ("anyOf", "oneOf", "allOf"):
            for item in sub:
                yield from price_fields(item, path)


# What `untraced_prices` checks, per schema. A new price field fails the guard below until
# the checker learns how to trace it.
CHECKED = {
    "defs": set(),
    "routes": {("/routes/*/months/*/typical_low", "eur"), ("/routes/*/months/*/average", "eur"),
               ("/routes/*/cheapest", "offer"), ("/routes/*/calendar/*/price", "eur"),
               ("/routes/*/drop/previous", "offer"), ("/routes/*/drop/current", "offer"),
               ("/routes/*/drop/week/*/quote/price", "eur")},
    "promotions": {("/promotions/*/offer", "offer"), ("/promotions/*/typical_low", "eur"),
                   ("/promotions/*/expired/latest/price", "eur"),
                   ("/promotions/*/latest", "offer"),               # D88: the whole checked fare
                   ("/promotions/*/latest/price", "eur"),            # D53: the last recheck's price
                   ("/promotions/*/also_seen/*/eur", "eur")},
    "low-prices": {("/rows/*/2", "eur"), ("/rows/*/10", "eur")},
}


def test_the_checker_covers_every_price_field_in_the_schemas():
    defs = json.loads((CONTRACT / "defs.schema.json").read_text("utf-8"))["$defs"]
    assert set(price_fields(defs["offer"])) == {("/price", "eur")}   # checked with its `obs`
    for path in sorted(CONTRACT.glob("*.schema.json")):
        name = path.name.removesuffix(".schema.json")
        assert set(price_fields(json.loads(path.read_text("utf-8")))) == CHECKED.get(name, set()), name


def route_lows(ctx, conn, key: str) -> dict[str, set[int]]:
    """'YYYY-MM' -> typical low and plain average (cents) recomputed from stored observations."""
    route = routes.get_route(conn, ctx.config.routes, key)
    history = pipeline.route_history(ctx, conn, route, db.utcnow())
    return {f"{y:04d}-{m:02d}": {cents(b.median), cents(b.mean)}
            for (y, m), b in detector.month_baselines(history, ctx.config.detector, db.utcnow(),
                                                      route.rules).items() if b.median}


def untraced_prices(ctx, conn, out: Path) -> list[str]:
    bad = []

    def offer(where: str, o: dict, route: str) -> None:
        stored = db.get_observation(conn, o["obs"])
        if stored.route_key != route or cents(stored.price) != cents(o["price"]):
            bad.append(f"{where}: {o['price']} (obs {o['obs']})")

    for r in read(out, "routes.json")["routes"]:
        lows = route_lows(ctx, conn, r["key"])
        for m in r["months"]:
            for field in ("typical_low", "average"):
                if m[field] is not None and cents(m[field]) not in lows.get(m["month"], set()):
                    bad.append(f"{r['key']} {m['month']} {field}: {m[field]}")
        if r["cheapest"]:
            offer(f"{r['key']} cheapest", r["cheapest"], r["key"])
        if "drop" in r:
            for entry in r["drop"].get("week", []):
                if entry["quote"]:
                    offer(f"{r['key']} drop {entry['day']}", entry["quote"], r["key"])
            for when in ("current", "previous"):
                offer(f"{r['key']} drop {when}", r["drop"][when], r["key"])
            if r["drop"]["current"]["obs"] not in {day["obs"] for day in r["calendar"]}:
                bad.append(f"{r['key']} drop: current price not in calendar")
        for c in r["calendar"]:
            offer(f"{r['key']} calendar {c['dep']}", c, r["key"])
            stored = db.get_observation(conn, c["obs"])
            if stored.departure_date.isoformat() != c["dep"]:
                bad.append(f"{r['key']} calendar {c['dep']}: obs {c['obs']} departs another day")
    for p in read(out, "promotions.json")["promotions"]:
        deal, obs = db.get_deal(conn, p["id"])
        offer(f"promotion {p['id']}", p["offer"], obs.route_key)
        if p["offer"]["obs"] != obs.id:
            bad.append(f"promotion {p['id']}: offer is not the deal's observation")
        for a in p.get("also_seen", []):           # D47: each comparison price on its observation
            offer(f"promotion {p['id']} also_seen {a['source']}", {"obs": a["obs"], "price": a["eur"]},
                  obs.route_key)
        if p["typical_low"] is not None and cents(p["typical_low"]) != cents(deal.baseline_median):
            bad.append(f"promotion {p['id']} typical_low: {p['typical_low']}")
        if p.get("latest"):                   # D53: the live page's price, the recheck's
            offer(f"promotion {p['id']} latest", p["latest"], obs.route_key)
            if (deal.checked_observation_id is not None
                    and deal.checked_observation_id != p["latest"]["obs"]):
                bad.append(f"promotion {p['id']} latest is not the selected observation")
            if cents(p["latest"]["price"]) != cents(deal.last_seen_price or -1):
                bad.append(f"promotion {p['id']} latest is not the deal's recheck price")
        if p["expired"]:
            if p["expired"]["latest"]:
                offer(f"promotion {p['id']} latest", p["expired"]["latest"], obs.route_key)
            reason = p["expired"]["reason"] or ""
            if "€" in reason and not p["expired"]["latest"]:
                bad.append(f"promotion {p['id']} quotes a rise without its observation")
            bad += [f"promotion {p['id']} reason: {s}"
                    for s in untraceable(ctx, conn, reason, Refs(deals={p["id"]}))]
    for path in sorted((out / "low-prices").glob("*.json")):
        doc = read(out, f"low-prices/{path.name}")
        cols = {c: i for i, c in enumerate(doc["cols"])}
        for row in doc["rows"]:
            key = f"{doc['origin']}-{row[cols['dest']]}"
            offer(f"{path.name} row", {"obs": row[cols["obs"]], "price": row[cols["price"]]}, key)
            if cents(row[cols["typical"]]) not in route_lows(ctx, conn, key).get(row[cols["dep"]][:7], set()):
                bad.append(f"{path.name} {key} typical: {row[cols['typical']]}")
    return bad


def test_every_price_in_the_export_traces_to_stored_data(exported):
    ctx, conn, _, out, _ = exported
    assert untraced_prices(ctx, conn, out) == []
    # the check really looked at prices of every kind
    assert read(out, "meta.json")["counts"]["low_prices"] >= 4
    assert len(read(out, "promotions.json")["promotions"]) == 2


def test_the_export_checker_flags_a_fabricated_price(exported):
    ctx, conn, _, out, _ = exported
    doc = read(out, "low-prices/LIS.json")
    doc["rows"][0][2] = 19
    (out / "low-prices/LIS.json").write_text(json.dumps(doc), "utf-8")
    doc = read(out, "routes.json")
    month = next(m for r in doc["routes"] for m in r["months"] if m["typical_low"])
    month["average"] = 12.34
    (out / "routes.json").write_text(json.dumps(doc), "utf-8")
    bad = untraced_prices(ctx, conn, out)
    assert len(bad) == 2 and "19" in bad[0] + bad[1] and "12.34" in bad[0] + bad[1]


# --- what the pages need ------------------------------------------------------------------

def route(out: Path, key: str) -> dict:
    return next(r for r in read(out, "routes.json")["routes"] if r["key"] == key)


def test_routes_carry_typical_lows_averages_status_and_counts(ctx, tmp_path):  # noqa: F811
    conn = pipeline.open_db(ctx)
    seed_history(conn, days=25, price=100)       # LIS-LON daily lows 100/101/102 €
    jan = date(db.utcnow().year + 1, 1, 10)
    store_run(conn, history("LIS", "BCN", [40, 41], jan))         # 2 days: not mature yet
    db.set_route_status(conn, [("OPO", "BER")], "dormant")
    out = tmp_path / "data"
    site_data.export_site_data(ctx, conn, out, new_links=False)

    lon = route(out, "LIS-LON")
    # 22 days older than the freshness window: 8 x 100, 7 x 101, 7 x 102 -> median 101,
    # mean 2221 / 22 = 100,95.
    assert lon["months"] == [{"month": "2026-11", "typical_low": 101, "average": 100.95,
                              "days": 22, "confidence": "high"}]         # D58: 22 lows, CV 0.01
    assert lon["path"] == "/voos/lisboa-londres/" and lon["kind"] == "europe"
    assert lon["rules"] == {"direct_only": True, "min_nights": 2, "max_nights": 10,
                            "max_transfers": 0}
    assert lon["counts"]["observations"] == 50 and lon["status"] == "active"   # 2 a day
    assert route(out, "LIS-BCN")["months"] == [
        {"month": f"{jan:%Y-%m}", "typical_low": None, "average": None, "days": 2,
         "confidence": "low"}]
    assert route(out, "OPO-BER")["status"] == "dormant"
    origins = {o["iata"]: o for o in read(out, "origins.json")["origins"]}
    assert list(origins) == ["LIS", "OPO"] and origins["OPO"]["routes"]["dormant"] == 1
    assert origins["LIS"]["name"] == "Lisboa" and origins["LIS"]["slug"] == "lisboa"
    dests = {d["code"]: d for d in read(out, "destinations.json")["destinations"]}
    assert dests["LON"]["routes"] == ["LIS-LON", "OPO-LON"] and dests["LON"]["city"] == "Londres"
    assert validation_errors(out) == []


def test_cheapest_is_the_routes_cheapest_fresh_offer_within_its_rules(exported):
    ctx, conn, s, out, _ = exported
    cheapest = route(out, "LIS-LON")["cheapest"]
    # 50 € has a stop (direct-only route), so 60 € (the live promotion's offer) is cheapest.
    assert cheapest["price"] == 60 and cheapest["obs"] == db.get_deal(conn, s.live_deal)[1].id
    assert cheapest["arrival_airport"] == "LGW" and cheapest["found_date"]
    assert cheapest["fetched_at"].endswith("Z")


def test_promotions_live_and_expired_after_approval(exported):
    ctx, conn, s, out, _ = exported
    promos = {p["id"]: p for p in read(out, "promotions.json")["promotions"]}
    assert set(promos) == {s.live_deal, s.expired_deal}           # never-approved deal left out
    live, expired = promos[s.live_deal], promos[s.expired_deal]
    assert live["live"] and live["status"] == "approved"
    assert live["path"] == f"/promos/{s.live_deal}-lisboa-londres/"
    assert live["offer"]["price"] == 60 and live["typical_low"] == 100.5
    assert live["booking_link"] == db.get_deal(conn, s.live_deal)[0].affiliate_url
    assert live["booking_link"].startswith("https://aviasales.tpo.lu/")
    assert not expired["live"] and expired["booking_link"] is None
    assert expired["expired"]["reason"] == "o preço subiu para 90 €"
    assert expired["expired"]["latest"]["price"] == 90
    assert db.get_observation(conn, expired["expired"]["latest"]["obs"]).price == 90
    assert [p["id"] for p in read(out, "promotions.json")["promotions"]] == [s.live_deal,
                                                                           s.expired_deal]


@pytest.mark.parametrize("post_url, shown", [
    ("https://www.instagram.com/p/C1234/", "https://www.instagram.com/p/C1234/"),
    ("https://instagram.com/p/C1234/", "https://instagram.com/p/C1234/"),
    ("https://t.me/pontonomada/12", None),           # given by hand: not an Instagram post
    (None, None),
])
def test_a_published_promotion_carries_its_instagram_post(exported, tmp_path, post_url, shown):
    """D36: the publisher's permalink reaches the deal through the published event; the page
    links it. Approved promotions have none yet."""
    ctx, conn, s, out, _ = exported
    assert {p["post_url"] for p in read(out, "promotions.json")["promotions"]} == {None}
    conn.execute("UPDATE deals SET status = 'published', published_at = reviewed_at, "
                 "post_url = ? WHERE id = ?", (post_url, s.live_deal))
    conn.commit()
    again = tmp_path / "again"
    site_data.export_site_data(ctx, conn, again, new_links=False)
    promos = {p["id"]: p for p in read(again, "promotions.json")["promotions"]}
    assert promos[s.live_deal]["status"] == "published"
    assert promos[s.live_deal]["post_url"] == shown and promos[s.expired_deal]["post_url"] is None
    assert validation_errors(again) == []


def test_expired_promotions_leave_the_export_after_the_configured_window(exported):
    """`site.expired_promotions_days` (default 30) after it expired (`expired_at`, D56: a
    re-evaluation's expiry has its own time, later than the deal's last check). The other
    promotion also times out without new confirmations, two days earlier."""
    ctx, conn, s, _, _ = exported
    assert ctx.config.site.expired_promotions_days == 30
    last_checked = db.get_deal(conn, s.expired_deal)[0].last_checked_at
    expired_at = last_checked + timedelta(days=2)
    conn.execute("UPDATE deals SET expired_at = ? WHERE id = ?", (expired_at.isoformat(), s.expired_deal))
    conn.commit()

    def exported_ids(days_later: float) -> list[int]:
        export = site_data.build_export(ctx, conn, expired_at + timedelta(days=days_later),
                                        new_links=False)
        route = next(r for r in export.files["routes.json"]["routes"] if r["key"] == "OPO-PAR")
        promos = export.files["promotions.json"]["promotions"]
        assert route["counts"]["promotions_expired"] == sum(
            not p["live"] for p in promos if p["route"] == route["key"])
        assert export.counts["promotions_expired"] == sum(not p["live"] for p in promos)
        return [p["id"] for p in promos]

    assert exported_ids(29.9) == [s.expired_deal]
    assert exported_ids(30.1) == []
    ctx.config.site.expired_promotions_days = 60
    assert exported_ids(30.1) == [s.live_deal, s.expired_deal]


@pytest.mark.parametrize("status", ["approved", "published"])
def test_standalone_export_never_reactivates_a_stale_price(exported, status):
    ctx, conn, s, _, _ = exported
    db.set_deal_status(conn, s.live_deal, status)
    deal, obs = db.get_deal(conn, s.live_deal)
    checked = max(t for t in (deal.detected_at, deal.last_checked_at, deal.reviewed_at) if t)
    end = checked + timedelta(hours=ctx.config.detector.max_unchecked_hours)
    def row(now):
        data = site_data.build_export(ctx, conn, now, new_links=False)
        return next(p for p in data.files["promotions.json"]["promotions"] if p["id"] == s.live_deal)
    assert row(end - timedelta(seconds=1))["live"]
    stale = row(end)
    assert stale["status"] == "expired" and "sem confirmação" in stale["expired"]["reason"]
    assert not stale["live"] and stale["booking_link"] is None
    assert not stale["also_seen"]
    assert db.get_deal(conn, s.live_deal) == (deal, obs)


def test_promotions_carry_what_visitors_may_know_about_approved_ones(exported, tmp_path):
    """#79 (D56): `outcomes` is `outcomes.published` over the deals of the last
    `review.outcomes_days` days, null below `review.outcomes_min_n` judged; the page's line."""
    from escapadinha import outcomes
    ctx, conn, s, out, _ = exported
    assert ctx.config.review.outcomes_min_n == 20
    assert read(out, "promotions.json")["outcomes"] is None            # two approved deals
    ctx.config.review.outcomes_min_n = 1
    now = db.utcnow()
    rows = pipeline.deal_outcomes(ctx, conn, now - timedelta(days=ctx.config.review.outcomes_days))
    expected = outcomes.published(rows, min_n=1)
    assert expected is not None and expected.hours == 24
    assert {o.deal_id for o in rows if o.approved_at} == {s.live_deal, s.expired_deal}
    again = tmp_path / "again"
    site_data.export_site_data(ctx, conn, again, new_links=False)
    assert read(again, "promotions.json")["outcomes"] == {
        "approved_n": expected.approved_n, "still_valid_pct": expected.still_valid_pct, "hours": 24}
    assert validation_errors(again) == []


def test_baggage_comes_only_from_an_enriched_observation(exported):
    """`baggage` on offers and low-price rows (D43): the matched offer's value, null elsewhere."""
    ctx, conn, s, out, _ = exported
    doc = read(out, "low-prices/LIS.json")
    rows = {r[0]: dict(zip(doc["cols"], r)) for r in doc["rows"]}
    assert "baggage" in doc["cols"] and all(r["baggage"] is None for r in rows.values())
    assert all(r["cheapest"] is None or r["cheapest"]["baggage"] is None
               for r in read(out, "routes.json")["routes"])
    assert all(p["offer"]["baggage"] is None for p in read(out, "promotions.json")["promotions"])
    db.set_enrichment(conn, s.low_only[1], with_baggage=True, baggage_code="1PC20", gate="Trip.com",
                      found_at=db.utcnow())
    export = site_data.build_export(ctx, conn, new_links=False)
    rows = {r[0]: dict(zip(export.files["low-prices/LIS.json"]["cols"], r))
            for r in export.files["low-prices/LIS.json"]["rows"]}
    assert rows[s.low_only[1]]["baggage"] is True
    assert all(r["baggage"] is None for i, r in rows.items() if i != s.low_only[1])
    assert "Trip.com" not in json.dumps(export.files)          # the agency stays off the site


def test_found_at_is_the_observations_exact_found_time(exported):
    """D59 (#81): `found_at` on offers (to the second) and low-price rows (to the minute) is the
    observation's exact found time, null when only the day is known; never a guess."""
    ctx, conn, s, out, _ = exported
    doc = read(out, "low-prices/LIS.json")
    rows = {r[0]: dict(zip(doc["cols"], r)) for r in doc["rows"]}
    assert "found_at" in doc["cols"] and all(r["found_at"] is None for r in rows.values())
    # D70: every row says its link kind; the cache's rows are partner rows.
    assert doc["cols"][-1] == "link_kind" and {r["link_kind"] for r in rows.values()} == {"partner"}
    assert all(p["offer"]["found_at"] is None for p in read(out, "promotions.json")["promotions"])
    at = datetime(2026, 11, 1, 13, 5, 44, tzinfo=timezone.utc)
    db.set_enrichment(conn, s.low_only[1], with_baggage=None, baggage_code=None, gate=None,
                      found_at=at)
    live_obs = db.get_deal(conn, s.live_deal)[1]
    db.set_enrichment(conn, live_obs.id, with_baggage=None, baggage_code=None, gate=None, found_at=at)
    export = site_data.build_export(ctx, conn, new_links=False)
    rows = {r[0]: dict(zip(export.files["low-prices/LIS.json"]["cols"], r))
            for r in export.files["low-prices/LIS.json"]["rows"]}
    assert rows[s.low_only[1]]["found_at"] == "2026-11-01T13:05Z"
    assert rows[s.low_only[1]]["found"] == db.get_observation(conn, s.low_only[1]).found_date.isoformat()
    promo = next(p for p in export.files["promotions.json"]["promotions"] if p["id"] == s.live_deal)
    assert promo["offer"]["found_at"] == "2026-11-01T13:05:44Z"
    # The live promotion's own offer is a low-price row too (D24): the two enriched rows only.
    assert all(r["found_at"] is None for i, r in rows.items() if i not in (s.low_only[1], live_obs.id))


def test_low_prices_per_origin_with_found_date_and_tracked_links(exported):
    ctx, conn, s, out, _ = exported
    doc = read(out, "low-prices/LIS.json")
    rows = {r[0]: dict(zip(doc["cols"], r)) for r in doc["rows"]}
    # LIS-LON 60 € (the promotion's offer is a low price too), 80 €, 85,40 €; BCN 26 €; ROM 70 €
    assert sorted(r["price"] for r in rows.values()) == [26, 60, 70, 80, 85.4]
    row = rows[s.low_only[1]]
    obs = db.get_observation(conn, s.low_only[1])
    assert row["dest"] == "LON" and row["airport"] == "STN" and row["typical"] == 100.5
    assert row["found"] == obs.found_date.isoformat() and row["stops"] == 0
    assert row["link"] == f"https://aviasales.tpo.lu/site-low-{obs.id}"
    assert [r[3] for r in doc["rows"]] == sorted(r[3] for r in doc["rows"])   # by departure
    assert read(out, "low-prices/OPO.json")["rows"] == []
    text = "".join(p.read_text("utf-8") for p in out.rglob("*.json"))
    assert "marker=" not in text and "aviasales.com/search" not in text   # no hand-built links


@respx.mock
def test_without_new_links_the_export_sends_no_partner_request(ctx, tmp_path):  # noqa: F811
    links = mock_links()
    conn = pipeline.open_db(ctx)
    build_scenario(ctx, conn)
    before = links.call_count
    site_data.export_site_data(ctx, conn, tmp_path / "data", new_links=False)
    assert links.call_count == before
    rows = read(tmp_path / "data", "low-prices/LIS.json")["rows"]
    link = site_data.LOW_COLS.index("link")
    assert rows and all(r[link] is None for r in rows)
    site_data.export_site_data(ctx, conn, tmp_path / "data")       # creates them, once
    made = links.call_count - before
    assert made == 1 and all(r[link] for r in read(tmp_path / "data", "low-prices/LIS.json")["rows"])
    site_data.export_site_data(ctx, conn, tmp_path / "data")       # stored: reused
    assert links.call_count - before == made


@respx.mock
def test_exports_share_one_new_link_budget_per_run(ctx, tmp_path):  # noqa: F811
    """`site.max_new_links_per_build` caps the new links of a run's exports together (D24,
    D27): the biggest discounts first, nothing more until the next run."""
    links = mock_links()
    conn = pipeline.open_db(ctx)
    build_scenario(ctx, conn)
    ctx.config.site.max_new_links_per_build = 2

    def low_link_requests() -> list[int]:
        return [int(link["sub_id"].removeprefix("site-low-")) for call in links.calls
                for link in json.loads(call.request.content)["links"]
                if link["sub_id"].startswith("site-low-")]

    site_data.export_site_data(ctx, conn, tmp_path / "data")
    run_id = db.latest_completed_run_id(conn)
    by_price = {(o.route_key, o.price): o.id for o in db.observations_seen_since(conn, run_id)}
    # LIS-ROM 70 € (-42 %) and LIS-LON 60 € (-40 %) are the biggest discounts.
    assert sorted(low_link_requests()) == sorted([by_price["LIS-ROM", 70], by_price["LIS-LON", 60]])
    site_data.export_site_data(ctx, conn, tmp_path / "data")
    assert len(low_link_requests()) == 2                      # still the same run: spent

    next_run = store_run(conn, db.observations_seen_since(conn, run_id))   # same offers again
    assert db.latest_completed_run_id(conn) == next_run
    site_data.export_site_data(ctx, conn, tmp_path / "data")
    assert len(low_link_requests()) == 4                      # a new run, a new budget


def test_a_month_shows_its_typical_low_only_once_mature(ctx, tmp_path):  # noqa: F811
    """D40: seven daily lows, counting only days that saw two departure dates; the route page
    reads both numbers from meta to say what "ainda sem dados suficientes" means."""
    conn = pipeline.open_db(ctx)
    jan = date(db.utcnow().year + 1, 1, 10)
    one_date = offer("LIS", "BCN", 30, found_ago=11, dep=jan)     # a 7th, cheap day: one date
    store_run(conn, history("LIS", "BCN", [40] * 6, jan) + [one_date]
              + history("LIS", "ROM", [50] * 7, jan))
    out = tmp_path / "data"
    site_data.export_site_data(ctx, conn, out, new_links=False)
    month = f"{jan:%Y-%m}"
    assert route(out, "LIS-BCN")["months"] == [
        {"month": month, "typical_low": None, "average": None, "days": 6, "confidence": "low"}]
    assert route(out, "LIS-ROM")["months"] == [
        {"month": month, "typical_low": 50, "average": 50, "days": 7, "confidence": "medium"}]
    det = read(out, "meta.json")["detector"]
    assert (det["min_baseline_days"], det["min_dates_per_day"]) == (7, 2)
    assert validation_errors(out) == []


def test_months_carry_their_confidence_and_meta_the_high_margin(exported):
    """D58 (#80): `months[].confidence` is `detector.confidence` on the export's baseline, and
    `meta.detector.high_margin` is config `site.price_insight.high_margin`: the verdict's inputs."""
    ctx, conn, _, out, _ = exported
    assert read(out, "meta.json")["detector"]["high_margin"] == 0.25
    assert read(out, "meta.json")["detector"]["max_unchecked_hours"] == 6
    # D60: the home page's cap and the window, from config too.
    assert (read(out, "meta.json")["home_expired_max"], read(out, "meta.json")["expired_promotions_days"]) == (6, 30)
    checked = 0
    for r in read(out, "routes.json")["routes"]:
        route = routes.get_route(conn, ctx.config.routes, r["key"])
        history = pipeline.route_history(ctx, conn, route, db.utcnow())
        bases = detector.month_baselines(history, ctx.config.detector, db.utcnow(), route.rules)
        for m in r["months"]:
            base = bases[(int(m["month"][:4]), int(m["month"][5:7]))]
            assert m["confidence"] == detector.confidence(base, ctx.config.detector), (r["key"], m)
            assert (m["confidence"] == "low") == (m["typical_low"] is None)   # D44: low = immature
            checked += 1
    assert checked > 0 and {m["confidence"] for r in read(out, "routes.json")["routes"]
                            for m in r["months"]} == {"medium"}     # the scenario's mature months


# --- size budget (D27) --------------------------------------------------------------------

@respx.mock
def test_low_price_files_stay_inside_the_size_budget(ctx, tmp_path):  # noqa: F811
    mock_links()
    conn = pipeline.open_db(ctx)
    jan = date(db.utcnow().year + 1, 1, 10)
    store_run(conn, history("LIS", "LON", [100] * 7, jan))           # typical low 100 € in Jan
    trips = [offer("LIS", "LON", 60 + (day * 9 + n) % 25 + 0.5 * (n % 2), found_ago=n % 3,
                   dep=jan + timedelta(days=day), nights=n)
             for day in range(22) for n in range(2, 11)]                # 198 trips, all -15 %+
    run_id = store_run(conn, trips)
    ctx.config.site.max_low_prices_per_origin = 150
    out = tmp_path / "data"
    now = db.utcnow()          # both exports at the same time: generated_at must not differ
    site_data.export_site_data(ctx, conn, out, now)

    path = out / "low-prices" / "LIS.json"
    doc = read(out, "low-prices/LIS.json")
    assert len(doc["rows"]) == 150 and doc["truncated"] == 48
    kept_ids = {r[0] for r in doc["rows"]}
    run_prices = {o.id: o.price for o in db.observations_seen_since(conn, run_id)}
    cut = [p for oid, p in run_prices.items() if oid not in kept_ids]
    assert len(cut) == 48 and max(run_prices[i] for i in kept_ids) <= min(cut)   # smallest discounts cut
    raw = path.read_bytes()
    assert len(raw) / len(doc["rows"]) <= site_data.ROW_BUDGET_BYTES
    assert len(gzip.compress(raw)) < len(raw) / 3                      # gzip-friendly
    assert raw.count(b"\n") == len(doc["rows"]) + 2                    # one row per line
    site_data.export_site_data(ctx, conn, tmp_path / "again", now)
    assert (tmp_path / "again" / "low-prices" / "LIS.json").read_bytes() == raw   # deterministic
    assert validation_errors(out) == []


# --- CLI and the run -----------------------------------------------------------------------

def test_export_command_writes_the_contract_files(ctx, monkeypatch):  # noqa: F811
    monkeypatch.setenv("ESCAPADINHA_HOME", str(ctx.root))
    conn = pipeline.open_db(ctx)
    seed_history(conn, days=25, price=100)
    conn.close()
    result = CliRunner().invoke(cli.app, ["export", "site-data", "--no-new-links"])
    assert result.exit_code == 0, result.output
    out = ctx.root / "web" / "src" / "data"                         # site.data_dir
    # Rich wraps the line at the terminal's width, wherever the temporary path makes it fall.
    assert "10 routes" in " ".join(result.output.split())
    assert str(out) in result.output.replace("\n", "")
    assert read(out, "meta.json")["counts"]["routes"] == 10 and validation_errors(out) == []
    custom = ctx.root / "web-data"
    custom.mkdir()
    (custom / "package.json").write_text("{}", "utf-8")             # not ours: left alone
    (custom / "low-prices").mkdir()
    (custom / "low-prices" / "XXX.json").write_text("{}", "utf-8")  # a stale origin: removed
    assert CliRunner().invoke(cli.app, ["export", "site-data", "--out", str(custom),
                                        "--no-new-links"]).exit_code == 0
    assert (custom / "routes.json").exists() and (custom / "package.json").exists()
    assert not (custom / "low-prices" / "XXX.json").exists()


def test_run_exports_the_site_data_in_the_full_path_right_before_the_site_build(monkeypatch):
    from types import SimpleNamespace

    from escapadinha import run_path
    calls = []
    for name in ("apply_review_events", "_warn_if_late", "routes_upkeep",
                 "_warn_if_daily_pass_missed", "recheck_cmd", "detect", "_enrich", "_special_offers",
                 "publish_due", "render_deals", "_rerender_stale", "_auto_approve", "_export_site_data", "_site_build",
                 "_site_deploy", "export_review_snapshot"):
        monkeypatch.setattr(cli, name, lambda *a, _n=name.lstrip("_"), **k: calls.append(_n)
                            or ([] if _n == "auto_approve" else None if _n == "rerender_stale"
                     else SimpleNamespace(installed=False)))
    monkeypatch.setattr(cli, "_collect", lambda: SimpleNamespace(
        run_id=1, status="ok", n_requests=1, n_observations=1, n_new=0, degraded=False, errors=[],
        plan=SimpleNamespace(describe=lambda: "daily pass")))
    monkeypatch.setattr(cli, "_ctx", lambda: (None, None))
    monkeypatch.setattr(cli, "_site_configured", lambda ctx: True)
    monkeypatch.setattr(cli.pipeline, "mirror_local_files", lambda ctx, conn: [])
    monkeypatch.setattr(run_path, "record_full_path",
                        lambda ctx, conn, export, degraded: calls.append("record_full_path"))
    monkeypatch.setattr(run_path, "decide", lambda ctx, conn, force, degraded: run_path.PathDecision(force, "x"))
    cli._run_steps(render=True, full=True, report=[])
    assert calls == ["apply_review_events", "warn_if_late", "routes_upkeep",
                     "warn_if_daily_pass_missed", "recheck_cmd", "detect", "enrich", "special_offers",
                     "publish_due", "render_deals", "rerender_stale", "auto_approve",
                     "export_site_data", "site_build", "site_deploy", "record_full_path",
                     "export_review_snapshot"]       # D25, D26, D27, D32, D41, D42, D43, D46, D66
    calls.clear()
    cli._run_steps(render=False, full=True, report=[])
    assert calls[-5:] == ["export_site_data", "site_build", "site_deploy", "record_full_path",
                          "export_review_snapshot"]
    calls.clear()
    cli._run_steps(render=True, full=False, report=[])                 # fast path: no export
    assert calls == ["apply_review_events", "warn_if_late", "routes_upkeep",
                     "warn_if_daily_pass_missed", "recheck_cmd", "detect", "enrich", "special_offers",
                     "publish_due", "export_review_snapshot"]  # posting on the fast path too


# --- committed fixtures -----------------------------------------------------------------------

FIXTURES = CONTRACT / "fixtures"


def no_real_links(out: Path) -> list[str]:
    """Links in a fixture set that are not the anonymous placeholder."""
    bad = []
    for path in out.rglob("*.json"):
        text = path.read_text("utf-8")
        bad += [f"{path.name}: {m}" for m in re.findall(r'"(https://[^"]+)"', text)
                if not m.startswith((site_data.FIXTURE_LINK, "https://pixabay.com",
                                     "https://ondestaanocas.pages.dev", "https://pontonomada.pt"))]
        if "marker" in text or "tpo.lu" in text:
            bad.append(f"{path.name}: marker / partner link")
    return bad


def test_committed_fixtures_validate_and_are_anonymous():
    assert validation_errors(FIXTURES) == []
    meta = read(FIXTURES, "meta.json")
    assert meta["fixture"] is True and no_real_links(FIXTURES) == []
    promos = read(FIXTURES, "promotions.json")["promotions"]
    assert any(p["live"] for p in promos) and any(not p["live"] for p in promos)
    assert meta["counts"]["routes"] <= 20 and meta["counts"]["low_prices"] >= 1
    # Small enough to read in a diff. The export of run 1711 was 97 KB; the additive photo
    # fields (D98) add 3 KB. A larger set needs fewer routes, never a trimmed promotion.
    assert sum(p.stat().st_size for p in FIXTURES.rglob("*.json")) < 110_000


def test_committed_fixtures_have_only_mature_typical_lows():
    """The fixtures are a real export under D40's rules (#52), never hand-edited months: every
    typical low rests on at least `min_baseline_days` counted days, and a month with too few
    days next to one with a typical low is still there for the web tests."""
    min_days = read(FIXTURES, "meta.json")["detector"]["min_baseline_days"]
    months = [m for r in read(FIXTURES, "routes.json")["routes"] for m in r["months"]]
    young = [m for m in months if m["typical_low"] is not None and m["days"] < min_days]
    assert young == []
    assert any(m["typical_low"] is not None for m in months)
    assert any(m["typical_low"] is None and m["days"] > 0 for m in months)


@respx.mock
def test_fixtures_come_from_a_read_only_database_and_are_anonymous(ctx, tmp_path):  # noqa: F811
    mock_links()
    conn = pipeline.open_db(ctx)
    s = build_scenario(ctx, conn)
    db.upsert_photo(conn, Photo("LON", "LON.jpg", "pixabay", "https://pixabay.com/photos/x-1/",
                                "Joana Silva", "https://pixabay.com/users/joana-1/",
                                "Pixabay Content License", db.utcnow()))
    conn.close()
    before = ctx.db_path.read_bytes()
    out = tmp_path / "fixtures"
    export = site_data.generate_fixtures(ctx, ctx.db_path, out)
    assert ctx.db_path.read_bytes() == before                        # never written
    assert validation_errors(out) == [] and no_real_links(out) == []
    meta = read(out, "meta.json")
    assert meta["fixture"] is True and meta["run"]["id"] == 3
    assert meta["generated_at"] == meta["run"]["finished_at"]       # windows as of that run
    promos = {p["id"]: p for p in read(out, "promotions.json")["promotions"]}
    assert set(promos) == {s.live_deal, s.expired_deal}
    assert promos[s.live_deal]["booking_link"] == f"{site_data.FIXTURE_LINK}site-deal-{s.live_deal}"
    routes_out = {r["key"] for r in read(out, "routes.json")["routes"]}
    assert {"LIS-LON", "OPO-PAR"} <= routes_out and len(routes_out) < 10   # a modest subset
    rows = read(out, "low-prices/LIS.json")["rows"]
    link = site_data.LOW_COLS.index("link")
    assert rows and all(r[link] == f"{site_data.FIXTURE_LINK}site-low-{r[0]}" for r in rows)
    assert export.files["meta.json"] == meta
    [lon] = [d for d in read(out, "destinations.json")["destinations"] if d["code"] == "LON"]
    text = "".join(p.read_text("utf-8") for p in out.rglob("*.json"))
    assert lon["photo"]["file"] == "LON.jpg" and "Joana" not in text and "joana" not in text


def test_fixtures_show_both_promotion_states_even_without_approved_deals(ctx, tmp_path):  # noqa: F811
    """Real data may have no approved deal yet: the fixture copy (in memory) marks the newest
    deal live and an expired one as approved before expiring, so the site can test both."""
    with respx.mock:
        mock_links()
        conn = pipeline.open_db(ctx)
        s = build_scenario(ctx, conn)
    conn.execute("UPDATE deals SET reviewed_at = NULL, status = 'expired'")
    conn.commit()
    conn.close()
    out = tmp_path / "fixtures"
    site_data.generate_fixtures(ctx, ctx.db_path, out)
    promos = read(out, "promotions.json")["promotions"]
    assert [(p["id"], p["live"]) for p in promos] == [(s.new_deal, True), (s.live_deal, False)]
    assert validation_errors(out) == []
    raw = pipeline.open_db(ctx).execute("SELECT COUNT(*) FROM deals WHERE status = 'expired'")
    assert raw.fetchone()[0] == 3                                       # the real file unchanged


# --- origin pages, destination hubs and the route calendar (#14, D30) -----------------------

def test_origins_and_destinations_carry_their_page_paths(exported):
    _, _, _, out, _ = exported
    origins = {o["iata"]: o for o in read(out, "origins.json")["origins"]}
    assert origins["LIS"]["path"] == "/partidas/lisboa/"
    assert origins["OPO"]["path"] == "/partidas/porto/"
    dests = {d["code"]: d for d in read(out, "destinations.json")["destinations"]}
    assert dests["LON"]["path"] == "/destinos/londres/" and dests["LON"]["slug"] == "londres"
    assert dests["ROM"]["path"] == "/destinos/roma/"


def test_destination_slugs_take_the_code_when_two_cities_share_a_name():
    from escapadinha.website import destination_slugs
    assert destination_slugs({"LON": "Londres", "AMS": "Amesterdão"}) == {
        "LON": "londres", "AMS": "amesterdao"}
    # Two provider cities with one Portuguese name: both get their code, whatever else exists.
    assert destination_slugs({"SJO": "São José", "SJC": "São José", "ROM": "Roma"}) == {
        "SJO": "sao-jose-sjo", "SJC": "sao-jose-sjc", "ROM": "roma"}


def test_a_published_hub_keeps_its_slug_when_a_same_name_city_appears_later():
    from escapadinha.website import destination_slugs
    # SJO was published as /destinos/sao-jose/; SJC (also "São José") is found afterwards.
    assert destination_slugs({"SJO": "São José", "SJC": "São José"}, {"SJO": ["sao-jose"]}) == {
        "SJO": "sao-jose", "SJC": "sao-jose-sjc"}
    # Published with its code, it keeps it; a renamed city gets a new slug (old path: 301).
    assert destination_slugs({"SJO": "São José", "SJC": "São José"},
                             {"SJO": ["sao-jose-sjo"], "SJC": ["sao-jose-sjc"]}) == {
        "SJO": "sao-jose-sjo", "SJC": "sao-jose-sjc"}
    assert destination_slugs({"SJO": "San José"}, {"SJO": ["sao-jose"]}) == {"SJO": "san-jose"}
    # Back to an earlier name: the slug it had then, the latest that fits.
    assert destination_slugs({"SJO": "São José"}, {"SJO": ["sao-jose", "san-jose"]}) == {
        "SJO": "sao-jose"}


def test_destination_slugs_stay_put_across_exports_and_changes_get_a_301(exported):
    """A same-name city discovered after the first export takes its code; the hub that was
    already published keeps /destinos/londres/. Every exported path is remembered in
    site.paths, so a slug that does change (a renamed city) gets a 301 from the old path."""
    from escapadinha.website import redirects
    ctx, conn, _, out, _ = exported
    assert route(out, "LIS-LON") and _dest(out, "LON")["path"] == "/destinos/londres/"
    assert pipeline.site_paths(ctx, conn)["destination:LON"] == ["/destinos/londres/"]
    db.insert_route(conn, origin="LIS", destination="XLO", city_pt="Londres", kind="europe",
                    discovered_at=db.utcnow())
    conn.commit()
    site_data.export_site_data(ctx, conn, out, new_links=False)
    assert _dest(out, "LON")["path"] == "/destinos/londres/"
    assert _dest(out, "XLO")["path"] == "/destinos/londres-xlo/"
    # Renamed in the data: a new slug, and the old path redirects to it.
    conn.execute("UPDATE routes SET city_pt = 'Londres (Reino Unido)' WHERE destination = 'LON'")
    conn.commit()
    site_data.export_site_data(ctx, conn, out, new_links=False)
    new = _dest(out, "LON")["path"]
    assert new == "/destinos/londres-reino-unido/"
    history = pipeline.site_paths(ctx, conn)
    assert history["destination:LON"] == ["/destinos/londres/", new]
    plan = redirects.plan_redirects({"destination:LON": new}, history, extra={}, aliases={})
    assert ("/destinos/londres/", new) in plan.rules


def _dest(out: Path, code: str) -> dict:
    return next(d for d in read(out, "destinations.json")["destinations"] if d["code"] == code)


def test_route_calendar_is_the_cheapest_fresh_offer_per_departure_date(exported):
    """The calendar of cheapest found prices (story 34): the latest run's fresh offers within
    the route's rules, the cheapest per departure day, ascending, each with its observation."""
    _, _, _, out, _ = exported
    lon = route(out, "LIS-LON")
    jan = date(db.utcnow().year + 1, 1, 10)
    # 50 € has a stop on a direct-only route: not in it. 60/80/85,40/95 € are fresh and direct.
    assert [(c["dep"], c["price"]) for c in lon["calendar"]] == [
        ((jan + timedelta(days=d)).isoformat(), p) for d, p in [(3, 60), (5, 80), (8, 85.4), (9, 95)]]
    first = lon["calendar"][0]
    assert first["obs"] == lon["cheapest"]["obs"]
    assert first["arrival_airport"] == lon["cheapest"]["arrival_airport"] is not None
    assert first["ret"] == (jan + timedelta(days=7)).isoformat()
    assert route(out, "OPO-BER")["calendar"] == []


def test_the_calendar_starts_after_the_lisbon_day_not_the_utc_day(ctx, tmp_path):  # noqa: F811
    """At 23:30 UTC on 1 July it is already 2 July in Lisbon. Both days are excluded."""
    from dataclasses import replace
    conn = pipeline.open_db(ctx)
    now = datetime(2026, 7, 1, 23, 30, tzinfo=timezone.utc)
    seen = datetime(2026, 7, 1, 20, 0, tzinfo=timezone.utc)

    def at(o):
        return replace(o, fetched_at=seen, found_date=seen.date())
    store_run(conn, [at(offer("LIS", "LON", 70, found_ago=0, dep=date(2026, 7, 1))),
                     at(offer("LIS", "LON", 80, found_ago=0, dep=date(2026, 7, 2)))])
    lon = next(r for r in site_data.build_export(ctx, conn, now, new_links=False)
               .files["routes.json"]["routes"] if r["key"] == "LIS-LON")
    assert lon["calendar"] == [] and lon["cheapest"] is None
    before = datetime(2026, 7, 1, 22, 59, tzinfo=timezone.utc)      # 23:59 in Lisbon: still 1 July
    lon = next(r for r in site_data.build_export(ctx, conn, before, new_links=False)
               .files["routes.json"]["routes"] if r["key"] == "LIS-LON")
    assert [c["dep"] for c in lon["calendar"]] == ["2026-07-02"]
    assert lon["cheapest"]["departure"] == "2026-07-02"


# --- pontes (D31) -----------------------------------------------------------------------------

def test_pontes_are_every_long_weekend_with_a_page_per_origin(ctx, tmp_path):  # noqa: F811
    """From content/holidays.yaml: every long weekend of the calendar, past ones too (their
    pages stay, noindex), each with its travel window and one page path per origin; raw values
    only (no titles: the site writes them from the name and the origin's article)."""
    conn = pipeline.open_db(ctx)
    now = datetime(2026, 12, 2, 23, 30, tzinfo=timezone.utc)       # 2 Dec, 23:30 in Lisbon
    out = tmp_path / "site-data"
    site_data.build_export(ctx, conn, now, new_links=False).write(out)
    assert validation_errors(out) == []
    assert read(out, "meta.json")["files"]["pontes"] == "pontes.json"
    doc = read(out, "pontes.json")
    assert doc["pontes"][0]["slug"] == "ano-novo-2026"    # long past: listed all the same
    assert [p["holiday"]["date"] for p in doc["pontes"]] == sorted(
        p["holiday"]["date"] for p in doc["pontes"])
    first = next(p for p in doc["pontes"] if p["slug"] == "1-dezembro-2026")
    assert first["name"] == "Ponte de 1 de dezembro"
    assert first["holiday"] == {"date": "2026-12-01", "name": "Restauração da Independência",
                                "optional": False}
    assert first["days_off"] == {"first": "2026-11-28", "last": "2026-12-01"}
    assert first["bridge"] == "2026-11-30"
    assert first["window"] == {"start": "2026-11-27", "end": "2026-12-02"}
    assert [o["iata"] for o in first["origins"]] == [
        o["iata"] for o in read(out, "origins.json")["origins"]]
    origins = {o["iata"]: o for o in first["origins"]}
    assert origins["OPO"] == {"iata": "OPO", "path": "/pontes/1-dezembro-2026/porto/"}
    # One origin slug for both page types: /partidas/porto/ and /pontes/<feriado>/porto/.
    pages = {o["iata"]: o for o in read(out, "origins.json")["origins"]}
    assert all(o["path"].endswith(f"/{pages[o['iata']]['slug']}/") for o in first["origins"])
    assert pages["OPO"]["path"] == "/partidas/porto/"
    # D68: the prices-by-month page sits under the origin page, on the same slug.
    assert pages["OPO"]["months_path"] == "/partidas/porto/meses/"
    assert all(o["months_path"] == o["path"] + "meses/" for o in pages.values())
    # The article for "desde o Porto" comes from config (origins_article), not from code.
    assert (pages["OPO"]["article"], pages["LIS"]["article"]) == ("o", None)
    assert "Código do Trabalho" in doc["source"]
    carnaval = next(p for p in doc["pontes"] if p["slug"] == "carnaval-2027")
    assert carnaval["holiday"]["optional"] is True and carnaval["bridge"] == "2027-02-08"
    later = datetime(2027, 6, 1, tzinfo=timezone.utc)
    assert site_data.build_export(ctx, conn, later, new_links=False).files[
        "pontes.json"] == doc                                      # the same list, whatever the day


def test_origin_articles_come_from_config(ctx, tmp_path):  # noqa: F811
    ctx.config.origins_article = {"LIS": "a"}
    conn = pipeline.open_db(ctx)
    origins = site_data.build_export(ctx, conn, db.utcnow(), new_links=False).files[
        "origins.json"]["origins"]
    assert {o["iata"]: o["article"] for o in origins}.get("LIS") == "a"
    assert all(o["article"] is None for o in origins if o["iata"] != "LIS")


# --- site integrations (D34): analytics token, search widget, Instagram handle ----------------

FAKE_TOKEN = "fakeTestToken0000000000000000000"
# The ctx fixture has no website Project, so the site uses the Instagram one (584711); its
# marker is the fake TRAVELPAYOUTS_MARKER 424242. Test values, not a real widget.
FAKE_WIDGET = "https://tp.media/content?trs=584711&shmarker=424242&fake=test-only&promo_id=0"


def test_meta_carries_the_analytics_token_search_widget_and_handle_from_config(ctx, tmp_path):  # noqa: F811
    ctx.config.site.analytics_token = FAKE_TOKEN
    ctx.config.site.search_widget = FAKE_WIDGET
    conn = pipeline.open_db(ctx)
    export = site_data.build_export(ctx, conn, db.utcnow(), new_links=False)
    meta = export.files["meta.json"]
    assert meta["analytics_token"] == FAKE_TOKEN
    assert meta["search_widget"] == FAKE_WIDGET
    assert meta["instagram_handle"] == ctx.config.brand.handle
    out = tmp_path / "site-data"
    export.write(out)
    assert validation_errors(out) == []


def test_meta_says_null_when_analytics_and_widget_are_not_configured(ctx):  # noqa: F811
    conn = pipeline.open_db(ctx)
    meta = site_data.build_export(ctx, conn, db.utcnow(), new_links=False).files["meta.json"]
    assert meta["analytics_token"] is None and meta["search_widget"] is None


@respx.mock
def test_fixtures_never_carry_the_analytics_token_or_the_widget(ctx, tmp_path):  # noqa: F811
    """A fixture build stays unconfigured (Lighthouse measures the site without third parties)."""
    mock_links()
    ctx.config.site.analytics_token = FAKE_TOKEN
    ctx.config.site.search_widget = FAKE_WIDGET
    conn = pipeline.open_db(ctx)
    build_scenario(ctx, conn)
    conn.close()
    out = tmp_path / "fixtures"
    site_data.generate_fixtures(ctx, ctx.db_path, out)
    meta = read(out, "meta.json")
    assert meta["analytics_token"] is None and meta["search_widget"] is None
    assert validation_errors(out) == [] and no_real_links(out) == []


def test_committed_fixtures_are_unconfigured():
    meta = read(FIXTURES, "meta.json")
    assert meta["analytics_token"] is None and meta["search_widget"] is None
    assert meta["instagram_handle"].startswith("@")


def test_search_widget_must_be_an_https_travelpayouts_widget_script():
    from pydantic import ValidationError
    from escapadinha.config import SEARCH_WIDGET_HOSTS, SiteConfig
    assert SiteConfig(search_widget=FAKE_WIDGET).search_widget == FAKE_WIDGET
    for bad in ("http://tp.media/content?x=1", "https://example.com/content?x=1",
                "https://tp.media.example.com/x", "https://tp.media/x\" onload=\"x"):
        with pytest.raises(ValidationError, match="search_widget"):
            SiteConfig(search_widget=bad)
    # The contract's pattern accepts exactly the same hosts.
    pattern = re.compile(json.loads((CONTRACT / "meta.schema.json").read_text("utf-8"))
                         ["properties"]["search_widget"]["anyOf"][0]["pattern"])
    for host in SEARCH_WIDGET_HOSTS:
        assert pattern.search(f"https://{host}/content?x=1"), host
    assert not pattern.search("https://example.com/content?x=1")
    assert not pattern.search("https://tp.media.example.com/x")


def test_search_widget_must_carry_the_websites_project_and_our_marker(ctx):  # noqa: F811
    """Host allowlist first; then the widget's affiliate Project (`trs`) must be the website's
    (`affiliate.project_for("website")`) and, with TRAVELPAYOUTS_MARKER set, its `shmarker` our
    marker: a widget copied from another account would earn someone else the commissions."""
    from pydantic import ValidationError
    from escapadinha.config import AppConfig, ConfigError
    base = ctx.config.model_dump()

    def load(src: str, website: int | None = None) -> AppConfig:
        data = {**base, "site": {**base["site"], "search_widget": src},
                "affiliate": {**base["affiliate"], "projects": {**base["affiliate"]["projects"],
                                                                 "website": website}}}
        return AppConfig.model_validate(data)

    assert load(FAKE_WIDGET).site.search_widget == FAKE_WIDGET       # Instagram's, as fallback
    site_widget = "https://tpwgts.com/content?trs=585209&shmarker=424242&locale=pt"
    assert load(site_widget, website=585209).site.search_widget == site_widget
    for bad, why in (("https://tp.media/content?shmarker=424242", "no trs"),
                     ("https://tp.media/content?trs=111111&shmarker=424242", "trs=111111"),
                     ("https://tp.media/content?trs=584711&trs=585209", "trs=584711,585209")):
        with pytest.raises(ValidationError,
                           match=f"search_widget: it has {why}, not the website's Project trs=584711"):
            load(bad)
    with pytest.raises(ValidationError, match="trs=585209"):
        load(FAKE_WIDGET, website=585209)                    # made for the Instagram Project

    # The marker comes from the secrets (TRAVELPAYOUTS_MARKER=424242 in the fixture).
    ctx.config.site.search_widget = FAKE_WIDGET
    assert ctx.search_widget() == FAKE_WIDGET
    ctx.config.site.search_widget = FAKE_WIDGET.replace("shmarker=424242", "shmarker=424242.site")
    assert ctx.search_widget()                                # the constructor's sub id form
    for bad in (FAKE_WIDGET.replace("shmarker=424242", "shmarker=999999"),
                FAKE_WIDGET.replace("shmarker=424242", "shmarker=4242421"),
                FAKE_WIDGET.replace("shmarker=424242&", "")):
        ctx.config.site.search_widget = bad
        with pytest.raises(ConfigError, match="TRAVELPAYOUTS_MARKER"):
            ctx.search_widget()
        conn = pipeline.open_db(ctx)
        with pytest.raises(ConfigError):                      # never exported
            site_data.build_export(ctx, conn, db.utcnow(), new_links=False)
        conn.close()


def test_without_a_known_marker_only_the_project_is_checked(ctx, monkeypatch):  # noqa: F811
    monkeypatch.setenv("TRAVELPAYOUTS_MARKER", "")
    ctx.config.site.search_widget = FAKE_WIDGET.replace("shmarker=424242", "shmarker=999999")
    assert ctx.search_widget() == ctx.config.site.search_widget


def _differences(a, b, path: str = "") -> set[str]:
    """Paths ('routes[].counts.observations') where two export documents differ."""
    if isinstance(a, dict) and isinstance(b, dict):
        return set().union(*(_differences(a.get(k), b.get(k), f"{path}.{k}" if path else k)
                             for k in a.keys() | b.keys()))
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        return set().union(*(_differences(x, y, f"{path}[]") for x, y in zip(a, b)))
    return set() if a == b else {path}


def test_every_field_a_new_run_changes_is_classified_per_run(ctx, collection_clock):  # noqa: F811
    """Two exports with the same offers and collection time, one run apart: differences are
    the fields `site_data.PER_RUN` lists, and `shown_digest` (the full path's fingerprint, D35)
    ignores them. A new field that changes every run fails here until it is classified there
    (or made stable), so a routine run never takes the full path for bookkeeping."""
    from test_web_build import store_offer
    conn = pipeline.open_db(ctx)
    seed_history(conn, days=25, price=100)
    departure = date(2026, 11, 20)        # in the seeded month, so the offer is a low price
    store_offer(conn, 70, departure)
    first = site_data.build_export(ctx, conn, db.utcnow(), new_links=False)
    store_offer(conn, 70, departure)                             # the same offer seen again
    second = site_data.build_export(ctx, conn, db.utcnow() + timedelta(seconds=1), new_links=False)
    assert first.files.keys() == second.files.keys()
    assert any(f["rows"] for rel, f in first.files.items() if rel.startswith("low-prices/"))
    unclassified, seen = [], set()
    for rel in first.files:
        pattern = "low-prices/*" if rel.startswith("low-prices/") else rel
        per_run = site_data.PER_RUN.get(pattern, ())
        for path in _differences(first.files[rel], second.files[rel]):
            match = next((p for p in per_run if path == p or path.startswith((f"{p}.", f"{p}[]"))),
                         None)
            if match is None:
                unclassified.append(f"{rel}: {path}")
            seen.add(f"{pattern}: {match}")
    assert unclassified == [], "classify these in site_data.PER_RUN (or make them stable)"
    assert {"meta.json: generated_at", "meta.json: run.id", "low-prices/*: run"} <= seen
    assert site_data.shown_digest(first) == site_data.shown_digest(second)
    # Every PER_RUN file exists in the export (a renamed file would silently stop matching).
    for pattern in site_data.PER_RUN:
        assert any(rel == pattern or (pattern.endswith("/*") and rel.startswith(pattern[:-1]))
                   for rel in first.files), pattern


def test_freshness_uses_the_completed_collection_not_the_export_clock():
    def digest(run, now="2026-11-20T14:00:00Z"):
        export = site_data.Export({"meta.json": {"generated_at": now, "run": run}})
        result = site_data.shown_digest(export)
        assert export.files["meta.json"]["run"] == run
        return result

    collected = "2026-11-20T10:27:31Z"
    first = digest({"id": 20, "finished_at": collected})
    assert digest(None) != first
    assert digest({"id": 21, "finished_at": collected}, now="2026-11-20T17:00:00Z") == first
    assert digest({"id": 21, "finished_at": "2026-11-20T10:57:31Z"}) != first


def test_analytics_token_is_a_plain_token():
    from pydantic import ValidationError
    from escapadinha.config import SiteConfig
    assert SiteConfig(analytics_token=FAKE_TOKEN).analytics_token == FAKE_TOKEN
    with pytest.raises(ValidationError, match="analytics_token"):
        SiteConfig(analytics_token='x"}; alert(1)')


def test_a_second_live_date_of_the_same_route_joins_the_promotions_page(exported, tmp_path):
    """D53: the export groups a route's dates under their promotion: the lead item (the
    cheapest live date) is the page, the member shows there (its `path` is the promotion's,
    its old URL redirects), the dates list both, and the counts count promotions, not dates."""
    from test_reevaluation import NOV, deal as insert_deal
    ctx, conn, s, _, _ = exported
    live = db.get_deal(conn, s.live_deal)[0]
    assert live.promotion_id is not None                     # detection grouped it (D53)
    dearer = insert_deal(conn, "LIS-LON", NOV + timedelta(days=20), 65, status="approved",
                         days=12, median=100)
    cheaper = insert_deal(conn, "LIS-LON", NOV + timedelta(days=22), 55, status="approved",
                          days=12, median=100)
    for deal_id in (dearer, cheaper):
        db.set_deal_promotion(conn, deal_id, live.promotion_id)
        conn.execute("UPDATE deals SET affiliate_url = 'https://aviasales.tpo.lu/x', reviewed_at = ? "
                     "WHERE id = ?", (db._ts(db.utcnow()), deal_id))
    conn.commit()
    out = tmp_path / "grouped"
    site_data.export_site_data(ctx, conn, out, new_links=False)
    promos = {p["id"]: p for p in read(out, "promotions.json")["promotions"]}
    lead_path = f"/promos/{s.live_deal}-lisboa-londres/"     # the deal that opened it
    assert promos[cheaper]["promotion"] == {"id": live.promotion_id, "path": lead_path,
                                            "lead": True, "dates": [cheaper, s.live_deal, dearer]}
    assert promos[s.live_deal]["promotion"]["lead"] is False
    assert {promos[i]["path"] for i in (cheaper, s.live_deal, dearer)} == {lead_path}
    assert promos[s.expired_deal]["promotion"] is None or promos[s.expired_deal]["promotion"]["lead"]
    meta = read(out, "meta.json")
    assert meta["counts"]["promotions_live"] == 1
    route = next(r for r in read(out, "routes.json")["routes"] if r["key"] == "LIS-LON")
    assert route["counts"]["promotions_live"] == 1
    assert validation_errors(out) == []


def test_archived_lead_is_the_lowest_original_price_even_if_it_rose_most(exported):
    from test_reevaluation import deal as insert_deal
    ctx, conn, s, _, _ = exported
    live, obs = db.get_deal(conn, s.live_deal)
    cheaper = insert_deal(conn, "LIS-LON", obs.departure_date + timedelta(days=1), 55,
                          status="approved", days=12, median=100)
    db.set_deal_promotion(conn, cheaper, live.promotion_id)
    conn.execute("UPDATE deals SET reviewed_at = ?, affiliate_url = 'https://aviasales.tpo.lu/t' "
                 "WHERE id = ?", (db._ts(db.utcnow()), cheaper))
    for deal_id, rise in ((s.live_deal, 80), (cheaper, 110)):
        db.record_recheck(conn, deal_id, valid=False, latest_price=rise, reason="subiu", kind="gone")
    data = site_data.build_export(ctx, conn, db.utcnow(), new_links=False)
    group = [p for p in data.files["promotions.json"]["promotions"]
             if p["id"] in (s.live_deal, cheaper)]
    assert len(group) == 2 and not any(p["live"] for p in group)
    assert [p["id"] for p in group if p["promotion"]["lead"]] == [cheaper]


def test_an_old_untraceable_rise_is_not_quoted_to_readers(exported):
    ctx, conn, s, _, _ = exported
    deal_id = s.expired_deal
    conn.execute("UPDATE deals SET last_seen_price=999, expired_reason='o preço subiu para 999 €', "
                 "checked_observation_id=NULL WHERE id = ?", (deal_id,))
    data = site_data.build_export(ctx, conn, db.utcnow(), new_links=False)
    expired = next(p["expired"] for p in data.files["promotions.json"]["promotions"]
                   if p["id"] == deal_id)
    assert expired == {"reason": "deixámos de conseguir confirmar esta tarifa", "latest": None}
    assert db.get_deal(conn, deal_id)[0].expired_reason == "o preço subiu para 999 €"


@pytest.mark.parametrize("reason", [
    "o preço subiu para 990 €",
    "o preço subiu para 90 € e já não é promoção face ao preço habitual (777 €)",
    "a tarifa ultrapassou o limite de 90 EUR",
])
def test_a_known_price_does_not_vouch_for_unrelated_amounts_in_the_expiry_text(exported, reason):
    ctx, conn, s, _, _ = exported
    conn.execute("UPDATE deals SET expired_reason=? WHERE id=?", (reason, s.expired_deal))
    data = site_data.build_export(ctx, conn, db.utcnow(), new_links=False)
    expired = next(p["expired"] for p in data.files["promotions.json"]["promotions"]
                   if p["id"] == s.expired_deal)
    assert expired["latest"]["price"] == 90
    assert expired["reason"] == "a tarifa deixou de cumprir os critérios da promoção"
    assert db.get_deal(conn, s.expired_deal)[0].expired_reason == reason


def test_material_change_of_a_public_fare_bypasses_the_site_data_cooldown(exported):
    from dataclasses import replace
    from escapadinha import run_path

    ctx, conn, s, _, _ = exported
    now = db.utcnow()
    _, original = db.get_deal(conn, s.live_deal)

    def remember():
        run_path.record_full_path(ctx, conn, site_data.build_export(ctx, conn, now, new_links=False))
        assert not run_path.decide(ctx, conn, now=now).full

    remember()
    # A clock change on its own can wait for the next scheduled rebuild.
    db.record_recheck(conn, s.live_deal, valid=True, latest_price=original.price, reason="igual",
                      at=now, checked_observation_id=original.id)
    assert not run_path.decide(ctx, conn, now=now).full
    run = db.start_run(conn, original.source, scope="live_check")
    db.insert_observations(conn, run, [replace(original, price=original.price + 1, fetched_at=now)])
    db.finish_run(conn, run, status="ok", n_requests=1, n_observations=1, error=None)
    [latest] = db.observations_seen_since(conn, run)
    db.record_recheck(conn, s.live_deal, valid=True, latest_price=latest.price, reason="revisto",
                      at=now, checked_observation_id=latest.id)
    assert run_path.decide(ctx, conn, now=now).full
    remember()
    # A withdrawal in the export alone must also remove the link immediately.
    db.record_recheck(conn, s.live_deal, valid=True, latest_price=61.87, reason="sem confirmação")
    assert run_path.decide(ctx, conn, now=now).full


@respx.mock
def test_the_run_decision_reads_the_export_without_asking_for_partner_links(exported):
    """Every run compares fingerprints, and most runs change nothing: no request, no budget."""
    from escapadinha import run_path

    ctx, conn, s, _, _ = exported
    db.set_meta(conn, run_path.FINGERPRINT, "{}")
    conn.execute("DELETE FROM partner_links")
    conn.execute("UPDATE deals SET affiliate_url = NULL WHERE id = ?", (s.live_deal,))
    links = mock_links()
    before = links.call_count
    assert run_path.decide(ctx, conn).full
    assert links.call_count == before


def test_a_full_path_reads_the_price_history_once(exported, monkeypatch):
    """D115: the export takes the prices its decision read, unless a run stored any since, the
    Lisbon day changed, or they are old."""
    from escapadinha import run_path

    ctx, conn, _, _, _ = exported
    now = db.utcnow()
    db.set_meta(conn, run_path.FINGERPRINT, "{}")
    prices = run_path.decide(ctx, conn, now=now).prices
    route_prices, reads = site_data.route_prices, []
    monkeypatch.setattr(site_data, "route_prices", lambda *a: reads.append(a[2]) or route_prices(*a))

    def export(at):
        return site_data.build_export(ctx, conn, at, new_links=False, prices=prices).files

    soon = now + timedelta(minutes=2)
    shared = export(soon)
    assert not reads
    assert shared == site_data.build_export(ctx, conn, soon, new_links=False).files and reads.pop()
    export(now + timedelta(minutes=16))
    export(now - timedelta(minutes=1))
    assert len(reads) == 2
    assert not replace(prices, at=datetime(2026, 10, 24, 22, 59, tzinfo=timezone.utc)).still_true(
        conn, datetime(2026, 10, 24, 23, 1, tzinfo=timezone.utc))              # midnight in Lisbon
    run = db.start_run(conn, "ryanair", scope="airlines")
    export(soon)
    db.finish_run(conn, run, status="ok", n_requests=1, n_observations=0, n_new=0, error=None)
    again = site_data.route_prices(ctx, conn, soon)
    assert len(reads) == 4 and not prices.still_true(conn, soon) and again.still_true(conn, soon)


def test_only_the_routes_of_an_export_bring_their_promotions(exported):
    ctx, conn, s, _, _ = exported
    now = db.utcnow()
    every = {d.id: o.route_key for d, o in site_data.exported_deals(ctx, conn, now)}
    keys = {every[s.live_deal]}
    some = [d.id for d, _ in site_data.exported_deals(ctx, conn, now, keys)]
    assert some == [i for i, key in every.items() if key in keys] and len(some) < len(every)


def test_missing_recheck_cannot_turn_the_original_ticket_into_a_live_offer(exported):
    ctx, conn, s, _, _ = exported
    db.record_recheck(conn, s.live_deal, valid=True, latest_price=61.87, reason="revisto")
    data = site_data.build_export(ctx, conn, db.utcnow(), new_links=False)
    item = next(p for p in data.files["promotions.json"]["promotions"] if p["id"] == s.live_deal)
    assert not item["live"] and not item["booking_link"]
    assert item["expired"]["reason"] == "deixámos de conseguir confirmar esta tarifa"
    deal, _ = db.get_deal(conn, s.live_deal)
    assert deal.status in site_data.LIVE  # still monitored and eligible for a real confirmation
    assert pipeline.promotion_lead(conn, deal) is None


def test_a_live_promotion_shows_the_latest_verified_price_on_its_own_observation(exported, tmp_path):
    """D53: after a recheck within the tolerance the item carries `latest {obs, price}` (the
    stored observation of the trip at that price); a trip two deals share is listed once."""
    from test_reevaluation import NOV, deal as insert_deal
    ctx, conn, s, _, _ = exported
    live, obs = db.get_deal(conn, s.live_deal)
    twin = insert_deal(conn, "LIS-LON", obs.departure_date, 62, status="approved", days=12,
                       median=100)                                   # the same trip, dearer
    # This helper otherwise creates a different airline, airport and source.
    conn.execute("UPDATE price_observations SET return_date = ?, source = ?, currency = ?, "
                 "airline = ?, destination_airport = ? WHERE id = "
                 "(SELECT observation_id FROM deals WHERE id = ?)",
                 (obs.return_date.isoformat(), obs.source, obs.currency, obs.airline, obs.destination_airport, twin))
    db.set_deal_promotion(conn, twin, live.promotion_id)
    conn.execute("UPDATE deals SET affiliate_url = 'https://aviasales.tpo.lu/t', reviewed_at = ? "
                 "WHERE id = ?", (db._ts(db.utcnow()), twin))
    # A recheck saw the trip at 62 € (a stored observation has that price): within 5 % of 60.
    db.record_recheck(conn, s.live_deal, valid=True, latest_price=62,
                      reason="subiu para 62 €, dentro da tolerância de 5%", at=db.utcnow())
    conn.commit()
    out = tmp_path / "latest"
    site_data.export_site_data(ctx, conn, out, new_links=False)
    promos = {p["id"]: p for p in read(out, "promotions.json")["promotions"]}
    item = promos[s.live_deal]
    assert item["latest"]["price"] == 62
    assert db.get_observation(conn, item["latest"]["obs"]).price == 62
    assert item["offer"]["price"] == 60                                # the detected price stays
    assert item["images"] is None                                     # still show the old price
    assert promos[s.expired_deal]["latest"] is None
    assert item["promotion"]["dates"] == [s.live_deal]                 # the twin trip counts once
    assert promos[twin]["promotion"]["lead"] is False
    assert validation_errors(out) == []
    assert untraced_prices(ctx, conn, out) == []
