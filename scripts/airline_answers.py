"""What does the site lose when it reads an airline source from the latest run only? (D69,
docs/research/2026-12-04-airline-answers.md)

The export's own computation (site_data: detector.eligible, is_fresh, the calendar's cheapest
offer per departure day, detector.low_prices) on a read-only copy of the database
(backtest.open_copy: the file is never written), twice: with the offers of the latest run only
(the rule before D69) and with `pipeline.latest_offers` (each airline pair-month's newest
answer within `airlines.<source>.answer_hours`). `now` is the copy's last collection run, never
the wall clock.

    uv run python scripts/airline_answers.py <copy.db>
"""
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from escapadinha import backtest, detector, i18n_pt, pipeline, routes
from escapadinha.collector import plan as collector_plan
from escapadinha.collector.ryanair import AIRLINE_SOURCES
from escapadinha.config import Context
from escapadinha.storage import db

path = Path(sys.argv[1])
ctx = Context()
cfg = ctx.config
conn = backtest.open_copy(path)
row = conn.execute("SELECT id, started_at, finished_at FROM fetch_runs WHERE scope='full' AND "
                   "status IN ('ok','partial') AND source='travelpayouts' ORDER BY id DESC LIMIT 1").fetchone()
now = datetime.fromisoformat(row["finished_at"] or row["started_at"])
if now.tzinfo is None:
    now = now.replace(tzinfo=timezone.utc)
now += timedelta(minutes=5)
today = now.astimezone(i18n_pt.LISBON).date()
print("copy:", path.name, "last collection run", row["id"], "now =", now.isoformat())

# ---- the rotation: how old is each pair-month's newest answer? -----------------------------
marks = ",".join("?" * len(AIRLINE_SOURCES))
groups = conn.execute(
    f"""SELECT origin, destination_airport, substr(departure_date, 1, 7) AS month,
               MAX(last_seen_at) AS seen
        FROM price_observations WHERE source IN ({marks}) AND last_seen_at >= ?
        GROUP BY 1, 2, 3""", (*sorted(AIRLINE_SOURCES), (now - timedelta(days=3)).isoformat())).fetchall()
ages = sorted((now - datetime.fromisoformat(g["seen"])).total_seconds() / 3600 for g in groups)
if ages:
    print(f"airline pair-months answered in 3 days: {len(ages)}; age of the newest answer in hours: "
          f"median {ages[len(ages) // 2]:.1f}, p90 {ages[int(len(ages) * .9)]:.1f}, max {ages[-1]:.1f}")
    for h in (6, 12, 24, 48):
        print(f"  answered within {h:2d} h: {sum(a <= h for a in ages)}")

# ---- the two readings ------------------------------------------------------------------------
run_id = db.latest_completed_run_id(conn)
last = db.get_meta_json(conn, pipeline.DAILY_PASS)
far_from = collector_plan.first_far_month(today, cfg.collector.months_ahead)
before = db.newest_observations(conn, run_id, (last["run"], far_from) if last else None)
_, after = pipeline.latest_offers(ctx, conn, now)
all_routes = [r for r in routes.all_routes(conn, cfg.routes) if r.status == "active"]
histories = {r.key: pipeline.route_history(ctx, conn, r, now) for r in all_routes}
ORIGINS = sorted({r.origin for r in all_routes}, key=lambda o: -sum(r.origin == o for r in all_routes))


def by_route(offers):
    out = defaultdict(list)
    for o in pipeline.comparable(offers):
        out[o.route_key].append(o)
    return out


def calendars(offers):
    """origin -> [routes with a price, route-months, calendar days, days on an airline's own offer]."""
    grouped = by_route(offers)
    per = defaultdict(lambda: [0, 0, 0, 0])
    for r in all_routes:
        fresh = [o for o in detector.eligible(grouped.get(r.key, []), r.rules)
                 if detector.is_fresh(o, cfg.detector, now) and o.departure_date >= today]
        best = {}
        for o in sorted(fresh, key=lambda o: (o.price, o.id)):
            best.setdefault(o.departure_date, o)
        p = per[r.origin]
        p[0] += bool(best)
        p[1] += len({d.strftime("%Y-%m") for d in best})
        p[2] += len(best)
        p[3] += sum(o.source in AIRLINE_SOURCES for o in best.values())
    return per


def lows(offers, airlines):
    """origin -> (destinations with a low price, rows): the export's rule; `airlines`: the
    airline's own offers may be rows too."""
    grouped = by_route(offers)
    dests, rows = defaultdict(set), defaultdict(int)
    for r in all_routes:
        mine = [o for o in grouped.get(r.key, []) if airlines or o.source not in AIRLINE_SOURCES]
        for _ in detector.low_prices(mine, histories[r.key], cfg.detector, now, r.rules):
            dests[r.origin].add(r.key)
            rows[r.origin] += 1
    return {o: (len(dests[o]), rows[o]) for o in ORIGINS}


for label, offers in (("LATEST RUN ONLY (before D69)", before), ("NEWEST ANSWER PER PAIR-MONTH (D69)", after)):
    print(f"\n{label}: {len(offers)} offers")
    per = calendars(offers)
    for o in ORIGINS:
        p = per[o]
        print(f"  {o}: routes with a price {p[0]:3d} | route-months {p[1]:4d} | calendar days {p[2]:5d}"
              f" (an airline's own: {p[3]})")
    print("  all: routes", sum(p[0] for p in per.values()), "| route-months", sum(p[1] for p in per.values()),
          "| calendar days", sum(p[2] for p in per.values()))
    for name, flag in (("partner rows only", False), ("airline rows too  ", True)):
        found = lows(offers, flag)
        print(f"  low prices, {name}: destinations {sum(d for d, _ in found.values()):3d},"
              f" rows {sum(n for _, n in found.values()):3d} |",
              " ".join(f"{o} {d}/{n}" for o, (d, n) in found.items()))
