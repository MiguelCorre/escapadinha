"""What may be described as a fall in the same advertised return fare."""

from dataclasses import replace
from datetime import timedelta

import pytest

from escapadinha import detector, price_drops, site_data
from escapadinha.config import DetectorConfig
from escapadinha.models import RouteRules
from test_ryanair import FETCHED as NOW, parse

CFG = DetectorConfig()
CURRENT = replace(parse()[0], id=101, price=45.00, found_date=NOW.date(), fetched_at=NOW)
TYPICAL = detector.Baseline(46, 15, 20)
RULES = RouteRules()


def past(days, price=50.00, **changes):
    instant = NOW - timedelta(days=days)
    return replace(CURRENT, **dict(dict(id=days, price=price, found_date=instant.date(),
                                        fetched_at=instant, found_at=instant), **changes))


PRIOR = [past(2, 60), past(3), past(8, 52)]


def find(history=PRIOR, current=CURRENT, base=TYPICAL):
    return price_drops.find([current], history, {detector.month_key(current): base},
                            CFG, NOW, RULES)


def test_reference_is_a_real_minimum_not_the_average_or_the_most_expensive_quote():
    [hit] = find()
    assert hit.previous == PRIOR[1]
    assert (hit.current, hit.percent, hit.days) == (CURRENT, 10, 3)
    exported = site_data._price_drop(hit)
    assert exported["previous"]["obs"] == 3 and exported["current"]["obs"] == 101
    assert exported["booking_link"] == CURRENT.deep_link
    assert exported["source"] == "ryanair"
    assert exported["current"]["times"] == ["10:25", "06:20"]
    assert not find([*PRIOR, past(6, 49.99)])  # misses both the percentage and euro thresholds


def test_calendar_link_always_uses_these_dates_at_this_airport_on_an_active_airline_route():
    day = site_data._calendar_day(replace(CURRENT, deep_link="https://invalid.example"), True)
    assert day["airline_link"] == CURRENT.deep_link
    assert day["arrival_airport"] == CURRENT.destination_airport
    assert day["times"] == ["10:25", "06:20"]
    assert day["obs"] == CURRENT.id and day["price"] == CURRENT.price
    assert "airline_link" not in site_data._calendar_day(CURRENT, False)
    assert "airline_link" not in site_data._calendar_day(replace(CURRENT, source="travelpayouts"), True)
    assert "airline_link" not in site_data._calendar_day(replace(CURRENT, destination_airport=None), True)


@pytest.mark.parametrize("changes", [
    {"source": "travelpayouts"}, {"return_at": None}, {"departure_at": "2026-11-19"},
    {"return_at": "2026-11-22T06:20:00Z"}, {"departure_at": "2026-11-19T24:17:00"},
    {"return_at": "2026-11-21T11:40:00"},
])
def test_unknown_inconsistent_or_utc_flight_times_stay_absent(changes):
    observation = replace(CURRENT, **changes)
    assert "times" not in site_data._calendar_day(observation, True)
    assert "times" not in site_data._offer(observation)


def test_a_known_price_must_beat_both_limits_and_the_route_month_must_have_context():
    assert not find(current=replace(CURRENT, price=45.01))
    assert not find(current=replace(CURRENT, price=46), history=[past(i, 51) for i in [3, 5, 6]])
    assert not find(current=replace(CURRENT, price=36), history=[past(i, 40) for i in [3, 5, 6]])
    assert not find(base=replace(TYPICAL, median=44.99))
    assert not find(base=replace(TYPICAL, sample_size=1))
    assert not find(base=replace(TYPICAL, median=None))
    [hit] = find(current=replace(CURRENT, price=44.55))
    assert hit.percent == 10  # 10.9 percent is not 11


@pytest.mark.parametrize("changes", [
    {"source": "kayak"}, {"source": "travelpayouts"}, {"destination_airport": "LHR"},
    {"origin_airport": "OPO"}, {"flight_number": "1100"}, {"flight_number": None},
    {"airline": "TP"}, {"currency": "USD"}, {"with_baggage": True}, {"with_baggage": None},
    {"return_at": "2026-11-22T13:00:00"}, {"return_at": None}, {"return_transfers": 1},
    {"departure_date": CURRENT.departure_date + timedelta(days=1)},
])
def test_another_itinerary_or_fare_product_cannot_establish_a_drop(changes):
    assert not find([replace(o, **changes) for o in PRIOR])
    assert not find(current=replace(CURRENT, **changes))


def test_repeated_polls_do_not_make_independent_days_and_no_lookahead_is_possible():
    assert not find([past(3), past(3), past(3)])
    assert not find([past(i, fetched_at=NOW - timedelta(days=2)) for i in (3, 4, 5)])
    assert not find([past(2), past(3), past(9), past(1), past(0)])
    assert not find([past(2), past(3), past(4, fetched_at=NOW + timedelta(days=1))])
    assert not find(current=replace(CURRENT, fetched_at=NOW - timedelta(hours=7)))
    assert not find(current=replace(CURRENT, last_seen_at=NOW + timedelta(seconds=1)))
    assert not find(current=replace(CURRENT, found_date=NOW.date() - timedelta(days=2)))
    assert find([*PRIOR, past(1, 47), past(9, 20)])  # recent days do not dilute the reference


