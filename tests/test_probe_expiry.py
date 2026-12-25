"""The probe may take a cache promotion down, never put one up (D65): the pure rule
(`recheck.probe_contradiction`), its config, and its wiring (`pipeline.run_probe_expiry`, the
`detect` step, the export's traceability guard, the posting queue)."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import get_args

import pytest
import respx
import yaml
from pydantic import ValidationError
from typer.testing import CliRunner

from escapadinha import cli, i18n_pt, pipeline, probe, run_path, site_data
from escapadinha.config import AppConfig, ProbeEngine, ProbeExpiryConfig
from escapadinha.models import Observation
from escapadinha.recheck import CACHE_SOURCES, probe_contradiction
from escapadinha.storage import db
from test_pipeline import REPO, ctx, mock_api, mock_links, seed_history, set_publishers  # noqa: F401

UTC = timezone.utc
NOW = datetime(2026, 11, 11, 15, 0, tzinfo=UTC)
H = timedelta(hours=1)
CFG = ProbeExpiryConfig()
GF, KAYAK = "google_flights", "kayak"
DEP, RET = date(2026, 12, 3), date(2026, 12, 6)


def trip_obs(source: str, price: float, at: datetime, *, oid: int = 0, airport: str | None = "BVA",
             last: datetime | None = None, seller: str | None = None,
             found_at: datetime | None = None, found_date: date | None = None,
             transfers: int | None = 0, return_transfers: int | None = 0) -> Observation:
    """OPO-PAR 03–06/12 at `source` (test data only)."""
    return Observation(source=source, origin="OPO", destination="PAR", origin_airport="OPO",
                       destination_airport=airport, departure_date=DEP, return_date=RET,
                       price=float(price), currency="EUR", airline="FR", flight_number=None,
                       transfers=transfers, return_transfers=return_transfers, deep_link=None,
                       fetched_at=at,
                       last_seen_at=last or at, id=oid, gate=seller, found_at=found_at,
                       found_date=found_date)


def cache_deal(price: float = 50, *, source: str = "travelpayouts", airport: str | None = "BVA",
               found_at: datetime | None = NOW - 10 * H, found_date: date | None = None,
               fetched: datetime = NOW - 10 * H, **kw) -> Observation:
    """A cache deal first fetched at `fetched` (10 h before NOW)."""
    return trip_obs(source, price, fetched, oid=1, airport=airport, found_at=found_at,
                    found_date=found_date, **kw)


def both(price_gf: float, price_kayak: float, at: datetime, **kw) -> list[Observation]:
    return [trip_obs(GF, price_gf, at, oid=101, **kw), trip_obs(KAYAK, price_kayak, at, oid=102, **kw)]


# --- the pure rule ----------------------------------------------------------------------------

def test_both_engines_well_above_the_cache_price_contradict_it():
    hit = probe_contradiction(cache_deal(50), both(62, 57, NOW - 2 * H), CFG, NOW)
    assert [(x.engine, x.observation_id, x.price, x.at) for x in hit.searches] == [
        (GF, 101, 62, NOW - 2 * H), (KAYAK, 102, 57, NOW - 2 * H)]
    assert hit.at == NOW - 2 * H
    # 13:00 UTC on 11/11 is 13:00 in Lisbon (winter time); no euro amount in the reason.
    assert hit.reason == ("o Google Flights e o Kayak mostraram esta viagem bem mais cara "
                          "(pesquisa de 11/11 às 13:00)")
    assert "€" not in hit.reason


def test_the_cheapest_option_of_a_search_decides_not_its_newest_row():
    """A search lists sellers: its price is the cheapest of them, whichever row came last."""
    readings = [trip_obs(GF, 54, NOW - 2 * H, oid=101, seller="Ryanair"),
                trip_obs(GF, 70, NOW - 2 * H, oid=103, seller="eDreams"),    # newest row, dearer
                trip_obs(KAYAK, 60, NOW - 2 * H, oid=102)]
    assert probe_contradiction(cache_deal(50), readings, CFG, NOW) is None   # 54: +8 %, +4 €


def test_a_row_seen_again_is_a_second_search_at_its_last_sighting():
    """The dedup keeps one row for the same price seen again the same day; its last sighting is
    the repeat's search time, so the newest search is that one."""
    old = NOW - 20 * H
    readings = [trip_obs(GF, 60, old, oid=101, last=NOW - H),
                trip_obs(KAYAK, 60, old, oid=102, last=NOW - H)]
    hit = probe_contradiction(cache_deal(50, found_at=NOW - 30 * H), readings, CFG, NOW)
    assert [x.at for x in hit.searches] == [NOW - H, NOW - H]


