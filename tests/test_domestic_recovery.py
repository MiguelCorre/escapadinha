"""An empty month is weak evidence on a small route. Revisit it within a fixed budget."""

from dataclasses import replace
from datetime import date, timedelta

import httpx
import pytest
import respx

from escapadinha import archive, pipeline, routes, site_data
from escapadinha.collector import plan
from escapadinha.collector.base import departure_months
from escapadinha.collector.travelpayouts import API_URL
from escapadinha.storage import db
from test_daily_pass import offer
from test_hotlist import route


def test_recovery_rotates_dormant_domestic_routes_after_the_main_tasks():
    first = date(2026, 12, 31)
    paused = [replace(route("PDL", code), kind="domestic", status="dormant", demand_pax_month=900)
              for code in ("TER", "FLW", "SMA", "CVU", "OPO")]
    active = replace(route("LIS", "OPO", pax=1), kind="domestic", last_observed_at=db.utcnow())
    pool = [*paused, active, route("FAO", "DUB", status="dormant")]

    def wanted(day=first, daily=True, limit=2):
        return plan.plan(pool, today=day, daily=daily, months_ahead=3, daily_months_ahead=6,
                         deep_routes=1, domestic_recovery_routes=limit)

    assert len(wanted(daily=False).tasks) == 3
    assert len(wanted(limit=0).tasks) == 6
    assert len(wanted(limit=10).tasks) == 21
    got = set()
    for i in range(3):
        today = first + timedelta(days=i)
        result = wanted(today)
        assert result.deep == {active.key}
        assert len(result.tasks) == len(set(result.tasks)) == 12
        assert list(result.tasks[:6]) == [(active, m) for m in departure_months(today, 6)]
        assert len(result.recovery) == 2 and "2 dormant domestic routes" in result.describe()
        for key in result.recovery:
            assert [m for r, m in result.tasks if r.key == key] == list(departure_months(today, 3))
        got.update(result.recovery)
    assert got == {r.key for r in paused}


@respx.mock
@pytest.mark.parametrize("case", ["fresh", "partial", "mixed", "old", "today", "unknown", "wrong_airport",
                                  "stop", "missing", "empty", "error", "excluded"])
def test_only_a_new_usable_response_can_recover_a_domestic_route(project, collection_clock, case):
    now = db.utcnow()
    conn = pipeline.open_db(project)
    db.insert_route(conn, origin="PDL", destination="TER", city_pt="Terceira", kind="domestic",
                    discovered_at=now - timedelta(days=50), destination_airports="TER")
    db.set_route_status(conn, [("PDL", "TER")], "dormant")
    if case == "excluded":
        project.config.routes.exclusions.append("PDL-TER")
    asked = []
    empty = {"success": True, "currency": "eur", "data": []}

    def respond(request):
        p = request.url.params
        if p["origin"] != "PDL" or p["destination"] != "TER":
            return httpx.Response(200, json=empty)
        month = p["departure_at"]
        asked.append(month)
        if case == "error" or (case == "partial" and month == "2026-12"):
            return httpx.Response(200, json={"success": False, "error": "failed"})
        if month != ("2026-10" if case == "today" else "2026-11") or case == "empty":
            return httpx.Response(200, json=empty)
        response = offer(p)
        item = response["data"][0]
        found = now.date() - timedelta(days=6 if case == "old" else 1)
        item["link"] = item["link"].replace("14102026", found.strftime("%d%m%Y"))
        item["airline"] = "SP"
        if case == "mixed":
            response["data"].append({**item, "price": 2, "destination_airport": "FLW"})
        if case == "stop":
            item["return_transfers"] = 1
        if case == "wrong_airport":
            item["destination_airport"] = "FLW"
        if case == "unknown":
            item["return_transfers"] = None
        if case == "missing":
            item.pop("link")
        if case == "today":
            item["departure_at"] = now.isoformat()
            item["return_at"] = (now + timedelta(days=4)).isoformat()
            item["link"] = f"/search/PDL2410TER28101?t=x&search_date={found:%d%m%Y}"
        return httpx.Response(200, json=response)

    respx.get(API_URL).mock(side_effect=respond)
    summary = pipeline.run_collect(project, conn, now=now)
    assert summary.plan.daily
    assert sorted(asked) == ([] if case == "excluded" else ["2026-10", "2026-11", "2026-12"])
    eligible = case in ("fresh", "partial", "mixed")
    if case in ("mixed", "wrong_airport"):
        raw = archive.items(archive.read(project.object_store, summary.archive_key))
        assert any(o["destination_airport"] == "FLW" for o in raw)
        assert summary.n_observations == int(eligible)
    assert summary.reactivated == (("PDL-TER",) if eligible else ())
    assert routes.get_route(conn, project.config.routes, "PDL-TER").status == ("active" if eligible else "dormant")
    if case == "partial":
        assert summary.status == "partial"
    returned = [o.price for o in pipeline.latest_offers(project, conn, now)[1] if o.route_key == "PDL-TER"]
    assert returned == ([80] if eligible else [])
    if eligible:
        assert not pipeline.run_dormancy(project, conn, summary, now)
    else:
        assert routes.get_route(conn, project.config.routes, "PDL-TER").last_observed_at is None
    plan_next = pipeline.collection_plan(project, conn, now.date(), daily=False, now=now)
    assert ("PDL-TER" in {r.key for r, _ in plan_next.tasks}) == eligible
    assert not plan_next.recovery
    files = site_data.build_export(project, conn, now, new_links=False).files
    route_page = next(r for r in files["routes.json"]["routes"] if r["key"] == "PDL-TER")
    assert [day["price"] for day in route_page["calendar"]] == returned
