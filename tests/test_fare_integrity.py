"""Cross-run fare provenance and failed vs. empty answers, using only fake providers."""

import re
from dataclasses import replace
from datetime import date, timedelta

import httpx
import pytest
import respx

from escapadinha import auto_review, backtest, detector, pipeline
from escapadinha.collector import answers, hotlist, ryanair, travelpayouts
from escapadinha.storage import db
from project import set_review
from test_airlines import TRIP, airline_answer, cache_offer, mock_ryanair, payload
from test_auto_review import CFG, NOW, deal, offer
from test_daily_pass import offer as one_month
from test_pipeline import EMPTY, FIXTURE, mock_api, november_lis_lon, seed_history
from test_review import price_api, rendered_deal
from test_ryanair import GROUP, landing_at, pair


@pytest.mark.parametrize("changed", [
    {"origin_airport": None}, {"destination_airport": "STN"},
    {"transfers": 1}, {"return_transfers": None}, {"currency": "USD"}, {"price": 58.001},
])
def test_legacy_offer_key_must_not_renew_a_different_trip(project, changed):
    conn = pipeline.open_db(project)
    original = offer()
    variant = offer(**changed)
    assert variant.dedup_key == original.dedup_key
    first = db.start_run(conn, original.source)
    assert db.insert_observations(conn, first, [original]) == db.Stored(1, 0)
    second = db.start_run(conn, original.source)
    assert db.insert_observations(conn, second, [variant, variant]) == db.Stored(1, 1)
    third = db.start_run(conn, original.source)
    repeated = replace(variant, price=float(variant.price), currency=variant.currency.lower())
    assert db.insert_observations(conn, third, [repeated]) == db.Stored(0, 1)
    rows = conn.execute("SELECT run_id, last_run_id, seen_count FROM price_observations ORDER BY id")
    assert [tuple(r) for r in rows] == [(first, first, 1), (second, third, 2)]


@respx.mock
def test_month_failure_is_not_an_empty_answer_or_a_confirmation(project):
    conn = pipeline.open_db(project)
    deal_id = rendered_deal(project, conn)
    db.set_deal_status(conn, deal_id, "approved")
    _, original = db.get_deal(conn, deal_id)
    month = original.departure_date.strftime("%Y-%m")

    def reply(request):
        params = request.url.params
        if params["departure_at"] == month:
            return httpx.Response(200, json={"success": False, "error": "try again"})
        return httpx.Response(200, json=one_month(params))

    respx.get(travelpayouts.API_URL).mock(side_effect=reply)
    run = pipeline.run_collect(project, conn)
    assert run.status == "partial"
    assert pipeline.run_recheck(project, conn) == []
    assert db.get_deal(conn, deal_id)[0].last_checked_at is None
    assert original.id not in {o.id for o in pipeline.latest_offers(project, conn, NOW)[1]}

    def shown(hours):
        return {o.id for o in pipeline.latest_offers(project, conn, NOW + timedelta(hours=hours),
                                                     recover_failed=True)[1]}

    assert original.id in shown(1) and original.id not in shown(7)
    [(closed, _, result)] = pipeline.run_recheck(project, conn, now=db.utcnow() + timedelta(hours=6))
    assert closed.status == "expired" and "sem confirmação" in result.reason
    assert result.kind == "rules" and result.latest_price is None
    assert closed.last_checked_at is None


@respx.mock
def test_a_near_total_failure_does_not_consume_the_day_pass(project):
    conn = pipeline.open_db(project)

    def reply(request):
        p = request.url.params
        good = p["destination"] == "LON" and p["origin"] == "LIS" and p["departure_at"] == "2026-11"
        return httpx.Response(200, json=EMPTY if good else {"success": False})

    respx.get(travelpayouts.API_URL).mock(side_effect=reply)
    run = pipeline.run_collect(project, conn)
    assert run.status == "partial" and run.plan.daily
    assert not db.get_meta_json(conn, pipeline.DAILY_PASS)
    respx.get(travelpayouts.API_URL).mock(return_value=httpx.Response(200, json=EMPTY))
    assert pipeline.run_collect(project, conn).plan.daily
    assert db.get_meta_json(conn, pipeline.DAILY_PASS)["run"] > run.run_id


@respx.mock
def test_a_successful_empty_airline_answer_invalidates_previous_airport_month(project):
    conn = pipeline.open_db(project)
    cache_offer(conn, 110)
    mock_ryanair()
    previous = pipeline.run_airlines(project, conn)
    assert previous.n_observations == 1
    assert any(o.source == "ryanair" for o in pipeline.latest_offers(project, conn, NOW)[1])
    respx.get(ryanair.API_URL).mock(return_value=httpx.Response(200, json=payload()))
    new = pipeline.run_airlines(project, conn)
    assert answers.read(conn, "ryanair")["latest"]["LIS-STN/2026-11"] == new.run_id
    assert not any(o.source == "ryanair" for o in pipeline.latest_offers(project, conn, NOW)[1])


