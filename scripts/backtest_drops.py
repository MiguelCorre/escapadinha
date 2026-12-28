"""Audit the same-itinerary drop signal on a read-only copy of stored fares.

    uv run python scripts/backtest_drops.py <copy.db> --days 14

A diagnostic, not a reconstruction of home-page impressions or bookings.
Use the two *recorded* sightings (first/last) of retained airline fares, never
infer intermediate requests. Take the day's cheapest departure in those
sightings per route and collection, apply the site's signal with the history
then known, and count only the first signal per distinct itinerary in the study.
At each horizon the next matching sighting within three hours is compared.
A missing sighting is unknown, never counted as a higher price or a sale.
The next 18 h are also reported separately for days with a slower rotation.

With --archives <folder>, also check the first actual answer in each window.
Supply the original {run_id:07d}.json.gz or {run_id}.json.gz airline archives
for every run in the study, including those on the final partial day. Fails
on a missing or reconstructed file. No network calls or live database writes.
"""
from __future__ import annotations

import argparse
import json
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

from escapadinha import archive, backtest, detector, i18n_pt, price_drops, routes, site_data
from escapadinha.collector import ryanair
from escapadinha.config import Context
from escapadinha.models import Observation, RouteRules
from escapadinha.storage import db

HORIZONS = (2, 6, 24)
WINDOW = timedelta(hours=3)
NEXT = timedelta(hours=18)


def outcome(current: Observation, at: datetime, hours: int,
            evidence: list[tuple[datetime, Observation]], until: datetime, *, window=WINDOW) -> str:
    """Compare the first hard observation in the window, without cherry-picking a later one."""
    target = at + timedelta(hours=hours)
    if target + window > until:
        return "incomplete"
    if (target + window).astimezone(i18n_pt.LISBON).date() >= current.departure_date:
        return "departure_too_close"
    key = price_drops.fare_identity(current)
    for seen, offer in evidence:
        if seen > target + window:
            break
        if key and seen > at and seen >= target and price_drops.fare_identity(offer) == key:
            return "same_or_lower" if offer.price <= current.price else "higher"
    return "no_observation"


def route_signals(rows, route, cfg, start, end, until):
    """Use observed run endpoints as a conservative sample of the rotation.
    No future first appearance may contribute to a reference or a signal.
    """
    history = sorted(rows, key=lambda o: o.fetched_at)
    samples = defaultdict(list)
    by_fare = defaultdict(list)
    refreshed = []
    for o in history:
        if o.source != ryanair.SOURCE or not route.rules.allows(o):
            continue
        key = price_drops.fare_identity(o)
        if key is None:
            continue
        points = [(o.fetched_at, o.run_id)]
        if o.last_seen_at and o.last_seen_at > o.fetched_at:
            points.append((o.last_seen_at, o.last_run_id))
            refreshed.append(o)
        for t, run in points:
            by_fare[key].append((t, o))
            if start <= t < end:
                samples[run].append(replace(o, last_seen_at=t, last_run_id=run))
    for evidence in by_fare.values():
        evidence.sort(key=lambda pair: pair[0])
    refreshed.sort(key=lambda o: o.last_seen_at)
    triggered = set()
    cache = backtest._BaselineCache()
    day = None
    for run in sorted(samples):
        quotes = samples[run]
        now = max(o.last_seen_at for o in quotes)
        if day != now.date():
            cache.values.clear()
            day = now.date()
        index = bisect_right(history, now, key=lambda o: o.fetched_at)
        # Work only with days the detector may inspect for this specific comparison.
        earliest = now - timedelta(days=price_drops.REFERENCE_DAYS + 2)
        first = bisect_left(history, earliest, key=lambda o: o.fetched_at)
        left = bisect_left(refreshed, earliest, key=lambda o: o.last_seen_at)
        right = bisect_right(refreshed, now, key=lambda o: o.last_seen_at)
        prior = history[first:index] + [o for o in refreshed[left:right] if o.fetched_at < earliest]
        bases = cache.at(history[:index], route, cfg, now)
        calendar = site_data._calendar(quotes, now.astimezone(i18n_pt.LISBON).date())
        matches = price_drops.find(calendar, prior, bases, cfg, now, route.rules)
        for hit in matches:
            current = hit.current
            key = price_drops.fare_identity(current)
            if key in triggered:
                continue
            triggered.add(key)
            evidence = by_fare[key]
            recent = now.date() - timedelta(days=1)
            cheaper = any(recent <= t.date() and t < now and o.price < current.price
                          for t, o in evidence)
            yield {"at": now.isoformat(), "run": run, "route": current.route_key,
                   "current_obs": current.id, "previous_obs": hit.previous.id,
                   "percent": hit.percent, "reference_days": hit.days,
                   "lower_seen_recently": cheaper,
                   "next_18h": outcome(current, now, 0, evidence, until, window=NEXT),
                   "later": {str(h): outcome(current, now, h, evidence, until) for h in HORIZONS}}