def test_the_newest_search_decides_an_older_dearer_one_does_not():
    readings = both(70, 70, NOW - 6 * H) + [trip_obs(GF, 52, NOW - H, oid=103)]
    assert probe_contradiction(cache_deal(50), readings, CFG, NOW) is None


@pytest.mark.parametrize("deal, readings", [
    pytest.param(cache_deal(50), [], id="no reading"),
    pytest.param(cache_deal(50), [trip_obs(GF, 70, NOW - H, oid=101)], id="one engine only"),
    pytest.param(cache_deal(50), [trip_obs(GF, 70, NOW - H, oid=101),
                                  trip_obs(KAYAK, 70, NOW - 13 * H, oid=102)], id="one engine too old"),
    pytest.param(cache_deal(50, found_at=NOW - H), both(70, 70, NOW - 2 * H),
                 id="searched before the price was found"),
    pytest.param(cache_deal(50, found_at=None, found_date=NOW.date()),
                 both(70, 70, NOW - 10 * H - timedelta(minutes=1)),
                 id="searched before the first fetch (no exact found time)"),
    pytest.param(cache_deal(50), both(70, 70, NOW - H, airport="CDG"), id="another airport"),
    pytest.param(cache_deal(50, airport=None), both(70, 70, NOW - H, airport=None),
                 id="the deal's airport unknown"),
    pytest.param(cache_deal(50), both(54.9, 70, NOW - H), id="one engine below the % margin"),
    pytest.param(cache_deal(30), both(34, 40, NOW - H), id="one engine below the euro floor"),
    pytest.param(cache_deal(50, source="ryanair"), both(70, 70, NOW - H), id="an airline source"),
    pytest.param(cache_deal(50, source=GF), both(70, 70, NOW - H), id="a comparison source"),
    pytest.param(cache_deal(50), both(70, 70, NOW + H), id="a search after now"),
    pytest.param(cache_deal(50, transfers=1), both(70, 70, NOW - H), id="a deal with a stop"),
    pytest.param(cache_deal(50, return_transfers=1), both(70, 70, NOW - H),
                 id="a deal with a stop on the way back"),
    pytest.param(cache_deal(50, transfers=None), both(70, 70, NOW - H), id="stops unknown"),
])
def test_the_rule_never_fires_without_fresh_dearer_searches_of_every_engine(deal, readings):
    assert probe_contradiction(deal, readings, CFG, NOW) is None


def test_the_margins_are_inclusive():
    assert probe_contradiction(cache_deal(50), both(55, 55, NOW - H), CFG, NOW) is not None  # 10 %, 5 €
    assert probe_contradiction(cache_deal(50, found_at=NOW - 20 * H), both(70, 70, NOW - 12 * H),
                               CFG, NOW) is not None                    # exactly 12 h old


def test_without_an_exact_found_time_the_first_fetch_is_when_the_price_was_found():
    """A deal detected this run has no `found_at` yet (the enrichment runs after `detect`): its
    found day starts at 00:00 UTC, but the cache's price may have appeared at 14:00. A 06:00
    search must not contradict it; the first fetch is never earlier than the real find."""
    new = cache_deal(50, found_at=None, found_date=NOW.date(), fetched=NOW - H)      # 14:00
    assert probe_contradiction(new, both(60, 60, NOW - 9 * H), CFG, NOW) is None     # 06:00
    later = probe_contradiction(new, both(60, 60, NOW - H + timedelta(minutes=5)), CFG, NOW)
    assert later is not None
    # An exact found time is kept, even when earlier than the first fetch.
    found = cache_deal(50, found_at=NOW - 12 * H, found_date=NOW.date(), fetched=NOW - H)
    assert probe_contradiction(found, both(60, 60, NOW - 9 * H), CFG, NOW) is not None


