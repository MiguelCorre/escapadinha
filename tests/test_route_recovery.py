"""An empty Portuguese cache must not permanently hide actual airline departures."""
from dataclasses import replace
from datetime import timedelta

import httpx
import pytest
import respx

from escapadinha import pipeline, routes
from escapadinha.collector import answers, hotlist, plan, ryanair
from escapadinha.collector.base import departure_months
from escapadinha.models import RouteRules
from escapadinha.storage import db
from test_airlines import TRIP, cache_offer, fare, payload
from test_hotlist import route


def test_checked_directions_only_fill_spare_slots_on_matching_groups():
    normal = [hotlist.Pair(route("FAO", "LON"), "STN")]
    extra = [replace(route("FAO", c, status="dormant", pax=pax), destination_airports=a)
             for c, a, pax in (("DUS", "DUS,NRN", 50), ("FRA", "HHN", 70), ("XXX", "STN", 300),
                                ("ZZZ", "ZZZ", 200), ("AAA", "BBB", 100))]
    extra[-2] = replace(extra[-2], rules=RouteRules(min_nights=5))
    extra.append(replace(route("OPO", "DUS"), destination_airports="NRN"))
    verified = {"FAO-DUS": "NRN", "FAO-FRA": "HHN", "FAO-XXX": "STN",
                "FAO-ZZZ": "ZZZ", "FAO-AAA": "AAA", "OPO-DUS": "NRN"}
    with_room = hotlist.fill_groups(normal, extra, verified, 3)
    assert [p.airport for p in with_room] == ["STN", "HHN", "NRN"]
    assert hotlist.fill_groups(normal, extra, verified, 2) == with_room[:2]
    assert hotlist.fill_groups(normal, extra, verified, 1) == normal
    assert hotlist.fill_groups([], extra, verified, 24) == []


def dormant_case(project):
    conn = pipeline.open_db(project)
    cache_offer(conn, 120)
    db.set_route_catalogue(conn, "LIS", "PAR", city_en="Paris", destination_airports="CDG,BVA")
    db.set_route_status(conn, [("LIS", "PAR")], "dormant")
    cfg = project.config.airlines.ryanair
    cfg.checked_on = db.utcnow().date()
    cfg.checked_airports = {"LIS-PAR": "BVA"}
    return conn


def test_hints_cannot_overrule_exclusions_and_expire_like_other_evidence(project):
    conn = dormant_case(project)
    cfg = project.config.airlines.ryanair

    def known(days=0):
        return {p.airport for p in pipeline.airline_pairs(project, conn, db.utcnow() + timedelta(days=days))}

    assert known() == {"STN", "BVA"}
    assert known(-1) == {"STN"}
    cfg.checked_on -= timedelta(days=cfg.lookback_days)
    assert known() == {"STN"}
    cfg.checked_on = db.utcnow().date()
    project.config.routes.exclusions.append("PAR")
    assert known() == {"STN"}


@pytest.mark.parametrize("case", ["ok", "empty", "wrong_return", "stale", "blocked", "failed"])
@respx.mock
def test_new_answers_are_needed_to_reactivate_a_route(project, case, collection_clock):
    conn = dormant_case(project)
    now = db.utcnow()
    stamp = now - timedelta(days=8 if case == "stale" else 0)
    example = fare(*TRIP, 39.98, int(stamp.timestamp() * 1000))
    example["outbound"]["arrivalAirport"] = {"iataCode": "BVA"}
    example["inbound"]["departureAirport"] = {"iataCode": "BVA" if case != "wrong_return" else "ORY"}

    def respond(request):
        assert set(request.url.params["arrivalAirportIataCodes"].split(",")) == {"STN", "BVA"}
        month = request.url.params["outboundDepartureDateFrom"][:7]
        if case == "blocked" and month == "2026-12":
            return httpx.Response(403)
        if case == "failed":
            return httpx.Response(500)
        return httpx.Response(200, json=payload(example) if month == "2026-11" and case != "empty" else payload())

    respx.get(ryanair.API_URL).mock(side_effect=respond)
    summary = pipeline.run_airlines(project, conn)
    assert summary.n_requests <= 3
    assert summary.reactivated == (("LIS-PAR",) if case == "ok" else ())
    assert ("LIS-PAR" in summary.describe()) == (case == "ok")
    current = routes.get_route(conn, project.config.routes, "LIS-PAR")
    assert current.status == ("active" if case == "ok" else "dormant")
    if case == "ok":
        project.config.airlines.ryanair.checked_airports = {}
        assert {p.airport for p in pipeline.airline_pairs(project, conn, now)} == {"BVA", "STN"}


def test_only_successful_recent_empty_checks_may_wait(project, collection_clock):
    conn = pipeline.open_db(project)
    now = db.utcnow()
    cache_offer(conn, 55, source="ryanair")
    near = departure_months(now.date(), project.config.collector.months_ahead)
    all_scopes = {answers.key("LIS", "LON", m) for m in near}
    run = db.start_run(conn, "travelpayouts")
    db.finish_run(conn, run, status="ok", n_requests=len(near), n_observations=0, error=None)

    def call(answered, failed=frozenset()):
        answers.record(conn, "travelpayouts", run, answered, set(failed), first_month=near[0])
        return pipeline._recent_empty(project, conn, now)

    assert not call(set(sorted(all_scopes)[1:]))
    assert call(all_scopes) == {"LIS-LON"}
    assert not call(set(), all_scopes)
    assert call(all_scopes) == {"LIS-LON"}
    assert not pipeline._recent_empty(project, conn, now + timedelta(hours=project.config.collector.empty_cache_hours))
    cache_offer(conn, 56, source="travelpayouts", airline="TP")
    assert not call(all_scopes)


def test_open_deals_and_daily_pass_override_cache_spacing():
    today = db.utcnow().date()
    served = [replace(route("LIS", dest), last_observed_at=db.utcnow()) for dest in ("LON", "PAR")]

    def planned(daily=False, deals=(), n=2):
        return plan.plan(served[:n], today=today, daily=daily, months_ahead=3, daily_months_ahead=5,
                         recent_empty=frozenset({"LIS-LON"}), deal_months=deals)

    assert planned().spaced == {"LIS-LON"} and len(planned().tasks) == 3
    assert "1 airline-only route" in planned().describe()
    assert len(planned(daily=True).tasks) == 10
    assert len(planned(deals=[("LIS-LON", departure_months(today, 5)[-1])]).tasks) == 7
    assert len(planned(n=1).tasks) == 3


def test_ambiguous_checks_are_skipped_only_for_the_affected_origin():
    normal = [hotlist.Pair(route(origin, "LON"), "STN") for origin in ("FAO", "OPO")]
    extra = [replace(route(origin, city, status="dormant", pax=pax), destination_airports="NRN")
             for origin, city, pax in (("FAO", "DUS", 10), ("FAO", "XYZ", 100), ("OPO", "DUS", 50))]
    checked = {r.key: "NRN" for r in extra}
    for directions in (extra, reversed(extra)):
        assert hotlist.fill_groups(normal, directions, checked, 12) == [
            *normal, hotlist.Pair(extra[-1], "NRN")]
