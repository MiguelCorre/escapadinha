"""The detector backtest (D44): a replay over a synthetic database, run by run, judged by the
detector and the recheck themselves, never writing the file it reads."""

from dataclasses import replace
from datetime import date, datetime, timedelta, timezone

import pytest

from escapadinha import backtest, routes
from escapadinha.config import DetectorConfig
from escapadinha.models import Observation
from escapadinha.storage import db
from test_pipeline import ctx  # noqa: F401

T0 = datetime(2026, 10, 1, 9, 0, tzinfo=timezone.utc)
DEC = date(2026, 12, 1)


def offer(route: str, dep: date, price: float, *, found: date, nights: int = 4) -> Observation:
    origin, destination = route.split("-")
    return Observation(source="test", origin=origin, destination=destination,
                       origin_airport=origin, destination_airport=destination,
                       departure_date=dep, return_date=dep + timedelta(days=nights), price=price,
                       currency="EUR", airline="TP", flight_number="1", transfers=0,
                       return_transfers=0, deep_link=None, fetched_at=T0, raw_json="{}",
                       found_date=found)


def run(conn, at: datetime, offers: list[Observation]) -> int:
    """One completed collection run at `at` that returned `offers` (repeats bump last_run_id)."""
    run_id = db.start_run(conn, "test")
    conn.execute("UPDATE fetch_runs SET started_at = ? WHERE id = ?", (db._ts(at), run_id))
    db.insert_observations(conn, run_id, offers)
    db.finish_run(conn, run_id, status="ok", n_requests=1, n_observations=len(offers), error=None)
    return run_id


def baseline_offers(route: str, days: int, price: float, *, before: date) -> list[Observation]:
    """`days` daily lows at `price`, two departure dates a day, found on the days before `before`."""
    return [offer(route, DEC + timedelta(days=i + k), price + 20 * k,
                  found=before - timedelta(days=i + 1))
            for i in range(days) for k in (0, 1)]


@pytest.fixture
def copy(ctx, tmp_path):
    """A database with 12 baseline days for LIS-LON and OPO-PAR, then three runs on 14/10:
    run A finds a 60 € new low on LIS-LON (held) and a 65 € OPO-PAR fare that is cheap but not a
    new low; run B (2 h later) still has them; run C (6 h later) no longer offers the LIS-LON
    trip at 60 €."""
    import escapadinha.pipeline as pipeline
    conn = pipeline.open_db(ctx)
    day = date(2026, 10, 14)
    history = (baseline_offers("LIS-LON", 12, 100, before=day - timedelta(days=3))
               + baseline_offers("OPO-PAR", 12, 100, before=day - timedelta(days=3))
               + [offer("OPO-PAR", DEC + timedelta(days=20), 62, found=day - timedelta(days=8))])
    at = datetime(2026, 10, 10, 9, 0, tzinfo=timezone.utc)
    run(conn, at, history)                                             # run 1: the history
    cheap_lon = offer("LIS-LON", DEC + timedelta(days=10), 60, found=day)
    cheap_par = offer("OPO-PAR", DEC + timedelta(days=11), 65, found=day)
    a = datetime(2026, 10, 14, 9, 0, tzinfo=timezone.utc)
    run(conn, a, history + [cheap_lon, cheap_par])                     # run 2
    run(conn, a + timedelta(hours=2), history + [cheap_lon, cheap_par])  # run 3
    run(conn, a + timedelta(hours=6), history + [cheap_par])           # run 4: 60 € gone
    conn.commit()
    conn.close()
    return backtest.open_copy(ctx.db_path), ctx


def test_the_copy_is_read_only_and_migrated_in_memory(copy):
    conn, ctx = copy
    import hashlib
    assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    # The file is untouched: opening a copy, replaying and migrating leave its bytes as they were.
    before = hashlib.sha256(ctx.db_path.read_bytes()).hexdigest()
    again = backtest.open_copy(ctx.db_path)
    again.execute("UPDATE fetch_runs SET status = 'failed'")           # only the copy changes
    again.commit()
    assert hashlib.sha256(ctx.db_path.read_bytes()).hexdigest() == before
    assert len(backtest.completed_runs(backtest.open_copy(ctx.db_path))) == 4


def test_runs_are_selected_by_id_or_by_the_days_before_the_latest(copy):
    conn, _ = copy
    runs = backtest.completed_runs(conn)
    assert [r.id for r in runs] == [1, 2, 3, 4]
    assert [r.id for r in backtest.select_runs(runs, ids=(2, 3))] == [2, 3]
    # The latest run's day (14/10) is never complete: `days` reaches back from the day before.
    assert backtest.select_runs(runs, days=3) == []
    assert [r.id for r in backtest.select_runs(runs, days=4)] == [1]


