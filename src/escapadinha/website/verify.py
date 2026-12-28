"""Audit an Astro output against the export and, optionally, its SQLite snapshot.

No external requests. The HTML check includes assets, links and fragments as emitted
by the build. Dynamic content is tested separately in the browser. Evidence checks
apply to individual fares. Baseline recomputation lives in the contract tests.
"""
from __future__ import annotations

import json
import sqlite3
from collections import Counter
from datetime import date, datetime, timedelta
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, unquote, urljoin, urlsplit

from escapadinha import i18n_pt, price_drops
from escapadinha.affiliate import valid_partner_url
from escapadinha.collector import ryanair, travelpayouts
from escapadinha.storage import db
from escapadinha.website import feeds


def _read(directory: Path, name: str) -> dict:
    file = (directory / name).resolve()
    if not file.is_relative_to(directory.resolve()):
        raise ValueError(f"Outside the export: {name}")
    return json.loads(file.read_text("utf-8"))


def _week_choice(selected: dict, calendar: dict[date, dict]) -> tuple[str | None, str | None]:
    """Reconstruct the promised comparison from the export, not the DOM (D107)."""
    def eligible(day: dict) -> bool:
        return bool(day.get("airline_link") and not day.get("partner_link") and day.get("airline")
                and day.get("arrival_airport") and day.get("stops") == 0
                and isinstance(day.get("baggage"), bool) and len(day.get("times") or []) == 2
                and day["price"] > 0)

    if not eligible(selected):
        return None, None
    departure = date.fromisoformat(selected["dep"])
    duration = date.fromisoformat(selected["ret"]) - departure
    candidates = []
    for delta in (-7, 7):
        dep = departure + timedelta(days=delta)
        other = calendar.get(dep)
        if (other and eligible(other) and other["obs"] != selected["obs"]
                and date.fromisoformat(other["ret"]) - dep == duration
                and all(other[k] == selected[k] for k in ("arrival_airport", "airline", "times", "baggage"))):
            candidates.append((i18n_pt.euro_cents(other["price"]), -delta, other["obs"]))
    if candidates:
        price, _, obs = min(candidates)
        base = i18n_pt.euro_cents(selected["price"])
        if 0 < price <= min(base - 500, base * 9 // 10):
            return str(obs), str((base - price) * 100 // base)
    return None, None


class _Page(HTMLParser):
    def __init__(self, path: str, audit: SiteAudit):
        super().__init__()
        self.path, self.audit, self.headings = path, audit, 0
        self.ids: set[str] = set()

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if element_id := values.get("id"):
            if element_id in self.ids:
                self.audit.issue("duplicate_id", self.path, element_id)
            self.ids.add(element_id)
        if tag == "h1":
            self.headings += 1
        if tag == "img" and "alt" not in values:
            self.audit.issue("missing_alt", self.path, values.get("src"))
        if tag == "a" and not (values.get("href") or "").strip():
            self.audit.issue("missing_href", self.path)
        if tag == "a" and values.get("target") == "_blank":
            if "noopener" not in (values.get("rel") or "").lower().split():
                self.audit.issue("new_window", self.path)
        if "data-collected-at" in values:
            self.audit.stamps.add(values["data-collected-at"])
        if "data-drop-alert" in values:
            self.audit.receipts[self.path] = (values.get("data-current"), values.get("data-previous"))
        if tag == "input" and "data-dep" in values:
            cell = self.path, values.get("data-id")
            if cell in self.audit.selections:
                self.audit.issue("duplicate_selection", *cell)
            self.audit.selections[cell] = values
        if "data-transport" in values and element_id != f"chegar-{values['data-transport']}":
            self.audit.issue("airport_fragment", self.path, values["data-transport"])
        for attr in ("src", "href", "poster", "srcset"):
            value = values.get(attr)
            if not value or value.startswith(("data:", "mailto:", "tel:")):
                continue
            targets = (u.split()[0] for u in value.split(",") if u.strip()) if attr == "srcset" else [value]
            for target in targets:
                self.audit.link(self.path, target)


class SiteAudit:
    def __init__(self, site: Path, base: str, conn: sqlite3.Connection | None = None):
        self.site, self.base, self.conn = site.resolve(), base.rstrip("/"), conn
        self.host = urlsplit(base).netloc
        self.stats = Counter()
        self.issues = []
        self.ids = {}
        self.links = []
        self.trips = []
        self.stamps = set()
        self.selections = {}
        self.receipts = {}
        self.xml = {}
        self.transfer_gaps = Counter()

    def issue(self, code, *details):
        self.issues.append([code, *details])

    def link(self, page: str, target: str) -> None:
        url = urlsplit(urljoin(self.base + page, target))
        if url.scheme != "https":
            self.issue("unsafe_scheme", page, url.scheme)
        elif url.netloc != self.host:
            self.stats["outbound_links"] += 1
        else:
            path, anchor = unquote(url.path), unquote(url.fragment)
            self.links.append((page, path, anchor))
            if path.startswith("/voos/") and url.query:
                params = parse_qs(url.query, keep_blank_values=True)
                if "ida" in params or "volta" in params:
                    self.trips.append((page, path, anchor, params.get("ida", []), params.get("volta", [])))

    def pages(self, collected: str | None) -> None:
        # Keep a list of build assets. Never open a path supplied by a link.
        files = set()
        for file in sorted(self.site.rglob("*")):
            if not file.is_file():
                continue
            path = "/" + file.relative_to(self.site).as_posix()
            files.add(path)
            if file.suffix == ".xml":
                self.xml[path] = file
            if file.suffix != ".html":
                continue
            page = path.removesuffix("index.html") if path.endswith("/index.html") else path
            parser = _Page(page, self)
            parser.feed(file.read_text("utf-8"))
            parser.close()
            self.ids[page] = parser.ids
            self.stats["pages"] += 1
            if parser.headings != 1:
                self.issue("headings", page, parser.headings)
        if "/" not in self.ids:
            self.issue("home_missing")
        if collected and self.stamps != {collected}:
            self.issue("collection_mismatch", collected, sorted(map(str, self.stamps)))
        self.stats["internal_links"] = len(self.links)
        for page, path, anchor in self.links:
            target = path.removesuffix("index.html") if path.endswith("/index.html") else path
            if target not in self.ids:
                if path not in files:
                    self.issue("missing_target", page, path)
            elif anchor:
                self.stats["anchors"] += 1
                if anchor not in self.ids[target]:
                    self.issue("missing_fragment", page, path, anchor)

    def subscriptions(self, origins: list[dict], routes: list[dict], promotions: list[dict]) -> None:
        for route in routes:
            drop = route.get("drop")
            receipt = (str(drop["current"]["obs"]), str(drop["previous"]["obs"])) if drop else (None, None)
            if (self.receipts.get(route["path"]) != receipt
                    or "descida" not in self.ids.get(route["path"], set())):
                self.issue("alert_target", route["path"])
        for folder, name, notices in (("/alertas/", "descidas.xml", feeds.drops(self.base, routes)),
                                      ("/promos/", "feed.xml", feeds.promotions(self.base, promotions))):
            for origin in [None, *origins]:
                path = (origin["path"] if origin else folder) + name
                expected = [n for n in notices if origin is None or n.origin == origin["iata"]]
                if path not in self.xml:
                    self.issue("feed_missing", path)
                    continue
                xml = self.xml[path].read_text("utf-8")
                self.stats["feeds"] += 1
                self.stats["feed_entries"] += len(expected)
                for issue in feeds.problems(xml, self.base, path, expected):
                    self.issue(*issue)

    def explorer(self, origin: str, stamp: str, prices: dict, routes: list[dict]) -> None:
        """Check the file fetched after the first paint, including dates outside the low-price table."""
        try:
            data = _read(self.site, f"explorar/dados/{origin}.json")
        except (OSError, ValueError):
            self.issue("explorer_unreadable", origin)
            return
        if not isinstance(data, dict) or not isinstance(data.get("places"), dict):
            self.issue("explorer_invalid", origin)
            return
        self.stats["explorer_files"] += 1
        if not all(obj.get("origin") == origin for obj in (data, prices, data["places"])):
            self.issue("explorer_origin", origin)
        if not stamp or data.get("generated_at") != stamp or prices.get("generated_at") != stamp:
            self.issue("explorer_generation", origin)
        if data.get("rows") != prices["rows"]:
            self.issue("explorer_prices", origin)
        wanted = [r for r in routes if r["origin"] == origin and r["status"] == "active" and r["calendar"]]
        found = data.get("calendar")
        if (not isinstance(found, list) or not all(isinstance(r, dict) for r in found)
                or [r.get("key") for r in found] != [r["key"] for r in wanted]):
            self.issue("explorer_routes", origin)
            return
        fields = ("dep", "ret", "price", "obs", "stops", "times", "arrival_airport")
        for item, route in zip(found, wanted, strict=True):
            days = [{k: d[k] for k in fields if k in d} for d in route["calendar"]]
            if (item.get("city") != route["city"] or item.get("path") != route["path"]
                    or item.get("days") != days):
                self.issue("explorer_calendar", route["key"])
            else:
                self.stats["explorer_dates"] += len(days)

    def fare(self, key: str, row: dict, link: str | None = None):
        """Check short calendar and low-price rows as well as full offer objects."""
        self.stats["fare_references"] += 1
        obs, price = row["obs"], row["price"]
        dep = row.get("dep", row.get("departure"))
        ret = row.get("ret", row.get("return"))
        airport = row.get("airport", row.get("arrival_airport"))
        if link:
            self.stats["direct_links"] += 1
            url = urlsplit(link)
            query = parse_qs(url.query, keep_blank_values=True)
            params = {"originIata": key.split("-")[0], "destinationIata": airport,
                      "dateOut": dep, "dateIn": ret, "isReturn": "true", "adults": "1"}
            if (url.scheme != "https" or url.netloc != "www.ryanair.com"
                    or url.path != "/pt/pt/trip/flights/select" or row.get("airline") != "FR"
                    or any(query.get(k) != [v] for k, v in params.items())):
                self.issue("booking_mismatch", key, obs)
        if self.conn is None:
            return None
        try:
            actual = db.get_observation(self.conn, obs)
        except KeyError:
            self.issue("missing_observation", key, obs)
            return None
        self.stats["checked_references"] += 1
        if (actual.route_key != key or actual.currency != "EUR"
                or round(actual.price * 100) != round(price * 100)
                or (dep is not None and dep != actual.departure_date.isoformat())
                or (ret is not None and ret != actual.return_date.isoformat())
                or (link and actual.source != ryanair.SOURCE)):
            self.issue("fare_mismatch", key, obs)
        stops = (actual.transfers, actual.return_transfers)
        checks = {"airline": (actual.airline or "").upper() or None,
                  "arrival_airport": (actual.destination_airport or "").upper() or None,
                  "baggage": actual.with_baggage, "transfers": actual.transfers,
                  "return_transfers": actual.return_transfers,
                  "stops": max(stops) if None not in stops else None}
        checks["airport"] = checks["arrival_airport"]
        for field, expected in checks.items():
            if field in row and row[field] != expected:
                self.issue("fare_details", key, obs, field)
        if "times" in row:
            clocks = [(value or "")[11:16] for value in (actual.departure_at, actual.return_at)]
            if actual.source != ryanair.SOURCE or row["times"] != clocks:
                self.issue("clocks_mismatch", key, obs)
        return actual

    def reference_week(self, key: str, drop: dict, current, at: datetime | None) -> None:
        week = drop.get("week")
        if week is None:
            return    # v1 exports before D91
        self.stats["reference_weeks"] += 1
        start = (at.date() - timedelta(days=price_drops.REFERENCE_DAYS + 1)
                 if at else date.fromisoformat(week[0]["day"]) if week else None)
        expected = [(start + timedelta(days=n)).isoformat() for n in range(price_drops.REFERENCE_DAYS)] if start else []
        quotes = [r["quote"] for r in week if r["quote"]]
        previous = drop["previous"]
        if (not start or [r["day"] for r in week] != expected
                or not price_drops.MIN_DAYS <= drop["days"] <= len(quotes)
                or min(q["price"] for q in quotes) != previous["price"]
                or not any(q["obs"] == previous["obs"] and q["price"] == previous["price"]
                           and q["seen_at"] == drop.get("previous_seen_at", previous["fetched_at"])
                           for q in quotes)):
            self.issue("reference_week", key)
        for r in week:
            if not (quote := r["quote"]):
                self.stats["days_without_quote"] += 1
                continue
            actual = self.fare(key, quote)
            self.stats["daily_quotes"] += 1
            if (not quote["seen_at"].startswith(r["day"] + "T") or actual and (
                    not current or price_drops.fare_identity(actual) != price_drops.fare_identity(current)
                    or quote["seen_at"] not in (db.utc_iso(actual.fetched_at), db.utc_iso(actual.last_seen_at)))):
                self.issue("reference_sighting", key, quote["obs"])

    def selection(self, path: str, day: dict, airports: dict, *,
                  alternative: tuple[str | None, str | None] = (None, None)) -> None:
        """Check what the static page would actually display on a calendar click."""
        obs = day["obs"]
        cell = self.selections.pop((path, str(obs)), None)
        if not cell:
            self.issue("selection_missing", path, obs)
            return
        self.stats["calendar_selections"] += 1
        if (cell.get("data-dep"), cell.get("data-ret")) != (day["dep"], day["ret"]):
            self.issue("selection_dates", path, obs)
        if (cell.get("data-value") or "").replace("\u00a0", " ") != i18n_pt.eur(day["price"]):
            self.issue("selection_price", path, obs)
        if (cell.get("data-airline-link") != day.get("airline_link")
                or cell.get("data-partner-link") != day.get("partner_link")):
            self.issue("selection_seller", path, obs)
        code = day.get("arrival_airport")
        # The comparison uses the unformatted value. A correct visible caption
        # must not conceal a different fare or a different airport in the form.
        amount = f"{day['price']:.2f}".rstrip("0").rstrip(".")
        if cell.get("data-fare") != amount or cell.get("data-arrival") != code:
            self.issue("selection_budget", path, obs)
        else:
            self.stats["budget_prices"] += 1
        if (cell.get("data-week-id"), cell.get("data-week-percent")) != alternative:
            self.issue("selection_week", path, obs)
        elif alternative[0]:
            self.stats["alternative_weeks"] += 1
        known = airports.get(code)
        if code:
            label = f"{known['name']} ({code})" if known else code
            self.stats["named_arrivals"] += int(bool(known))
            if known and known.get("remote"):
                label += " · longe do centro"
                self.stats["remote_arrivals"] += 1
            if any(label not in (cell.get(k) or "") for k in ("data-more", "aria-label")):
                self.issue("selection_airport", path, obs)
        anchor = cell.get("data-transfer-ref")
        if anchor:
            self.stats["transport_links"] += 1
            if not code or anchor != f"#chegar-{code}" or anchor[1:] not in self.ids.get(path, set()):
                self.issue("selection_transport", path, obs)
        elif code:
            # A new airport needs editorial research, not a guessed transfer or a failed build.
            self.transfer_gaps[path, code] += 1

    def routes(self, rows: list[dict], at: datetime | None = None, airports: dict | None = None) -> None:
        dates = {r["path"]: {(d["dep"], d["ret"]) for d in r["calendar"]} for r in rows}
        for page, path, anchor, dep, ret in self.trips:
            self.stats["dated_links"] += 1
            if (len(dep) != 1 or len(ret) != 1 or (dep[0], ret[0]) not in dates.get(path, set())
                    or anchor != f"mes-{dep[0][:7]}"):
                self.issue("trip_mismatch", page, path, dep, ret)
        for route in rows:
            key = route["key"]
            if route["path"] not in self.ids:
                self.issue("route_page_missing", key, route["path"])
            if route.get("cheapest"):
                self.fare(key, route["cheapest"])
            calendar = {date.fromisoformat(d["dep"]): d for d in route["calendar"]}
            for day in route["calendar"]:
                self.stats["calendar"] += 1
                self.stats["hours"] += int(bool(day.get("times")))
                self.stats["airline_links"] += int(bool(day.get("airline_link")))
                actual = self.fare(key, day, day.get("airline_link"))
                if partner := day.get("partner_link"):
                    self.stats["partner_searches"] += 1
                    if day.get("airline_link") or not valid_partner_url(partner) or route["status"] != "active":
                        self.issue("partner_mismatch", key, day["obs"])
                    if actual and self.conn is not None:
                        matched = self.conn.execute(
                            "SELECT 1 FROM partner_links WHERE observation_id=? AND partner_url=?",
                            (day["obs"], partner)).fetchone()
                        if not matched or not travelpayouts.calendar_search_matches(
                                actual, travelpayouts.DEFAULT_BOOKING_BASE):
                            self.issue("unverified_search", key, day["obs"])
                if airports is not None:
                    self.selection(route["path"], day, airports, alternative=_week_choice(day, calendar))
            if drop := route.get("drop"):
                self.stats["drops"] += 1
                current = self.fare(key, drop["current"], drop["booking_link"])
                before = self.fare(key, drop["previous"])
                self.reference_week(key, drop, current, at)
                if current and before:
                    identity = price_drops.fare_identity(current)
                    amount = price_drops.Drop(current, before, drop["days"])
                    if (not identity or identity != price_drops.fare_identity(before)
                            or round(before.price * 100) - round(current.price * 100) < price_drops.MIN_CENTS
                            or amount.percent < price_drops.MIN_PERCENT or amount.percent != drop["percent"]):
                        self.issue("invalid_drop", key, current.id, before.id)
        if airports is not None:
            for path, obs in self.selections:
                self.issue("unexpected_selection", path, obs)

    def promotions(self, rows: list[dict]) -> None:
        for p in rows:
            key = p["route"]
            link = p.get("booking_link") if p.get("link_kind") == "airline" else None
            if not p["live"] and p.get("booking_link"):
                self.issue("expired_link", p["id"])
            latest = p.get("latest")
            self.fare(key, p["offer"], link if not latest else None)
            if latest:
                self.fare(key, {**p["offer"], **latest}, link)
            if expired := (p.get("expired") or {}).get("latest"):
                self.fare(key, expired)
            for other in p.get("also_seen", []):
                self.fare(key, {"obs": other["obs"], "price": other["eur"]})


def audit(site: Path, data: Path, conn: sqlite3.Connection | None = None) -> dict:
    meta = _read(data, "meta.json")
    files = meta["files"]
    check = SiteAudit(site, meta["base_url"], conn)
    # The pages carry the collection time only with the hours a price stays current (Base.astro).
    hours = (meta.get("detector") or {}).get("max_unchecked_hours")
    check.pages((meta.get("run") or {}).get("finished_at") if hours else None)
    at = datetime.fromisoformat(meta["generated_at"]) if meta.get("generated_at") else None
    airports = _read(data, files["labels"])["airports"] if files.get("labels") else None
    routes = _read(data, files["routes"])["routes"]
    promotions = _read(data, files["promotions"])["promotions"]
    check.routes(routes, at, airports)
    check.promotions(promotions)
    if files.get("origins"):
        check.subscriptions(_read(data, files["origins"])["origins"], routes, promotions)
    for origin, name in files["low_prices"].items():
        prices = _read(data, name)
        check.explorer(origin, meta["generated_at"], prices, routes)
        for values in prices["rows"]:
            row = dict(zip(prices["cols"], values, strict=True))
            check.fare(f"{origin}-{row['dest']}", row,
                       row.get("link") if row.get("link_kind") == "airline" else None)
    gaps = [{"route": path, "airport": airport, "dates": count}
            for (path, airport), count in check.transfer_gaps.most_common()]
    return {"stats": dict(check.stats), "transfer_gaps": gaps, "issues": check.issues}