@respx.mock
@pytest.mark.parametrize(("hours", "block", "returns", "expected"), [
    (7, 500, 49.99, True),    # same quote and dedup key, later confirmation
    (25, 403, 49.99, True),   # full pause, same product on another day
    (25, 403, 52.00, False),  # an actual increase must not be re-flagged
    (25, 200, 49.99, False),  # the previous answer positively reported a price rise
])
def test_fare_after_outage_needs_a_new_confirmation_and_the_usual_detector(
        project, collection_clock, hours, block, returns, expected):
    conn = pipeline.open_db(project)
    start = db.utcnow()
    seed_history(conn, days=25, price=100)
    cache_offer(conn, 120, trip=(date(2026, 11, 10), date(2026, 11, 13)))
    respx.get(travelpayouts.API_URL).mock(return_value=httpx.Response(200, json=EMPTY))
    state = mock_ryanair(49.99)

    def candidates():
        return next(r.deal_ids for r in pipeline.run_detect(project, conn)[1] if r.route == "LIS-LON")

    pipeline.run_collect(project, conn)
    assert pipeline.run_airlines(project, conn).status == "ok"
    [original] = candidates()
    db.set_deal_status(conn, original, "approved")
    _, quoted = db.get_deal(conn, original)
    collection_clock(start + timedelta(minutes=5))
    if block == 200:
        state["price"] = 89
    else:
        respx.get(ryanair.API_URL).mock(return_value=httpx.Response(block, text="unavailable"))
    pipeline.run_collect(project, conn)
    pipeline.run_airlines(project, conn)
    if block != 200:
        collection_clock(start + timedelta(hours=6, minutes=1))
    [(closed, _, why)] = pipeline.run_recheck(project, conn)
    assert closed.status == "expired"
    assert why.kind == ("gone" if block == 200 else "rules")
    assert not candidates()
    assert (quoted.id in db.confirmation_deadlines(conn, start)) == (block != 200)

    collection_clock(start + timedelta(hours=hours))
    mock_ryanair(returns)
    pipeline.run_collect(project, conn)
    assert pipeline.run_airlines(project, conn).status == "ok"
    new = candidates()
    assert bool(new) == expected
    if new:
        [id_] = new
        fresh, obs = db.get_deal(conn, id_)
        assert fresh.status == "new" and id_ != original
        assert obs.price == 49.99 and obs.id != quoted.id
        assert obs.same_product(quoted) and obs.fetched_at == db.utcnow()
        assert db.get_deal(conn, original)[1].last_seen_at == start
        assert not candidates()


@pytest.mark.parametrize(("prior", "airline", "airport", "amount", "expect"), [
    ("approved", "TP", "LGW", 57, True),
    ("approved", "U2", "LHR", 58, True),
    ("approved", "TP", "LGW", 59, False),
    ("approved", "U2", "LGW", 57, False),
    ("rejected", "TP", "LGW", 57, False),
    ("published", "TP", "LGW", 57, False),
])
@respx.mock
def test_cache_may_replace_a_withdrawn_fare_without_a_false_discount(
        project, collection_clock, prior, airline, airport, amount, expect):
    conn = pipeline.open_db(project)
    original = rendered_deal(project, conn)
    set_review(conn, original, status=prior, note=None)
    collection_clock(db.utcnow() + timedelta(minutes=30))
    # This API may return a different airline or arrival as the single cheapest
    # quote per date pair. It cannot confirm what was originally advertised.
    item = {**FIXTURE["data"][0], "airline": airline, "destination_airport": airport, "price": amount}
    respx.get(travelpayouts.API_URL).mock(side_effect=lambda req: httpx.Response(
        200, json={**EMPTY, "data": [item]} if november_lis_lon(req) else EMPTY))
    pipeline.run_collect(project, conn)
    pipeline.run_recheck(project, conn)
    prior_deal = db.get_deal(conn, original)[0]
    ids = [i for r in pipeline.run_detect(project, conn)[1] for i in r.deal_ids]
    assert len(ids) == int(expect)
    if expect:
        assert prior_deal.status == "expired" and "tarifa" in prior_deal.expired_reason
        fresh, obs = db.get_deal(conn, ids[0])
        assert fresh.status == "new" and fresh.id != original and not fresh.published_at
        assert (obs.airline, obs.destination_airport, obs.price) == (airline, airport, amount)
        assert not any(r.deal_ids for r in pipeline.run_detect(project, conn)[1])