def test_an_old_quote_seen_again_can_lower_the_weekly_minimum_but_cannot_mature_the_sample():
    older = past(10, 40, last_seen_at=NOW - timedelta(days=4))
    assert not find([*PRIOR, older], current=replace(CURRENT, price=44))
    assert not find([*PRIOR[:2], replace(older, price=55)])
    [hit] = find([*PRIOR, replace(older, price=48)], current=replace(CURRENT, price=42))
    assert (hit.previous.id, hit.previous.price, hit.days, hit.percent) == (10, 48, 3, 12)
    assert hit.reference_at == older.last_seen_at
    assert site_data._price_drop(hit)["previous_seen_at"] != site_data._offer(older)["fetched_at"]
    assert find([*PRIOR, replace(older, last_seen_at=NOW + timedelta(minutes=5))])
    assert find([*PRIOR, replace(older, last_seen_at=NOW - timedelta(days=9))])
    assert not find([*PRIOR, past(10, 40, fetched_at=NOW - timedelta(days=4))])


def test_daily_points_cover_exactly_the_reference_week_and_leave_unsampled_days_empty():
    extra = past(20, 54, last_seen_at=NOW - timedelta(days=6))
    [hit] = find([*PRIOR, past(2, 55), past(3, 70), past(0, 60), extra])
    week = site_data._price_drop(hit)["week"]
    assert [r["day"] for r in week] == [(NOW.date() - timedelta(days=i)).isoformat() for i in range(8, 1, -1)]
    assert [r["quote"] and r["quote"]["price"] for r in week] == [52, None, 54, None, None, 50, 55]
    assert [r["quote"] and r["quote"]["obs"] for r in week] == [8, None, 20, None, None, 3, 2]
    assert all(r["quote"] is None or r["quote"]["seen_at"].startswith(r["day"]) for r in week)
    assert hit.days == 3   # the repeated observation did not add an independent day


def test_a_rebound_does_not_make_a_featured_drop_against_a_high_previous_week():
    assert not find([*PRIOR, past(1, 44.99)])
    assert not find([*PRIOR, past(0, 40)])
    assert not find([*PRIOR, past(12, 35, last_seen_at=NOW - timedelta(hours=4))])
    assert find([*PRIOR, past(1, 45)])  # same low again
    assert find([*PRIOR, past(1, 35, destination_airport="LGW")])
    assert find([*PRIOR, past(1, 35, fetched_at=NOW + timedelta(minutes=2))])


@pytest.fixture(scope="module")
def study():
    from importlib.util import module_from_spec, spec_from_file_location
    from pathlib import Path
    spec = spec_from_file_location(
        "backtest_drops", Path(__file__).parent.parent / "scripts" / "backtest_drops.py")
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_study_checks_the_first_observed_same_itinerary_within_the_window_only(study):
    module = study
    until = NOW + timedelta(hours=36)
    later = [(NOW, CURRENT), (NOW + timedelta(hours=1), replace(CURRENT, price=43)),
             (NOW + timedelta(hours=2), replace(CURRENT, flight_number="other", price=24)),
             (NOW + timedelta(hours=3), replace(CURRENT, price=46)),
             (NOW + timedelta(hours=4), replace(CURRENT, price=43))]
    assert module.outcome(CURRENT, NOW, 2, later, until) == "higher"
    assert module.outcome(CURRENT, NOW, 0, later, until, window=module.NEXT) == "same_or_lower"
    assert module.outcome(CURRENT, NOW, 6, later, until) == "no_observation"
    assert module.outcome(CURRENT, NOW, 6, [], NOW + timedelta(hours=8)) == "incomplete"
    today = replace(CURRENT, departure_date=NOW.date())
    assert module.outcome(today, NOW, 2, [], until) == "departure_too_close"


def test_archive_study_distinguishes_an_empty_answer_from_a_missing_or_later_answer(study):
    from test_ryanair import FIXTURE

    original = parse()[0]
    key = price_drops.fare_identity(original)
    response = {"source": "ryanair", "origin": "LIS", "airports": ["STN", "LTN"],
                "params": {"currency": "EUR", "adultPaxCount": 1, "durationFrom": 2, "durationTo": 5},
                "month": "2026-11", "fetched_at": NOW.isoformat(), "payload": FIXTURE}
    prices = study.archived_prices(response, original)
    assert prices[key] == original.price
    assert study.archived_prices(response | {"month": "2026-12"}, original) is None
    assert study.archived_prices(response | {"airports": ["LTN"]}, original) is None
    assert study.archived_prices(response | {"payload": {"fares": [], "nextPage": 2}}, original) is None
    single = {**response, "airports": None, "airport": "STN", "payload": {"fares": []}}
    assert study.archived_prices(single, original) == {}
    assert study.archived_prices(single | {"airport": "LTN"}, original) is None
    assert study.archived_prices(single | {"params": response["params"] | {"durationTo": 2}}, original) is None
    later = [(NOW, 1, prices), (NOW + timedelta(hours=2), 2, {}),
             (NOW + timedelta(hours=3), 3, prices)]
    until = NOW + timedelta(hours=36)
    assert study.answer_outcome(original, NOW, until, later, 2) == "not_returned"
    assert study.answer_outcome(original, NOW, until, later, 3) == "same_or_lower"
    assert study.answer_outcome(CURRENT, NOW, until, later, 3) == "higher"
    assert study.answer_outcome(original, NOW, until, later, 6) == "no_answer"
    assert study.answer_outcome(original, NOW, until, later, 24, study.NEXT) == "incomplete"
