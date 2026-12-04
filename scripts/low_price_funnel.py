"""Why are there few low prices? (docs/research/2026-12-04-low-price-tier.md)

The site export's own low-price computation (site_data: pipeline.latest_offers, detector.low_prices)
on a read-only copy of the database (backtest.open_copy: the file is never written), with the
count of routes at every gate and a few rule variants. `now` is the copy's last collection run,
never the wall clock.

    uv run python scripts/low_price_funnel.py <copy.db>
"""
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from escapadinha import backtest, detector, pipeline, routes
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
print("copy:", path.name, "last collection run", row["id"], "now =", now.isoformat())

run_id, run_offers = pipeline.latest_offers(ctx, conn, now)
by_route = defaultdict(list)
for o in pipeline.comparable(run_offers):
    by_route[o.route_key].append(o)
all_routes = [r for r in routes.all_routes(conn, cfg.routes) if r.status == "active"]
print("active routes:", len(all_routes), "latest offers:", len(run_offers))
histories = {r.key: pipeline.route_history(ctx, conn, r, now) for r in all_routes}


def lows_for(det, *, airlines=False):
    """origin -> list of LowPrice under detector config `det` (the export's rule)."""
    out = defaultdict(list)
    for r in all_routes:
        offers = by_route.get(r.key, [])
        for lp in detector.low_prices(offers, histories[r.key], det, now, r.rules):
            if airlines or lp.observation.source not in AIRLINE_SOURCES:
                out[r.origin].append(lp)
    return out


def summary(lows):
    rows = sum(len(v) for v in lows.values())
    dests = {o: len({lp.observation.route_key for lp in v}) for o, v in lows.items()}
    return rows, sum(dests.values()), dests


# ---- the funnel under today's rule ---------------------------------------------------------
det = cfg.detector
stage = Counter()
per_origin = defaultdict(Counter)
bucket = Counter()
src_low = Counter()
for r in all_routes:
    offers = by_route.get(r.key, [])
    c = per_origin[r.origin]
    c["routes"] += 1
    if not offers:
        c["no latest offers"] += 1
        continue
    elig = detector.eligible(offers, r.rules)
    if not elig:
        c["offers, none within rules"] += 1
        continue
    fresh = [o for o in elig if detector.is_fresh(o, det, now)]
    if not fresh:
        c["none fresh"] += 1
        continue
    c["with fresh eligible offers"] += 1
    baselines = detector.month_baselines(histories[r.key], det, now, r.rules)
    empty = detector.Baseline(None, 0, 0)
    best = None
    states = set()
    for o in fresh:
        base = baselines.get(detector.month_key(o), empty)
        if base.median is None:
            stage["offer: month has no typical low"] += 1
            states.add("none")
            continue
        conf = detector.confidence(base, det)
        if not detector.at_least(conf, det.low_confidence):
            stage["offer: typical low immature (< min_baseline_days)"] += 1
            states.add("immature")
            continue
        states.add("mature")
        disc = 1 - o.price / base.median
        best = disc if best is None else max(best, disc)
        b = (">=30%" if disc >= 0.30 else "20-30%" if disc >= 0.20 else "15-20%" if disc >= 0.15
             else "10-15%" if disc >= 0.10 else "5-10%" if disc >= 0.05 else "0-5%" if disc >= 0 else "above typical")
        stage["offer: mature, " + b] += 1
        if disc >= det.low_threshold:
            src_low[o.source] += 1
    if "mature" not in states:
        c["fresh offers, no mature month"] += 1
    else:
        c["fresh offers in a mature month"] += 1
        key = ("best >=15%" if best >= 0.15 else "best 10-15%" if best >= 0.10 else "best 5-10%" if best >= 0.05
               else "best 0-5%" if best >= 0 else "best above typical")
        c[key] += 1

print("\n== routes per origin, by the gate that stops them (today's rule) ==")
cols = ["routes", "no latest offers", "offers, none within rules", "none fresh", "with fresh eligible offers",
        "fresh offers, no mature month", "fresh offers in a mature month", "best >=15%", "best 10-15%",
        "best 5-10%", "best 0-5%", "best above typical"]
print("| origin | " + " | ".join(cols) + " |")
for origin in sorted(per_origin, key=lambda o: -per_origin[o]["routes"]):
    print(f"| {origin} | " + " | ".join(str(per_origin[origin][c]) for c in cols) + " |")
tot = Counter()
for c in per_origin.values():
    tot.update(c)
print("| all | " + " | ".join(str(tot[c]) for c in cols) + " |")

print("\n== fresh eligible offers by state ==")
for k, v in sorted(stage.items(), key=lambda kv: -kv[1]):
    print(f"{v:6d}  {k}")
print("low offers (>= threshold) by source:", dict(src_low))

# ---- variants ------------------------------------------------------------------------------
print("\n== variants: low-price rows / destinations with one (partner sources only, as exported) ==")
variants = [
    ("today", {}),
    ("with airline sources", {}),
    ("low_threshold 0.10", {"low_threshold": 0.10}),
    ("low_threshold 0.05", {"low_threshold": 0.05}),
    ("max_offer_age_days 5", {"max_offer_age_days": 5}),
    ("max_offer_age_days 7", {"max_offer_age_days": 7}),
    ("min_baseline_days 5", {"min_baseline_days": 5}),
    ("min_dates_per_day 1", {"min_dates_per_day": 1}),
    ("threshold 0.10 + age 7", {"low_threshold": 0.10, "max_offer_age_days": 7}),
]
origins = sorted(per_origin, key=lambda o: -per_origin[o]["routes"])
print("| variant | rows | destinations | " + " | ".join(origins) + " |")
for name, over in variants:
    d = det.model_copy(update=over)
    lows = lows_for(d, airlines=(name == "with airline sources"))
    rows, dests, per = summary(lows)
    print(f"| {name} | {rows} | {dests} | " + " | ".join(str(per.get(o, 0)) for o in origins) + " |")