def test_replay_includes_one_off_airline_steps_and_ignores_comparison_engines(copy):
    conn, _ = copy
    own = replace(offer("LIS-LON", DEC, 29, found=T0.date()), source="ryanair", destination_airport="STN")
    step = db.start_run(conn, "ryanair", scope="airlines")
    db.insert_observations(conn, step, [own, replace(own, source="kayak", price=19)])
    db.finish_run(conn, step, status="ok", n_requests=1, n_observations=2, error=None)
    last = backtest.completed_runs(conn)[-1]
    assert last.id == 4 and last.airlines == (step,)
    rows = backtest.observations_by_route(conn)["LIS-LON"]
    assert not any(o.source == "kayak" for o in rows)
    assert [o.price for o in backtest.present_at(rows, last) if o.source == "ryanair"] == [29]
    assert backtest.known_at(rows, last)[-1].source == "ryanair"
    failed = db.start_run(conn, "travelpayouts")
    db.finish_run(conn, failed, status="failed", n_requests=1, n_observations=0, error="timeout")
    later = db.start_run(conn, "ryanair", scope="airlines")
    db.finish_run(conn, later, status="ok", n_requests=1, n_observations=0, error=None)
    assert backtest.completed_runs(conn)[-1] == last
    # The cycle still happened: the airline answered and nothing came from the cache (D108).
    lost = backtest.cycles(conn)[-1]
    assert (lost.id, lost.airlines, lost.cache) == (failed, (later,), False)
    again = replace(own, id=900, run_id=step, last_run_id=later)
    cached = replace(own, id=901, source="test", run_id=1, last_run_id=later)
    assert backtest.present_at([again, cached], lost) == [again]
    crashed = db.start_run(conn, "travelpayouts")
    assert crashed not in [c.id for c in backtest.cycles(conn)]


def test_replay_does_not_expire_an_airline_fare_on_another_airports_turn(copy):
    conn, ctx = copy
    route = next(r for r in routes.all_routes(conn, ctx.config.routes) if r.key == "LIS-LON")
    o = replace(offer("LIS-LON", DEC, 40, found=T0.date()), source="ryanair",
                destination_airport="STN", run_id=2, last_run_id=6)
    different = replace(o, destination_airport="LTN", run_id=4, last_run_id=4)
    cycles = [backtest.Run(i, T0 + timedelta(hours=i - 1), (i + 1,)) for i in [1, 3, 5]]
    cfg = DetectorConfig()
    assert backtest.present_at([o, different], cycles[1]) == [different]
    assert backtest.expiry_within(o, [o, different], route, cfg, cycles[0], cycles) == (False, None)
    missed = replace(cycles[-1], at=T0 + timedelta(hours=cfg.max_unchecked_hours), airlines=())
    expired, why = backtest.expiry_within(o, [o, different], route, cfg, cycles[0], [missed])
    assert expired and "sem confirmação" in why


def _silence(conn, at: datetime) -> int:
    """A cycle whose whole cache collection failed."""
    lost = db.start_run(conn, "test")
    conn.execute("UPDATE fetch_runs SET started_at = ? WHERE id = ?", (db._ts(at), lost))
    db.finish_run(conn, lost, status="failed", n_requests=1, n_observations=0, error="timeout")
    return lost


@pytest.mark.parametrize(("back", "again"), [
    ({}, True),                                                 # the same fare, confirmed anew
    ({"airline": "U2", "price": 58}, False),                    # another carrier, D112
    ({"price": 66}, False),                                     # the same flight rose
])
def test_replay_lets_a_fare_return_after_a_silence_only_once(copy, back, again):
    conn, ctx = copy
    cheap = replace(offer("LIS-LON", DEC + timedelta(days=10), 60, found=date(2026, 10, 14)),
                    fetched_at=datetime(2026, 10, 15, tzinfo=timezone.utc))
    start = datetime(2026, 10, 15, 0, 0, tzinfo=timezone.utc)
    seen = run(conn, start, [replace(cheap, flight_number="9")])
    lost = [_silence(conn, start + timedelta(hours=h)) for h in (3, 6)]
    after = [run(conn, start + timedelta(hours=h), [replace(cheap, flight_number="9", **back)])
             for h in (7, 8)]
    watched = [r for r in routes.all_routes(conn, ctx.config.routes) if r.key == "LIS-LON"]
    cycles = backtest.cycles(conn)
    assert set(lost) < {c.id for c in cycles}
    out = backtest.replay(conn, watched, [backtest.RuleSet("test", DetectorConfig(require_new_low=False))],
                          [c for c in cycles if c.id >= seen], all_runs=cycles)[0]
    assert [c.run_id for c in out.candidates] == [seen] + after[:1] * again
    first = out.candidates[0]
    assert first.expired_within_24h and first.expiry == f"run {lost[1]}: sem confirmação da fonte há 6 h"


