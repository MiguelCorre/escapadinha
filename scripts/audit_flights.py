"""Reproduce the fare and editorial coverage audit on a read-only database copy.

    uv run python scripts/audit_flights.py <copy.db> --days 30
    uv run python scripts/audit_flights.py <copy.db> --days 14 --probe-archives <folder>
    uv run python scripts/audit_flights.py <copy.db> --rotation
    uv run python scripts/audit_flights.py <copy.db> --airline-checks <folder>

The clock is the latest finished collection, not the wall clock. No live queries,
partner requests, rendering, publication, storage sync or modification of the file.
The estimates apply today's rules to retained observations. The optional probe breakdown
reads the original local archives for each imported run to count actual searches.
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path

from escapadinha import archive, articles, auto_review, backtest, detector, pipeline, price_drops, routes, site_data
from escapadinha.collector import hotlist, ryanair, travelpayouts
from escapadinha.collector.base import departure_months
from escapadinha.collector.ryanair import AIRLINE_SOURCES
from escapadinha.config import Context
from escapadinha.i18n_pt import LISBON
from escapadinha.probe import results
from escapadinha.storage import db
from escapadinha.website import is_public


def audit(ctx: Context, conn, at: datetime, days: int) -> dict:
    start = at - timedelta(days=days)
    cfg = ctx.config.detector
    by_key = {r.key: r for r in routes.all_routes(conn, ctx.config.routes)}
    report = site_data.build_export(ctx, conn, at, new_links=False)
    origins = Counter()
    coverage = Counter()
    missing = Counter()
    changes = []
    links = Counter()
    items = articles.published(ctx.root / "web", fixture=False)
    guides = {a.destination for a in items if a.destination}
    for r in report.files["routes.json"]["routes"]:
        if r["status"] != "active":
            continue
        if r["calendar"]:
            origins[r["origin"]] += 1
            coverage[r["origin"]] += len(r["calendar"])
            for day in r["calendar"]:
                if day.get("airline_link"):
                    links["airline"] += 1
                    continue
                observation = db.get_observation(conn, day["obs"])
                if travelpayouts.calendar_search_matches(observation, ctx.config.collector.booking_base):
                    links["partner_stored" if day.get("partner_link") else "partner_eligible"] += 1
                else:
                    links["no_matching_search"] += 1
            if r["destination"] not in guides:
                missing[r["destination"]] += len(r["calendar"])
        if drop := r.get("drop"):
            changes.append({"route": r["key"], "percent": drop["percent"], "days": drop["days"],
                            "current_obs": drop["current"]["obs"], "previous_obs": drop["previous"]["obs"]})

    public = Counter()
    manual = []
    for deal, obs in db.deals_detected_since(conn, start):
        if not is_public(deal) or deal.detected_at > at:
            continue
        public[obs.source] += 1
        if obs.source not in AIRLINE_SOURCES or obs.route_key not in by_key:
            continue
        history = db.month_observations(conn, obs, seen_since=deal.detected_at - timedelta(days=cfg.lookback_days),
                                        until=deal.detected_at)
        sample = auto_review.airline_history(obs, history, cfg, by_key[obs.route_key].rules,
                                             at=deal.detected_at)
        if not detector.is_mature(sample, cfg):
            manual.append({"deal": deal.id, "route": obs.route_key, "days": sample.sample_size,
                           "airport": obs.destination_airport, "month": obs.departure_date.strftime("%Y-%m")})

    today = at.astimezone(LISBON).date()
    daily = pipeline.collection_plan(ctx, conn, today, daily=True)
    regular = pipeline.collection_plan(ctx, conn, today, daily=False, now=at)
    runs = conn.execute("""SELECT source, scope, status, count(*) AS runs FROM fetch_runs
                           WHERE started_at >= ? AND finished_at <= ?
                           GROUP BY source, scope, status ORDER BY source, scope, status""",
                        (start.isoformat(), at.isoformat()))
    return {
        "as_of": at.isoformat(), "window_days": days,
        "runs": [dict(row) for row in runs], "site": report.counts,
        "active_routes": sum(r.status == "active" for r in by_key.values()),
        "next_plan": {"regular_requests": len(regular.tasks), "daily_requests": len(daily.tasks),
                      "daily_extra_routes": sorted(daily.extra_deep),
                      "daily_domestic_checks": sorted(daily.recovery)},
        "routes_with_dates": {o["iata"]: origins[o["iata"]] for o in report.files["origins.json"]["origins"]},
        "calendar_rows": sum(coverage.values()), "calendar_rows_by_origin": dict(coverage),
        "calendar_links": dict(links),
        "price_drops": changes, "approved_deals": dict(public),
        "airline_deals_below_history_gate": manual,
        "reviewed_itineraries": len(guides), "reviewed_tips": sum(a.kind == "tips" for a in items),
        "dates_by_destination_without_guide": dict(missing.most_common()),
    }


def rotation_audit(ctx: Context, conn, at: datetime, drops: list[dict]) -> dict:
    """Compare schedules from the saved cursor. No forecast of the fares themselves.

    Freeze route membership and open promotions. Assume one successful page per
    task, half-hourly dispatches, no further publications and no source pause.
    """
    cfg = ctx.config.airlines.ryanair
    known = pipeline.airline_pairs(ctx, conn, at)
    depth = hotlist.depth(known, size=cfg.pairs_per_request, near=ctx.config.collector.months_ahead,
                          far=ctx.config.collector.daily_months_ahead, budget=cfg.rotation_tasks)
    months = departure_months(at.astimezone(LISBON).date(), depth)
    pending = sorted(db.recheckable_deals(conn), key=lambda p: p[0].last_checked_at or p[0].detected_at)

    def trip(o):
        return o.origin, o.destination, o.destination_airport, o.departure_date.replace(day=1)

    deals = [trip(o) for _, o in pending if o.airline == ryanair.AIRLINE]
    targets = [db.get_observation(conn, d["current_obs"]) for d in drops]
    targets.sort(key=lambda o: (o.last_seen_at or o.fetched_at, o.id))
    rotation = {(g, m) for g in hotlist.groups(known, cfg.pairs_per_request) for m in months}
    start = int(db.get_meta_json(conn, pipeline.AIRLINE_CURSOR.format(ryanair.SOURCE)).get("cursor", 0))

    def schedule(priority):
        seen, previous = set(), []
        cursor, complete, requests = start, None if rotation else 0, 0
        reached, first, advanced = {}, {}, 0
        for minutes in range(30, 361, 30):
            now = at + timedelta(minutes=minutes)
            due = [trip(o) for o in targets if priority and o.route_key not in first
                   and o.departure_date > now.astimezone(LISBON).date()
                   and price_drops.RECHECK_AFTER <= now - (o.last_seen_at or o.fetched_at)
                   <= timedelta(hours=price_drops.MAX_HOURS)]
            plan = hotlist.plan(known, months=months, deal_trips=deals, drop_trips=due, cursor=cursor,
                                size=cfg.pairs_per_request, limit=cfg.max_requests_per_run,
                                just_answered=(lambda g, m: any((g, m) in p for p in previous))
                                if priority else None)
            cursor = plan.cursor
            passes = 2 if cfg.answer_hours > 1 else 1
            previous = [*previous, set(plan.tasks)][-passes:]
            seen.update(rotation.intersection(plan.tasks))
            if minutes <= 120:
                requests += len(plan.tasks)
                advanced += plan.n_drop_tasks
            if minutes in (60, 120, 180, 360):
                reached[str(minutes)] = len(seen)
            if seen == rotation and complete is None:
                complete = minutes
            requested = {(*p.key, m) for g, m in plan.tasks for p in g.pairs}
            for o in targets:
                if trip(o) in requested:
                    first.setdefault(o.route_key, minutes)
        return {"first_check_minutes": {o.route_key: first.get(o.route_key) for o in targets},
                "rotation_tasks_reached": reached, "full_rotation_minutes": complete,
                "requests_in_two_hours": requests, "drop_slots_in_two_hours": advanced}

    return {"scenario": "fixed routes, one page per task, successful half-hourly runs, no later publications",
            "tasks": len(rotation), "open_trips": len(deals), "limit": cfg.max_requests_per_run,
            "pairs": len(known), "dormant_to_verify": [p.route.key for p in known if p.route.status == "dormant"],
            "regular": schedule(False), "with_drop_checks": schedule(True)}


def airline_checks(ctx: Context, conn, folder: Path) -> dict:
    """Reparse isolated public fare-finder answers. Count only dormant routes.

    The collection has its own clock. Each sample is judged at its capture time.
    No amounts from these files enter the exported site or the database.
    """
    cfg = ctx.config.routes
    dormant = [r for r in routes.all_routes(conn, cfg)
               if r.status == "dormant" and not cfg.excluded(r.origin, r.destination)]
    raw_files = sorted(folder.glob("*.json"))
    if not raw_files:
        raise ValueError("No airline controls in this directory")
    attempts, dates, instants = 0, set(), []
    for path in raw_files:
        response = json.loads(path.read_text("utf-8"))
        params = response["params"]
        when = datetime.fromisoformat(response["fetched_at"])
        month = date.fromisoformat(response["month"] + "-01")
        airports = response["airports"]
        pages = [response["payload"], *response["more_pages"]]
        if (response.get("source") != ryanair.SOURCE or not when.tzinfo
                or params["departureAirportIataCode"] != response["origin"]
                or params["arrivalAirportIataCodes"].split(",") != airports
                or params["currency"] != "EUR" or params["adultPaxCount"] != 1
                or params["outboundDepartureDateFrom"][:7] != response["month"]
                or pages[-1].get("nextPage") is not None):
            raise ValueError(f"Incomplete or inconsistent request in {path.name}")
        attempts += len(pages)
        instants.append(when)
        for r in dormant:
            if (r.origin != response["origin"] or r.rules.min_nights != params["durationFrom"]
                    or r.rules.max_nights != params["durationTo"]):
                continue
            for airport in set(pipeline.route_airports(r)).intersection(airports):
                for page in pages:
                    for o in ryanair.parse_fares(page, origin=r.origin, destination=r.destination,
                                                 airport=airport, fetched_at=when, month=month, rules=r.rules):
                        if r.rules.allows(o) and detector.is_fresh(o, ctx.config.detector, when):
                            dates.add((r.key, airport, o.departure_date, o.return_date))
    pairs = Counter(f"{key}/{airport}" for key, airport, _, _ in dates)
    return {"first": min(instants).isoformat(), "last": max(instants).isoformat(),
            "requests": attempts, "routes": len({r for r, *_ in dates}), "trips": len(dates),
            "departure_days": len({(r, dep) for r, _, dep, _ in dates}),
            "trips_by_pair": dict(sorted(pairs.items()))}


def probe_counts(conn, folder: Path, at: datetime, days: int) -> dict:
    """Separate engine attempts from sellers and from the number of imported files."""
    runs = conn.execute("""SELECT id FROM fetch_runs WHERE scope = 'probe'
                           AND status IN ('ok', 'partial') AND finished_at BETWEEN ? AND ?""",
                        ((at - timedelta(days=days)).isoformat(), at.isoformat()))
    by_engine: dict[str, tuple[int, int]] = {}
    count = 0
    for (run,) in runs:
        for response in archive.original_responses(folder, run):
            results.add_counts(by_engine, results.to_observations(response["document"]))
        count += 1
    return {"import_runs": count, "engines": {
        engine: {"searches": attempts, "with_quotes": good, "without_quotes": attempts - good}
        for engine, (good, attempts) in sorted(by_engine.items())}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("copy", type=Path)
    parser.add_argument("--days", type=int, default=30)
    parser.add_argument("--probe-archives", type=Path, help="Local folder with all probe runs in the window")
    parser.add_argument("--airline-checks", type=Path, help="Isolated group responses, one JSON file per check")
    parser.add_argument("--rotation", action="store_true", help="Compare hypothetical airline schedules offline")
    args = parser.parse_args()
    if args.days < 1:
        parser.error("--days must be positive")
    with closing(backtest.open_copy(args.copy)) as conn:
        row = conn.execute("""SELECT max(finished_at) FROM fetch_runs WHERE scope IN ('full','airlines')
                              AND status IN ('ok','partial')""").fetchone()
        if not row[0]:
            parser.error("No completed collection in this copy")
        at = datetime.fromisoformat(row[0])
        ctx = Context()
        report = audit(ctx, conn, at, args.days)
        if args.rotation:
            report["airline_rotation"] = rotation_audit(ctx, conn, at, report["price_drops"])
        if args.probe_archives is not None:
            report["probe"] = probe_counts(conn, args.probe_archives, at, args.days)
        if args.airline_checks is not None:
            report["airline_checks"] = airline_checks(ctx, conn, args.airline_checks)
        print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
