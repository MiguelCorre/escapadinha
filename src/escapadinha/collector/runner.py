"""Runs one collection pass over the active routes and stores the observations."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date

from escapadinha import archive
from escapadinha.collector import answers, pauses
from escapadinha.collector.base import NotAttempted, PriceSource
from escapadinha.collector.plan import Plan
from escapadinha.models import Observation, Route
from escapadinha.storage import db
from escapadinha.storage.objects import ObjectStore


@dataclass(frozen=True)
class RunSummary:
    run_id: int
    status: str
    n_requests: int
    n_observations: int     # offers admitted from the source
    n_new: int              # of those, stored for the first time
    n_repeated: int         # already stored: last_seen_at/seen_count updated
    archive_key: str | None
    errors: list[str]
    plan: Plan              # what the run asked for: the day's pass or not (D42)
    reactivated: tuple[str, ...] = ()
    skipped: int = 0       # counted as missing scopes, never as requests
    missing: int = 0
    refused: bool = False

    @property
    def degraded(self) -> bool:
        """Only a complete pass with at least 90% answered can release new deals."""
        return (self.status == "failed" or self.refused or self.skipped > 0
                or 10 * self.missing > self.n_requests)


def collect(conn: sqlite3.Connection, source: PriceSource, plan: Plan, *,
            store: ObjectStore, workers: int = 1,
            recovery_offers: Callable[[Route, date, list[Observation]], list[Observation]] | None = None) -> RunSummary:
    """One request per (route, month) of the plan, each with the route's rules, `workers` at a
    time (the source's rate limiter caps requests per minute). Results are stored in request
    order on this thread (SQLite connections are per-thread). A failing request is recorded
    and skipped. All responses go to one archive object."""
    run_id = db.start_run(conn, source.name)
    n_observations = n_new = 0
    errors: list[str] = []
    answered: set[str] = set()
    failed: set[str] = set()
    responses: list[dict] = []
    recovered: set[tuple[str, str]] = set()
    tasks = list(plan.tasks)
    skipped_scopes: set[str] = set()
    stopped = ""
    paused = pauses.active(conn, source.name, db.utcnow())
    refused = paused is not None

    def fetch(task):
        route, month = task
        if paused:
            return None, NotAttempted(f"paused until {paused.isoformat()}")
        try:
            return source.fetch(route.origin, route.destination, month,
                                rules=route.rules), None
        except Exception as exc:  # one bad route/month must not lose the rest of the run
            return None, exc

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for (route, month), (fetched, exc) in zip(tasks, pool.map(fetch, tasks)):
            scope = answers.key(route.origin, route.destination, month)
            if exc is not None:
                failed.add(scope)
                if isinstance(exc, NotAttempted):
                    skipped_scopes.add(scope)
                    stopped = str(exc)
                else:
                    if pauses.cache_refusal(conn, exc, db.utcnow()):
                        refused = True
                    errors.append(f"{route.key} {month:%Y-%m}: {exc}")
                continue
            answered.add(scope)
            responses.append(fetched.response)
            offers = fetched.observations
            if route.key in plan.recovery:
                offers = recovery_offers(route, month, offers) if recovery_offers else []
                if not offers:
                    continue
                recovered.add((route.origin, route.destination))
            stored = db.insert_observations(conn, run_id, offers)
            n_observations += len(offers)
            n_new += stored.new

    if tasks:
        answers.record(conn, source.name, run_id, answered, failed,
                       first_month=min(month for _, month in tasks), skipped=skipped_scopes)
    skipped = len(skipped_scopes)
    n_requests = len(tasks) - skipped
    if skipped:
        errors.append(f"{skipped} route-months skipped: {stopped}")
    archive_key = None
    try:
        archive_key = archive.write_run(store, conn, run_id, responses)
    except Exception as exc:  # prices are stored; say loudly that their payloads are not
        errors.append(f"archive: {exc}")
    if not errors:
        status = "ok"
    elif answered:
        status = "partial"
    else:
        status = "failed"
    db.finish_run(conn, run_id, status=status, n_requests=n_requests,
                  n_observations=n_observations, n_new=n_new, error="\n".join(errors) or None)
    if status in {"ok", "partial"}:
        db.touch_routes_observed(conn, run_id)
        if recovered:
            db.set_route_status(conn, sorted(recovered), "active")
    return RunSummary(run_id, status, n_requests, n_observations, n_new,
                      n_observations - n_new, archive_key, errors, plan,
                      tuple(f"{origin}-{dest}" for origin, dest in sorted(recovered)), skipped,
                      len(failed - answered), refused)