@pytest.mark.parametrize(("then", "again"), [
    ({"airline": "U2", "price": 58}, True),                     # D109: gone, another carrier
    ({"airline": "U2", "price": 61}, False),
    ({"flight_number": "7"}, False),                            # same carrier and airport
])
def test_replay_lets_another_carrier_replace_a_fare_that_left(copy, then, again):
    conn, ctx = copy
    cheap = replace(offer("LIS-LON", DEC + timedelta(days=10), 60, found=date(2026, 10, 14)),
                    fetched_at=datetime(2026, 10, 15, tzinfo=timezone.utc))
    start = datetime(2026, 10, 15, 0, 0, tzinfo=timezone.utc)
    seen = run(conn, start, [replace(cheap, flight_number="9")])
    after = run(conn, start + timedelta(hours=1), [replace(cheap, flight_number="9") if not then
                                                   else replace(cheap, **{"flight_number": "9", **then})])
    watched = [r for r in routes.all_routes(conn, ctx.config.routes) if r.key == "LIS-LON"]
    cycles = backtest.cycles(conn)
    out = backtest.replay(conn, watched, [backtest.RuleSet("test", DetectorConfig(require_new_low=False))],
                          [c for c in cycles if c.id >= seen], all_runs=cycles)[0]
    assert [c.run_id for c in out.candidates] == [seen] + [after] * again


def test_replay_keeps_an_airline_fare_that_every_step_confirms(copy):
    """The copy keeps a row's first and last sighting only. A deal's month is asked in every
    cycle, so the steps between the two are confirmations, not a silence."""
    conn, ctx = copy
    start = datetime(2026, 10, 15, 0, 0, tzinfo=timezone.utc)
    own = replace(offer("LIS-LON", DEC + timedelta(days=10), 40, found=date(2026, 10, 14)),
                  source="ryanair", airline="FR", destination_airport="STN")
    cycles_seen = []
    for n in range(21):                                                 # ten hours
        at = start + timedelta(minutes=30 * n)
        cycles_seen.append(run(conn, at, []))
        step = db.start_run(conn, "ryanair", scope="airlines")
        db.insert_observations(conn, step, [replace(own, fetched_at=at)])
        db.finish_run(conn, step, status="ok", n_requests=1, n_observations=1, error=None)
    watched = [r for r in routes.all_routes(conn, ctx.config.routes) if r.key == "LIS-LON"]
    cycles = backtest.cycles(conn)
    out = backtest.replay(conn, watched, [backtest.RuleSet("test", DetectorConfig(require_new_low=False))],
                          [c for c in cycles if c.id >= cycles_seen[0]], all_runs=cycles)[0]
    assert [(c.run_id, c.expired_within_24h) for c in out.candidates] == [(cycles_seen[0], False)]


@pytest.mark.parametrize(("months_ahead", "back", "again"), [
    (3, {"airline": "U2", "price": 58}, True),                  # December was asked: it left, D109
    (3, {}, False),                                             # the same flights
    (2, {"airline": "U2", "price": 58}, False),                 # a far month: nobody asked, D112
])
def test_replay_reads_an_empty_near_month_as_an_answer(copy, months_ahead, back, again):
    conn, ctx = copy
    cheap = replace(offer("LIS-LON", DEC + timedelta(days=10), 60, found=date(2026, 10, 14)),
                    fetched_at=datetime(2026, 10, 15, tzinfo=timezone.utc), flight_number="9")
    start = datetime(2026, 10, 15, 0, 0, tzinfo=timezone.utc)
    seen = run(conn, start, [cheap])
    empty = [run(conn, start + timedelta(hours=h), []) for h in (1, 6)]
    after = run(conn, start + timedelta(hours=7), [replace(cheap, found_date=start.date(), **back)])
    watched = [r for r in routes.all_routes(conn, ctx.config.routes) if r.key == "LIS-LON"]
    cycles = backtest.cycles(conn, months_ahead=months_ahead)
    out = backtest.replay(conn, watched, [backtest.RuleSet("test", DetectorConfig(require_new_low=False))],
                          [c for c in cycles if c.id >= seen], all_runs=cycles)[0]
    assert [c.run_id for c in out.candidates] == [seen] + [after] * again
    left = empty[0] if months_ahead == 3 else empty[1]
    assert out.candidates[0].expiry.startswith(f"run {left}: ")
    # A collection that lost requests says nothing about a month without rows.
    conn.execute("UPDATE fetch_runs SET status = 'partial' WHERE id = ?", (empty[0],))
    assert next(c for c in backtest.cycles(conn, months_ahead=3) if c.id == empty[0]).answered_before is None