@respx.mock
def test_timeout_can_recover_a_cache_fare_before_baggage_enrichment(project, collection_clock):
    conn = pipeline.open_db(project)
    old = rendered_deal(project, conn)
    original = db.get_deal(conn, old)[1]
    db.set_enrichment(conn, original.id, with_baggage=True, baggage_code="1PC20",
                      gate=None, found_at=None)
    collection_clock(db.utcnow() + timedelta(hours=7))
    respx.get(travelpayouts.API_URL).mock(return_value=httpx.Response(200, json={"success": False}))
    pipeline.run_collect(project, conn)
    [(expired, quoted, _)] = pipeline.run_recheck(project, conn)
    assert expired.status == "expired" and quoted.with_baggage
    collection_clock(db.utcnow() + timedelta(minutes=30))
    mock_api()
    pipeline.run_collect(project, conn)
    [new_id] = [i for r in pipeline.run_detect(project, conn)[1] for i in r.deal_ids]
    fresh, returned = db.get_deal(conn, new_id)
    assert (fresh.status, returned.with_baggage, returned.baggage_code) == ("new", None, None)
    assert not quoted.same_product(returned) and not quoted.same_quote(returned)
    assert detector._already_flagged(replace(returned, with_baggage=False, baggage_code="0PC"),
                                     [quoted], deadlines={quoted.id: expired.expired_at})


@pytest.mark.parametrize(("missing", "statuses", "new"), [
    (False, db.OPEN_STATUSES, False),        # a rule expired it: the same quote stays the same row
    (True, db.OPEN_STATUSES, True),          # a silence did: the next answer is new evidence
    (True, ("approved",), False),            # it was not expired at all
])
@respx.mock
def test_only_a_silence_lets_the_same_quote_become_a_new_observation(project, missing, statuses, new):
    conn = pipeline.open_db(project)
    deal_id = rendered_deal(project, conn)
    _, obs = db.get_deal(conn, deal_id)
    db.expire_deal(conn, deal_id, "x", kind="superseded", confirmation_missing=missing, statuses=statuses)
    assert (db.get_deal(conn, deal_id)[0].status == "expired") == ("rendered" in statuses)
    run = db.start_run(conn, obs.source)
    assert db.insert_observations(conn, run, [obs]) == (db.Stored(1, 0) if new else db.Stored(0, 1))


def test_timeout_exception_does_not_apply_to_a_different_product_or_an_old_reading():
    original = replace(offer(), id=17, price=45)
    deadlines = {17: NOW - timedelta(minutes=2)}
    fresh = replace(original, id=43, fetched_at=NOW, last_seen_at=NOW)
    def blocked(o):
        return detector._already_flagged(o, [original], deadlines=deadlines)
    assert not blocked(fresh)
    assert blocked(replace(fresh, source="other"))
    assert blocked(replace(fresh, last_seen_at=deadlines[17], fetched_at=deadlines[17]))
    assert blocked(replace(fresh, flight_number="a different flight"))
    assert blocked(replace(fresh, airline="ZZ"))      # D112: only a seen absence admits another carrier
    assert blocked(replace(fresh, price=45.01))
    assert blocked(replace(fresh, with_baggage=True))     # the same code, another allowance
    assert blocked(replace(fresh, baggage_code="1PC20"))


@respx.mock
def test_recheck_expires_departure_even_during_an_outage(project):
    conn = pipeline.open_db(project)
    _, obs = db.get_deal(conn, rendered_deal(project, conn))
    now = NOW.replace(month=obs.departure_date.month, day=obs.departure_date.day)
    [(closed, _, result)] = pipeline.run_recheck(project, conn, now=now)
    assert result.reason == "a data de partida já chegou" and closed.status == "expired"


def test_automatic_review_bounds_date_only_age_and_rejects_future_observations():
    old = offer(found_date=NOW.date() - timedelta(days=2))
    assert "60 h" in auto_review.disqualified(deal(), old, CFG, now=NOW)
    assert not auto_review.disqualified(deal(), replace(old, found_date=NOW.date()), CFG, now=NOW)
    assert "futura" in auto_review.disqualified(deal(), offer(found_at=NOW + timedelta(hours=1)),
                                                 CFG, now=NOW)


