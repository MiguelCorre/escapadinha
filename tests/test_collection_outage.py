"""An unavailable cache must leave time for a healthy source and site expiry."""

from datetime import date, timedelta
from types import SimpleNamespace

import httpx
import pytest
import respx
import typer

from escapadinha import cli, pipeline, run_path
from escapadinha.collector import answers, ryanair, travelpayouts
from escapadinha.collector.base import NotAttempted
from escapadinha.storage import db
from test_airlines import TRIP, cache_offer, fare, mock_ryanair, payload
from test_daily_pass import configure, offer
from test_pipeline import EMPTY


@respx.mock
def test_request_budget_applies_before_a_retry(project):
    clock = [0.0]
    wait = []
    budget = travelpayouts.RequestBudget(lambda: clock[0])
    source = travelpayouts.TravelpayoutsSource("fake", currency="EUR", limit=20,
                                               budget=budget, sleep=wait.append)
    response = respx.get(travelpayouts.API_URL).mock(return_value=httpx.Response(
        503, headers={"Retry-After": "110"}))
    clock[0] = 11 * 60
    with pytest.raises(travelpayouts.TravelpayoutsError, match="time budget"):
        source._get({})
    assert response.call_count == 1 and not wait
    clock[0] = 12 * 60
    with pytest.raises(NotAttempted, match="time budget"):
        source._get({})
    assert response.call_count == 1


@respx.mock
def test_a_hanging_cache_cannot_use_the_job_budget(project, monkeypatch):
    # No real timeout, retry delay or rate limit.
    conn = pipeline.open_db(project)
    source = pipeline.price_source(project)
    sleeps = []
    source._sleep = sleeps.append
    monkeypatch.setattr(pipeline, "price_source", lambda ctx: source)
    route = respx.get(travelpayouts.API_URL).mock(side_effect=httpx.ReadTimeout("hung"))
    summary = pipeline.run_collect(project, conn)
    assert summary.status == "failed"
    assert 0 < summary.n_requests == route.call_count < len(summary.plan.tasks)
    assert not sleeps
    log = answers.read(conn, source.name)
    assert not log["latest"] and len(log["failed"]) == len(summary.plan.tasks)
    assert db.get_meta_json(conn, pipeline.DAILY_PASS) == {}


@pytest.mark.parametrize("wall", [403, 429])
@respx.mock
def test_cache_refusal_stops_the_pass_without_retry(project, wall, monkeypatch):
    project.config.collector.workers = 1
    conn = pipeline.open_db(project)
    source = pipeline.price_source(project)
    waits = []
    source._sleep = waits.append
    monkeypatch.setattr(pipeline, "price_source", lambda ctx: source)
    route = respx.get(travelpayouts.API_URL)
    route.mock(side_effect=[httpx.Response(200, json=EMPTY)] + [httpx.Response(wall) for _ in range(90)])
    summary = pipeline.run_collect(project, conn)
    assert summary.status == "partial" and not waits
    assert route.call_count == summary.n_requests == 2
    assert any("skipped" in error for error in summary.errors)
    log = answers.read(conn, source.name)
    assert len(log["latest"]) == 1 and len(log["failed"]) == len(summary.plan.tasks) - 1
    assert db.get_meta_json(conn, pipeline.DAILY_PASS) == {}


@respx.mock
def test_an_airline_refusal_after_an_answer_keeps_the_good_result(project, collection_clock):
    conn = pipeline.open_db(project)
    cache_offer(conn, 120)
    mock_ryanair()
    assert pipeline.run_airlines(project, conn).status == "ok"
    now = db.utcnow() + timedelta(minutes=30)
    collection_clock(now)
    example = fare(*TRIP, 49.99, int((now - timedelta(minutes=30)).timestamp() * 1000))

    def reply(request):
        month = request.url.params["outboundDepartureDateFrom"][:7]
        if month == "2026-12":
            return httpx.Response(403)
        return httpx.Response(200, json=payload(example) if month == "2026-11" else payload())

    wall = respx.get(ryanair.API_URL).mock(side_effect=reply)
    previous_calls = wall.call_count
    summary = pipeline.run_airlines(project, conn)
    assert summary.status == "blocked" and summary.paused_until and not summary.reactivated
    assert pipeline.run_airlines(project, conn).status == "paused"
    assert wall.call_count - previous_calls == 3
    row = conn.execute("SELECT status FROM fetch_runs WHERE id = ?", (summary.run_id,)).fetchone()
    assert row["status"] == "partial"
    def prices(when):
        return [o.price for o in pipeline.latest_offers(project, conn, when)[1] if o.source == "ryanair"]
    assert prices(now) == [49.99]
    assert prices(now + timedelta(hours=project.config.airlines.ryanair.answer_hours + 1)) == []