def study(conn, config, days):
    row = conn.execute("""SELECT max(finished_at) FROM fetch_runs WHERE scope = 'airlines'
                          AND status IN ('ok', 'partial') AND source = ?""", (ryanair.SOURCE,)).fetchone()
    if not row[0]:
        raise ValueError("No completed Ryanair collection")
    until = datetime.fromisoformat(row[0])
    end = until.replace(hour=0, minute=0, second=0, microsecond=0)
    start = end - timedelta(days=days)
    active = routes.active_routes(conn, config.routes)
    by_route = backtest.observations_by_route(conn)
    rows = sorted((signal for r in active for signal in route_signals(
        by_route.get(r.key, []), r, config.detector, start, end, until)),
        key=lambda s: (s["at"], s["route"], s["current_obs"]))
    return {"start": start.isoformat(), "end_exclusive": end.isoformat(), "as_of": until.isoformat(),
            "signal_count": len(rows), "routes": len({r["route"] for r in rows}),
            "window_hours": int(WINDOW.total_seconds() / 3600),
            "lower_seen_recently": sum(r["lower_seen_recently"] for r in rows),
            "next_18h": dict(Counter(r["next_18h"] for r in rows)),
            "horizons": {str(h): dict(Counter(r["later"][str(h)] for r in rows)) for h in HORIZONS},
            "signals": rows}


def archived_prices(response: dict, current: Observation) -> dict[tuple, float] | None:
    """One complete answer for the right airport pair and night range, including an empty one."""
    airport = current.destination_airport
    if (response.get("source") != ryanair.SOURCE or response.get("origin") != current.origin
            or response.get("month") != current.departure_date.strftime("%Y-%m")
            or airport not in (response.get("airports") or [response.get("airport")])):
        return None
    params = response["params"]
    if (params.get("currency") != "EUR" or params.get("adultPaxCount") != 1
            or not params["durationFrom"] <= current.nights <= params["durationTo"]):
        return None
    rules = RouteRules(min_nights=params["durationFrom"], max_nights=params["durationTo"])
    pages = [response["payload"], *response.get("more_pages", [])]
    if pages[-1].get("nextPage") is not None:
        return None
    fetched = datetime.fromisoformat(response["fetched_at"])
    prices = {}
    for page in pages:
        if not isinstance(page.get("fares"), list):
            return None
        # A combined response may consist entirely of other airports' prices.
        for quote in ryanair.parse_fares(page, origin=current.origin, destination=current.destination,
                                          airport=airport, fetched_at=fetched, rules=rules,
                                          month=current.departure_date):
            key = price_drops.fare_identity(quote)
            if key:
                prices[key] = min(quote.price, prices.get(key, quote.price))
    return prices


def answer_outcome(current, at, until, answers, hours, window=WINDOW):
    """Use the first *answer*, even when the fare was absent. A gap isn't a sale or a price rise."""
    target = at + timedelta(hours=hours)
    if target + window > until:
        return "incomplete"
    if (target + window).astimezone(i18n_pt.LISBON).date() >= current.departure_date:
        return "departure_too_close"
    key = price_drops.fare_identity(current)
    for seen, _, prices in answers:
        if seen > target + window:
            break
        if seen > at and seen >= target:
            if key not in prices:
                return "not_returned"
            return "same_or_lower" if prices[key] <= current.price else "higher"
    return "no_answer"


def archive_study(conn, report, folder):
    """Recheck the sampled signals against complete stored runs, without any API access."""
    start, until = (datetime.fromisoformat(report[k]) for k in ("start", "as_of"))
    wanted, evidence = defaultdict(dict), defaultdict(list)
    signals = []
    for signal in report["signals"]:
        o = db.get_observation(conn, signal["current_obs"])
        pair = o.origin, o.destination_airport, o.departure_date.strftime("%Y-%m")
        scope = (*pair, o.destination, o.nights)
        wanted[pair][scope] = o
        signals.append((o, signal, scope))

    count = 0
    for (run,) in conn.execute(
        """SELECT id FROM fetch_runs WHERE scope = 'airlines' AND source = ?
           AND status IN ('ok','partial') AND finished_at BETWEEN ? AND ? ORDER BY id""",
        (ryanair.SOURCE, start.isoformat(), until.isoformat()),
    ):
        responses = archive.original_responses(folder, run)
        count += 1
        for response in responses:
            seen = datetime.fromisoformat(response["fetched_at"])
            if not start <= seen <= until:
                continue
            for airport in response.get("airports") or [response.get("airport")]:
                pair = response["origin"], airport, response["month"]
                for scope, o in wanted.get(pair, {}).items():
                    prices = archived_prices(response, o)
                    if prices is not None:
                        evidence[scope].append((seen, run, prices))
    for answers in evidence.values():
        answers.sort(key=lambda t: t[0])
    windows = {f"{h}h": (h, WINDOW) for h in HORIZONS}
    windows.update({"next_18h": (0, NEXT), "24h_to_42h": (24, NEXT)})
    counts = {k: Counter() for k in windows}
    confirmed = 0
    for o, signal, scope in signals:
        answers = evidence[scope]
        key = price_drops.fare_identity(o)
        at = next((seen for seen, run, prices in answers
                   if run == signal["run"] and prices.get(key) == o.price), None)
        if at is None:
            signal["archive"] = None
            continue
        confirmed += 1
        signal["archive"] = {}
        for label, (h, width) in windows.items():
            value = answer_outcome(o, at, until, answers, h, width)
            signal["archive"][label] = value
            counts[label][value] += 1
    return {"runs": count, "confirmed": confirmed, "unconfirmed": len(signals) - confirmed,
            "first_answer": counts}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("copy", type=Path)
    parser.add_argument("--days", type=int, default=14)
    parser.add_argument("--archives", type=Path, help="Local folder of original airline archives")
    args = parser.parse_args()
    if args.days < 1:
        parser.error("--days must be positive")
    with closing(backtest.open_copy(args.copy)) as conn:
        report = study(conn, Context().config, args.days)
        if args.archives:
            report = {"archives": archive_study(conn, report, args.archives), **report}
        print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