def test_comparison_sources_cannot_supply_a_rechecked_price_or_a_stale_quote(project):
    conn = pipeline.open_db(project)
    run = cache_offer(conn, 89, source="travelpayouts")
    [original] = db.observations_seen_since(conn, run)
    cache_offer(conn, 80, source="kayak")
    cache_offer(conn, 80, source="travelpayouts", airline="TP")
    cache_offer(conn, 80, source="travelpayouts", airport="LHR", airline="BA")
    assert db.trip_observation_at(conn, original, 80) is None
    assert [o.source for o in pipeline.also_seen(conn, original, db.utcnow())] == ["kayak"]
    assert pipeline.also_seen(conn, original, NOW + timedelta(hours=25)) == []
    cache_offer(conn, 80, source="travelpayouts")
    assert db.trip_observation_at(conn, original, 80).airline == original.airline


def test_a_connecting_flight_is_not_evidence_for_a_direct_airline_pair(project):
    conn = pipeline.open_db(project)
    run = cache_offer(conn, 90, trip=TRIP)
    conn.execute("UPDATE price_observations SET return_transfers = 1 WHERE run_id = ?", (run,))
    assert not db.airline_airport_counts(conn, "FR", since=NOW - timedelta(days=1))


def test_rotation_spends_only_spare_capacity_and_caps_even_the_open_deals():
    known = [pair("LON", "STN"), pair("MIL", "BGY")]
    months = [date(2026, m, 1) for m in (10, 11, 12)]
    assert hotlist.depth(known, size=1, near=3, far=6, budget=10) == 5
    assert hotlist.depth(known, size=2, near=3, far=6, budget=10) == 6
    assert hotlist.depth(known, size=1, near=3, far=6, budget=0) == 3
    result = hotlist.plan(known, months=months, deal_trips=[("LIS", "LON", "STN", m)
                                                           for m in months], cursor=0, limit=2, size=1)
    assert len(result.tasks) == 2 and [m for _, m in result.tasks] == months[:2]


@respx.mock
def test_extra_airline_pages_count_towards_the_limit_and_never_look_like_a_full_answer():
    respx.get(ryanair.API_URL).mock(return_value=httpx.Response(200, json={
        "fares": [landing_at("STN")], "nextPage": 1}))
    source = ryanair.RyanairSource(user_agent="test", request_limit=1)
    with pytest.raises(ryanair.RyanairError, match="incomplete"):
        source.fetch_group(GROUP, date(2026, 11, 1))
    assert source.requests == 1


@respx.mock
@pytest.mark.parametrize("limit", [2, 3])
def test_paginated_months_do_not_skip_the_ones_we_never_asked_or_did_not_finish(project, limit):
    conn = pipeline.open_db(project)
    cache_offer(conn, 120)
    project.config.airlines.ryanair.max_requests_per_run = limit
    project.config.airlines.ryanair.rotation_tasks = 4
    project.config.collector.daily_months_ahead = 4
    asked = []

    def reply(request):
        params = request.url.params
        asked.append(params["outboundDepartureDateFrom"][:7])
        return httpx.Response(200, json={**payload(), "nextPage": None if "pageNumber" in params else 1})

    respx.get(ryanair.API_URL).mock(side_effect=reply)
    for i in range(4):
        run = pipeline.run_airlines(project, conn)
        assert run.n_requests == limit
        assert run.plan.cursor == (i + 1) % 4
        assert run.status == ("ok" if limit == 2 else "partial")
        assert len(run.plan.tasks) == limit - 1
    assert len(set(asked[::limit])) == 4
    assert asked[::limit] == asked[1::limit]
    if limit == 3:
        assert asked[2::limit] == asked[3::limit] + [asked[0]]


@respx.mock
def test_airline_cannot_renew_or_withdraw_another_month():
    respx.get(ryanair.API_URL).mock(return_value=httpx.Response(200, json={
        "fares": [landing_at("STN")]}))
    source = ryanair.RyanairSource(user_agent="test")
    wrong = date(2026, 12, 1)
    with pytest.raises(ryanair.RyanairError, match="no readable"):
        source.fetch_group(GROUP, wrong)
    with pytest.raises(ryanair.RyanairError, match="no readable"):
        source.fetch_fares("LIS", "LON", "STN", wrong, rules=GROUP.rules)


def test_departure_month_is_local_even_when_the_utc_stamp_crosses_new_year():
    body = {**EMPTY, "data": [{"origin": "LIS", "destination": "LON", "price": 60,
                               "departure_at": "2026-12-31T23:30:00Z",
                               "return_at": "2027-01-05T19:00:00Z",
                               "link": "/search/LIS0101LON05011?search_date=18122026"}]}
    kwargs = dict(origin="LIS", destination="LON", fetched_at=NOW, min_nights=2, max_nights=10)
    assert travelpayouts.parse_response(body, **kwargs, month=date(2027, 1, 1))[0].nights == 4
    with pytest.raises(travelpayouts.TravelpayoutsError, match="No readable"):
        travelpayouts.parse_response(body, **kwargs, month=date(2026, 12, 1))