def test_replay_recomputes_today_for_a_late_arrival_in_the_reference_period(copy):
    conn, ctx = copy
    route = next(r for r in routes.all_routes(conn, ctx.config.routes) if r.key == "LIS-LON")
    cfg = DetectorConfig()
    before = T0.date() - timedelta(days=cfg.max_offer_age_days)
    rows = baseline_offers(route.key, 2, 100, before=before)
    cache = backtest._BaselineCache()
    assert cache.at(rows, route, cfg, T0)[(2026, 12)].sample_size == 2
    for off in [0, 1]:
        rows.append(offer(route.key, DEC + timedelta(days=off), 39, found=before - timedelta(days=5)))
    assert cache.at(rows, route, cfg, T0)[(2026, 12)].sample_size == 3


def replay(copy, cfg: DetectorConfig, runs=(2, 3, 4)):
    conn, ctx = copy
    watched = routes.all_routes(conn, ctx.config.routes)
    all_runs = backtest.completed_runs(conn)
    chosen = backtest.select_runs(all_runs, ids=(runs[0], runs[-1]))
    return backtest.replay(conn, watched, [backtest.RuleSet("test", cfg)], chosen,
                           all_runs=all_runs)[0]


def test_replay_flags_each_candidate_once_and_judges_its_next_24_hours(copy):
    lax = DetectorConfig(require_new_low=False)
    out = replay(copy, lax)
    assert [(c.run_id, c.route, c.price) for c in out.candidates] == [
        (2, "LIS-LON", 60.0), (2, "OPO-PAR", 65.0)]                  # never flagged twice
    lon, par = out.candidates
    assert (lon.days, lon.typical_low, lon.confidence, lon.new_low) == (12, 100, "medium", True)
    assert lon.discount == pytest.approx(0.4)
    # Run 4 (6 h later) offers the trip only at the baseline's 100 €: the recheck expires it.
    assert lon.expired_within_24h is True and lon.expiry == "run 4: o preço subiu para 100 €"
    assert par.new_low is False                                        # 62 € was seen before
    assert par.expired_within_24h is False and par.expiry is None
    s = out.summary()
    assert (s["candidates"], s["routes"], s["expired_24h"], s["judged"]) == (2, 2, 1, 2)
    assert (s["new_lows"], s["new_low_known"], s["days"]) == (1, 2, 1)
    assert s["confidence"] == {"medium": 2}
    assert s["low_prices_per_run"] == pytest.approx((2 + 2 + 1) / 3)
    assert s["distinct_low_prices"] == 2 and out.summary("europe")["candidates"] == 2
    # Hindsight: against everything stored, without the candidate's own found day, both hold.
    assert (lon.typical_low_today, lon.holds_today) == (100, True)
    assert par.holds_today is True and par.discount_today == pytest.approx(0.35)


def test_the_new_low_rule_drops_the_cheap_day_that_was_seen_cheaper_before(copy):
    out = replay(copy, DetectorConfig(require_new_low=True))
    assert [(c.route, c.new_low) for c in out.candidates] == [("LIS-LON", True)]
    nothing = replay(copy, DetectorConfig(), runs=(4, 4))               # 60 € gone, 65 € taken? no:
    assert nothing.candidates == [] or all(c.route == "OPO-PAR" for c in nothing.candidates)


def test_a_run_with_no_later_run_within_24_hours_is_not_judged(copy):
    out = replay(copy, DetectorConfig(require_new_low=False), runs=(4, 4))
    [par] = out.candidates
    assert (par.route, par.expired_within_24h, par.expiry) == ("OPO-PAR", None, None)
    assert out.summary()["judged"] == 0


