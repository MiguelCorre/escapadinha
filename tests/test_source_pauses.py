"""Source pauses apply to the scheduled pass, live rechecks and automatic approvals."""

from datetime import date, timedelta

import httpx
import pytest
import respx

from escapadinha import i18n_pt, pipeline
from escapadinha.collector import pauses, ryanair, travelpayouts
from escapadinha.review import ReviewError
from escapadinha.storage import db
import clock
from test_airlines import cache_offer, mock_ryanair
from test_auto_review import clone_candidate
from test_pipeline import mock_api, seed_history
from test_review import rendered_deal


def airline_candidate(project, conn):
    seed_history(conn, days=25, price=100)
    cache_offer(conn, 120, trip=(date(2026, 11, 10), date(2026, 11, 13)))
    mock_api()
    mock_ryanair()
    pipeline.run_collect(project, conn)
    assert pipeline.run_airlines(project, conn).n_observations == 1
    _, results = pipeline.run_detect(project, conn)
    [deal_id] = next(r.deal_ids for r in results if r.route == "LIS-LON")
    assert db.get_deal(conn, deal_id)[1].source == ryanair.SOURCE
    pipeline.ensure_affiliate_links(project, conn, [db.get_deal(conn, deal_id)])
    db.set_deal_status(conn, deal_id, "rendered")
    project.config.review.auto_approve.require_airline_history = False
    return deal_id


@pytest.mark.parametrize("status", [403, 429, 200])
@respx.mock
def test_live_airline_refusal_pauses_all_checks(project, status, collection_clock):
    conn = pipeline.open_db(project)
    deal_id = airline_candidate(project, conn)
    clone_candidate(conn, deal_id, 1)
    wall = respx.get(ryanair.API_URL).mock(return_value=httpx.Response(status, html="refused"))
    before = wall.call_count
    now = db.utcnow()
    results = pipeline.run_auto_approve(project, conn, now)
    assert len(results) == 2 and not any(r.approved for r in results)
    assert all("pausa" in r.reason for r in results)
    assert wall.call_count - before == 1
    assert pipeline.airline_pause(conn, ryanair.SOURCE, now) == now + timedelta(hours=24)
    assert pipeline.run_airlines(project, conn).status == "paused"
    with pytest.raises(ReviewError, match="pausa"):
        pipeline.price_now(project, conn, deal_id, now)
    with pytest.raises(ReviewError, match="pausa"):
        pipeline.live_check(project, conn, deal_id, now)
    assert wall.call_count - before == 1
    assert db.get_deal(conn, deal_id)[0].status == "rendered"
    collection_clock(now + timedelta(hours=24))
    mock_ryanair()
    assert pipeline.price_now(project, conn, deal_id).valid


@respx.mock
def test_scheduled_airline_pause_prevents_a_later_approval(project):
    conn = pipeline.open_db(project)
    deal_id = airline_candidate(project, conn)
    wall = respx.get(ryanair.API_URL).mock(return_value=httpx.Response(403))
    assert pipeline.run_airlines(project, conn).status == "blocked"
    before = wall.call_count
    [result] = pipeline.run_auto_approve(project, conn)
    assert result.deal_id == deal_id and not result.approved and "pausa" in result.reason
    assert wall.call_count == before


@pytest.mark.parametrize("status", [403, 429])
@respx.mock
def test_cache_refusal_protects_the_remaining_approvals_and_next_collection(
        project, status, collection_clock):
    conn = pipeline.open_db(project)
    deal_id = rendered_deal(project, conn)
    clone_candidate(conn, deal_id, 1)
    wall = respx.get(travelpayouts.API_URL).mock(return_value=httpx.Response(
        status, headers={"Retry-After": "2400"}))
    before = wall.call_count
    now = db.utcnow()
    results = pipeline.run_auto_approve(project, conn)
    assert len(results) == 2 and not any(r.approved for r in results)
    assert wall.call_count - before == 1
    until = i18n_pt.lisbon_from(now + timedelta(minutes=40))
    collection_clock(now + timedelta(minutes=30))
    with pytest.raises(ReviewError, match=f"pausa até {until}"):
        pipeline.price_now(project, conn, deal_id)
    summary = pipeline.run_collect(project, conn)
    assert summary.degraded and summary.n_requests == 0
    assert wall.call_count - before == 1
    collection_clock(now + timedelta(minutes=40))
    mock_api()
    assert pipeline.price_now(project, conn, deal_id).valid
    assert not pipeline.run_collect(project, conn).degraded