@respx.mock
def test_cache_transport_failure_retries_under_the_same_budget():
    waits = []
    calls = respx.get(travelpayouts.API_URL).mock(side_effect=[
        httpx.ConnectError("offline"), httpx.Response(200, json=EMPTY)])
    source = travelpayouts.TravelpayoutsSource("fake", currency="eur", limit=10, sleep=waits.append)
    result = source.fetch("LIS", "LON", date(2026, 11, 1), rules=GROUP.rules)
    assert not result.observations and calls.call_count == 2 and waits == [1]


def test_another_cache_fare_replaces_only_one_that_left_from_the_same_airport():
    gone = replace(offer(), id=17, run_id=1)
    other = replace(gone, id=43, run_id=5, airline="FR")
    missing = detector.MissingFares({17: NOW}, {5: NOW, 4: NOW - timedelta(minutes=1)})
    assert missing.replaced(gone, other)
    assert missing.replaced(gone, replace(gone, id=43, run_id=5, destination_airport="STN"))
    assert not missing.replaced(gone, replace(gone, id=43, run_id=5))       # the same ticket came back
    for change in ({"origin_airport": "OPO"}, {"source": "ryanair"}, {"currency": "USD"},
                   {"destination": "PAR"}, {"run_id": 4}, {"last_run_id": 4}):
        assert not missing.replaced(gone, replace(other, **change)), change


@pytest.mark.parametrize("change", [
    {"departure_at": None}, {"return_at": 20261122}, {"transfers": -1}, {"origin": "OPO"},
    {"currency": "usd"}, {"link": 7},
])
def test_a_cache_fare_with_an_unreadable_field_is_left_out_and_the_others_stay(change):
    good = FIXTURE["data"][0]
    def prices(*rows):
        return [o.price for o in travelpayouts.parse_response(
            {**EMPTY, "data": list(rows)}, origin="LIS", destination="LON", fetched_at=NOW,
            min_nights=2, max_nights=10)]
    assert prices(good) == [good["price"]]
    assert prices({**good, "price": 1, **change}, good) == [good["price"]]
    with pytest.raises(travelpayouts.TravelpayoutsError):
        prices({**good, **change})


@pytest.mark.parametrize("bad", [None, {}, {"price": True}, {"price": float("inf")}, {"price": -1}])
def test_malformed_cache_list_is_a_failure_instead_of_a_successful_empty_response(bad):
    with pytest.raises(travelpayouts.TravelpayoutsError):
        travelpayouts.parse_response({**EMPTY, "data": [bad]}, origin="LIS", destination="LON",
                                     fetched_at=NOW, min_nights=2, max_nights=10)


@respx.mock
def test_posted_promotions_are_rechecked_until_they_close(project):
    conn = pipeline.open_db(project)
    deal_id = rendered_deal(project, conn)
    db.set_deal_status(conn, deal_id, "published")
    assert not db.open_deals(conn)  # not available to the publisher again
    price_api(58)
    pipeline.run_collect(project, conn)
    [(still, _, held)] = pipeline.run_recheck(project, conn)
    assert held.valid and still.status == "published"
    price_api(130)
    pipeline.run_collect(project, conn)
    [(closed, _, gone)] = pipeline.run_recheck(project, conn)
    assert not gone.valid and closed.status == "expired"
    assert db.get_promotion(conn, still.promotion_id).closed_at is not None


@respx.mock
def test_a_failed_full_run_cannot_replay_an_earlier_price_as_a_candidate(project):
    conn = pipeline.open_db(project)
    seed_history(conn, days=25, price=100)
    mock_api()
    before = pipeline.run_collect(project, conn)
    assert before.status == "ok" and before.n_observations
    respx.get(travelpayouts.API_URL).mock(return_value=httpx.Response(200, json={"success": False}))
    failed = pipeline.run_collect(project, conn)
    assert failed.status == "failed"
    for since in (None, before.run_id):
        _, results = pipeline.run_detect(project, conn, run_id=since)
        assert results and all(r.status == "no_data" for r in results)
    assert not db.open_deals(conn)


@respx.mock
def test_older_airline_fares_cannot_be_detected_after_an_empty_answer(project):
    conn = pipeline.open_db(project)
    seed_history(conn, days=25, price=100)
    cache_offer(conn, 110)
    mock_ryanair()
    assert pipeline.run_airlines(project, conn).n_observations == 1
    respx.get(ryanair.API_URL).mock(return_value=httpx.Response(200, json=payload()))
    assert pipeline.run_airlines(project, conn).n_observations == 0
    _, results = pipeline.run_detect(project, conn)
    assert results and not any(r.deal_ids for r in results)