@respx.mock
def test_partial_daily_pass_retries_just_failed_distant_months_until_they_answer(
        project, collection_clock):
    project = configure(project, daily_months_ahead=6)
    conn = pipeline.open_db(project)
    now = db.utcnow()
    failed = {"LIS-LON", "OPO-PAR"}
    def reply(request):
        p = request.url.params
        route = f"{p['origin']}-{p['destination']}"
        if route in failed and p["departure_at"] == "2027-02":
            return httpx.Response(200, json={"success": False})
        return httpx.Response(200, json=offer(p))

    respx.get(travelpayouts.API_URL).mock(side_effect=reply)
    first = pipeline.run_collect(project, conn)
    assert first.plan.daily and first.status == "partial" and first.n_requests == 60
    assert db.get_meta_json(conn, pipeline.DAILY_PASS)["run"] == first.run_id
    for minutes, expected in ((30, 2), (60, 1), (90, 0)):
        failed.discard("OPO-PAR" if minutes == 30 else "LIS-LON")
        collection_clock(now + timedelta(minutes=minutes))
        check = pipeline.run_collect(project, conn)
        assert not check.plan.daily and check.n_requests == 30 + expected
        assert len(set((r.key, m) for r, m in check.plan.tasks)) == 30 + expected
    _, rows = pipeline.latest_offers(project, conn, db.utcnow())
    assert len([o for o in rows if o.departure_date.replace(day=1) == date(2027, 2, 1)]) == 10


@respx.mock
def test_budget_is_checked_again_after_waiting_for_a_slot(project):
    clock = [0.0]
    def wait(seconds):
        clock[0] += seconds

    limiter = travelpayouts.RateLimiter(1, clock=lambda: clock[0], sleep=wait)
    source = travelpayouts.TravelpayoutsSource("fake", currency="EUR", limit=20,
        budget=travelpayouts.RequestBudget(lambda: clock[0]), limiter=limiter)
    route = respx.get(travelpayouts.API_URL).mock(return_value=httpx.Response(200, json=EMPTY))
    clock[0] = 11 * 60
    assert source._get({}) == EMPTY
    with pytest.raises(NotAttempted, match="time budget"):
        source._get({})
    assert clock[0] == 12 * 60 and route.call_count == 1


@pytest.mark.parametrize(("failures", "degraded"), [(3, False), (4, True), (29, True)])
@respx.mock
def test_daily_pass_and_release_have_the_same_health_threshold(project, failures, degraded):
    project.config.collector.workers = 1
    conn = pipeline.open_db(project)
    route = respx.get(travelpayouts.API_URL)
    route.mock(side_effect=[httpx.Response(200, json={"success": False}) for _ in range(failures)]
              + [httpx.Response(200, json=EMPTY) for _ in range(30 - failures)])
    summary = pipeline.run_collect(project, conn)
    assert summary.n_requests == 30 and summary.skipped == 0 and summary.status == "partial"
    assert summary.degraded is degraded
    assert bool(db.get_meta_json(conn, pipeline.DAILY_PASS)) is not degraded


@respx.mock
def test_a_refusal_on_the_last_request_is_still_degraded(project):
    project.config.collector.workers = 1
    conn = pipeline.open_db(project)
    route = respx.get(travelpayouts.API_URL)
    route.mock(side_effect=[httpx.Response(200, json=EMPTY) for _ in range(29)] + [httpx.Response(429)])
    summary = pipeline.run_collect(project, conn)
    assert summary.status == "partial" and not summary.skipped and summary.degraded
    assert db.get_meta_json(conn, pipeline.DAILY_PASS) == {}
    assert pipeline.run_collect(project, conn).n_requests == 0