@pytest.mark.parametrize(("asked", "wait"), [
    ("2400", timedelta(minutes=40)),
    ("604800", timedelta(days=7)),
    ("604801", None), ("1792056600", None), ("1792056600000", None), ("9" * 30, None),
    ("Sat, 24 Oct 2026 13:00:00 GMT", timedelta(hours=1)),
    ("Sat, 24 Oct 2026 11:00:00 GMT", None), ("Sat, 24 Oct 2099 12:00:00 GMT", None),
    ("2026-10-24T13:00:00Z", None), ("Sat, 24 Oct 2026 13:00:00", None),
    ("Sat, 99 Oct 2026 13:00:00 GMT", None), ("soon", None), ("-30", None), (None, None),
])
def test_only_a_wait_of_up_to_a_week_extends_a_pause(asked, wait):
    """A timestamp in `Retry-After` must not stop the prices for a week (D112)."""
    now = clock.ANCHOR
    minimum = timedelta(minutes=30)
    assert pauses.retry_at(now, asked, minimum) == now + (wait or minimum)


@respx.mock
def test_a_failing_source_costs_one_request_for_each_waiting_deal(project):
    """The approvals run on the full path's clock: a server error leaves the deal for the next
    path, without the collection's retries and waits (D112)."""
    conn = pipeline.open_db(project)
    deal_id = rendered_deal(project, conn)
    for n in (1, 2):
        clone_candidate(conn, deal_id, n)
    wall = respx.get(travelpayouts.API_URL).mock(return_value=httpx.Response(
        503, headers={"Retry-After": "0"}))
    before = wall.call_count
    results = pipeline.run_auto_approve(project, conn)
    assert len(results) == 3 and all("HTTP 503" in r.reason for r in results)
    assert wall.call_count - before == 3


@pytest.mark.parametrize(("status", "minutes"), [(403, 30), (429, 1)])
def test_a_refusal_that_names_no_wait_pauses_for_the_minimum(project, status, minutes):
    """A 403 waits through the collection cycle, a 429 one rate window (D111)."""
    conn = pipeline.open_db(project)
    now = clock.ANCHOR
    refused = travelpayouts.TravelpayoutsError("no", kind="http", status=status)
    until = now + timedelta(minutes=minutes)
    assert pauses.cache_refusal(conn, refused, now) == until
    assert pauses.active(conn, travelpayouts.SOURCE, until - timedelta(seconds=1)) == until
    assert pauses.active(conn, travelpayouts.SOURCE, until) is None


def test_a_later_refusal_can_only_lengthen_a_pause(project):
    """Requests already on their way answer after the first refusal."""
    conn = pipeline.open_db(project)
    now = clock.ANCHOR

    def refuse(status, wait=None):
        return pauses.cache_refusal(conn, travelpayouts.TravelpayoutsError(
            "no", kind="http", status=status, retry_after=wait), now)

    assert refuse(403, "2400") == now + timedelta(minutes=40)
    assert refuse(429) == now + timedelta(minutes=40)
    assert pauses.active(conn, travelpayouts.SOURCE, now) == now + timedelta(minutes=40)
    assert refuse(429, "3600") == now + timedelta(hours=1)
    assert pauses.active(conn, travelpayouts.SOURCE, now) == now + timedelta(hours=1)