def test_a_cheaper_option_at_another_airport_neither_hides_nor_stands_in():
    """The airport is filtered before each search's cheapest option is taken."""
    at = NOW - 2 * H
    readings = [trip_obs(GF, 40, at, oid=103, airport="CDG"),
                trip_obs(GF, 62, at, oid=101), trip_obs(KAYAK, 60, at, oid=102)]
    hit = probe_contradiction(cache_deal(50), readings, CFG, NOW)
    assert [(x.engine, x.observation_id) for x in hit.searches] == [(GF, 101), (KAYAK, 102)]


def test_disabled_or_a_single_engine_by_config():
    readings = [trip_obs(GF, 70, NOW - H, oid=101)]
    assert probe_contradiction(cache_deal(50), both(70, 70, NOW - H),
                               ProbeExpiryConfig(enabled=False), NOW) is None
    hit = probe_contradiction(cache_deal(50), readings, ProbeExpiryConfig(engines=[GF]), NOW)
    assert hit.reason.startswith("o Google Flights mostrou esta viagem bem mais cara")


def test_the_cache_is_the_only_source_the_probe_may_contradict():
    assert CACHE_SOURCES == {"travelpayouts"}
    assert not CACHE_SOURCES & (pipeline.COMPARISON_SOURCES | {"ryanair"})


def test_the_reason_names_the_engines_and_the_lisbon_search_time():
    summer = datetime(2026, 7, 1, 13, 39, tzinfo=UTC)          # 14:39 in Lisbon
    assert i18n_pt.probe_contradiction(["Google Flights", "Kayak"], summer) == (
        "o Google Flights e o Kayak mostraram esta viagem bem mais cara (pesquisa de 01/07 às 14:39)")
    assert i18n_pt.probe_contradiction(["Kayak"], summer) == (
        "o Kayak mostrou esta viagem bem mais cara (pesquisa de 01/07 às 14:39)")


# --- config -------------------------------------------------------------------------------

def test_the_config_block_and_its_validation():
    config = yaml.safe_load((REPO / "config.yaml").read_text("utf-8"))
    cfg = AppConfig.model_validate(config).detector.probe_expiry
    assert (cfg.enabled, cfg.min_rise_pct, cfg.min_rise_eur, cfg.max_age_hours, cfg.engines) == (
        True, 0.10, 10, 12, [KAYAK])
    assert set(get_args(ProbeEngine)) == probe.SOURCES       # every engine name is a probe source
    for bad in ({"engines": []}, {"engines": [GF, GF]}, {"engines": ["skyscanner"]},
                {"min_rise_pct": 0}, {"min_rise_eur": -1}, {"max_age_hours": 0}):
        with pytest.raises(ValidationError):
            ProbeExpiryConfig(**bad)


# --- the pipeline -------------------------------------------------------------------------

def store(conn, source: str, rows: list[Observation], scope: str = "full") -> list[int]:
    """`rows` stored under one run row of `source`; their ids, in order."""
    run_id = db.start_run(conn, source, scope=scope)
    db.insert_observations(conn, run_id, rows)
    db.finish_run(conn, run_id, status="ok", n_requests=0, n_observations=len(rows), error=None)
    return [conn.execute("SELECT id FROM price_observations WHERE dedup_key = ?",
                         (r.dedup_key,)).fetchone()[0] for r in rows]


def on_trip(o: Observation, source: str, price: float, at: datetime, **kw) -> Observation:
    """Another source's offer of `o`'s trip, seen and found at `at` (test data only)."""
    return Observation(**{
        "source": source, "origin": o.origin, "destination": o.destination,
        "origin_airport": o.origin, "destination_airport": o.destination_airport,
        "departure_date": o.departure_date, "return_date": o.return_date, "price": float(price),
        "currency": "EUR", "airline": o.airline, "flight_number": None, "transfers": 0,
        "return_transfers": 0, "deep_link": None, "fetched_at": at, "found_date": at.date(),
        "found_at": at, **kw})


def probe_rows(conn, o: Observation, prices: dict[str, float], at: datetime) -> list[int]:
    """Each engine's search of `o`'s trip at `at`, as `run_probe_import` stores them."""
    return store(conn, "probe", [on_trip(o, engine, price, at) for engine, price in prices.items()],
                 scope="probe")


def deal_on(conn, observation_id: int, status: str) -> int:
    deal_id = db.insert_deal(conn, observation_id=observation_id, rule="median",
                             baseline_median=100, sample_size=25, discount_pct=0.4, threshold=0.3)
    db.set_deal_status(conn, deal_id, status)
    return deal_id