@pytest.mark.parametrize("row", [None, {}, {"outbound": {}}, landing_at("ZZZ")])
@respx.mock
def test_unreadable_airline_page_is_a_failure_not_a_withdrawal(row):
    respx.get(ryanair.API_URL).mock(return_value=httpx.Response(200, json={"fares": [row]}))
    with httpx.Client() as client:
        source = ryanair.RyanairSource(user_agent="test", client=client)
        with pytest.raises(ryanair.RyanairError, match="no readable"):
            source.fetch_group(GROUP, date(2026, 11, 1))
        with pytest.raises(ryanair.RyanairError, match="no readable"):
            source.fetch_fares("LIS", "LON", "STN", date(2026, 11, 1), rules=GROUP.rules)


@respx.mock
def test_the_airline_live_check_also_reads_the_last_page():
    respx.get(ryanair.API_URL).mock(side_effect=[
        httpx.Response(200, json={"fares": [], "nextPage": 1}),
        httpx.Response(200, json={"fares": [landing_at("STN")]}),
    ])
    with httpx.Client() as client:
        source = ryanair.RyanairSource(user_agent="test", client=client)
        fetched = source.fetch_fares("LIS", "LON", "STN", date(2026, 11, 1), rules=GROUP.rules)
        assert [o.price for o in fetched.observations] == [59.39] and source.requests == 2
        assert len(fetched.response["more_pages"]) == 1


@respx.mock
def test_new_airline_calendar_with_only_cache_history_waits_for_a_human(project):
    conn = pipeline.open_db(project)
    seed_history(conn, days=25, price=100)
    cache_offer(conn, 110)
    mock_api()
    state = mock_ryanair()
    pipeline.run_collect(project, conn)
    pipeline.run_airlines(project, conn)
    pipeline.run_detect(project, conn)
    deal, obs = next((d, o) for d, o in db.open_deals(conn) if o.source == "ryanair")
    pipeline.ensure_affiliate_links(project, conn, [(deal, obs)])
    db.set_deal_status(conn, deal.id, "rendered")
    before = len(state["calls"])
    [result] = pipeline.run_auto_approve(project, conn)
    assert not result.approved and "histórico da companhia para STN" in result.reason
    assert len(state["calls"]) == before
    assert db.get_deal(conn, deal.id)[0].status == "rendered"


@respx.mock
def test_an_airline_fare_with_weeks_of_its_own_history_needs_no_human(project):
    """The same gate opens: the days it counts are the ones before the deal."""
    conn = pipeline.open_db(project)
    cfg = project.config.detector
    assert project.config.review.auto_approve.require_airline_history
    later = tuple(d + timedelta(days=4) for d in TRIP)
    for n in range(cfg.confidence.high_days + 1, 0, -1):
        airline_answer(conn, db.utcnow() - timedelta(days=n + cfg.max_offer_age_days),
                       (*TRIP, 100), (*later, 104))
    mock_api()
    mock_ryanair()
    pipeline.run_collect(project, conn)
    pipeline.run_airlines(project, conn)
    pipeline.run_detect(project, conn)
    deal, obs = next((d, o) for d, o in db.open_deals(conn) if o.source == "ryanair")
    pipeline.ensure_affiliate_links(project, conn, [(deal, obs)])
    db.set_deal_status(conn, deal.id, "rendered")
    [result] = pipeline.run_auto_approve(project, conn)
    assert result.approved, result.reason
    assert db.get_deal(conn, deal.id)[0].status == "approved"


def test_minimum_airline_coverage_uses_independent_days_dates_and_exact_airports(project):
    cfg = project.config.detector
    o = offer(source="ryanair", destination_airport="STN", airline="FR")
    rules = GROUP.rules
    def day(n):
        then = NOW - timedelta(days=n + cfg.max_offer_age_days + 1)
        return [replace(o, fetched_at=then, found_date=then.date(),
                        departure_date=o.departure_date + timedelta(days=delta),
                        return_date=o.return_date + timedelta(days=delta)) for delta in (0, 1)]
    def ready(offers):
        return detector.is_mature(auto_review.airline_history(o, offers, cfg, rules, at=NOW), cfg)
    history = [q for i in range(cfg.min_baseline_days) for q in day(i)]
    assert ready(history)
    assert not ready(history[::2] * 8)   # one departure date per day
    assert not ready([replace(q, source="travelpayouts") for q in history])
    assert not ready([replace(q, destination_airport="LGW") for q in history])
    assert not ready([replace(q, airline="BA") for q in history])
    assert not ready([replace(q, fetched_at=NOW + timedelta(days=1)) for q in history])
    assert not ready(history[:-2] + day(0) * 80)