def test_rule_set_presets_and_the_report(copy):
    base = DetectorConfig()
    names = [rs.name for rs in backtest.rule_sets(base, "data-reliability")]
    assert names[:2] == ["before (D3/D24)", "min 7 days"] and len(names) == 5
    d44 = backtest.rule_sets(base, "d44")
    assert [rs.name for rs in d44][-2:] == ["D44 (configured)", "D44, high confidence for low prices"]
    assert d44[-2].cfg == base
    before = backtest.rule_sets(base, "data-reliability")[0].cfg
    assert (before.min_dates_per_day, before.min_baseline_days, before.require_new_low) == (1, 4, False)
    with pytest.raises(ValueError):
        backtest.rule_sets(base, "nope")
    out = replay(copy, DetectorConfig(require_new_low=False))
    text = backtest.markdown([out], candidates=True)
    assert "| test | 2 (2) | 2.00 | 1/2 (50%) | 2/2 (100%) | 1/2 (50%) | medium 2 |" in text
    assert "| test | europe | 2 |" in text
    assert "| 2 (14/10 09:00) | LIS-LON | 11/12–15/12 | 60 € | 100 € (12 d, CV 0.00) | 40% | medium | yes | expired: run 4:" in text
    data = backtest.to_json([out])
    assert data["rule_sets"][0]["summary"]["candidates"] == 2
    assert data["rule_sets"][0]["candidates"][0]["departure_date"] == "2026-12-11"
    assert backtest.markdown([]) == "No runs to replay.\n"


def test_the_stays_preset_replays_the_detector_under_each_routes_own_nights_range(copy):
    """D52: the same detector, the kinds' ranges against the config's per-destination ranges.
    London capped at 3 nights loses the 4-night 60 € candidate; OPO-PAR keeps its."""
    conn, ctx = copy
    from test_routes import configure
    ctx = configure(ctx, overrides={"LON": {"max_nights": 3}})
    watched = routes.all_routes(conn, ctx.config.routes)
    sets = backtest.rule_sets(DetectorConfig(require_new_low=False), "stays",
                              routes_cfg=ctx.config.routes, watched=watched)
    assert [rs.name for rs in sets] == ["kinds only", "destination stays (D52)"]
    assert sets[1].note == "config overrides: 2 of 10 routes differ"          # LIS-LON, OPO-LON
    assert sets[0].rules["LIS-LON"].max_nights == 10 and sets[1].rules["LIS-LON"].max_nights == 3
    assert sets[1].for_route(watched[0]).rules.max_nights == 3 and watched[0].key == "LIS-LON"
    with pytest.raises(ValueError):
        backtest.rule_sets(DetectorConfig(), "stays")
    runs = backtest.select_runs(backtest.completed_runs(conn), ids=(2, 4))
    kinds, stays = backtest.replay(conn, watched, sets, runs)
    assert {c.route for c in kinds.candidates} == {"LIS-LON", "OPO-PAR"}
    assert {c.route for c in stays.candidates} == {"OPO-PAR"}
    assert kinds.summary()["nights_median"] == 4 and kinds.summary()["nights_max"] == 4
    text = backtest.markdown([kinds, stays])
    assert "| Nights (median, max) |" in text
    assert "| kinds only (the kind's nights range on every route) | 2 (2) |" in text
    assert text.count("| 4, 4 |") == 2          # both sets' candidates are 4-night trips
    assert "| destination stays (D52) (config overrides: 2 of 10 routes differ) | 1 (1) |" in text


def test_the_state_of_every_route_month(copy):
    conn, ctx = copy
    watched = routes.all_routes(conn, ctx.config.routes)
    data = backtest.state(conn, watched, DetectorConfig())
    months = {(m["route"], m["month"]): m for m in data["route_months"]}
    lon = months[("LIS-LON", "2026-12")]
    assert (lon["days"], lon["median"], lon["mature"], lon["mature_promo"]) == (12, 100, True, True)
    assert lon["confidence"] == "medium" and lon["days_without_lead_filter"] == 12
    text = backtest.state_markdown(data, DetectorConfig())
    assert "| >= 10 days | 2 | 2 |" in text and "| LIS-LON | 2026-12 | 12 (12) | 100 € | 0.00 |" in text


def test_the_script_runs_on_a_copy(copy, capsys):
    import importlib.util
    from pathlib import Path
    conn, ctx = copy
    spec = importlib.util.spec_from_file_location(
        "backtest_detector", Path(__file__).parent.parent / "scripts" / "backtest_detector.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.REPO = ctx.root                                              # the test's config.yaml
    assert module.main([str(ctx.db_path), "--runs", "2-4", "--preset", "d44", "--state"]) == 0
    out = capsys.readouterr().out
    assert "| D44 (configured) (new low + lead time, as config.yaml) | 1 (1) |" in out
    assert "Route-months at" in out
    assert module.main([str(ctx.db_path), "--runs", "9-9"]) == 1
    assert module.main([str(ctx.db_path), "--runs", "2-4", "--preset", "stays"]) == 0
    assert "| kinds only (the kind's nights range on every route) |" in capsys.readouterr().out