def detected_deal(ctx, conn) -> tuple[int, Observation]:
    """The 58 € LIS-LON cache offer (LGW, 06–09/11, found yesterday) detected as a promotion."""
    seed_history(conn, days=25, price=100)
    mock_api()
    pipeline.run_collect(ctx, conn)
    _, results = pipeline.run_detect(ctx, conn)
    [deal_id] = {r.route: r for r in results}["LIS-LON"].deal_ids
    return deal_id, db.get_deal(conn, deal_id)[1]


@respx.mock
def test_run_probe_expiry_takes_down_approved_and_waiting_cache_deals_only(ctx):
    conn = pipeline.open_db(ctx)
    approved, obs = detected_deal(ctx, conn)
    db.record_review(conn, approved, status="approved", note=None)     # on the site
    promotion = db.get_deal(conn, approved)[0].promotion_id
    at = db.utcnow()                                   # the probe searched after the first fetch
    now = at + 2 * H
    # Another cache offer of the trip (another carrier) awaiting review, and the airline's own
    # fare of it (D47), both at prices the probe contradicts as much.
    [cache_id] = store(conn, "travelpayouts", [
        on_trip(obs, "travelpayouts", 60, at - 5 * H, airline="TP", deep_link="https://x/tp")])
    [airline_id] = store(conn, "ryanair", [
        on_trip(obs, "ryanair", 58, at - 5 * H, flight_number="FR1",
                deep_link="https://www.ryanair.com/x")])
    waiting = deal_on(conn, cache_id, "rendered")
    airline = deal_on(conn, airline_id, "rendered")
    probe_rows(conn, obs, {GF: 75, KAYAK: 72}, at)
    before = run_path.fingerprint(ctx, conn, now)

    expired = pipeline.run_probe_expiry(ctx, conn, now)

    assert sorted(d.id for d, _, _ in expired) == sorted([approved, waiting])
    for deal_id in (approved, waiting):
        d = db.get_deal(conn, deal_id)[0]
        assert (d.status, d.expired_kind, d.expired_at) == ("expired", "contradicted", now)
        assert d.expired_reason.startswith("o Kayak mostrou esta viagem")
    assert db.get_deal(conn, airline)[0].status == "rendered"   # the seller's own price stands
    closed = db.get_promotion(conn, promotion)
    assert closed.closed_at == now and closed.closed_reason.startswith("a data expirou: o Kayak")
    after = run_path.fingerprint(ctx, conn, now)
    assert before["promotions"] != after["promotions"] and before["site_data"] != after["site_data"]
    assert pipeline.run_probe_expiry(ctx, conn, now) == []      # an expiry is final


@respx.mock
def test_run_probe_expiry_needs_kayak_the_margin_and_the_config(ctx):
    conn = pipeline.open_db(ctx)
    deal_id, obs = detected_deal(ctx, conn)
    at = db.utcnow()
    now = at + H
    probe_rows(conn, obs, {GF: 75}, at)                         # Kayak paused: no row of it
    assert pipeline.run_probe_expiry(ctx, conn, now) == []
    probe_rows(conn, obs, {KAYAK: 67}, at)                      # 9 € above: within Kayak's own error (D83)
    assert pipeline.run_probe_expiry(ctx, conn, now) == []
    probe_rows(conn, obs, {KAYAK: 72}, at + H / 2)
    ctx.config.detector.probe_expiry.enabled = False
    assert pipeline.run_probe_expiry(ctx, conn, now) == []
    ctx.config.detector.probe_expiry.enabled = True
    [(d, _, reason)] = pipeline.run_probe_expiry(ctx, conn, now)
    assert d.id == deal_id and d.status == "expired"


@respx.mock
def test_a_deal_detected_this_run_is_judged_from_its_first_fetch_not_its_found_day(ctx):
    """The cache's offer has only a found day (yesterday) and no `found_at` until the
    enrichment, which runs after `detect`: searches from before the pipeline first saw the
    price cannot contradict it."""
    conn = pipeline.open_db(ctx)
    deal_id, obs = detected_deal(ctx, conn)
    assert obs.found_at is None and obs.found_date < obs.fetched_at.date()
    probe_rows(conn, obs, {GF: 75, KAYAK: 72}, obs.fetched_at - 2 * H)
    assert pipeline.run_probe_expiry(ctx, conn, obs.fetched_at + H) == []
    assert db.get_deal(conn, deal_id)[0].status == "new"