@respx.mock
def test_three_interrupted_passes_cover_every_scope_without_repeating_the_first_twelve(
        project, collection_clock):
    project.config.collector.workers = 1
    conn = pipeline.open_db(project)
    now = db.utcnow()
    count = 0
    answered = set()
    def reply(request):
        nonlocal count
        count += 1
        if count % 13 == 0:
            return httpx.Response(429)
        p = request.url.params
        answered.add((p["origin"], p["destination"], p["departure_at"]))
        return httpx.Response(200, json=EMPTY)

    respx.get(travelpayouts.API_URL).mock(side_effect=reply)
    for n in range(3):
        collection_clock(now + timedelta(minutes=30*n))
        run = pipeline.run_collect(project, conn)
        assert run.plan.daily and run.n_requests == 13 and run.skipped == 17
    assert len(answered) == 30


@respx.mock
def test_open_promotion_checked_before_the_retry_backlog(project):
    from test_review import rendered_deal
    project.config.collector.workers = 1
    conn = pipeline.open_db(project)
    deal_id = rendered_deal(project, conn)
    _, obs = db.get_deal(conn, deal_id)
    now = db.utcnow()
    answers.record(conn, project.config.collector.source, 1, set(), {"OPO-PAR/2026-11"},
                   first_month=now.date())
    for daily in (True, False):
        plan = pipeline.collection_plan(project, conn, now.date(), daily=daily, now=now)
        route, month = plan.tasks[0]
        assert (route.key, month) == (obs.route_key, obs.departure_date.replace(day=1))


@pytest.mark.parametrize("degraded", [False, True])
def test_an_outage_updates_the_site_and_releases_nothing_new(monkeypatch, degraded):
    """The full path still withdraws, renders again and deploys. New slides, partner links,
    approvals and posts wait for a healthy run, and the job fails so that somebody looks."""
    calls = []

    def step(name, result=None):
        def run(*args, **kwargs):
            calls.append((name, kwargs))
            return result
        return run

    for name in ("_warn_if_late", "routes_upkeep", "_warn_if_daily_pass_missed", "recheck_cmd", "detect",
                 "publish_due", "render_deals", "_rerender_stale", "_site_deploy"):
        monkeypatch.setattr(cli, name, step(name))
    for name in ("_airlines", "_probe_import", "_probe_wanted", "_enrich", "_special_offers"):
        monkeypatch.setattr(cli, name, step(name, name))
    monkeypatch.setattr(cli, "_auto_approve", step("_auto_approve", []))
    monkeypatch.setattr(cli, "_export_site_data", lambda out, new_links, prices: calls.append(
        ("_export_site_data", {"new_links": new_links, "prices": prices})))
    monkeypatch.setattr(cli, "_site_build", step("_site_build", SimpleNamespace(installed=False)))
    monkeypatch.setattr(cli, "_collect", lambda: SimpleNamespace(
        run_id=1, status="partial", n_requests=1, n_observations=0, n_new=0, degraded=degraded,
        errors=[], plan=SimpleNamespace(describe=lambda: "routine")))
    monkeypatch.setattr(cli, "_ctx", lambda: (None, None))
    monkeypatch.setattr(cli, "_site_configured", lambda ctx: True)
    monkeypatch.setattr(cli.pipeline, "mirror_local_files", lambda ctx, conn: [])
    monkeypatch.setattr(run_path, "decide", lambda *a, **k: run_path.PathDecision(True, "x", "prices"))
    monkeypatch.setattr(run_path, "record_full_path", step("record_full_path"))
    if degraded:
        with pytest.raises(typer.Exit) as stopped:
            cli._pipeline_steps(render=True, full=True, report=[])
        assert stopped.value.exit_code == 1
    else:
        cli._pipeline_steps(render=True, full=True, report=[])
    done = dict(calls)
    release = {"_enrich", "_special_offers", "publish_due", "render_deals", "_auto_approve"}
    assert release & done.keys() == (set() if degraded else release)
    assert done["_export_site_data"] == {"new_links": not degraded, "prices": "prices"}
    assert {"_airlines", "recheck_cmd", "detect", "_rerender_stale", "_site_build",
            "_site_deploy"} <= done.keys()
    assert done["record_full_path"] == {"degraded": degraded}