@pytest.mark.parametrize("status", ["running", "failed"])
@pytest.mark.parametrize("response", ["empty", "equal", "cheaper", "before_receipt"])
@respx.mock
def test_interrupted_run_cannot_reprice_remove_or_advertise_a_fare(
        project, collection_clock, status, response):
    conn = pipeline.open_db(project)
    deal_id = rendered_deal(project, conn)
    deal, original = db.get_deal(conn, deal_id)
    now = db.utcnow() + timedelta(minutes=45)
    collection_clock(now)
    run = db.start_run(conn, original.source)
    if response != "empty":
        renewed = replace(original, fetched_at=now,
                          price=original.price if response == "equal" else original.price - 10)
        db.insert_observations(conn, run, [renewed])
    if response != "before_receipt":
        answers.record(conn, original.source, run, {answers.scope(original, airline=False)},
                       set(), first_month=original.departure_date)
    if status == "failed":
        db.finish_run(conn, run, status="failed", n_requests=1,
                      n_observations=int(response != "empty"), error="interrupted")

    assert pipeline.run_recheck(project, conn, now=now) == []
    assert db.get_deal(conn, deal_id)[0] == deal
    assert not any(r.fresh for r in pipeline.run_detect(project, conn, now=now)[1])
    for fallback in (True, False):
        _, shown = pipeline.latest_offers(project, conn, now, recover_failed=fallback)
        assert not any(o.last_run_id == run for o in shown)
    [(closed, _, result)] = pipeline.run_recheck(project, conn, now=now + timedelta(hours=6))
    assert closed.status == "expired" and "sem confirmação" in result.reason
    assert closed.last_checked_at == deal.last_checked_at


@pytest.mark.parametrize("status", ["running", "failed", "partial", "ok"])
@respx.mock
def test_airline_response_requires_a_closed_successful_run(project, status):
    conn = pipeline.open_db(project)
    cache_offer(conn, 120)
    mock_ryanair()
    run = pipeline.run_airlines(project, conn)
    assert run.n_observations == 1
    conn.execute("UPDATE fetch_runs SET status = ? WHERE id = ?", (status, run.run_id))
    if status == "running":
        conn.execute("UPDATE fetch_runs SET finished_at = NULL WHERE id = ?", (run.run_id,))
    _, shown = pipeline.latest_offers(project, conn, db.utcnow(), recover_failed=True)
    assert any(o.source == ryanair.SOURCE for o in shown) == (status in {"partial", "ok"})


@pytest.mark.parametrize(("first", "last", "usable"), [
    ("failed", "running", ()), ("running", "ok", (2,)), ("partial", "failed", (1,)),
    ("ok", "partial", (1, 2)),
])
def test_each_end_of_a_repeated_quote_needs_its_own_confirmation(project, first, last, usable):
    conn = pipeline.open_db(project)
    jan = NOW - timedelta(days=4)
    original = offer(source="travelpayouts", fetched_at=jan)
    for index, status in enumerate((first, last)):
        run = db.start_run(conn, original.source)
        db.insert_observations(conn, run, [replace(original, fetched_at=jan + timedelta(days=index))])
        if status != "running":
            db.finish_run(conn, run, status=status, n_requests=1, n_observations=1, error=None)

    history = db.route_history(conn, "LIS", "LON", since=jan, exclude_run_id=None)
    assert history == backtest.observations_by_route(conn).get("LIS-LON", [])
    assert db.trip_observations(conn, original, {original.source}) == history
    assert db.trip_observation_at(conn, original, original.price, at=jan) == (
        history[0] if 1 in usable else None)
    if usable:
        [row] = history
        assert (row.run_id, row.last_run_id) == (min(usable), max(usable))
        assert row.seen_count == len(usable)              # a run that failed saw nothing
        assert row.fetched_at == jan + timedelta(days=min(usable) - 1)
        assert row.last_seen_at == jan + timedelta(days=max(usable) - 1)
    else:
        assert history == []
    # What was known when a deal was found: neither a later confirmation nor a failed last look.
    noon, later = jan + timedelta(hours=12), jan + timedelta(days=2)
    assert db.month_observations(conn, original, seen_since=jan, until=noon) == (history if 1 in usable else [])
    assert db.month_observations(conn, original, seen_since=noon, until=later) == (history if 2 in usable else [])
    earlier = db.earlier_confirmations(conn, "LIS", "LON", before=jan + timedelta(hours=12),
                                      seen_since=jan + timedelta(hours=12))
    assert earlier == (history if len(usable) == 2 else [])
    raw = db.observations_seen_since(conn, run)
    assert len(raw) == 1 and raw[0].run_id == 1 and raw[0].last_run_id == 2