@respx.mock
def test_the_detect_step_expires_a_deal_it_just_detected_when_the_probe_contradicts_it(ctx, monkeypatch):
    """`detect` runs the rule after the re-evaluation, before the full path's automatic
    approval: a new deal the probe already saw dearer never reaches the site."""
    conn = pipeline.open_db(ctx)
    seed_history(conn, days=25, price=100)
    mock_api()
    pipeline.run_collect(ctx, conn)
    offer = next(o for o in db.observations_seen_since(conn, db.latest_completed_run_id(conn))
                 if o.route_key == "LIS-LON" and o.price == 58)
    probe_rows(conn, offer, {GF: 80, KAYAK: 74}, db.utcnow())     # after the first fetch
    conn.close()
    monkeypatch.setenv("ESCAPADINHA_HOME", str(ctx.root))
    out = CliRunner().invoke(cli.app, ["detect"], catch_exceptions=False).output
    conn = pipeline.open_db(ctx)
    [(deal, obs)] = db.deals_with_status(conn, *db.OPEN_STATUSES, "expired")
    assert obs.id == offer.id and (deal.status, deal.expired_kind) == ("expired", "contradicted")
    assert f"deal {deal.id} LIS-LON" in out and "desmentida pela sonda" in out


@respx.mock
def test_a_failing_probe_rule_never_fails_the_detect_step(ctx, monkeypatch):
    """Like every probe step (D48), the rule's failure is a red line and the run goes on."""
    conn = pipeline.open_db(ctx)
    seed_history(conn, days=25, price=100)
    mock_api()
    pipeline.run_collect(ctx, conn)
    conn.close()

    def boom(*args, **kwargs):
        raise RuntimeError("boom")
    monkeypatch.setattr(pipeline, "probe_contradiction", boom)
    monkeypatch.setenv("ESCAPADINHA_HOME", str(ctx.root))
    result = CliRunner().invoke(cli.app, ["detect"], catch_exceptions=False)
    assert result.exit_code == 0
    assert "Probe expiry: failed (RuntimeError: boom)" in result.output
    conn = pipeline.open_db(ctx)
    [(deal, _)] = db.deals_with_status(conn, *db.OPEN_STATUSES, "expired")
    assert deal.status == "new"                         # detection itself went through


def test_an_exported_contradicted_promotion_passes_the_traceability_guard(ctx, tmp_path):
    from test_site_data import read, untraced_prices
    from test_traceability import build_scenario, prices_in
    with respx.mock:
        mock_links()
        conn = pipeline.open_db(ctx)
        s = build_scenario(ctx, conn)
        obs = db.get_deal(conn, s.live_deal)[1]
        probe_rows(conn, obs, {GF: 75, KAYAK: 70}, db.utcnow())
        [(d, _, reason)] = pipeline.run_probe_expiry(ctx, conn, db.utcnow() + H)
        assert d.id == s.live_deal and prices_in(reason) == []
        out = tmp_path / "site-data"
        site_data.export_site_data(ctx, conn, out)
    promo = next(p for p in read(out, "promotions.json")["promotions"] if p["id"] == s.live_deal)
    assert not promo["live"] and promo["booking_link"] is None
    assert promo["expired"]["reason"] == reason
    assert promo["also_seen"] == []          # the comparison is a live page's only
    assert untraced_prices(ctx, conn, out) == []


@respx.mock
def test_a_queued_post_of_a_contradicted_promotion_is_cancelled(ctx):
    from test_posting import APPLIED, approved, publish
    set_publishers(ctx, instagram="dry-run", telegram="dry-run")
    conn = pipeline.open_db(ctx)
    deal_id = approved(ctx, conn)
    obs = db.get_deal(conn, deal_id)[1]
    probe_rows(conn, obs, {GF: 75, KAYAK: 72}, APPLIED - H)
    [(_, _, reason)] = pipeline.run_probe_expiry(ctx, conn, APPLIED)
    done, _ = publish(ctx, conn, APPLIED)
    assert sorted(done) == [(deal_id, "instagram", "cancelled"), (deal_id, "telegram", "cancelled")]
    assert {p.reason for p in db.posts(conn)} == {f"A promoção expirou: a data expirou: {reason}."}
