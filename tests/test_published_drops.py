"""Only an actual export's published drops can bring checks forward."""

from dataclasses import replace
from datetime import timedelta

from escapadinha import pipeline, price_drops, routes, run_path, site_data
from escapadinha.collector import answers, hotlist, ryanair
from escapadinha.storage import db
from test_price_drops import CURRENT, NOW, PRIOR


def store(conn, offer):
    run = db.start_run(conn, offer.source, "airlines")
    db.insert_observations(conn, run, [offer])
    return db.observations_seen_since(conn, run)[0]


def published(project):
    conn = pipeline.open_db(project)
    current = store(conn, CURRENT)
    export = site_data.build_export(project, conn, NOW, new_links=False)
    matching = next(r for r in export.files["routes.json"]["routes"] if r["key"] == current.route_key)
    matching["drop"] = site_data._price_drop(price_drops.Drop(current, PRIOR[1], 3))
    assert pipeline._due_drops(conn, NOW + timedelta(hours=2), {}) == []
    run_path.record_full_path(project, conn, export, now=NOW)
    return conn, current, export


def test_a_successful_publication_records_one_follow_up_per_sighting_and_clears_old_ones(project):
    conn, current, export = published(project)
    month = current.departure_date.replace(day=1)
    trips = [(current.origin, current.destination, current.destination_airport, month)]
    for minutes in (-60, 0, 89, 361):
        assert pipeline._due_drops(conn, NOW + timedelta(minutes=minutes), {}) == []
    for minutes in (90, 120, 360):
        assert pipeline._due_drops(conn, NOW + timedelta(minutes=minutes), {}) == trips
    # Another successful deployment omitted the drop. It is no longer a target.
    for row in export.files["routes.json"]["routes"]:
        row.pop("drop", None)
    run_path.record_full_path(project, conn, export, now=NOW)
    assert pipeline._due_drops(conn, NOW + timedelta(hours=2), {}) == []


def test_last_answer_receipt_retires_a_drop_even_if_the_answer_was_empty(project):
    conn, current, _ = published(project)
    scope = answers.scope(current, airline=True)
    when = NOW + timedelta(hours=2)
    assert pipeline._due_drops(conn, when, {"latest": {scope: current.run_id}})
    assert not pipeline._due_drops(conn, when, {"failed": [scope]})
    assert not pipeline._due_drops(conn, when, {"latest": {scope: current.run_id + 1}})
    assert pipeline._due_drops(conn, when, {"latest": {"LIS-LTN/2026-11": current.run_id + 1}})
    newer = store(conn, replace(current, fetched_at=when))
    assert newer.id == current.id and newer.last_seen_at == when
    assert not pipeline._due_drops(conn, when + timedelta(hours=2), {})


def test_partial_or_stale_receipts_cannot_skip_a_rotation_group(project, monkeypatch):
    conn, current, _ = published(project)
    month = current.departure_date.replace(day=1)
    first, other = ("STN", "LTN")
    route = next(r for r in routes.active_routes(conn, project.config.routes) if r.key == current.route_key)
    group = hotlist.Group(tuple(hotlist.Pair(route, code) for code in (first, other)))
    answers.record(conn, ryanair.SOURCE, current.run_id, {answers.key("LIS", first, month)}, set(),
                   first_month=month)
    when = NOW + timedelta(hours=2)
    monkeypatch.setattr(db, "completed_results", lambda _, runs: {
        r: when - timedelta(minutes=30) for r in runs})
    monkeypatch.setattr(hotlist, "plan", lambda *_, **kw: kw)
    options = pipeline._hot_plan(project, conn, when)
    assert options["drop_trips"] and not options["just_answered"](group, month)
    answers.record(conn, ryanair.SOURCE, current.run_id,
                   {answers.key("LIS", other, month)}, set(), first_month=month)
    assert pipeline._hot_plan(project, conn, when)["just_answered"](group, month)
    assert not pipeline._hot_plan(project, conn, when + timedelta(hours=1))["just_answered"](group, month)
    # A full answer two passes ago still counts. Three passes ago does not.
    for offset in (1, 2):
        answers.record(conn, ryanair.SOURCE, current.run_id + offset,
                       {answers.key("LIS", f"XX{offset}", month)}, set(), first_month=month)
        assert pipeline._hot_plan(project, conn, when)["just_answered"](group, month) == (offset == 1)