def test_unconfirmed_price_cannot_displace_the_only_valid_daily_low(project):
    conn = pipeline.open_db(project)
    old = NOW - timedelta(days=20)
    airline_answer(conn, old, (*TRIP, 50))
    cheaper = airline_answer(conn, old, (*TRIP, 40))
    conn.execute("UPDATE fetch_runs SET status='failed' WHERE id=?", (cheaper,))
    assert db.thin_airline_history(conn, ryanair.SOURCE, before=NOW - timedelta(days=14)) == 0
    prices = db.route_history(conn, "LIS", "LON", since=old, exclude_run_id=None)
    assert [o.price for o in prices] == [50]
    assert db.airline_airport_counts(conn, "FR", since=old) == [("LIS", "LON", "STN", 1)]


@respx.mock
def test_a_month_nobody_asked_about_cannot_withdraw_a_promotion(project, collection_clock):
    """The airline's pass can be paused, cut or fail before it starts. The collection's run is
    newer than the airline's last answer then, and that answer says nothing about today."""
    conn = pipeline.open_db(project)
    start = db.utcnow()
    seed_history(conn, days=25, price=100)
    cache_offer(conn, 120, trip=(date(2026, 11, 10), date(2026, 11, 13)))
    respx.get(travelpayouts.API_URL).mock(return_value=httpx.Response(200, json=EMPTY))
    mock_ryanair(49.99)
    pipeline.run_collect(project, conn)
    pipeline.run_airlines(project, conn)
    [deal_id] = next(r.deal_ids for r in pipeline.run_detect(project, conn)[1] if r.route == "LIS-LON")
    db.set_deal_status(conn, deal_id, "approved")
    collection_clock(start + timedelta(minutes=30))
    pipeline.run_collect(project, conn)
    pipeline.run_airlines(project, conn)
    assert [r.valid for _, _, r in pipeline.run_recheck(project, conn)] == [True]
    collection_clock(start + timedelta(minutes=60))
    pipeline.run_collect(project, conn)                     # this cycle never reaches the airline
    assert pipeline.run_recheck(project, conn) == []
    kept, _ = db.get_deal(conn, deal_id)
    assert (kept.status, kept.expired_kind) == ("approved", None), kept.expired_reason
    assert kept.last_checked_at == start + timedelta(minutes=30)


@pytest.mark.parametrize(("sold", "found", "kept"), [
    (False, False, True), (False, True, True), (False, None, True),
    (True, True, True), (True, None, True), (None, True, True), (None, False, True),
    (True, False, False),            # the bag was part of the price we advertised
])
@respx.mock
def test_only_a_lost_bag_withdraws_a_promotion_at_the_same_price(
        project, collection_clock, sold, found, kept):
    """The same flights at the same price, found again by another traveller. The enrichment
    (D43) tells the new quote's bag only after the recheck took it."""
    conn = pipeline.open_db(project)
    deal_id = rendered_deal(project, conn)
    db.set_deal_status(conn, deal_id, "approved")
    _, original = db.get_deal(conn, deal_id)

    def bag(observation_id, included):
        db.set_enrichment(conn, observation_id, with_baggage=included, gate=None, found_at=None,
                          baggage_code={True: "1PC20", False: "0PC", None: None}[included])

    bag(original.id, sold)
    _, original = db.get_deal(conn, deal_id)
    start = db.utcnow()
    collection_clock(start + timedelta(days=1))
    again = {**FIXTURE, "data": [
        {**item, "link": re.sub(r"search_date=\d{8}", f"search_date={db.utcnow():%d%m%Y}", item["link"])}
        for item in FIXTURE["data"]]}
    respx.get(travelpayouts.API_URL).mock(side_effect=lambda req: httpx.Response(
        200, json=again if november_lis_lon(req) else EMPTY))
    pipeline.run_collect(project, conn)
    pipeline.run_recheck(project, conn)
    checked, _ = db.get_deal(conn, deal_id)
    assert checked.status == "approved" and checked.checked_observation_id != original.id
    bag(checked.checked_observation_id, found)
    assert pipeline.missing_checked_fare(conn, checked, original) is not kept
    if kept:                                                # the page shows the new quote's own bag
        assert pipeline.shown_observation(conn, checked, original).with_baggage is found
    collection_clock(start + timedelta(days=1, minutes=30))
    pipeline.run_collect(project, conn)
    pipeline.run_recheck(project, conn)
    after, _ = db.get_deal(conn, deal_id)
    assert (after.status, after.expired_kind) == (("approved", None) if kept else ("expired", "gone"))
