"""Wires storage to collector, detector, photos, renderer and captions. One function per CLI step."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from functools import partial
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Protocol

import httpx

from escapadinha import (archive, auto_review, demand, detector, discovery, i18n_pt, instagram, outcomes, posting,
                         price_drops, review_events, routes, telegram)
from escapadinha.affiliate import AffiliateError, PartnerLinksClient, valid_partner_url
from escapadinha.articles import Article
from escapadinha.captions import deal_caption, guide_caption, whatsapp_text
from escapadinha.collector import plan as collector_plan
from escapadinha.collector.runner import RunSummary, collect
from escapadinha.collector.base import Fetched, NotAttempted, departure_months
from escapadinha.collector import graphql
from escapadinha.collector.catalogue import TravelpayoutsCatalogue
from escapadinha.collector.eurostat import EurostatClient, EurostatError
from escapadinha.collector import eurostat
from escapadinha.collector import answers, coverage, hotlist, pauses, ryanair
from escapadinha.collector.ryanair import RyanairError, RyanairSource
from escapadinha.collector.travelpayouts import (
    RateLimiter, TravelpayoutsError, TravelpayoutsSource, calendar_search_matches, request_params,
)
from escapadinha.config import DESTINATION_PROGRAMMES, Context, DetectorConfig
from escapadinha.guides import load_guide
from escapadinha.models import Deal, Observation, Photo, Post, Promotion, Route, RouteRules
from escapadinha.photos import PhotoSourceError, PixabayClient, fetch_photo, photo_number
from escapadinha import probe
from escapadinha.probe import results as probe_results
from escapadinha.probe import wanted as probe_wanted
from escapadinha.presentation import (DealView, OtherDate, PhotoCredit, booking_url,
                                      build_deal_view, other_date)
from escapadinha.recheck import (Recheck, comparison_quotes, probe_contradiction,
                                 promotion_expiry, recheck, scheduled_recheck)
from escapadinha.review import DECISION_PT, STATUS_PT, ReviewError, UnknownDeal, check_decision
from escapadinha.renderer import SlideRenderer
from escapadinha.storage import db, sync
from escapadinha.storage.mirror import Mirror
from escapadinha.storage.objects import md5
from escapadinha.storage.s3 import STORE_ERRORS


def open_db(ctx: Context) -> sqlite3.Connection:
    """Connect, migrate, archive payloads left by migration 7, apply config's route settings."""
    conn = db.connect(ctx.db_path)
    db.init(conn)
    archive.flush_legacy(conn, ctx.object_store)
    routes.sync(conn, ctx.config.routes, db.utcnow())
    return conn


def route_for(ctx: Context, conn: sqlite3.Connection, key: str) -> Route:
    return routes.get_route(conn, ctx.config.routes, key)


def lisbon_today() -> date:
    return db.utcnow().astimezone(i18n_pt.LISBON).date()


# --- collect ------------------------------------------------------------------

DAILY_PASS = "collector.daily_pass"   # meta: the latest daily pass, {"day": Lisbon date, "run": id} (D42)


def _recent_empty(ctx: Context, conn: sqlite3.Connection, now: datetime) -> frozenset[str]:
    """Space only completed, successful near-month checks of airline-only routes."""
    c = ctx.config.collector
    log = answers.receipts(conn, c.source)
    if not c.empty_cache_hours or not log.latest:
        return frozenset()
    finished = db.completed_results(conn, log.latest.values())
    recent = coverage.recent_runs(finished, now, timedelta(hours=c.empty_cache_hours))
    today = now.astimezone(i18n_pt.LISBON).date()
    quiet = db.airline_only_routes(conn, ryanair.SOURCE, c.source,
                                   now - timedelta(days=collector_plan.COVERAGE_WINDOW))
    return log.recent_empty(quiet, departure_months(today, c.months_ahead), recent)


def collection_plan(ctx: Context, conn: sqlite3.Connection, today: date, *,
                    daily: bool, now: datetime | None = None) -> collector_plan.Plan:
    """Read-only plan, shared by the collector and the coverage audit."""
    c = ctx.config.collector
    evidence = {}
    if daily and c.extra_deep_routes and c.daily_months_ahead > c.months_ahead:
        evidence = db.route_found_days(conn, c.source, before=today, months=c.months_ahead,
                                       days=collector_plan.COVERAGE_WINDOW)
    deal_months = {(o.route_key, o.departure_date.replace(day=1)) for _, o in db.recheckable_deals(conn)}
    return collector_plan.plan(routes.included_routes(conn, ctx.config.routes), today=today,
                               daily=daily, months_ahead=c.months_ahead,
                               daily_months_ahead=c.daily_months_ahead, deal_months=deal_months,
                               deep_routes=c.deep_routes, extra_deep_routes=c.extra_deep_routes,
                               domestic_recovery_routes=c.domestic_recovery_routes,
                               previous=answers.receipts(conn, c.source),
                               found_days=evidence, recent_empty=(
                                   _recent_empty(ctx, conn, now or db.utcnow()) if not daily else frozenset()))


def run_collect(ctx: Context, conn: sqlite3.Connection, now: datetime | None = None) -> RunSummary:
    """One collection run: the day's pass when due (D42), else every run's months. A daily pass
    is recorded after at least 90% of its requests succeeded (otherwise the next run retries)."""
    now = now or db.utcnow()
    c = ctx.config.collector
    last = db.get_meta_json(conn, DAILY_PASS).get("day")
    daily = collector_plan.daily_pass_due(date.fromisoformat(last) if last else None, now,
                                          c.daily_pass_hour)
    today = now.astimezone(i18n_pt.LISBON).date()
    asked = collection_plan(ctx, conn, today, daily=daily, now=now)
    screened = partial(coverage.recovery_offers, source=c.source, cfg=ctx.config.detector, now=now)
    summary = collect(conn, price_source(ctx), asked, store=ctx.object_store, workers=c.workers,
                      recovery_offers=screened)
    # Do not let a near-total provider outage consume the day's only wide pass.
    if daily and not summary.degraded:
        db.set_meta(conn, DAILY_PASS, json.dumps({"day": today.isoformat(), "run": summary.run_id}))
    return summary


# --- the run's own-row steps (D63) ------------------------------------------------------

class StepSummary(Protocol):
    """What a run step did: its errors (printed under its line) and its one line in the run's
    report. `line()` is `describe()` unless the step names itself first (the airlines)."""

    errors: list[str]

    def describe(self) -> str: ...

    def line(self) -> str:
        return self.describe()


@dataclass(frozen=True)
class StepFailed(StepSummary):
    """A step that raised: one red line in the report, and the run goes on."""

    label: str
    error: str                  # "Type: message"
    errors: list[str] = field(default_factory=list)

    def describe(self) -> str:
        return f"{self.label}: failed ({self.error})"


@dataclass
class StepRun:
    """A step's run row while its items run: `run_step` opens and closes it, the step records
    each item on it (`store` / `answer` / `fail`)."""

    run_id: int
    responses: list[dict] = field(default_factory=list)   # archived with the run (D18)
    errors: list[str] = field(default_factory=list)
    n_requests: int = 0
    n_observations: int = 0
    n_new: int = 0
    answered: int = 0           # items that answered (the rest are in `errors`)
    stopped: bool = False       # a wall ended the pass (D13, D47): keep prior successes
    cut: bool = False           # items were left without a request (`fail`)

    def answer(self, response: dict, *, observations: int = 0, new: int = 0) -> None:
        self.responses.append(response)
        self.n_observations += observations
        self.n_new += new
        self.answered += 1

    def store(self, conn: sqlite3.Connection, response: dict,
              observations: list[Observation]) -> None:
        """An item that brought prices: stored under the run, counted, its answer archived."""
        stored = db.insert_observations(conn, self.run_id, observations)
        self.answer(response, observations=len(observations), new=stored.new)

    def fail(self, label: str, exc: Exception) -> None:
        """An item without an answer. One the pass never asked (its budget ended, or the API
        refused another, D112) is no request, and one line says why for all of them."""
        if not isinstance(exc, NotAttempted):
            self.errors.append(f"{label}: {exc}")
            return
        self.n_requests -= 1
        if not self.cut:
            self.errors.append(f"stopped: {exc}")
        self.cut = True

    def status(self) -> str:
        """The row's status: ok without errors, partial when some item answered, else failed."""
        if not self.errors and not self.stopped:
            return "ok"
        return "partial" if self.answered else "failed"


class RunStep(Protocol):
    """One of the run's steps with their own run row that never fail the run (D63): the
    airlines (D47), the probe's import (D48), the enrichment (D43), the special offers (D46).
    `run_step` calls `plan`, opens the row, `run`, archives, `finish`, closes the row."""

    name: str                   # the run row's source
    scope: str                  # the run row's scope
    label: str                  # the report's name for it: "<label>: failed (…)"

    def plan(self, ctx: Context, conn: sqlite3.Connection, now: datetime) -> StepSummary | None:
        """Before any run row: a summary when there is nothing to ask, else None."""
        return None

    def run(self, ctx: Context, conn: sqlite3.Connection, run: StepRun, now: datetime) -> None:
        """The items, each recorded on `run`; an item's failure is `run.fail`, never a raise."""

    def archived(self, ctx: Context, run: StepRun) -> None:
        """After the archive is written (a failure here counts as the archive's)."""
        return None

    def finish(self, ctx: Context, conn: sqlite3.Connection, run: StepRun, status: str,
               now: datetime) -> StepSummary:
        """Before the row is closed with `status`: the step's own bookkeeping, its summary."""


def guard(label: str, call: Callable[[], StepSummary]) -> StepSummary:
    """The step's summary, or `StepFailed` when it raised: never fails the run."""
    try:
        return call()
    except Exception as exc:
        return StepFailed(label, f"{type(exc).__name__}: {exc}")


def run_step(ctx: Context, conn: sqlite3.Connection, step: RunStep,
             now: datetime | None = None) -> StepSummary:
    """Run one own-row step (D63): its plan, its run row (`step.name`, `step.scope`), its
    items, one archive object with their answers, the row's status and counts. Never raises:
    an unexpected error closes the row as failed and comes back as `StepFailed`."""
    now = now or db.utcnow()
    return guard(step.label, lambda: _run_step(ctx, conn, step, now))


def _run_step(ctx: Context, conn: sqlite3.Connection, step: RunStep,
              now: datetime) -> StepSummary:
    early = step.plan(ctx, conn, now)
    if early is not None:
        return early
    run = StepRun(db.start_run(conn, step.name, scope=step.scope))
    try:
        step.run(ctx, conn, run, now)
        _archive_step(ctx, conn, step, run)
        status = run.status()
        summary = step.finish(ctx, conn, run, status, now)
    except Exception as exc:   # the row never stays open; `guard` reports the error
        run.errors.append(f"{type(exc).__name__}: {exc}")
        _close_run(conn, run, "failed")
        raise
    _close_run(conn, run, status)
    return summary


def _archive_step(ctx: Context, conn: sqlite3.Connection, step: RunStep, run: StepRun) -> None:
    try:
        archive.write_run(ctx.object_store, conn, run.run_id, run.responses)
        step.archived(ctx, run)
    except Exception as exc:  # what was stored stays; say loudly that its payloads are not
        run.errors.append(f"archive: {exc}")


def _close_run(conn: sqlite3.Connection, run: StepRun, status: str) -> None:
    db.finish_run(conn, run.run_id, status=status, n_requests=run.n_requests,
                  n_observations=run.n_observations, n_new=run.n_new,
                  error="\n".join(run.errors) or None)

# --- the airlines' own fares (D47) ---------------------------------------------

AIRLINE_CURSOR = "airlines.{}.cursor"     # meta: {"cursor": n}: where the rotation continues


@dataclass(frozen=True)
class AirlinesSummary(StepSummary):
    """What the airline step did: its own run row (scope `airlines`), or why nothing was asked."""

    source: str
    run_id: int | None          # None: nothing asked (disabled, paused, no pairs known)
    status: str                 # ok | partial | failed | blocked | paused | disabled | empty
    n_requests: int
    n_observations: int
    n_new: int
    errors: list[str]
    plan: hotlist.HotPlan | None = None
    paused_until: datetime | None = None
    reactivated: tuple[str, ...] = ()

    def describe(self) -> str:
        name = ryanair.SELLER if self.source == ryanair.SOURCE else self.source
        if self.status == "disabled":
            return f"{name}: off (airlines.{self.source}.enabled)"
        if self.status == "paused":
            return f"{name}: paused until {self.paused_until:%Y-%m-%d %H:%M} UTC after a block"
        if self.status == "empty":
            return f"{name}: nothing to ask (no airport pairs seen for it yet)"
        text = (f"{name}: {self.status}, {self.plan.describe()}, {self.n_requests} requests, "
                f"{self.n_observations} offers ({self.n_new} new)")
        if self.status == "blocked":
            text += f"; paused until {self.paused_until:%Y-%m-%d %H:%M} UTC"
        if self.reactivated:
            text += f"; reactivated {', '.join(self.reactivated)}"
        if self.errors:
            text += f", {len(self.errors)} failed"
        return text

    def line(self) -> str:
        return f"Airlines: {self.describe()}"


def also_seen(conn: sqlite3.Connection, obs: Observation, now: datetime) -> list[Observation]:
    """The newest stored price of the deal's trip at every other source, cheapest first: the
    comparison the review pages and the promotion page show (D47). A comparison, never a
    confirmation: the recheck only trusts the deal's own source."""
    others = db.trip_observations_by_source(conn, obs).values()
    return comparison_quotes(obs, others, now)


def live_check_query(ctx: Context, obs: Observation, rules: RouteRules) -> dict:
    """The exact provider request that prices the deal's trip now, at the deal's own source
    (`_fetch_trip_month` sends the same): the snapshot carries it for the review Function."""
    month = obs.departure_date.replace(day=1)
    if obs.source == ryanair.SOURCE:
        return ryanair.request_params(obs.origin, obs.destination_airport or "", month, rules)
    c = ctx.config.collector
    return request_params(obs.origin, obs.destination, month, rules, currency=c.currency,
                          limit=c.limit_per_request, market=c.market)


def airline_pause(conn: sqlite3.Connection, source: str, now: datetime) -> datetime | None:
    """Until when the source is paused after a block, if it still is."""
    return pauses.active(conn, source, now)


def ryanair_source(ctx: Context) -> RyanairSource:
    c = ctx.config.airlines.ryanair
    return RyanairSource(user_agent=ryanair.user_agent(ctx.config.site.base_url),
                         request_limit=c.max_requests_per_run,
                         limiter=RateLimiter(c.requests_per_minute))


def run_airlines(ctx: Context, conn: sqlite3.Connection,
                 now: datetime | None = None) -> AirlinesSummary | StepFailed:
    """Ryanair's fare finder for the hot list (D47): the open promotions' months on Ryanair
    flights, then the next tasks of the rotation, at most `max_requests_per_run` in all, one
    request at a time, each for a group of airport pairs (D81). Its own run row (source `ryanair`, scope `airlines`): detection and
    the recheck read its offers like the collection's (`observations_seen_since` the collection
    run, which is older). The first 403/429/challenge stops the pass and pauses the source for
    `blocked_hours`. Any other failed request is listed and the pass goes on, until
    `ryanair.MAX_TIMEOUTS` timeouts in a row. Never raises."""
    return run_step(ctx, conn, _Airlines(), now)


def _due_drops(conn: sqlite3.Connection, now: datetime, log: dict) -> list[hotlist.Trip]:
    """A bounded second look at the drops on the site, oldest sighting first.

    An unchanged quote updates last_seen_at. A changed or empty answer advances
    the scope receipt. Either means this publication has already had its check.
    """
    due = []
    receipts = coverage.Receipts.from_log(log)
    for seen_at, obs in db.get_meta_json(conn, price_drops.PUBLISHED).get("checks", ()):
        try:
            o = db.get_observation(conn, obs)
        except KeyError:
            continue  # e.g. history thinning after an extended outage
        if price_drops.needs_check(o, seen_at, receipts, now):
            due.append((o.origin, o.destination, o.destination_airport, o.departure_date.replace(day=1)))
    return due


def airline_pairs(ctx: Context, conn: sqlite3.Connection, now: datetime) -> list[hotlist.Pair]:
    """Use discoveries for their limited lifetime, even on a route the cache lost."""
    c = ctx.config.airlines.ryanair
    cfg = ctx.config.routes
    available = routes.included_routes(conn, cfg)
    seen = db.airline_airport_counts(conn, ryanair.AIRLINE,
                                     since=now - timedelta(days=c.lookback_days))
    known = hotlist.pairs(available, seen)
    today = now.astimezone(i18n_pt.LISBON).date()
    return hotlist.with_checks(known, available, today=today, checked_on=c.checked_on,
                               checked=c.checked_airports, days=c.lookback_days, size=c.pairs_per_request)


def _hot_plan(ctx: Context, conn: sqlite3.Connection, now: datetime) -> hotlist.HotPlan:
    """Open promotions, eligible published drops and the normal rotation (D47, D94)."""
    c = ctx.config.airlines.ryanair
    today = now.astimezone(i18n_pt.LISBON).date()
    known = airline_pairs(ctx, conn, now)
    depth = hotlist.depth(known, size=c.pairs_per_request, near=ctx.config.collector.months_ahead,
                          far=ctx.config.collector.daily_months_ahead, budget=c.rotation_tasks)
    months = departure_months(today, depth)
    pending = sorted(db.recheckable_deals(conn), key=lambda p: p[0].last_checked_at or p[0].detected_at)
    trips = [(o.origin, o.destination, o.destination_airport, o.departure_date.replace(day=1))
             for _, o in pending if o.airline == ryanair.AIRLINE]
    cursor = int(db.get_meta_json(conn, AIRLINE_CURSOR.format(ryanair.SOURCE)).get("cursor", 0))
    log = answers.read(conn, ryanair.SOURCE)
    receipts = coverage.Receipts.from_log(log)
    age = min(price_drops.RECHECK_AFTER, timedelta(hours=c.answer_hours))
    runs = sorted(set(receipts.latest.values()), reverse=True)[:2]
    recent = coverage.recent_runs(db.completed_results(conn, runs), now, age)

    def just_answered(group: hotlist.Group, month: date) -> bool:
        return receipts.group_answered(group.origin, group.airports, month, recent)

    return hotlist.plan(known, months=months, deal_trips=trips, drop_trips=_due_drops(conn, now, log),
                        just_answered=just_answered,
                        cursor=cursor, limit=c.max_requests_per_run, size=c.pairs_per_request)


class _Airlines(RunStep):
    """Ryanair's fare finder as a run step (D47, D63)."""

    name = ryanair.SOURCE
    scope = "airlines"
    label = "Airlines"

    def plan(self, ctx: Context, conn: sqlite3.Connection, now: datetime) -> AirlinesSummary | None:
        if not ctx.config.airlines.ryanair.enabled:
            return AirlinesSummary(self.name, None, "disabled", 0, 0, 0, [])
        until = airline_pause(conn, self.name, now)
        if until is not None:
            return AirlinesSummary(self.name, None, "paused", 0, 0, 0, [], paused_until=until)
        self.hot = _hot_plan(ctx, conn, now)
        if not self.hot.tasks:
            return AirlinesSummary(self.name, None, "empty", 0, 0, 0, [], self.hot)
        self.source = ryanair_source(ctx)
        self.blocked: RyanairError | None = None
        self.confirmed: set[tuple[str, str]] = set()
        return None

    def run(self, ctx: Context, conn: sqlite3.Connection, run: StepRun, now: datetime) -> None:
        answered: set[str] = set()
        failed: set[str] = set()
        attempted, cut_short, timeouts = 0, False, 0
        for group, month in self.hot.tasks:
            if self.source.requests >= ctx.config.airlines.ryanair.max_requests_per_run:
                break
            attempted += 1
            scopes = {answers.key(group.origin, airport, month) for airport in group.airports}
            label = f"{group.origin}-{'/'.join(group.airports)} {month:%Y-%m}"
            try:
                fetched = self.source.fetch_group(group, month)
            except RyanairError as exc:
                timeouts = 0
                failed.update(scopes)
                run.fail(label, exc)
                if exc.kind == "blocked":
                    self.blocked, run.stopped = exc, True
                    break
                if exc.kind == "limit":
                    cut_short = True
                    break
                continue
            except Exception as exc:  # one group must not lose the rest
                failed.update(scopes)
                run.fail(label, exc)
                timeouts = timeouts + 1 if isinstance(exc, httpx.TimeoutException) else 0
                if timeouts == ryanair.MAX_TIMEOUTS:
                    run.errors.append(f"stopped: {timeouts} timeouts in a row")
                    break
                continue
            finally:
                run.n_requests = self.source.requests
            timeouts = 0
            answered.update(scopes)
            run.store(conn, fetched.response, fetched.observations)
            self.confirmed.update(hotlist.confirmed_routes(
                group, fetched.observations, source=self.name, airline=ryanair.AIRLINE,
                cfg=ctx.config.detector, now=now))
        self.hot = self.hot.attempted(attempted, cut_short=cut_short)
        answers.record(conn, self.name, run.run_id, answered, failed,
                       first_month=now.astimezone(i18n_pt.LISBON).date())

    def finish(self, ctx: Context, conn: sqlite3.Connection, run: StepRun, status: str,
               now: datetime) -> AirlinesSummary:
        paused_until = None
        if run.stopped:      # row partial or failed, pause either way and never reactivate
            assert self.blocked is not None
            paused_until = pauses.airline_refusal(conn, self.blocked, now,
                                                   ctx.config.airlines.ryanair.blocked_hours)
            status = "blocked"
        db.set_meta(conn, AIRLINE_CURSOR.format(self.name), json.dumps({"cursor": self.hot.cursor}))
        if status in {"ok", "partial"}:
            db.touch_routes_observed(conn, run.run_id)
        recovered = sorted(self.confirmed) if status in {"ok", "partial"} else []
        if recovered:
            db.set_route_status(conn, recovered, "active")
        db.thin_airline_history(conn, self.name, before=now - timedelta(
            days=ctx.config.airlines.ryanair.every_price_days))
        return AirlinesSummary(self.name, run.run_id, status, run.n_requests, run.n_observations,
                               run.n_new, run.errors, self.hot, paused_until,
                               tuple(f"{origin}-{dest}" for origin, dest in recovered))


# --- the probe on the PC (D48) ----------------------------------------------------

# Sources that only compare: their offers never enter detection (candidates, low prices, the
# typical low) or a route page; they show as "Também visto" next to a promotion (D47's rule:
# a deal links to, and is rechecked at, a source the pipeline can ask itself). The probe's
# engines (D48 Google Flights, D49 Kayak).
COMPARISON_SOURCES = frozenset(probe.SOURCES)
PROBE_RUN_SOURCE = "probe"             # the import's run row (its observations carry each engine's source)
PROBE_CURSOR = "probe.cursor"          # meta: {"cursor": n}: where the wanted rotation continues


def comparable(observations: list[Observation]) -> list[Observation]:
    """Observations a detector may use: the comparison sources left out."""
    return [o for o in observations if o.source not in COMPARISON_SOURCES]


@dataclass(frozen=True)
class WantedSummary(StepSummary):
    trips: int
    promotions: int
    key: str

    @property
    def errors(self) -> list[str]:
        return []

    def describe(self) -> str:
        return (f"Probe list: {self.trips} trips" + (f" ({self.promotions} open promotions first)"
                                                    if self.promotions else "") + f" → {self.key}")


def run_probe_wanted(ctx: Context, conn: sqlite3.Connection,
                     now: datetime | None = None) -> WantedSummary | StepFailed:
    """Write `probe/wanted.json` for the PC's probe (D48): every open promotion's trip, then the
    cheapest fresh nonstop offer of each route, busiest route first, in rotation (meta
    `probe.cursor`), up to `probe.max_trips`. Runs after detection on every run. Never raises:
    no run row of its own, but the run steps' guard (D63)."""
    now = now or db.utcnow()
    return guard("Probe list", lambda: _write_probe_wanted(ctx, conn, now))


def _write_probe_wanted(ctx: Context, conn: sqlite3.Connection, now: datetime) -> WantedSummary:
    cfg = ctx.config
    promotions = [(d.id, o) for d, o in db.recheckable_deals(conn)]
    run_id, offers = latest_offers(ctx, conn, now)
    active = routes.active_routes(conn, cfg.routes)
    ranks = demand.rank_routes(active)
    ordered = sorted(active, key=lambda r: (ranks.get(r.key, len(active) + 1), r.key))
    by_route: dict[str, list[Observation]] = {}
    for o in comparable(offers):
        by_route.setdefault(o.route_key, []).append(o)
    cheapest: list[Observation] = []
    for route in ordered:
        fresh = [o for o in detector.eligible(by_route.get(route.key, []), route.rules)
                 if detector.is_fresh(o, cfg.detector, now) and o.transfers == 0
                 and o.return_transfers == 0]
        if fresh:
            cheapest.append(min(fresh, key=lambda o: (o.price, o.departure_date, o.id)))
    cursor = int(db.get_meta_json(conn, PROBE_CURSOR).get("cursor", 0))
    plan = probe_wanted.plan(promotions, cheapest, cursor=cursor, limit=cfg.probe.max_trips)
    ctx.object_store.put(probe_wanted.KEY, json.dumps(
        probe_wanted.to_json(plan, generated_at=now, run_id=run_id), ensure_ascii=False).encode("utf-8"))
    db.set_meta(conn, PROBE_CURSOR, json.dumps({"cursor": plan.cursor}))
    return WantedSummary(len(plan.trips), plan.n_promotions, probe_wanted.KEY)


@dataclass(frozen=True)
class ProbeImport(StepSummary):
    run_id: int | None          # its own run row (source probe, scope probe), or None
    files: int
    records: int
    searches_ok: int
    observations: int
    n_new: int
    errors: list[str]
    by_engine: dict[str, tuple[int, int]] = field(default_factory=dict)

    def describe(self) -> str:
        if not self.files:
            return "Probe results: none waiting"
        text = (f"Probe results: {self.files} files, {self.searches_ok} of {self.records} searches "
                f"with booking options, {self.observations} offers ({self.n_new} new)")
        for name, (usable, attempts) in sorted(self.by_engine.items()):
            text += f", {name} {usable}/{attempts}"
            if attempts >= 10 and usable == 0:
                text += " (no usable comparisons)"
        if self.errors:
            text += f", {len(self.errors)} failed"
        return text


def run_probe_import(ctx: Context, conn: sqlite3.Connection,
                     now: datetime | None = None) -> ProbeImport | StepFailed:
    """Read the probe's results files from the object store, store their offers (source
    `google_flights` or `kayak`: comparison sources) under one run row (source `probe`, scope
    `probe`), archive the files with that run and delete them. Never raises: a file that cannot
    be read is listed and left in place for the next run."""
    return run_step(ctx, conn, _ProbeImport(), now)


class _ProbeImport(RunStep):
    """The probe's results files as a run step (D48, D63)."""

    name = PROBE_RUN_SOURCE
    scope = "probe"
    label = "Probe results"

    def plan(self, ctx: Context, conn: sqlite3.Connection, now: datetime) -> ProbeImport | None:
        self.keys = ctx.object_store.list(probe_results.RESULTS_PREFIX)
        self.imported: list[str] = []
        self.records = self.searches_ok = 0
        self.by_engine: dict[str, tuple[int, int]] = {}
        return None if self.keys else ProbeImport(None, 0, 0, 0, 0, 0, [])

    def run(self, ctx: Context, conn: sqlite3.Connection, run: StepRun, now: datetime) -> None:
        run.n_requests = len(self.keys)
        for key in self.keys:
            try:
                doc = json.loads(ctx.object_store.get(key).decode("utf-8"))
                found = probe_results.to_observations(doc)
            except Exception as exc:  # a bad file must not lose the others, nor stop the run
                run.fail(key, exc)
                continue
            run.store(conn, {"key": key, "document": doc}, found.observations)
            self.records += found.records
            self.searches_ok += found.searches_ok
            probe_results.add_counts(self.by_engine, found)
            self.imported.append(key)

    def archived(self, ctx: Context, run: StepRun) -> None:
        # Deleted only once archived: on a failure the files stay and the next run reads them
        # again (dedup keeps one row).
        for key in self.imported:
            ctx.object_store.delete(key)

    def finish(self, ctx: Context, conn: sqlite3.Connection, run: StepRun, status: str,
               now: datetime) -> ProbeImport:
        return ProbeImport(run.run_id, len(self.keys), self.records, self.searches_ok,
                           run.n_observations, run.n_new, run.errors, self.by_engine)


def latest_offers(ctx: Context, conn: sqlite3.Connection, now: datetime, *,
                  recover_failed: bool = False) -> tuple[int | None, list[Observation]]:
    """The latest completed run and the newest prices of every route-month (D42): that run's,
    for the far months only the day's pass asks for, the latest pass's (or newer), and for an
    airline source, which asks a few airport pairs a run in rotation (D47), the newest answer
    of each pair-month within its `answer_hours` (D69, `db.newest_answers`)."""
    run_id = db.latest_completed_run_id(conn)
    last = db.get_meta_json(conn, DAILY_PASS)
    today = now.astimezone(i18n_pt.LISBON).date()
    far_from = collector_plan.first_far_month(today, ctx.config.collector.months_ahead)
    cache = ctx.config.collector.source
    airlines = ryanair.AIRLINE_SOURCES
    logs = {name: answers.receipts(conn, name) for name in (cache, *airlines)}
    # Airlines have a separate, shorter window even in the far departure months.
    recent = (db.newest_observations(conn, run_id, (last["run"], far_from) if last else None)
              if run_id is not None else [])
    rows = [o for o in recent if o.source not in airlines]
    for source in sorted(airlines):
        hours = getattr(ctx.config.airlines, source).answer_hours
        rows.extend(db.newest_answers(conn, source, since=now - timedelta(hours=hours)))
    finished = db.completed_results(conn, (o.last_run_id for o in rows))
    offers = coverage.visible(rows, logs, cache=cache, airlines=airlines, finished=finished)
    if recover_failed and (failed := logs[cache].fallback_runs()):
        cutoff = now - timedelta(hours=ctx.config.detector.max_unchecked_hours)
        good = db.completed_results(conn, failed.values())
        fallback = db.offers_in_runs(conn, cache, set(good), since=cutoff)
        offers.extend(coverage.recovered(fallback, failed, good))
    return run_id, offers


# The schedule dispatches a run every 30 min (D41, D46); its skips leave at most 50 min between runs.
RUN_GAP_WARNING = timedelta(hours=2)    # D46: 30-minute runs; was 3 h for the 2-hourly ones


def late_run_warning(conn: sqlite3.Connection, now: datetime) -> str | None:
    """The run log's warning when the previous collection started more than `RUN_GAP_WARNING`
    before `now` (D41): the half-hourly schedule missed runs. None on time or without
    a previous run. Live checks (scope `live_check`) are not runs."""
    previous = db.latest_collection_start(conn)
    if previous is None or now - previous[1] <= RUN_GAP_WARNING:
        return None
    run_id, started = previous
    hours, minutes = divmod(int((now - started).total_seconds() // 60), 60)
    return (f"the previous run (#{run_id}) started {hours} h {minutes:02d} min ago, more than "
            f"{RUN_GAP_WARNING.seconds // 3600} h: the half-hourly schedule missed runs. Check the "
            "scheduler Worker (docs/runbooks/agendamento.md).")


# A day's pass is the first run at or after `daily_pass_hour` (D42): about 24 h apart, 26 h when
# that hour's run is late, 25 h across the autumn clock change. 30 h means a Lisbon day went by
# without one.
DAILY_PASS_WARNING = timedelta(hours=30)


def missed_daily_pass_warning(ctx: Context, conn: sqlite3.Connection, now: datetime) -> str | None:
    """The run log's warning when the last recorded daily pass (meta `collector.daily_pass`)
    started more than `DAILY_PASS_WARNING` before `now`: far months and never-seen routes went
    a day without a request. Checked after the collection, so a run that is the pass and records
    it never warns. None without a recorded pass (the next run is one)."""
    last = db.get_meta_json(conn, DAILY_PASS)
    started = db.run_started_at(conn, last["run"]) if last else None
    if started is None or now - started <= DAILY_PASS_WARNING:
        return None
    hours, minutes = divmod(int((now - started).total_seconds() // 60), 60)
    c = ctx.config.collector
    return (f"the last daily pass (#{last['run']}, {last['day']}) started {hours} h {minutes:02d} "
            f"min ago, more than {DAILY_PASS_WARNING // timedelta(hours=1)} h: months "
            f"{c.months_ahead + 1}–{c.daily_months_ahead} and the never-seen routes were not "
            "asked since. A pass that was refused, cut short or answered less than 90% is not "
            f"recorded: check the runs after {c.daily_pass_hour:02d}:00 Lisbon (D42, D108).")


def run_dormancy(ctx: Context, conn: sqlite3.Connection, summary: RunSummary,
                 now: datetime | None = None) -> list[Route]:
    """After a collection: routes without prices for `dormant_after_days` go dormant.

    Skipped when the whole run failed (an API outage must not put every route to sleep). A
    route the run didn't ask for (never seen, between daily passes, D42) waits for its probe.
    """
    if summary.status == "failed":
        return []
    failed = answers.receipts(conn, ctx.config.collector.source).failed
    return routes.mark_dormant(conn, ctx.config.routes, now or db.utcnow(),
                               spare={r.key for r in summary.plan.waiting} |
                                     {name.partition("/")[0] for name in failed})


# --- discover routes ------------------------------------------------------------

DISCOVERED_AT = "routes.discovered_at"     # meta key: last successful discovery (UTC ISO)


@dataclass(frozen=True)
class DemandUpdate:
    """What a discovery's Eurostat fetch (D45) gave the routes table."""

    period: str | None                     # the dataset's latest month with values, "YYYY-MM"
    with_figure: int                       # routes that got a passengers-per-month figure
    routes: int                            # routes in the table
    seasonal: int                          # routes with a month at zero passengers
    top: list[tuple[str, float]]           # the busiest routes, (key, passengers per month)
    archive_key: str                       # the answer, as it came, in the object store


@dataclass(frozen=True)
class Discovery:
    applied: routes.Applied
    errors: list[str]                      # supplements that failed (a catalogue failure raises)
    photos: list[tuple[str, str]]          # (destination, result) for new photos
    photos_missing: int                    # destinations still without a photo
    demand: DemandUpdate | None = None     # the Eurostat demand update (None: it failed, D45)


def last_discovery(conn: sqlite3.Connection) -> datetime | None:
    value = db.get_meta(conn, DISCOVERED_AT)
    return datetime.fromisoformat(value) if value else None


def discovery_due(ctx: Context, conn: sqlite3.Connection, now: datetime) -> bool:
    last = last_discovery(conn)
    return last is None or now - last >= timedelta(days=ctx.config.routes.discover_every_days)


def run_discover(ctx: Context, conn: sqlite3.Connection, now: datetime | None = None, *,
                 photos: bool = True, dry_run: bool = False) -> Discovery:
    """Fetch the catalogues, find every direct route from the configured origins, store it.

    The static catalogue is required (an error aborts before anything changes); the popular
    directions and the recent direct fares are supplements, so their errors are reported and
    the discovery goes on without them.
    """
    now = now or db.utcnow()
    cfg = ctx.config
    origins = cfg.routes.origins
    client = TravelpayoutsCatalogue(ctx.secrets.travelpayouts_token,
                                    currency=cfg.collector.currency, market=cfg.collector.market)
    payloads = client.static()
    catalogue = discovery.Catalogue.from_payloads(payloads.routes, payloads.airports,
                                                  payloads.cities_pt, origins)
    errors: list[str] = []
    popular: dict[str, dict] = {}
    recent: dict[str, list[dict]] = {}
    months = departure_months(now.astimezone(i18n_pt.LISBON).date(), cfg.collector.months_ahead)
    for origin in origins:
        try:
            popular[origin] = client.popular_directions(origin)
        except (TravelpayoutsError, httpx.HTTPError, ValueError) as exc:
            errors.append(f"popular directions {origin}: {exc}")
        for month in months:
            try:
                recent.setdefault(origin, []).append(client.recent_direct(origin, month))
            except (TravelpayoutsError, httpx.HTTPError, ValueError) as exc:
                errors.append(f"recent direct fares {origin} {month:%Y-%m}: {exc}")
    found = discovery.discover(catalogue, origins, popular=popular, recent=recent,
                               long_haul=routes.curated_long_haul(cfg.routes))
    applied = routes.apply_discovery(conn, cfg.routes, found, now, dry_run=dry_run)
    demand_update = None
    try:
        demand_update = run_demand(ctx, conn, now, airports=payloads.airports, dry_run=dry_run)
    except (EurostatError, demand.DemandError, httpx.HTTPError, ValueError, *STORE_ERRORS) as exc:
        errors.append(f"route demand (Eurostat {demand.DATASET}): {exc}")
    if dry_run:
        return Discovery(applied, errors, [], 0, demand_update)
    db.set_meta(conn, DISCOVERED_AT, now.isoformat())
    done, missing = run_missing_photos(ctx, conn) if photos else ([], len(missing_photos(ctx, conn)))
    return Discovery(applied, errors, done, missing, demand_update)


TOP_DEMAND = 5


def run_demand(ctx: Context, conn: sqlite3.Connection, now: datetime, *, airports: list[dict],
               dry_run: bool = False) -> DemandUpdate:
    """Route demand from Eurostat (D45): one GET of `avia_par_pt`, archived as it came, parsed
    and summed into every stored route's passengers per month (`routes.demand_pax_month`,
    `demand_period`, the months in `route_demand`). Routes the dataset has no pair for get
    NULLs. `airports`: the provider's `airports.json` rows (partner airport -> city code),
    which the discovery already downloaded. Raises on a failed fetch or an unexpected answer:
    the caller reports it and goes on."""
    since = eurostat.since_month(now.astimezone(i18n_pt.LISBON).date(), ctx.config.demand.since_months)
    doc = EurostatClient().passengers(since)
    key = eurostat.archive(ctx.object_store, eurostat.archive_key(now), doc)
    cells = demand.parse_jsonstat(doc)
    rows = db.route_rows(conn)
    figures = demand.route_demand(cells, airports, [(r["origin"], r["destination"]) for r in rows])
    if not dry_run:
        db.set_route_demand(conn, figures)
    months = demand.months_available(cells)
    busiest = sorted(figures.items(), key=lambda kv: (-kv[1].pax_month, kv[0]))[:TOP_DEMAND]
    return DemandUpdate(period=months[-1] if months else None, with_figure=len(figures),
                        routes=len(rows), seasonal=sum(f.seasonal for f in figures.values()),
                        top=[(k, f.pax_month) for k, f in busiest], archive_key=key)


def run_discover_if_due(ctx: Context, conn: sqlite3.Connection,
                        now: datetime | None = None) -> Discovery | None:
    """The scheduled run's monthly discovery: runs when the last one is older than
    `routes.discover_every_days` (or never ran)."""
    now = now or db.utcnow()
    return run_discover(ctx, conn, now) if discovery_due(ctx, conn, now) else None


# --- detect -------------------------------------------------------------------

@dataclass(frozen=True)
class RouteDetection:
    route: str
    fresh: int                          # offers found within the freshness window
    best: Observation | None            # biggest discount vs its month's typical low (or cheapest)
    baseline: detector.Baseline | None  # typical low for `best`'s departure month
    status: str                         # deals | no_deal | insufficient_history | no_fresh | no_data
    deal_ids: list[int]
    note: str
    low_prices: int = 0                 # low prices this run (shown on the route page, D24)


def run_detect(ctx: Context, conn: sqlite3.Connection, run_id: int | None = None,
               now: datetime | None = None) -> tuple[int | None, list[RouteDetection]]:
    """Evaluate the given (default: latest completed) run against each route's typical lows.

    Both tiers come from the offers seen in that run or later (D18, D24): low prices are
    counted (the site data export lists them); promotion candidates, minus offers
    that already are a deal, become deals in status `new`.
    """
    cfg = ctx.config.detector
    now = now or db.utcnow()
    run_id = run_id or db.latest_completed_run_id(conn)
    if run_id is None:
        return None, []
    taken = db.deal_observation_ids(conn)
    start = now - timedelta(days=cfg.dedupe_days)
    deadlines = db.confirmation_deadlines(conn, start)
    # A full failure leaves latest_completed_run_id pointing to the previous
    # success. Its prices are for bounded site fallback only, never a new deal.
    last = db.latest_collection_start(conn)
    floor = max(run_id, last[0]) if last else run_id
    receipts = {name: answers.receipts(conn, name)
                for name in (ctx.config.collector.source, *ryanair.AIRLINE_SOURCES)}
    candidates = db.observations_seen_since(conn, floor)
    finished = db.completed_results(conn, (o.last_run_id for o in candidates))
    missing = detector.MissingFares(db.missing_cache_fares(conn, ctx.config.collector.source, start),
                                    finished)
    by_route = coverage.for_detection(
        candidates, receipts, finished, since=now - timedelta(hours=cfg.max_unchecked_hours),
        airlines=ryanair.AIRLINE_SOURCES, comparisons=COMPARISON_SOURCES)

    results = []
    for route in routes.active_routes(conn, ctx.config.routes):
        offers = by_route.get(route.key, [])
        if not offers:
            results.append(RouteDetection(route.key, 0, None, None, "no_data", [], "no prices this run"))
            continue
        history = comparable(db.route_history(conn, route.origin, route.destination,
                                              since=now - timedelta(days=cfg.lookback_days),
                                              exclude_run_id=None))
        recent = db.recently_flagged_offers(conn, route.origin, route.destination, since=start)
        found = detector.detect(offers, history, recent, cfg, route.price_cap_eur, now,
                                cfg.max_deals_per_route, route.rules, taken=taken, deadlines=deadlines,
                                missing=missing)
        # D53: every candidate joins the route's open promotion (one per route), else opens it.
        promotion_id = (promotion_for(conn, route.origin, route.destination, now)
                        if found.candidates else None)
        deal_ids = [
            db.insert_deal(conn, observation_id=f.observation.id, rule=f.decision.rule,
                           baseline_median=f.baseline.median, sample_size=f.baseline.sample_size,
                           discount_pct=f.decision.discount_pct, threshold=cfg.threshold,
                           promotion_id=promotion_id, **_deal_columns(f, cfg))
            for f in found.candidates
        ]
        open_offers = [o for o in offers if o.id not in taken]
        results.append(_summarise(route, open_offers, history, found, deal_ids, cfg, now))
    return run_id, results


# --- promotions: one per route, the group of its dates (D53) ---------------------------

PROMOTION_LIVE = ("approved", "published")       # a date the site shows (website.LIVE)
REJECTED_ALL = "todas as datas foram rejeitadas"   # a promotion's closed_reason after rejections
PROMOTION_OPEN = db.RECHECKABLE_STATUSES  # a date that keeps the promotion open


def promotion_for(conn: sqlite3.Connection, origin: str, destination: str,
                  now: datetime) -> int:
    """The route's open promotion, opened now when there is none."""
    found = db.open_promotion(conn, origin, destination)
    return found.id if found else db.insert_promotion(conn, origin, destination, now)


def latest_seen(conn: sqlite3.Connection, deal: Deal, obs: Observation) -> Observation | None:
    """The stored observation of the trip at the last recheck's price (D53), if any: what a live
    promotion page shows instead of the detected price (`promotions.json` `latest`)."""
    if deal.last_seen_price is None:
        return None
    return db.trip_observation_at(conn, obs, deal.last_seen_price, checked_id=deal.checked_observation_id,
                                  at=deal.last_checked_at)


SHOWN_LATEST = db.RECHECKABLE_STATUSES   # the page shows their recheck's price


def missing_checked_fare(conn: sqlite3.Connection, deal: Deal, obs: Observation) -> bool:
    """Some legacy checks pointed at a different airport or a now missing row.
    Never revert a changed, untraceable price to the old ticket and keep selling it."""
    if deal.last_seen_price is None:
        return False
    if deal.checked_observation_id is None and deal.last_seen_price == obs.price:
        return False  # the original remains evidence for an unchanged legacy price
    return latest_seen(conn, deal, obs) is None


def shown_observation(conn: sqlite3.Connection, deal: Deal, obs: Observation) -> Observation:
    """The observation whose price the deal's page shows, and so its slides must (D66): the
    recheck's (`latest_seen`) while the deal is open or live, else the detected one (an
    expired page shows the price it was a promotion at)."""
    if deal.status in SHOWN_LATEST:
        return latest_seen(conn, deal, obs) or obs
    return obs


def promotion_order(conn: sqlite3.Connection, pair: tuple[Deal, Observation]) -> tuple[float, int]:
    """Rank the price a reader will actually see. A later rise is not the price
    of an archived deal, and an untraceable recheck must not choose a lead."""
    deal, obs = pair
    return shown_observation(conn, deal, obs).price, deal.id


def stale_renders(conn: sqlite3.Connection, pairs: list[tuple[Deal, Observation]]
                  ) -> list[tuple[Deal, Observation]]:
    """The rendered deals among `pairs` whose slides show another observation than the one
    their page shows (D66): a recheck held a rise within the tolerance, or the deal expired
    after slides of its recheck's price. A deal rendered before v21 was rendered from its own
    observation."""
    return [(d, o) for d, o in pairs if d.output_path
            and (d.rendered_observation_id or d.observation_id) != shown_observation(conn, d, o).id]


def promotion_dates(conn: sqlite3.Connection, promotion_id: int,
                    statuses: tuple[str, ...] = PROMOTION_LIVE, *,
                    one_per_trip: bool = True) -> list[tuple[Deal, Observation]]:
    """The promotion's dates in `statuses`, cheapest first by their current price (then the
    oldest): the first is the lead, whose price heads the page, the card and the post. With
    `one_per_trip` (the site, the posts) a trip two deals share (the dearer one survives a
    bounce the cheaper one does not, D53) counts once, by its cheapest deal; the review pages
    pass False and see every deal."""
    dates = [(d, o) for d, o in db.promotion_deals(conn, promotion_id)
             if d.status in statuses and (not one_per_trip or d.status not in PROMOTION_LIVE
                                          or not missing_checked_fare(conn, d, o))]
    dates.sort(key=lambda pair: promotion_order(conn, pair))
    if not one_per_trip:
        return dates
    seen, out = set(), []
    for d, o in dates:
        trip = (o.departure_date, o.return_date)
        if trip not in seen:
            seen.add(trip)
            out.append((d, o))
    return out


def promotion_lead(conn: sqlite3.Connection, deal: Deal) -> tuple[Deal, Observation] | None:
    """The live date that heads `deal`'s promotion (None: the deal has no promotion, or none
    of its dates is live)."""
    if deal.promotion_id is None:
        return None
    dates = promotion_dates(conn, deal.promotion_id)
    return dates[0] if dates else None


def close_empty_promotions(conn: sqlite3.Connection, now: datetime) -> list[Promotion]:
    """Every open promotion with no open date left closes now (D53), with the reason of the date
    that closed last: pipeline-owned, like a recheck's expiry (D26). Run after anything that
    changes a date's status (applied events, the recheck, the re-evaluation)."""
    closed = []
    for promotion in db.open_promotions(conn):
        dates = db.promotion_deals(conn, promotion.id)
        if any(d.status in PROMOTION_OPEN for d, _ in dates):
            continue
        if not dates:
            continue                  # just opened, its deals not inserted yet
        last = max(dates, key=lambda pair: (pair[0].last_checked_at or pair[0].reviewed_at
                                            or pair[0].detected_at, pair[0].id))[0]
        if all(d.status == "rejected" for d, _ in dates):
            reason = REJECTED_ALL
        elif last.status == "expired":
            why = f": {last.expired_reason}" if last.expired_reason else ""
            reason = f"todas as datas expiraram; última{why}" if len(dates) > 1 else \
                f"a data expirou{why}"
        else:
            reason = "nenhuma data em aberto"
        db.close_promotion(conn, promotion.id, at=now, reason=reason)
        closed.append(db.get_promotion(conn, promotion.id))
    return closed


@dataclass(frozen=True)
class BaselineRange:
    """A deal's typical low as the reviewer sees it (D40), next to `sample_size` days."""

    span_days: int              # first to last baseline day
    lowest: Observation         # the cheapest daily low
    highest: Observation        # the dearest daily low


def baseline_range(conn: sqlite3.Connection, deal: Deal) -> BaselineRange | None:
    """The span and extreme daily lows stored with the deal, read from their observations;
    None for a deal detected before D40 or without a typical low (price cap)."""
    ids = (deal.baseline_lowest_obs_id, deal.baseline_highest_obs_id)
    if deal.baseline_span_days is None or None in ids:
        return None
    lowest, highest = (db.get_observation(conn, i) for i in ids)
    return BaselineRange(deal.baseline_span_days, lowest, highest)


def _deal_columns(flag: detector.Flag, cfg: DetectorConfig) -> dict:
    """What a deal stores of its typical low for the reviewer: the confidence in it and
    whether the price is a new low (D44), and, with a typical low (not a price cap), its span
    and the observations of the extreme daily lows (D40)."""
    base = flag.baseline
    columns = {"confidence": detector.confidence(base, cfg), "new_low": flag.decision.new_low}
    if base.median is not None:
        columns.update(baseline_span_days=base.span_days,
                       baseline_lowest_obs_id=base.lowest.id if base.lowest else None,
                       baseline_highest_obs_id=base.highest.id if base.highest else None)
    return columns


def _summarise(route: Route, offers: list[Observation], history: list[Observation],
               found: detector.Detection, deal_ids: list[int], cfg, now: datetime) -> RouteDetection:
    flags, lows = found.candidates, len(found.low_prices)
    fresh = [o for o in detector.eligible(offers, route.rules) if detector.is_fresh(o, cfg, now)]
    if not fresh:
        kind = "direct " if route.rules.direct_only else ""
        return RouteDetection(route.key, 0, None, None, "no_fresh", [],
                              f"no {kind}price found in the last {cfg.max_offer_age_days} days",
                              lows)
    baselines = detector.month_baselines(history, cfg, now, route.rules)
    empty = detector.Baseline(None, 0, 0)

    def discount(o: Observation) -> float:
        base = baselines.get(detector.month_key(o), empty)
        return 1 - o.price / base.median if base.median else float("-inf")

    best = flags[0].observation if flags else max(fresh, key=lambda o: (discount(o), -o.price))
    base = baselines.get(detector.month_key(best), empty)
    decision = detector.evaluate(best, base, cfg, route.price_cap_eur)
    status = "deals" if deal_ids else decision.kind
    return RouteDetection(route.key, len(fresh), best, base, status, deal_ids, decision.reason,
                          lows)


def route_history(ctx: Context, conn: sqlite3.Connection, route: Route,
                  now: datetime) -> list[Observation]:
    """The route's stored offers inside the typical low's lookback window (the comparison
    sources left out, D48)."""
    return comparable(db.route_history(conn, route.origin, route.destination,
                                       since=now - timedelta(days=ctx.config.detector.lookback_days),
                                       exclude_run_id=None))

def current_baselines(ctx: Context, conn: sqlite3.Connection,
                      route: Route) -> dict[tuple[int, int], detector.Baseline]:
    """Typical low per departure month from all stored history (for `stats`)."""
    now = db.utcnow()
    return detector.month_baselines(route_history(ctx, conn, route, now), ctx.config.detector,
                                    now, route.rules)


# --- enrich (D43) --------------------------------------------------------------

@dataclass(frozen=True)
class EnrichSummary(StepSummary):
    run_id: int | None        # the enrichment's own run row (its archive holds the answers)
    offers: int               # low prices and candidates of the run still without a match
    queried: int              # GraphQL requests made (one per route and trip dates)
    matched: int              # offers that got their baggage, agency and found time
    skipped: int              # offers left for a later run (over `enrich_per_run`)
    errors: list[str]

    def describe(self) -> str:
        if self.run_id is None and not self.offers:
            return "Enrichment: nothing to ask (no new low prices or candidates)"
        if self.run_id is None:
            return f"Enrichment: skipped ({self.offers} offers)"
        return (f"Enrichment: {self.queried} GraphQL requests, {self.matched} of "
                f"{self.offers} offers matched"
                + (f", {self.skipped} left for the next run" if self.skipped else "")
                + (f", {len(self.errors)} failed" if self.errors else ""))

def graphql_client(ctx: Context) -> graphql.GraphQLClient:
    c = ctx.config.collector
    return graphql.GraphQLClient(ctx.secrets.travelpayouts_token, currency=c.currency,
                                 market=c.market,
                                 limiter=RateLimiter(c.graphql_requests_per_minute))


def _graphql_session(ctx: Context, conn: sqlite3.Connection,
                     now: datetime) -> graphql.GraphQLClient:
    """A client for one step, unless the API refused a recent one (D112)."""
    until = pauses.active(conn, graphql.SOURCE, now)
    if until:
        raise graphql.GraphQLError(f"paused until {until.isoformat()}")
    return graphql_client(ctx)


def _graphql_failure(conn: sqlite3.Connection, run: StepRun, label: str, exc: Exception) -> None:
    pauses.cache_refusal(conn, exc, db.utcnow(), graphql.SOURCE)    # from the refusal, not the step's start
    run.fail(label, exc)


def enrich_targets(ctx: Context, conn: sqlite3.Connection, run_id: int,
                   now: datetime) -> list[Observation]:
    """The run's promotion candidates (open deals seen in it) first, then its low prices by
    discount, then the offer each route page shows as its cheapest (D81), without the offers already matched (`found_at` set): what `enrich_offers` asks
    the GraphQL API about, in budget order."""
    run_obs = db.observations_seen_since(conn, run_id)
    by_id = {o.id: o for o in run_obs}
    ordered: list[Observation] = []
    for _deal, obs in db.deals_with_status(conn, *db.OPEN_STATUSES):
        if obs.id in by_id:
            ordered.append(obs)
    for route in routes.active_routes(conn, ctx.config.routes):
        offers = [o for o in run_obs if o.route_key == route.key]
        if not offers:
            continue
        history = route_history(ctx, conn, route, now)
        ordered += [lp.observation for lp in
                    detector.low_prices(offers, history, ctx.config.detector, now, route.rules)]
    ordered += _cheapest_to_enrich(ctx, conn, now)
    seen: set[int] = set()
    targets = []
    for o in ordered:
        if o.id in seen or o.found_at is not None:
            continue
        seen.add(o.id)
        targets.append(o)
    return targets


ENRICH_ASKED = "enrich.asked"           # meta: {observation id: when its cheapest-offer query went out}
ENRICH_ASK_AGAIN = timedelta(hours=24)


def _cheapest_to_enrich(ctx: Context, conn: sqlite3.Connection, now: datetime) -> list[Observation]:
    """Each active route's cheapest price of now ("Mais barato agora"), when it is the cache's and
    its baggage is unknown (D81). An offer no GraphQL row matched is asked again only after
    `ENRICH_ASK_AGAIN`: it is one per route on every run, unlike a candidate or a low price."""
    asked = db.get_meta_json(conn, ENRICH_ASKED)
    by_route: dict[str, list[Observation]] = {}
    for o in comparable(latest_offers(ctx, conn, now)[1]):
        by_route.setdefault(o.route_key, []).append(o)
    out = []
    for route in routes.active_routes(conn, ctx.config.routes):
        best = detector.cheapest_fresh(by_route.get(route.key, []), ctx.config.detector, now,
                                       route.rules)
        if best is None or best.source != TravelpayoutsSource.name:
            continue
        last = asked.get(str(best.id))
        if last is None or now - datetime.fromisoformat(last) >= ENRICH_ASK_AGAIN:
            out.append(best)
    return out


def _remember_asked(conn: sqlite3.Connection, offers: list[Observation], now: datetime) -> None:
    """Record the queries that went out, forgetting the ones past `ENRICH_ASK_AGAIN`."""
    kept = {k: at for k, at in db.get_meta_json(conn, ENRICH_ASKED).items()
            if now - datetime.fromisoformat(at) < ENRICH_ASK_AGAIN}
    db.set_meta(conn, ENRICH_ASKED, json.dumps(kept | {str(o.id): now.isoformat() for o in offers}))


def run_enrich(ctx: Context, conn: sqlite3.Connection, run_id: int | None = None,
               now: datetime | None = None) -> EnrichSummary | StepFailed:
    """Enrich the given (default: latest completed) run's candidates and low prices."""
    now = now or db.utcnow()

    def targets() -> list[Observation]:
        of_run = run_id or db.latest_completed_run_id(conn)
        return [] if of_run is None else enrich_targets(ctx, conn, of_run, now)
    return run_step(ctx, conn, _Enrich(targets), now)


def enrich_offers(ctx: Context, conn: sqlite3.Connection, offers: list[Observation],
                  now: datetime | None = None) -> EnrichSummary | StepFailed:
    """Ask the Aviasales GraphQL API about these offers, one query per (route, departure,
    return) in the given order, at most `collector.enrich_per_run` queries, and store
    `with_baggage`, `baggage_code`, `gate` and `found_at` on each offer a row matches
    (`graphql.match`). Prices are never touched; an offer without a match keeps its fields
    null. Answers are archived under an `enrich` run (D18). Never raises: a failed query is
    listed in `errors` and the run goes on; a refusal or a silent API ends the queries (D112)
    and the offers left are asked on a later run."""
    return run_step(ctx, conn, _Enrich(lambda: offers), now)


Trip = tuple[str, str, date, date]      # origin, destination, departure, return


def _trips(offers: list[Observation]) -> dict[Trip, list[Observation]]:
    groups: dict[Trip, list[Observation]] = {}
    for o in offers:
        groups.setdefault((o.origin, o.destination, o.departure_date, o.return_date), []).append(o)
    return groups


class _Enrich(RunStep):
    """The GraphQL enrichment as a run step (D43, D63): `offers` is read in `plan`, inside the
    step's guard."""

    name = graphql.SOURCE
    scope = "enrich"
    label = "Enrichment"

    def __init__(self, offers: Callable[[], list[Observation]]):
        self.offers = offers

    def plan(self, ctx: Context, conn: sqlite3.Connection, now: datetime) -> EnrichSummary | None:
        budget = ctx.config.collector.enrich_per_run
        offers = [o for o in self.offers() if o.source == TravelpayoutsSource.name]  # an airline's
        self.n_offers = len(offers)                                       # own row has no GraphQL match
        if not offers or budget == 0:
            return EnrichSummary(None, len(offers), 0, 0, len(offers), [])
        groups = _trips(offers)
        self.tasks = list(groups.items())[:budget]
        self.skipped = sum(len(v) for v in list(groups.values())[budget:])
        try:
            self.client = _graphql_session(ctx, conn, now)
        except TravelpayoutsError as exc:
            return EnrichSummary(None, len(offers), 0, 0, len(offers), [str(exc)])
        self.rules = {key: route_for(ctx, conn, key).rules
                      for key in {f"{k[0]}-{k[1]}" for k, _ in self.tasks}}
        return None

    def _fetch(self, task: tuple[Trip, list[Observation]]):
        (origin, destination, departure, ret), _ = task
        try:
            direct = self.rules[f"{origin}-{destination}"].direct_only
            return self.client.prices_round_trip(origin, destination, departure, ret,
                                                 direct=direct), None
        except Exception as exc:  # one trip must not lose the rest
            return None, exc

    def run(self, ctx: Context, conn: sqlite3.Connection, run: StepRun, now: datetime) -> None:
        run.n_requests = len(self.tasks)
        answered: list[Observation] = []
        with ThreadPoolExecutor(max_workers=ctx.config.collector.workers) as pool:
            for (key, group), (answer, exc) in zip(self.tasks, pool.map(self._fetch, self.tasks)):
                if exc is not None:
                    _graphql_failure(conn, run, f"{key[0]}-{key[1]} {key[2]} {key[3]}", exc)
                    if isinstance(exc, NotAttempted):
                        self.skipped += len(group)
                    continue
                run.answer(answer.response, observations=len(answer.offers),
                           new=_store_matches(conn, group, answer.offers))
                answered += group
        _remember_asked(conn, answered, now)

    def finish(self, ctx: Context, conn: sqlite3.Connection, run: StepRun, status: str,
               now: datetime) -> EnrichSummary:
        return EnrichSummary(run.run_id, self.n_offers, run.n_requests, run.n_new, self.skipped,
                             run.errors)


def _store_matches(conn: sqlite3.Connection, group: list[Observation], rows: list) -> int:
    """Store each offer's GraphQL match (D43); how many matched."""
    matched = 0
    for o in group:
        found = graphql.match(o, rows)
        if found.found:
            db.set_enrichment(conn, o.id, with_baggage=found.with_baggage,
                              baggage_code=found.baggage_code, gate=found.gate,
                              found_at=found.found_at)
            matched += 1
    return matched


@dataclass(frozen=True)
class SpecialOffersSummary(StepSummary):
    run_id: int | None        # its own run row (scope `special_offers`; the archive holds the answers)
    deals: int                # open deals looked at
    queried: int              # one GraphQL request per origin with an open deal
    flagged: int              # deals found on Aviasales' list
    errors: list[str]

    def describe(self) -> str:
        if self.run_id is None and not self.deals:
            return "Special offers: nothing to ask (no open deals)"
        if self.run_id is None:
            return f"Special offers: skipped ({self.deals} open deals)"
        return (f"Special offers: {self.queried} GraphQL requests, {self.flagged} of "
                f"{self.deals} open deals on Aviasales' list"
                + (f", {len(self.errors)} failed" if self.errors else ""))


def run_special_offers(ctx: Context, conn: sqlite3.Connection,
                       now: datetime | None = None) -> SpecialOffersSummary | StepFailed:
    """Aviasales' own "special offers" as a second opinion for the reviewer (D46): one
    `special_offers_round_trip` query per origin that has an open deal; a deal whose trip is on
    the list (`graphql.special_offer_for`) stores their `discount` (a percentage of their average:
    their measure, shown as such and never as a price), a deal not on it stores null. Answers
    are archived under a `special_offers` run. Never raises: a failed origin is reported and its
    deals keep what they had."""
    return run_step(ctx, conn, _SpecialOffers(), now)


class _SpecialOffers(RunStep):
    """Aviasales' special-offers list as a run step (D46, D63)."""

    name = graphql.SOURCE
    scope = "special_offers"
    label = "Special offers"

    def plan(self, ctx: Context, conn: sqlite3.Connection,
             now: datetime) -> SpecialOffersSummary | None:
        deals = db.open_deals(conn)
        self.n_deals = len(deals)
        if not deals:
            return SpecialOffersSummary(None, 0, 0, 0, [])
        try:
            self.client = _graphql_session(ctx, conn, now)
        except TravelpayoutsError as exc:
            return SpecialOffersSummary(None, len(deals), 0, 0, [str(exc)])
        self.by_origin: dict[str, list[tuple[Deal, Observation]]] = {}
        for deal, obs in deals:
            self.by_origin.setdefault(obs.origin, []).append((deal, obs))
        return None

    def run(self, ctx: Context, conn: sqlite3.Connection, run: StepRun, now: datetime) -> None:
        run.n_requests = len(self.by_origin)
        for origin, pairs in sorted(self.by_origin.items()):
            try:
                answer = self.client.special_offers_round_trip(origin)
            except Exception as exc:          # one origin must not lose the rest
                _graphql_failure(conn, run, origin, exc)
                continue
            rows = answer.response["payload"].get("data", {}).get(graphql.SPECIAL_OFFERS_FIELD) or []
            run.answer(answer.response, observations=len(rows),
                       new=_store_partner_offers(conn, pairs, answer.offers, now))

    def finish(self, ctx: Context, conn: sqlite3.Connection, run: StepRun, status: str,
               now: datetime) -> SpecialOffersSummary:
        return SpecialOffersSummary(run.run_id, self.n_deals, run.n_requests, run.n_new,
                                    run.errors)


def _store_partner_offers(conn: sqlite3.Connection, pairs: list[tuple[Deal, Observation]],
                          offers: list, now: datetime) -> int:
    """Each deal's discount on Aviasales' list, or null off it (D46); how many were on it."""
    flagged = 0
    for deal, obs in pairs:
        found = graphql.special_offer_for(obs, offers)
        db.set_partner_offer(conn, deal.id, None if found is None else found.discount,
                             None if found is None else now)
        flagged += found is not None
    return flagged


# --- recheck ------------------------------------------------------------------

def run_recheck(ctx: Context, conn: sqlite3.Connection, run_id: int | None = None,
                now: datetime | None = None) -> list[tuple[Deal, Observation, Recheck]]:
    """Re-verify every open deal against the newest run; expire the ones that moved.

    Only a successful answer for this source, airport (or city) and month
    can say a fare has gone. A failure gets bounded grace, never a new timestamp.
    """
    now = now or db.utcnow()
    if run_id is None:
        last = db.latest_collection_start(conn)
        run_id = last[0] if last else None
    pending = db.recheckable_deals(conn)
    rows = db.observations_seen_since(conn, run_id) if run_id is not None and pending else []
    indexed = coverage.by_scope(rows, ryanair.AIRLINE_SOURCES)
    logs = {name: answers.receipts(conn, name) for name in {o.source for _, o in pending}}
    checks = []
    for deal, obs in pending:
        airline = obs.source in ryanair.AIRLINE_SOURCES
        name = coverage.scope(obs, airline=airline)
        matched = indexed.get((obs.source, obs.route_key, name), [])
        answered = logs[obs.source].confirmation(obs, matched, floor=run_id, airline=airline)
        checks.append((deal, obs, answered, [o for o in matched if o.last_run_id == answered]))
    finished = db.completed_results(conn, (run for _, _, run, _ in checks))
    results = []
    for deal, obs, answered, offers in checks:
        rules = route_for(ctx, conn, obs.route_key).rules
        check = scheduled_recheck(deal, obs, offers, ctx.config.detector, rules, now, finished.get(answered))
        if check is None:
            continue
        result, at, missing = check
        if result.kind == "rules":
            # A local rule or timeout is not a new successful fetch. Keep the last real check.
            db.expire_deal(conn, deal.id, result.reason, kind="rules", at=at,
                           confirmation_missing=missing, statuses=db.RECHECKABLE_STATUSES)
        else:
            db.record_recheck(conn, deal.id, valid=result.valid, latest_price=result.latest_price,
                              reason=result.reason, kind=result.kind, at=at,
                              checked_observation_id=result.observation_id)
        if not result.valid:
            _mark_expired_outputs(ctx, deal.id, result.reason, now)
        results.append((db.get_deal(conn, deal.id)[0], obs, result))
    close_empty_promotions(conn, now)
    return results


def run_reevaluate(ctx: Context, conn: sqlite3.Connection,
                   now: datetime | None = None) -> list[tuple[Deal, Observation, str]]:
    """Every deal awaiting review judged again against its departure month's current typical
    low and the route's current rules (D40): one that would not be detected now expires, with
    the reason (`recheck.promotion_expiry`). Runs after detection on every run, so a deal
    detected on a young typical low (before D40) never waits for a human to be published.

    Pipeline-owned, like the price recheck's expiry (D26). Approved deals are left to the price
    recheck: a human approved them against the figures the review showed."""
    now = now or db.utcnow()
    cfg = ctx.config.detector
    baselines: dict[str, dict[tuple[int, int], detector.Baseline]] = {}
    expired = []
    for deal, obs in db.open_deals(conn):
        if deal.status not in db.AWAITING_REVIEW:
            continue
        route = route_for(ctx, conn, obs.route_key)
        if route.key not in baselines:
            baselines[route.key] = detector.month_baselines(route_history(ctx, conn, route, now),
                                                            cfg, now, route.rules)
        base = baselines[route.key].get(detector.month_key(obs), detector.Baseline(None, 0, 0))
        reason = promotion_expiry(obs, deal.rule, base, cfg, route.price_cap_eur)
        if reason is None:
            continue
        db.expire_deal(conn, deal.id, reason, kind="superseded", at=now)   # a judgement, not the fare
        _mark_expired_outputs(ctx, deal.id, reason, now)
        expired.append((db.get_deal(conn, deal.id)[0], obs, reason))
    close_empty_promotions(conn, now)
    return expired


def run_probe_expiry(ctx: Context, conn: sqlite3.Connection,
                     now: datetime | None = None) -> list[tuple[Deal, Observation, str]]:
    """Every open deal (approved ones too: they are the ones on the site) that the probe
    contradicts (D65, `recheck.probe_contradiction`: a cache deal whose trip every configured
    engine recently saw clearly dearer, at its airport, after its price was found) expires
    with kind `contradicted` and the reason. Runs in `detect` right after the re-evaluation,
    so after the probe's import and the recheck, before the automatic approval.

    Pipeline-owned (D26), like the recheck's expiry. The probe only takes a promotion down: its
    rows never confirm one. No run row: it stores no observation."""
    now = now or db.utcnow()
    cfg = ctx.config.detector.probe_expiry
    expired = []
    for deal, obs in db.recheckable_deals(conn):
        readings = db.trip_observations(conn, obs, COMPARISON_SOURCES)
        hit = probe_contradiction(obs, readings, cfg, now)
        if hit is None:
            continue
        reason = hit.reason
        db.expire_deal(conn, deal.id, reason, kind="contradicted", at=now,
                       statuses=db.RECHECKABLE_STATUSES)
        _mark_expired_outputs(ctx, deal.id, reason, now)
        expired.append((db.get_deal(conn, deal.id)[0], obs, reason))
    close_empty_promotions(conn, now)
    return expired


@dataclass(frozen=True)
class ProbeExpiry(StepSummary):
    """What the probe rule took down in a `detect` step (D65)."""

    expired: list[tuple[Deal, Observation, str]]
    errors: list[str] = field(default_factory=list)

    def describe(self) -> str:
        return f"Probe expiry: {len(self.expired)} contradicted"


def probe_expiry_step(ctx: Context, conn: sqlite3.Connection,
                      now: datetime | None = None) -> ProbeExpiry | StepFailed:
    """`run_probe_expiry` under the run steps' guard: like every probe step (D48), it never
    fails the run; an error is one red line."""
    return guard("Probe expiry", lambda: ProbeExpiry(run_probe_expiry(ctx, conn, now)))


def _mark_expired_outputs(ctx: Context, deal_id: int, reason: str, now: datetime) -> None:
    """Drop a NÃO PUBLICAR note into any already-rendered folder of this deal."""
    for folder in ctx.output_dir.glob(f"*/deal-*-{deal_id}"):
        _write_text(folder / "EXPIRADO.txt",
                    f"NÃO PUBLICAR: deal expirado a {i18n_pt.lisbon_timestamp(now)}.\n"
                    f"Motivo: {reason}\n")


# --- review (approval queue) ---------------------------------------------------

def price_source(ctx: Context, *, max_attempts: int = 3) -> TravelpayoutsSource:
    c = ctx.config.collector
    return TravelpayoutsSource(ctx.secrets.travelpayouts_token, currency=c.currency,
                               limit=c.limit_per_request, market=c.market,
                               booking_base=c.booking_base, max_attempts=max_attempts,
                               limiter=RateLimiter(c.requests_per_minute))


def _fetch_trip_month(ctx: Context, conn: sqlite3.Connection,
                      obs: Observation, now: datetime) -> tuple[Fetched, RouteRules]:
    """The deal's route and departure month, priced now at the deal's own source: the price shown
    must come from the same place as the link (D13, D47). One request, as in the review Function
    (D29): the reviewer or the next full path asks again, and the approvals never spend the
    site build's time on retries (D112)."""
    rules = route_for(ctx, conn, obs.route_key).rules
    month = obs.departure_date.replace(day=1)
    airline = obs.source == ryanair.SOURCE
    source = ryanair.SOURCE if airline else ctx.config.collector.source
    paused = pauses.active(conn, source, now)
    if paused:
        raise NotAttempted(f"{'a Ryanair' if airline else 'o Travelpayouts'} está em pausa até "
                           f"{i18n_pt.lisbon_from(paused)}")
    try:
        if airline:
            fetched = ryanair_source(ctx).fetch_fares(obs.origin, obs.destination,
                                                      obs.destination_airport or "", month, rules=rules)
        else:
            fetched = price_source(ctx, max_attempts=1).fetch(obs.origin, obs.destination, month,
                                                              rules=rules)
    except RyanairError as exc:
        if exc.kind == "blocked":
            pauses.airline_refusal(conn, exc, now, ctx.config.airlines.ryanair.blocked_hours)
        raise
    except TravelpayoutsError as exc:
        pauses.cache_refusal(conn, exc, now)
        raise
    return fetched, rules


CHECK_FAILED = "Não foi possível verificar o preço agora"


def _come_back(retry_after: str | None, now: datetime) -> str:
    """When a rate-limited check is worth repeating: what the provider asked, a minute at least."""
    at = pauses.retry_at(now, retry_after, pauses.RATE_WINDOW)
    if at == now + pauses.RATE_WINDOW:
        return "daqui a um minuto"
    return f"a partir de {i18n_pt.lisbon_from(at)}"


def check_failure(exc: Exception, now: datetime) -> str:
    """The reviewer's pt-PT reason when the provider couldn't price a deal: no English and no
    response text (that stays in the run's error / the log). The review Function says the same
    (web/functions/_lib/review/live-check.ts; cases in live-check-cases.json `failures`)."""
    if isinstance(exc, NotAttempted):
        why = str(exc)
    elif isinstance(exc, RyanairError) and exc.kind == "blocked":
        why = "a Ryanair recusou o pedido (a fonte fica em pausa)"
    elif isinstance(exc, RyanairError) and exc.kind == "http":
        why = f"a Ryanair respondeu com o erro HTTP {exc.status}"
    elif isinstance(exc, RyanairError):
        why = "resposta inesperada da Ryanair"
    elif isinstance(exc, TravelpayoutsError) and exc.kind == "http" and exc.status == 429:
        why = f"o Travelpayouts está a limitar os pedidos. Tenta {_come_back(exc.retry_after, now)}"
    elif isinstance(exc, TravelpayoutsError) and exc.kind == "http":
        why = f"o Travelpayouts respondeu com o erro HTTP {exc.status}"
    elif isinstance(exc, TravelpayoutsError) and exc.kind == "api":
        why = "o Travelpayouts devolveu um erro"
    elif isinstance(exc, TravelpayoutsError) and exc.kind == "token":
        why = "falta o token do Travelpayouts (TRAVELPAYOUTS_TOKEN)"
    elif isinstance(exc, httpx.HTTPError):
        why = "o Travelpayouts não respondeu"
    else:
        why = "resposta inesperada do Travelpayouts"
    return f"{CHECK_FAILED}: {why}."


def deal_outcomes(ctx: Context, conn: sqlite3.Connection,
                  since: datetime) -> list[outcomes.Outcome]:
    """Every deal detected since `since` as the survival report reads it (D56): its expiry, who
    approved it, its route's kind and the cheap dates around it at detection."""
    kinds = {r.key: r.kind for r in routes.all_routes(conn, ctx.config.routes)}
    backfilled = db.expiries_backfilled_before(conn)
    return [outcomes.outcome(
                deal, obs, route_kind=kinds.get(obs.route_key, outcomes.UNKNOWN),
                seen=db.month_observations(conn, obs, until=deal.detected_at,
                                           seen_since=deal.detected_at - outcomes.BREADTH_WINDOW),
                backfilled_before=backfilled)
            for deal, obs in db.deals_detected_since(conn, since)]


def review_survival(ctx: Context, conn: sqlite3.Connection,
                    now: datetime) -> dict[tuple[str, str | None], outcomes.Horizon]:
    """How often deals of each source and confidence were gone within 24 h of detection over
    the last `review.outcomes_days` days, where at least `review.outcomes_min_n` were judged:
    what both review pages print next to a queue item (#79, D56)."""
    cfg = ctx.config.review
    rows = deal_outcomes(ctx, conn, now - timedelta(days=cfg.outcomes_days))
    return {k: mark for k, mark in outcomes.by_source_and_confidence(rows, 24).items()
            if mark.judged >= cfg.outcomes_min_n}


def site_survival(ctx: Context, conn: sqlite3.Connection, now: datetime) -> outcomes.Published | None:
    """What a live promotion page may tell visitors about the promotions approved in the last
    `review.outcomes_days` days (#79, Miguel 2026-11-05): how many were still bookable
    `outcomes.PUBLISHED_HOURS` after approval. None below `review.outcomes_min_n` judged."""
    cfg = ctx.config.review
    rows = deal_outcomes(ctx, conn, now - timedelta(days=cfg.outcomes_days))
    return outcomes.published(rows, min_n=cfg.outcomes_min_n)


def find_deal(conn: sqlite3.Connection, deal_id: int) -> tuple[Deal, Observation]:
    """The deal and its observation, or `UnknownDeal` in pt-PT for the reviewer."""
    try:
        return db.get_deal(conn, deal_id)
    except KeyError:
        raise UnknownDeal(f"O deal {deal_id} não existe nesta base de dados.") from None


def live_check(ctx: Context, conn: sqlite3.Connection, deal_id: int,
               now: datetime | None = None) -> tuple[Deal, Recheck]:
    """Fetch this deal's route and departure month right now and recheck the price.

    Without R2 keys this database is the real one: the prices are stored as a `live_check` run
    (traceable like any other data) and a deal whose price moved expires immediately (a
    recheck, owned by the pipeline like `run_recheck`). With R2 keys it is a local copy a later
    pull sets aside, so the check only reports (`price_now`: nothing stored, no status change)
    and the next run's recheck expires the deal (D26).
    """
    deal, obs = find_deal(conn, deal_id)
    if deal.status not in db.OPEN_STATUSES:
        raise ReviewError(f"O deal {deal_id} está '{STATUS_PT[deal.status]}' e já não é verificado.")
    if ctx.remote_store:
        return deal, price_now(ctx, conn, deal_id, now)
    run_id = db.start_run(conn, obs.source, scope="live_check")
    try:
        fetched, rules = _fetch_trip_month(ctx, conn, obs, now or db.utcnow())
    except Exception as exc:
        db.finish_run(conn, run_id, status="failed", n_requests=0 if isinstance(exc, NotAttempted) else 1,
                      n_observations=0, error=str(exc))
        raise ReviewError(check_failure(exc, now or db.utcnow())) from exc
    fresh = fetched.observations
    stored = db.insert_observations(conn, run_id, fresh)
    archive.write_run(ctx.object_store, conn, run_id, [fetched.response])
    db.finish_run(conn, run_id, status="ok", n_requests=1, n_observations=len(fresh),
                  n_new=stored.new, error=None)
    now = now or db.utcnow()
    # Look up the stored rows so that a deduplicated quote keeps its own id.
    checked = [o for o in db.observations_seen_since(conn, run_id) if o.last_run_id == run_id]
    result = recheck(obs, checked, ctx.config.detector, now, rules=rules,
                     typical_low=deal.baseline_median)
    db.record_recheck(conn, deal_id, valid=result.valid, latest_price=result.latest_price,
                      reason=result.reason, kind=result.kind, at=now,
                      checked_observation_id=result.observation_id)
    if not result.valid:
        _mark_expired_outputs(ctx, deal_id, result.reason, now)
        close_empty_promotions(conn, now)
    return db.get_deal(conn, deal_id)[0], result


def price_now(ctx: Context, conn: sqlite3.Connection, deal_id: int,
              now: datetime | None = None) -> Recheck:
    """The approval gate: this deal's trip priced right now, same rule as the recheck.

    Stores no price or decision. A source refusal records only its pause. A moved price
    refuses approval, and the run's own recheck expires the deal (D26).
    """
    deal, obs = db.get_deal(conn, deal_id)
    try:
        fetched, rules = _fetch_trip_month(ctx, conn, obs, now or db.utcnow())
    except Exception as exc:
        raise ReviewError(check_failure(exc, now or db.utcnow())) from exc
    return recheck(obs, fetched.observations, ctx.config.detector, now or db.utcnow(), rules=rules,
                   typical_low=deal.baseline_median)


@dataclass(frozen=True)
class ReviewResult:
    """A review decision written as an event (D26)."""

    event: review_events.Event
    deal: Deal                                   # as the database has it now
    outcome: review_events.Outcome | None        # None: pending, applied by the next run (R2)
    check: Recheck | None = None                 # the live price check behind an approval


def pending_decisions(ctx: Context, conn: sqlite3.Connection) -> list[review_events.Event]:
    """Decisions written but not applied to this database yet, oldest first."""
    return review_events.pending(ctx.object_store, conn)


def ensure_current_copy(ctx: Context) -> None:
    """With R2 keys the bucket's database is the real one and this machine decides on a local
    copy: refuse (ReviewError) when the bucket has a newer generation than the copy came from,
    so a decision is never made on statuses a run has since changed (D26)."""
    if not ctx.remote_store:
        return
    remote = sync.remote_meta(ctx.object_store)
    if remote is None:
        return
    state = sync.read_state(ctx.sync_state_path)
    if state is None or remote.generation > state.generation:
        have = f"da geração {state.generation}" if state else "nunca sincronizada"
        raise ReviewError(f"A base de dados no bucket é mais recente (geração "
                          f"{remote.generation}; esta cópia é {have}): corre "
                          "`escapadinha store pull` primeiro.")


def _decidable(ctx: Context, conn: sqlite3.Connection, deal_id: int, kind: str,
               post_url: str | None = None) -> Deal:
    """Refuse up front what the applier would refuse now (same rules), so the reviewer hears
    it at once; the applier still re-checks against the status at application time."""
    ensure_current_copy(ctx)
    deal, _ = find_deal(conn, deal_id)
    waiting = [e for e in pending_decisions(ctx, conn) if e.deal_id == deal_id]
    if waiting:
        e = waiting[-1]
        raise ReviewError(f"Já há uma decisão pendente para o deal {deal_id} "
                          f"({DECISION_PT[e.type]}, {e.actor}): é aplicada na próxima execução.")
    check_decision(kind, deal.status, affiliate_url=deal.affiliate_url, post_url=post_url)
    return deal


def _decide(ctx: Context, conn: sqlite3.Connection, event: review_events.Event,
            check: Recheck | None = None) -> ReviewResult:
    """Write the event. With a local database (no R2 keys) nothing else owns it, so apply at
    once; with R2 the next `run` applies it to the bucket's database."""
    review_events.write(ctx.object_store, event)
    outcome = None
    if not ctx.remote_store:
        # at the event's own time: a caller's `now` (tests, backfills) must not meet the real clock here
        outcome = next((o for o in apply_review_events(ctx, conn, event.created_at)
                        if o.event_id == event.id), None)
    return ReviewResult(event, db.get_deal(conn, event.deal_id)[0], outcome, check)


def approve(ctx: Context, conn: sqlite3.Connection, deal_id: int, note: str | None = None, *,
            actor: str, now: datetime | None = None) -> ReviewResult:
    """Live price check, then an `approve` event carrying it. A moved price refuses (ReviewError
    with the reason) and writes nothing."""
    _decidable(ctx, conn, deal_id, "approve")
    now = now or db.utcnow()
    check = price_now(ctx, conn, deal_id, now)
    if not check.valid:
        raise ReviewError(f"O preço mudou ({check.reason}): não aprovado. "
                          "A próxima recolha expira o deal.")
    event = review_events.Event.new("approve", deal_id, actor=actor, now=now, note=note,
                                    live_check=review_events.LiveCheck.from_recheck(check, now))
    return _decide(ctx, conn, event, check)


def reject(ctx: Context, conn: sqlite3.Connection, deal_id: int, note: str | None = None, *,
           actor: str, now: datetime | None = None) -> ReviewResult:
    _decidable(ctx, conn, deal_id, "reject")
    event = review_events.Event.new("reject", deal_id, actor=actor, now=now or db.utcnow(),
                                    note=note)
    return _decide(ctx, conn, event)


def mark_published(ctx: Context, conn: sqlite3.Connection, deal_id: int,
                   post_url: str | None = None, *, actor: str,
                   now: datetime | None = None) -> ReviewResult:
    _decidable(ctx, conn, deal_id, "published", post_url)
    event = review_events.Event.new("published", deal_id, actor=actor, now=now or db.utcnow(),
                                    post_url=post_url)
    return _decide(ctx, conn, event)


@dataclass(frozen=True)
class AutoReview:
    """What the automatic approval (D46) did with one rendered candidate."""

    deal_id: int
    route: str
    approved: bool
    reason: str                  # pt-PT: what passed, or why it was left to a human


def run_auto_approve(ctx: Context, conn: sqlite3.Connection,
                     now: datetime | None = None) -> list[AutoReview]:
    """Automatic approval for the website (D46), in the full path right after rendering: every
    rendered candidate that passes `auto_review.disqualified` is approved through `approve` (the
    live price check is the gate, as for a human; a moved price writes nothing and the next
    recheck expires the deal), then the pending events are applied, so the export that follows
    publishes it. Never raises for one deal: a failed check or a refused decision is reported.
    No daily cap (D51): every candidate the rules and the live check accept is approved."""
    now = now or db.utcnow()
    cfg = ctx.config.review.auto_approve
    results: list[AutoReview] = []
    if not cfg.enabled:
        return results
    written = False
    for deal, obs in db.deals_with_status(conn, "rendered"):
        why = auto_review.disqualified(deal, obs, cfg, now=now)
        if not why and cfg.require_airline_history and obs.source in ryanair.AIRLINE_SOURCES:
            detector_cfg = ctx.config.detector
            history = db.month_observations(
                conn, obs, seen_since=deal.detected_at - timedelta(days=detector_cfg.lookback_days),
                until=deal.detected_at)
            base = auto_review.airline_history(obs, history, detector_cfg,
                                               route_for(ctx, conn, obs.route_key).rules,
                                               at=deal.detected_at)
            if not detector.is_mature(base, detector_cfg):
                why = (f"histórico da companhia para {obs.destination_airport} em "
                       f"{obs.departure_date:%m/%Y} com {base.sample_size} de "
                       f"{detector_cfg.min_baseline_days} dias necessários")
        if why is not None:
            results.append(AutoReview(deal.id, obs.route_key, False, why))
            continue
        try:
            approve(ctx, conn, deal.id, auto_review.NOTE, actor=auto_review.ACTOR, now=now)
        except (ReviewError, TravelpayoutsError) as exc:
            results.append(AutoReview(deal.id, obs.route_key, False, str(exc)))
            continue
        written = True
        results.append(AutoReview(deal.id, obs.route_key, True, auto_review.summary(deal, obs)))
    if written and ctx.remote_store:          # a local database applied it in `_decide` already
        apply_review_events(ctx, conn, now)
    return results


def apply_review_events(ctx: Context, conn: sqlite3.Connection,
                        now: datetime | None = None) -> list[review_events.Outcome]:
    """First step of every run: apply pending review events (D26). Never raises for a bad event.
    Approve events older than `review.approve_max_age_hours` are refused."""
    max_age = timedelta(hours=ctx.config.review.approve_max_age_hours)
    now = now or db.utcnow()
    outcomes = review_events.apply_pending(ctx.object_store, conn, now=now,
                                           durable=not ctx.remote_store, approve_max_age=max_age,
                                           plan_posts=_post_planner(ctx))
    close_empty_promotions(conn, now)       # D53: a rejected last date closes the promotion
    return outcomes


# --- posting queue (D32) --------------------------------------------------------

def _post_planner(ctx: Context) -> review_events.PlanPosts:
    """What an applied approval queues: Instagram at the next free daily slot, Telegram now."""
    cfg = ctx.config.posting

    def plan(conn: sqlite3.Connection, deal_id: int, now: datetime) -> list[tuple[str, datetime]]:
        # D53: one post per promotion: a date joining a promotion that already has posts
        # (queued or published) queues nothing; a cancelled post leaves the next date to try.
        deal = db.get_deal(conn, deal_id)[0]
        if deal.promotion_id is not None and any(
                p.status in ("queued", "published") for p in db.promotion_posts(conn, deal.promotion_id)):
            return []
        due = {"instagram": posting.next_slot(now, db.post_due_times(conn, "instagram"),
                                              slots=cfg.slots, max_per_day=cfg.max_per_day),
               "telegram": now}
        return [(channel, due[channel]) for channel in posting.CHANNELS]
    return plan


@dataclass(frozen=True)
class PostResult:
    post: Post               # as stored after this step
    action: posting.PostAction
    reason: str | None = None


def _same_quote(conn: sqlite3.Connection, original: int, current: int) -> bool:
    """Rechecking an unchanged ticket can create another observation every day."""
    if original == current:
        return True
    try:
        before, after = db.get_observation(conn, original), db.get_observation(conn, current)
    except KeyError:
        return False
    return before.same_quote(after)


def _message(ctx: Context, conn: sqlite3.Connection, post: Post, deal: Deal,
             obs: Observation) -> posting.Message:
    view = text_view(ctx, conn, deal, obs)
    text = deal_caption_text(ctx, view) if post.channel == "instagram" else whatsapp_text(view)
    shown = obs if obs.id == view.observation_id else db.get_observation(conn, view.observation_id)
    other = tuple((d.deal_id, d.observation_id) for d in view.other_dates)
    return posting.Message(post, deal, shown, f"{view.origin_city} → {view.destination_headline}",
                           view.price, text, deal.affiliate_url, other,
                           original_fares_valid=posting.caption_still_valid(
                               post, deal.id, {deal.id: shown.id, **dict(other)},
                               lambda before, after: _same_quote(conn, before, after)))


@dataclass(frozen=True)
class PublisherSetup:
    """What a publisher factory gets (`PUBLISHERS`): one run's context, database, HTTP client,
    clock, log and sleeper."""

    ctx: Context
    conn: sqlite3.Connection
    http: httpx.Client
    now: datetime
    log: Callable[[str], None]
    sleep: Callable[[float], None]


def _site_images(setup: PublisherSetup) -> dict:
    """The promotion's public JPEGs and their HEAD check, as both real publishers take them."""
    from escapadinha.website import image_problem, public_jpeg_urls   # imports this module
    return {"image_urls": lambda deal: public_jpeg_urls(setup.ctx, deal),
            "check_image": lambda url: image_problem(setup.http, url),
            "save": lambda post_id, **fields: db.save_post_progress(setup.conn, post_id, **fields)}


def _instagram_publisher(s: PublisherSetup) -> posting.Publisher:
    """Instagram (D36): needs both INSTAGRAM_* secrets and a usable token (refreshed here when
    due, every run, so a quiet week never lets it expire); else `Paused`."""
    secrets, api = s.ctx.secrets, s.ctx.config.instagram
    if not secrets.instagram_configured:
        return instagram.Paused("À espera do token: faltam INSTAGRAM_ACCESS_TOKEN e/ou "
                                f"INSTAGRAM_ACCOUNT_ID (.env ou secrets do GitHub, "
                                f"{instagram.RUNBOOK}).")
    try:
        token, problem = instagram.ensure_token(
            secrets.instagram_access_token.strip(), api, conn=s.conn, store=s.ctx.object_store,
            http=s.http, now=s.now, log=s.log)
    except Exception as exc:                # e.g. the store unreachable: never stops the run
        token, problem = None, (f"Não foi possível ler ou guardar o token do Instagram "
                                f"({type(exc).__name__}); as publicações esperam.")
    if token is None:
        s.log(f"Instagram: {problem}")
        return instagram.Paused(problem)
    return instagram.InstagramPublisher(
        instagram.Graph(s.http, api, token), secrets.instagram_account_id.strip(),
        **_site_images(s), now=s.now, images_wait=timedelta(hours=api.images_wait_hours),
        sleep=s.sleep, log=s.log, token_state=lambda problem: instagram.token_state(s.conn, problem))


def _telegram_publisher(s: PublisherSetup) -> posting.Publisher:
    """Telegram (D38): needs both TELEGRAM_* secrets, the channel an @handle or a numeric id;
    else `Paused` (posts wait, the run goes on)."""
    secrets = s.ctx.secrets
    if not secrets.telegram_configured:
        return posting.Paused("telegram", "À espera do bot: faltam TELEGRAM_BOT_TOKEN e/ou "
                                          "TELEGRAM_CHANNEL (.env ou secrets do GitHub, "
                                          f"{telegram.RUNBOOK}).")
    malformed = telegram.channel_problem(secrets.telegram_channel)
    if malformed:
        s.log(f"Telegram: {malformed}")
        return posting.Paused("telegram", malformed)
    return telegram.TelegramPublisher(
        telegram.BotApi(s.http, secrets.telegram_bot_token.strip()),
        secrets.telegram_channel.strip(),
        store=s.ctx.object_store, **_site_images(s), now=s.now,
        images_wait=timedelta(hours=s.ctx.config.telegram.images_wait_hours), log=s.log,
        problem=lambda reason: telegram.problem_state(s.conn, reason))


@dataclass(frozen=True)
class PublisherKind:
    """One publisher name of `posting.publishers` (config's `PublisherName`): how a run builds
    it, and what `queue list` says about it (pt-PT notices: a token, a channel, a send to
    confirm)."""

    build: Callable[[PublisherSetup], posting.Publisher]
    notices: Callable[[Context, sqlite3.Connection], list[str]] = lambda ctx, conn: []


# `paused` (D46): the channel is kept quiet on purpose; due posts wait, nothing is settled.
PAUSED_REASON = ("Em pausa por decisão do Miguel (2026-10-24): só o site publica. As publicações "
                 "ficam à espera; para retomar, muda posting.publishers no config.yaml.")

# The one place a publisher is registered (a test checks config's `PublisherName` against it).
PUBLISHERS: dict[str, PublisherKind] = {
    "dry-run": PublisherKind(lambda s: posting.DryRunPublisher(s.log)),
    "paused": PublisherKind(lambda s: posting.Paused("paused", PAUSED_REASON),
                            lambda ctx, conn: [PAUSED_REASON]),
    "instagram": PublisherKind(_instagram_publisher,
                               lambda ctx, conn: instagram.notices(conn)),
    "telegram": PublisherKind(_telegram_publisher,
                              lambda ctx, conn: telegram.notices(
                                  conn, ctx.object_store, ctx.secrets.telegram_channel)),
}


def publishers_for(ctx: Context, conn: sqlite3.Connection, http: httpx.Client, *,
                   now: datetime, log: Callable[[str], None],
                   sleep: Callable[[float], None]) -> dict[str, posting.Publisher]:
    """channel -> publisher, from `posting.publishers` in config, built by `PUBLISHERS`. A real
    publisher without its secrets (or token) is paused: its due posts wait, never settled by a
    dry run, so no post is lost (D36, D38)."""
    setup = PublisherSetup(ctx, conn, http, now, log, sleep)
    return {channel: PUBLISHERS[name].build(setup)
            for channel, name in ctx.config.posting.publishers.items()}


def publisher_notices(ctx: Context, conn: sqlite3.Connection) -> list[str]:
    """What `queue list` says about the configured publishers (pt-PT)."""
    names = dict.fromkeys(ctx.config.posting.publishers.values())
    return [notice for name in names for notice in PUBLISHERS[name].notices(ctx, conn)]


def retry_post(ctx: Context, conn: sqlite3.Connection, deal_id: int, channel: str, *,
               now: datetime | None = None) -> str:
    """`escapadinha queue retry`: Miguel checked the channel after a send whose answer was lost
    (D38) and the message isn't there: put the cancelled post back in the queue. Written to the
    object store; without R2 applied at once, with R2 by the next run (which owns the database).
    Raises `telegram.RetryRefused` (pt-PT) when there is nothing to put back."""
    now = now or db.utcnow()
    if channel != "telegram":
        raise telegram.RetryRefused("Só as publicações do Telegram voltam à fila assim (o "
                                    "Instagram encontra sozinho um post perdido).")
    deal, _ = db.get_deal(conn, deal_id)
    if deal.status not in WHATSAPP_STATUSES:
        raise telegram.RetryRefused(f"deal {deal_id}: a promoção já não está aprovada "
                                    f"({STATUS_PT[deal.status]}): não volta à fila.")
    telegram.request_retry(ctx.object_store, deal, now=now)
    if ctx.remote_store:
        return (f"deal {deal_id}: pedido registado; a próxima execução põe a publicação do "
                "Telegram de novo na fila.")
    telegram.apply_retries(conn, ctx.object_store, log=lambda line: None)
    return f"deal {deal_id}: a publicação do Telegram voltou à fila e sai na próxima execução."


def _run_stories(ctx: Context, conn: sqlite3.Connection, publishers: dict[str, posting.Publisher],
                 now: datetime, log: Callable[[str], None]) -> None:
    """Pending stories of published carousels (D36): skipped once `posting.story_verdict` says
    so or after `posting.max_attempts` errors; a wait counts nothing. Never touches the post."""
    cfg = ctx.config.posting
    max_check_age = timedelta(hours=cfg.max_check_age_hours)
    Story = posting.StoryStatus
    for post in db.posts(conn, "published"):
        publisher = publishers.get(post.channel)
        if post.story_status != Story.PENDING or not isinstance(publisher, posting.StoryPublisher):
            continue
        # A grouped promotion can have a different cover from the date that queued it.
        subject = post.quoted_fares[0][0] if post.quoted_fares else post.deal_id
        deal, obs = db.get_deal(conn, subject)
        what = f"Story Instagram deal {subject}"
        verdict = posting.story_verdict(post, deal, now=now, max_check_age=max_check_age)
        if (verdict.action is posting.VerdictAction.PUBLISH and post.quoted_fares
                and (missing_checked_fare(conn, deal, obs) or not _same_quote(
                    conn, post.quoted_fares[0][1], shown_observation(conn, deal, obs).id))):
            verdict = posting.Verdict(posting.VerdictAction.CANCEL,
                                      "A tarifa da capa mudou. A story já não sai.")
        if verdict.action is posting.VerdictAction.CANCEL:
            db.save_post_progress(conn, post.id, story_status=Story.SKIPPED,
                                  story_note=verdict.reason)
            log(f"{what}: não sai ({verdict.reason})")
            continue
        done = posting.attempt(lambda: publisher.publish_story(post, deal))
        if done.wait:
            db.save_post_progress(conn, post.id, story_note=done.wait)
            log(f"{what}: à espera ({done.wait})")
        elif done.cancel:
            db.save_post_progress(conn, post.id, story_status=Story.SKIPPED,
                                  story_note=done.cancel)
            log(f"{what}: não sai ({done.cancel})")
        elif done.error:
            attempts = db.story_fails(conn, post.id, done.error)
            if attempts >= cfg.max_attempts:
                db.save_post_progress(conn, post.id, story_status=Story.SKIPPED,
                                      story_note=f"A story falhou {attempts} vezes: {done.error}")
                log(f"{what}: não sai (falhou {attempts} vezes: {done.error})")
            else:
                log(f"{what}: falhou ({done.error}), nova tentativa na próxima execução")
        else:
            db.save_post_progress(conn, post.id, story_status=Story.PUBLISHED,
                                  story_media_id=done.result, story_note=None)
            log(f"{what}: publicada")


def run_publish(ctx: Context, conn: sqlite3.Connection, now: datetime | None = None, *,
                log: Callable[[str], None] = print,
                publishers: dict[str, posting.Publisher] | None = None,
                sleep: Callable[[float], None] = time.sleep) -> list[PostResult]:
    """Every run, after `detect` and before `run_path.decide` (fast and full path, so after this
    run's recheck): cancel queued posts whose promotion can no longer go out, then publish the
    due ones whose price was verified recently (`posting.verdict`, D32). At most one Instagram
    post per run, so a backlog never goes out in a burst. A publisher error leaves the post
    queued; `posting.max_attempts` errors cancel it; a `PublishWait` (images not deployed yet,
    API limit, token, no secrets) waits without counting one. A real Instagram post writes a
    `published` decision and leaves its story pending, posted right after (`_run_stories`, D36);
    a Telegram message (D38) only settles its row (message link in `result_url`)."""
    now = now or db.utcnow()
    cfg = ctx.config.posting
    try:                              # Miguel's `queue retry` requests (D38) first
        telegram.apply_retries(conn, ctx.object_store, log=log)
    except Exception as exc:          # the store unreachable: never stops the run
        log(f"Telegram: os pedidos de `queue retry` não foram lidos ({type(exc).__name__}).")
    with httpx.Client(timeout=30) as http:
        publishers = publishers or publishers_for(ctx, conn, http, now=now, log=log, sleep=sleep)
        max_check_age = timedelta(hours=cfg.max_check_age_hours)
        results, instagram_done = [], False
        for post in db.posts(conn, "queued"):
            deal, obs = post_subject(conn, post)
            verdict = posting.verdict(post, deal, now=now, max_check_age=max_check_age)
            closed = promotion_closed(conn, post)           # D53: the whole promotion is over
            if closed is not None:
                verdict = posting.Verdict(posting.VerdictAction.CANCEL, closed)
            elif (verdict.action is posting.VerdictAction.PUBLISH
                  and missing_checked_fare(conn, deal, obs)):
                verdict = posting.Verdict(posting.VerdictAction.WAIT,
                                          "Falta o registo da tarifa. Aguarda nova confirmação.")
            elif verdict.action is posting.VerdictAction.PUBLISH and stale_renders(conn, [(deal, obs)]):
                verdict = posting.Verdict(posting.VerdictAction.WAIT,
                                          "A imagem ainda mostra a tarifa anterior. Aguarda a nova versão.")
            if verdict.action is posting.VerdictAction.CANCEL:
                db.settle_post(conn, post.id, "cancelled", at=now, reason=verdict.reason)
                action, reason = posting.PostAction.CANCELLED, verdict.reason
            elif (verdict.action is posting.VerdictAction.LATER
                  or (post.channel == "instagram" and instagram_done)):
                continue
            elif verdict.action is posting.VerdictAction.WAIT:
                db.post_waits(conn, post.id, verdict.reason, failed=False)
                action, reason = posting.PostAction.WAITING, verdict.reason
            else:
                action, reason = _publish_one(ctx, conn, publishers[post.channel], post, deal,
                                              obs, now, log)
                instagram_done = instagram_done or (post.channel == "instagram" and action
                                                    is posting.PostAction.PUBLISHED)
            results.append(PostResult(db.get_post(conn, post.id), action, reason))
        _run_stories(ctx, conn, publishers, now, log)
    return results


def promotion_closed(conn: sqlite3.Connection, post: Post) -> str | None:
    """Why the post's promotion is closed (D53: no date left open), as the cancel reason the
    queue shows; None while it is open or the post has no promotion."""
    if post.promotion_id is None:
        return None
    promotion = db.get_promotion(conn, post.promotion_id)
    if promotion.closed_at is None:
        return None
    if promotion.closed_reason == REJECTED_ALL:
        return "A promoção foi rejeitada."
    why = f": {promotion.closed_reason}" if promotion.closed_reason else ""
    return f"A promoção expirou{why}."


def post_subject(conn: sqlite3.Connection, post: Post) -> tuple[Deal, Observation]:
    """What a post is about now (D53): the lead of its promotion (the cheapest live date, with
    the other dates in its text) while the promotion has one; else the date that queued it,
    whose status then decides the verdict (expired or rejected: cancelled)."""
    if post.quoted_fares:
        # A retry must reconcile the previous send, even if a new date got cheaper.
        return db.get_deal(conn, post.quoted_fares[0][0])
    deal, obs = db.get_deal(conn, post.deal_id)
    lead = promotion_lead(conn, deal) if post.promotion_id is not None else None
    return lead or (deal, obs)


def _publish_one(ctx: Context, conn: sqlite3.Connection, publisher: posting.Publisher,
                 post: Post, deal: Deal, obs: Observation, now: datetime,
                 log: Callable[[str], None]) -> tuple[posting.PostAction, str | None]:
    cfg = ctx.config.posting
    done = posting.attempt(lambda: publisher.publish(_message(ctx, conn, post, deal, obs)))
    if done.wait:
        db.post_waits(conn, post.id, done.wait, failed=False)
        return posting.PostAction.WAITING, done.wait
    if done.cancel:
        db.settle_post(conn, post.id, "cancelled", at=now, reason=done.cancel)
        return posting.PostAction.CANCELLED, done.cancel
    if done.error:                    # a channel being down never stops the run
        attempts = db.post_waits(conn, post.id, done.error, failed=True)
        if attempts >= cfg.max_attempts:
            reason = f"O publicador falhou {attempts} vezes: {done.error}"
            db.settle_post(conn, post.id, "cancelled", at=now, reason=reason)
            return posting.PostAction.CANCELLED, reason
        return posting.PostAction.FAILED, done.error
    published: posting.Published = done.result
    if published.marks_published:     # the promotion is out: a `published` decision (D26)
        try:
            mark_published(ctx, conn, deal.id, published.url,
                           actor=posting.publisher_actor(publisher.name), now=now)
        except Exception as exc:      # it is out: failing to record that never fails the post
            log(f"Deal {deal.id}: publicado, mas a decisão 'publicado' não foi escrita "
                f"({type(exc).__name__}: {exc}); marca-o com `escapadinha deal published`.")
    db.settle_post(conn, post.id, "published", at=now, publisher=publisher.name,
                   result_url=published.url)
    if published.story:
        db.save_post_progress(conn, post.id, story_status=posting.StoryStatus.PENDING)
    return posting.PostAction.PUBLISHED, None


def export_review_snapshot(ctx: Context, conn: sqlite3.Connection,
                           now: datetime | None = None) -> dict:
    """Last step of every run (fast or full): `review/snapshot.json` for any review UI (D26)."""
    from escapadinha import review_snapshot      # imports the site builder, which imports us
    return review_snapshot.export(ctx, conn, now or db.utcnow())


# --- photos -------------------------------------------------------------------

def photo_query(ctx: Context, route: Route) -> str:
    """`photos.queries` override, else the English city name (Pixabay tags are English),
    else the Portuguese name."""
    return ctx.config.photos.queries.get(route.destination) or route.city_en or route.city_pt


def photo_must(ctx: Context, route: Route) -> str | None:
    """City name the photo should be tagged with (also for `photos.queries` overrides: on
    2026-10-13 "Ankara Turkey" returned an Istanbul mosque)."""
    return route.city_en or route.city_pt


def photo_current(ctx: Context, conn: sqlite3.Connection, destination: str) -> bool:
    """True when nothing is left to fetch for this destination: its pinned photo is the stored one
    (`photos.pins`, D80), it is pinned to no photo, or it has no pin and has a photo."""
    pins = ctx.config.photos.pins
    photo = db.get_photo(conn, destination)
    if destination not in pins:
        return photo is not None
    pin = pins[destination]
    return pin is None or (photo is not None and photo_number(photo) == pin)


def photo_targets(ctx: Context, conn: sqlite3.Connection) -> dict[str, str]:
    """Destination key -> Pixabay search query, for every route destination plus extra config keys."""
    cfg = ctx.config
    targets = {r.destination: photo_query(ctx, r) for r in routes.all_routes(conn, cfg.routes)}
    for key, query in cfg.photos.queries.items():
        targets.setdefault(key, query)
    return targets


def missing_photos(ctx: Context, conn: sqlite3.Connection) -> dict[str, tuple[str, str | None]]:
    """Destinations to fetch a photo for -> (search query, must-tag): the active routes' ones
    without a photo, then the ones whose photo is not their pin. A pin counts for a dormant route
    too: its pages stay online with the photo they have (D23)."""
    cfg = ctx.config
    wanted = [r for r in routes.active_routes(conn, cfg.routes) if db.get_photo(conn, r.destination) is None]
    wanted += [r for r in routes.all_routes(conn, cfg.routes) if r.destination in cfg.photos.pins]
    return {r.destination: (photo_query(ctx, r), photo_must(ctx, r)) for r in wanted
            if not photo_current(ctx, conn, r.destination)}


def _store_photo(ctx: Context, conn: sqlite3.Connection, client: PixabayClient, key: str, query: str,
                 must: str | None, pick: int = 0) -> str:
    """Fetch one destination's photo (its pin, else the search's), store file and credit."""
    photo = fetch_photo(client, key, query, ctx.photos_dir, pick=pick, must=must,
                        pin=ctx.config.photos.pins.get(key))
    photo_files(ctx).put(ctx.photos_dir / photo.file_path)
    db.upsert_photo(conn, photo)
    return f"{photo.photographer} ({photo.source_url})"


def _drop_photos_pinned_to_none(ctx: Context, conn: sqlite3.Connection) -> list[tuple[str, str]]:
    """Forget the photo of every destination pinned to none (`null` in `photos.pins`)."""
    dropped = [key for key, pin in ctx.config.photos.pins.items()
               if pin is None and db.get_photo(conn, key) is not None]
    for key in dropped:
        db.delete_photo(conn, key)
    return [(key, "removed: no true photo of it (photos.pins)") for key in dropped]


def run_missing_photos(ctx: Context, conn: sqlite3.Connection,
                       limit: int | None = None) -> tuple[list[tuple[str, str]], int]:
    """Fetch a photo (with its credit) for up to `limit` destinations of `missing_photos`, and
    forget the photos of the ones pinned to none (D80).

    Returns (destination, result) per change and how many are still missing. A failure
    (no results, no key, HTTP error) is reported per destination and retried next time;
    the photo a destination had stays until its pin is stored.
    """
    limit = ctx.config.photos.max_per_run if limit is None else limit
    done = _drop_photos_pinned_to_none(ctx, conn)
    targets = list(missing_photos(ctx, conn).items())
    if not targets or limit == 0:
        return done, len(targets)
    try:
        client = PixabayClient(ctx.secrets.pixabay_api_key)
    except PhotoSourceError as exc:                      # no key: one line, not one per destination
        return [*done, (f"{len(targets)} destinos", f"skipped: {exc}")], len(targets)
    for key, (query, must) in targets[:limit]:
        try:
            done.append((key, _store_photo(ctx, conn, client, key, query, must)))
        except (PhotoSourceError, httpx.HTTPError) as exc:
            done.append((key, f"failed ({ctx.config.photos.pins.get(key) or query}): {exc}"))
    return done, len(missing_photos(ctx, conn))


def run_fetch_photos(ctx: Context, conn: sqlite3.Connection, dest: str | None, force: bool,
                     pick: int) -> list[tuple[str, str]]:
    targets = photo_targets(ctx, conn)
    if dest:
        dest = dest.upper()
        targets = {dest: targets.get(dest) or ctx.config.origin_name(dest)}
    musts = {r.destination: photo_must(ctx, r) for r in routes.all_routes(conn, ctx.config.routes)}
    client = PixabayClient(ctx.secrets.pixabay_api_key)
    done = []
    pins = ctx.config.photos.pins
    for key, query in targets.items():
        if key in pins and pins[key] is None:
            done.append((key, "no photo (photos.pins)"))
        elif not force and photo_current(ctx, conn, key):
            done.append((key, "cached"))
        else:
            done.append((key, _store_photo(ctx, conn, client, key, query, musts.get(key), pick)))
    return done


def _photo(ctx: Context, conn: sqlite3.Connection, key: str | None) -> tuple[PhotoCredit, Path | None]:
    photo = db.get_photo(conn, key) if key else None
    if photo is None:
        return PhotoCredit.from_photo(None, None), None
    path = photo_files(ctx).file(photo.file_path) or ctx.photos_dir / photo.file_path
    return PhotoCredit.from_photo(photo, path.as_uri()), path


# --- files a fresh runner lacks (D25) -------------------------------------------------

def photo_files(ctx: Context) -> Mirror:
    """The Pixabay photo cache, also kept under `photos/` in the object store when R2 is set."""
    return Mirror(ctx.object_store if ctx.remote_store else None, ctx.photos_dir, "photos")


def web_photo_files(ctx: Context) -> Mirror:
    """The site's versions of the destination photos (`images.photo_large`, D79), kept under
    `photos-web/` in the object store: a runner downloads 80 KB per destination instead of the
    original and never converts a photo twice."""
    return Mirror(ctx.object_store if ctx.remote_store else None, ctx.web_photos_dir, "photos-web")


def _made_from(*sources: object) -> str:
    """The part of a stored conversion's name that says what it was made from."""
    return hashlib.sha256(" ".join(map(str, sources)).encode()).hexdigest()[:10]


def _large_photo(photo: Photo) -> tuple[object, ...]:
    from escapadinha.website import images

    return photo.source_url, images.PHOTO_LARGE, images.PHOTO_QUALITY


def photo_sizes(ctx: Context, photo: Photo, focus: int) -> Path | None:
    """The folder with a destination photo's files for the site, `large.webp`, `small.webp`,
    `card.webp` and `wide.webp` (`images.write_photo`), cut once per photo, sizes and `focus`
    (D115). None like `web_photo`, which it is made from."""
    from escapadinha.website import images

    def make(folder: Path) -> bool:
        large = web_photo(ctx, photo)
        if large is None:
            return False
        images.write_photo(large, folder / "large.webp", folder / "small.webp",
                           folder / "card.webp", out_wide=folder / "wide.webp", focus=focus)
        return True

    made_from = _made_from(*_large_photo(photo), images.PHOTO_CARD, images.PHOTO_WIDE,
                           images.PHOTO_SMALL, focus)
    return web_photo_files(ctx).made_once(f"{Path(photo.file_path).stem}-{made_from}",
                                          ["large.webp", "small.webp", "card.webp", "wide.webp"], make)


def web_photo(ctx: Context, photo: Photo) -> Path | None:
    """The site's version of one destination photo, made (and stored) the first time. Its name
    carries the photo's source and the crop, so another photo or size is another file. None when
    neither this machine nor the store has the original, or when it is not a readable picture:
    one bad photo never stops the site (the build puts the placeholder there)."""
    from escapadinha.website import images

    name = f"{Path(photo.file_path).stem}-{_made_from(*_large_photo(photo))}.webp"
    files = web_photo_files(ctx)
    found = files.file(name)
    if found is not None:
        return found
    original = photo_files(ctx).file(photo.file_path)
    if original is None:
        return None
    out = ctx.web_photos_dir / name
    try:
        images.photo_large(original, out)
    except OSError:                             # PIL's UnidentifiedImageError is one
        return None
    files.put(out)
    return out


def web_promo_files(ctx: Context) -> Mirror:
    """The site's versions of the promotions' slides, kept under `promos-web/` (D115)."""
    return Mirror(ctx.object_store if ctx.remote_store else None, ctx.web_promos_dir, "promos-web")


def output_files(ctx: Context) -> Mirror:
    """Rendered slides and captions, also kept under `output/` in the object store when R2 is set."""
    return Mirror(ctx.object_store if ctx.remote_store else None, ctx.output_dir, "output")


def deal_rel(output_path: str) -> str:
    """'<date>/deal-<O>-<D>-<id>' from a stored output path (absolute, written on any OS)."""
    return "/".join(PureWindowsPath(output_path).parts[-2:])


SLIDES = "slide_*.png"      # a rendered folder's slides (what the site and review pages show)


def deal_folder(ctx: Context, deal: Deal, files: str | None = "*") -> Path | None:
    """The deal's rendered folder. `files`: the glob of the files the caller reads; those only
    the object store has are downloaded first, each once per machine (D25). None: never
    download, only a folder this machine already has."""
    if not deal.output_path:
        return None
    local = Path(deal.output_path)
    if local.is_dir() and (files is None or any(local.glob(files))):
        return local
    rel = deal_rel(deal.output_path)
    if files is None:
        path = ctx.output_dir / rel
        return path if path.is_dir() else None
    return output_files(ctx).folder(rel, files)


def promo_images(ctx: Context, deal: Deal) -> Path | None:
    """The folder with the site's images of a deal's slides (`images.write_promo_images`),
    converted once per set of slides (D115): its name carries the slides' own MD5s, read from
    the store's listing, so a runner downloads 14 small files instead of 8 MB of slides, and
    slides rendered again (D66) are converted again. None without slides."""
    from escapadinha.website import images

    if not deal.output_path:
        return None
    rel = deal_rel(deal.output_path)
    local = deal_folder(ctx, deal, files=None)
    slides = ({p.name: md5(p.read_bytes()) for p in local.glob(SLIDES)} if local else {}
              ) or output_files(ctx).versions(rel, SLIDES)
    if not slides:
        return None

    def make(folder: Path) -> bool:
        source = deal_folder(ctx, deal, SLIDES)
        return source is not None and bool(images.write_promo_images(source, folder))

    made_from = _made_from(sorted(slides.items()), images.PROMO_ENCODING)
    return web_promo_files(ctx).made_once(f"{PurePosixPath(rel).name}-{made_from}",
                                          images.promo_names(slides), make)


def deal_slide_names(ctx: Context, deal: Deal) -> list[str]:
    """'slide_01.png', ... of the deal's rendered folder, local or listed in the object store,
    without downloading anything."""
    if not deal.output_path:
        return []
    local = deal_folder(ctx, deal, files=None)
    if local is not None:
        return sorted(p.name for p in local.glob(SLIDES))
    return output_files(ctx).names(deal_rel(deal.output_path), SLIDES)


def guide_folder(ctx: Context, slug: str, files: str = "*") -> Path | None:
    """The guide's latest rendered folder (`output/<date>/guia-<slug>`), local or stored
    (`files` as in `deal_folder`)."""
    name = f"guia-{slug}"
    local = sorted(ctx.output_dir.glob(f"*/{name}"))
    if local:
        return local[-1]
    mirror = output_files(ctx)
    dates = sorted({rel.split("/")[0] for rel in mirror.keys() if rel.split("/")[1:2] == [name]})
    return mirror.folder(f"{dates[-1]}/{name}", files) if dates else None


def mirror_local_files(ctx: Context, conn: sqlite3.Connection) -> list[str]:
    """Upload the photos and rendered folders this machine made before D25 that the object
    store lacks (a no-op without R2 keys or on a fresh runner). Returns the keys uploaded."""
    photos = {p.name: p for p in ctx.photos_dir.glob("*") if p.is_file()}
    outputs: dict[str, Path] = {}
    folders = [(deal_rel(d.output_path), Path(d.output_path))
               for d in db.deals_with_output(conn) if Path(d.output_path).is_dir()]
    folders += [(f.relative_to(ctx.output_dir).as_posix(), f)
                for f in ctx.output_dir.glob("*/guia-*") if f.is_dir()]
    for rel, folder in folders:
        outputs |= {f"{rel}/{p.relative_to(folder).as_posix()}": p
                    for p in folder.rglob("*") if p.is_file()}
    return photo_files(ctx).upload_missing(photos) + output_files(ctx).upload_missing(outputs)


# --- render -------------------------------------------------------------------

def _write_text(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8", newline="\n")


def ensure_affiliate_links(ctx: Context, conn: sqlite3.Connection,
                           pairs: list[tuple[Deal, Observation]]) -> list[tuple[Deal, Observation]]:
    """The booking link of each deal, once: a tracked partner link for an Aviasales offer, the
    airline's own page for an airline source (D47: no commission, no partner API). Partner
    failures are recorded, not hidden, and retried on every render. There is deliberately no
    fallback to a hand-built `marker=` URL: the program terms allow only network tools.
    """
    for d, o in pairs:
        if not d.affiliate_url and o.deep_link and o.source in ryanair.AIRLINE_SOURCES:
            db.set_deal_affiliate(conn, d.id, o.deep_link, None)
    pairs = [db.get_deal(conn, d.id) for d, _ in pairs]
    missing = [(d, o) for d, o in pairs if not d.affiliate_url and o.deep_link
               and o.source not in ryanair.AIRLINE_SOURCES]
    if not missing:
        return pairs
    links = _partner_links(ctx, "instagram", [(d.id, o) for d, o in missing], sub_prefix="deal")
    for d, _ in missing:
        url, error = links[d.id]
        db.set_deal_affiliate(conn, d.id, url, error)
    return [db.get_deal(conn, d.id) for d, _ in pairs]


def _partner_links(ctx: Context, channel: str, items: list[tuple[int, Observation]],
                   sub_prefix: str) -> dict[int, tuple[str | None, str | None]]:
    """Tracked links for `channel`'s Travelpayouts Project: key -> (partner_url, error).

    `items` are (key, observation) pairs; the key (deal or observation id) also names the
    link's sub_id (`<sub_prefix>-<key>`). Always through `PartnerLinksClient`; a failure
    yields (None, reason), never a hand-built URL.
    """
    base = ctx.config.collector.booking_base
    made = _tracked_links(ctx, channel, [(booking_url(o.deep_link, base), f"{sub_prefix}-{key}")
                                         for key, o in items])
    return {key: made[booking_url(o.deep_link, base)] for key, o in items}


def _tracked_links(ctx: Context, channel: str, pairs: list[tuple[str, str]]
                   ) -> dict[str, tuple[str | None, str | None]]:
    """(brand url, sub_id) pairs -> url -> (partner_url, error), from `channel`'s Project.

    Always through `PartnerLinksClient`; a failure yields (None, reason), never a hand-built
    URL. Results are keyed by url, so one call must not ask for the same url twice.
    """
    project_id = ctx.config.affiliate.project_for(channel)
    if project_id is None:
        results, failure = {}, f"affiliate.projects.{channel} is not set in config.yaml"
    else:
        try:
            client = PartnerLinksClient(ctx.secrets.travelpayouts_token,
                                        marker=ctx.secrets.travelpayouts_marker,
                                        project_id=project_id, shorten=ctx.config.affiliate.shorten)
            results = client.create(pairs)
            failure = None
        except (AffiliateError, httpx.HTTPError) as exc:
            results, failure = {}, str(exc)
    out = {}
    for url, _ in pairs:
        link = results.get(url)
        out[url] = (link.partner_url if link else None, (link.error if link else failure) or None)
    return out


SITE_LINKS = "site.links"   # meta: website Project -> deal id -> {url, error} (D25)
# meta: website Project -> "<programme>:<destination code>" -> link (D73)
DESTINATION_LINKS = "site.destination_links"
SITE_PATHS = "site.paths"   # meta: stable page key -> every path it was published at (D19, D25)


def legacy_json(ctx: Context, name: str) -> dict:
    """A data/ file written before D25 (a CI runner has none; the PC keeps its last copy)."""
    path = ctx.db_path.parent / name
    return json.loads(path.read_text("utf-8")) if path.is_file() else {}


def site_links(ctx: Context, conn: sqlite3.Connection) -> dict[str, dict[str, dict]]:
    """Cached website links per Project and deal, from the database (synced to R2), with
    the entries of the old data/site_links.json it lacks merged in."""
    cache = db.get_meta_json(conn, SITE_LINKS)
    for project, entries in legacy_json(ctx, "site_links.json").items():
        for deal_id, entry in entries.items():
            cache.setdefault(project, {}).setdefault(deal_id, entry)
    return cache


def site_paths(ctx: Context, conn: sqlite3.Connection) -> dict[str, list[str]]:
    """Redirect history from the database, with the old data/site_paths.json merged in
    (append-only, so merging it again changes nothing)."""
    history = db.get_meta_json(conn, SITE_PATHS)
    for key, paths in legacy_json(ctx, "site_paths.json").items():
        known = history.setdefault(key, [])
        known += [p for p in paths if p not in known]
    return history


def save_site_paths(conn: sqlite3.Connection, history: dict[str, list[str]]) -> None:
    db.set_meta(conn, SITE_PATHS, json.dumps(history, sort_keys=True))


def website_links(ctx: Context, conn: sqlite3.Connection, pairs: list[tuple[Deal, Observation]],
                  create: bool = True) -> dict[int, str | None]:
    """Booking link per deal for the website, from the website's Travelpayouts Project.

    Without a separate website Project (`affiliate.projects.website: null`) the site uses
    the deal's stored link, exactly as before. With one, a link per (Project, deal) is created
    once (sub_id `site-deal-<id>`) and cached in the database (`site_links`, D25); failures are
    retried on the next build and meanwhile fall back to the deal's own tracked link (also from
    the partner links API, only attributed to the Instagram Project). `create=False` only
    reads what is already cached (no API request, nothing written).
    """
    aff = ctx.config.affiliate
    project = aff.project_for("website")
    if project is None or project == aff.project_for("instagram"):
        return {d.id: d.affiliate_url for d, _ in pairs}
    cache = site_links(ctx, conn)
    known = cache.setdefault(str(project), {})
    missing = [(d, o) for d, o in pairs if o.deep_link and not known.get(str(d.id), {}).get("url")]
    if missing and create:
        made = _partner_links(ctx, "website", [(d.id, o) for d, o in missing], "site-deal")
        for deal_id, (url, error) in made.items():
            known[str(deal_id)] = {"url": url, "error": error}
    value = json.dumps(cache, sort_keys=True)
    if create and value != db.get_meta(conn, SITE_LINKS):   # new links, or the old file merged in
        db.set_meta(conn, SITE_LINKS, value)
    return {d.id: known.get(str(d.id), {}).get("url") or d.affiliate_url for d, _ in pairs}


ARTICLE_LINKS = "site.article_links"   # meta: website Project -> "<programme>:<article>" -> link (D37)


def block_targets(ctx: Context, published: list[Article]) -> dict[tuple[str, str], tuple[Article, str]]:
    """What gets an affiliate block link (D37): (article key, programme) -> (article, brand page)
    for every programme a published article lists that config.yaml configures. The page is
    `ProgrammeConfig.target`: the article's city page when config has one, else the brand's site."""
    aff = ctx.config.affiliate
    return {(a.key, name): (a, programme.target(a.destination))
            for a in published for name in a.affiliates
            if (programme := aff.programme(name)) is not None}


def article_links(ctx: Context, conn: sqlite3.Connection, published: list[Article],
                  create: bool = True) -> dict[tuple[str, str], str]:
    """Tracked link per `block_targets` pair of the published articles: (key, programme) ->
    partner link.

    Each link is created once through `PartnerLinksClient` for the website's Project, for the
    brand page with the article's sub_id (`roteiro-<slug>`, `dica-<slug>`), and stored in the
    database (meta `site.article_links`, D25: a CI runner keeps no files). A new page (config
    changed) gets a new link; failures are kept with their reason and retried by the next call
    that creates (the export of the next full path). Writing also forgets every other entry: of
    articles no longer published, programmes no longer listed or configured, other Projects. One
    API request per article (its programmes are different brands, and the client keys results
    by url). `create=False` only reads the stored links.
    """
    targets = block_targets(ctx, published)
    project = ctx.config.affiliate.project_for("website")
    if project is None:
        return {}
    known = db.get_meta_json(conn, ARTICLE_LINKS).get(str(project), {})

    def stored(key: str, programme: str) -> str | None:
        entry = known.get(f"{programme}:{key}", {})
        return entry.get("url") if entry.get("target") == targets[key, programme][1] else None

    if create:
        todo: dict[str, list[tuple[str, Article, str]]] = {}
        for (key, programme), (article, target) in targets.items():
            if not stored(key, programme):
                todo.setdefault(key, []).append((programme, article, target))
        for key, items in sorted(todo.items()):
            made = _tracked_links(ctx, "website", [(t, a.sub_id) for _, a, t in items])
            for programme, _, target in items:
                url, error = made[target]
                known[f"{programme}:{key}"] = {"target": target, "url": url, "error": error}
        kept = {f"{p}:{key}": known[f"{p}:{key}"] for key, p in targets if f"{p}:{key}" in known}
        value = json.dumps({str(project): kept} if kept else {}, sort_keys=True)
        if value != (db.get_meta(conn, ARTICLE_LINKS) or "{}"):
            db.set_meta(conn, ARTICLE_LINKS, value)
    return {(key, p): url for key, p in targets if (url := stored(key, p))}


def destination_targets(ctx: Context, hubs: list[dict]) -> dict[tuple[str, str], tuple[str, str]]:
    """What gets a destination link (D73): (destination code, programme) -> (brand page, sub_id)
    for every configured destination programme and every hub (`destinations.json` items) the
    programme has a page for (`ProgrammeConfig.city_target`). sub_id: `destino-<slug>`."""
    aff = ctx.config.affiliate
    out = {}
    for name in DESTINATION_PROGRAMMES:
        programme = aff.programme(name)
        if programme is None:
            continue
        for hub in hubs:
            target = programme.city_target(hub["code"], hub.get("city_en"))
            if target:
                out[hub["code"], name] = (target, f"destino-{hub['slug']}")
    return out


def destination_links(ctx: Context, conn: sqlite3.Connection, hubs: list[dict],
                      create: bool = True) -> dict[tuple[str, str], str]:
    """Tracked link per `destination_targets` pair: (destination code, programme) -> partner link.

    As `article_links`: each link is created once through `PartnerLinksClient` for the
    website's Project and stored in the database (meta `site.destination_links`); a changed
    page (config) gets a new link; failures are kept with their reason and retried by the next
    call that creates; writing forgets every entry that is no longer a target or belongs to
    another Project. New links spend the run's link budget (`link_budget`, after the low
    prices'): a programme's first export may need several runs. Two pairs with the same page
    are asked in separate requests (the client keys results by url). `create=False` only
    reads the stored links.
    """
    targets = destination_targets(ctx, hubs)
    project = ctx.config.affiliate.project_for("website")
    if project is None:
        return {}
    known = db.get_meta_json(conn, DESTINATION_LINKS).get(str(project), {})

    def stored(code: str, programme: str) -> str | None:
        entry = known.get(f"{programme}:{code}", {})
        return entry.get("url") if entry.get("target") == targets[code, programme][0] else None

    if create:
        todo = [(pair, targets[pair]) for pair in sorted(targets) if not stored(*pair)]
        todo = todo[: link_budget(ctx, conn)]
        batches: list[dict[str, tuple[tuple[str, str], str]]] = []
        for pair, (target, sub_id) in todo:
            batch = next((b for b in batches if target not in b), None)
            if batch is None:
                batches.append(batch := {})
            batch[target] = (pair, sub_id)
        for batch in batches:
            made = _tracked_links(ctx, "website", [(t, sub_id) for t, (_, sub_id) in batch.items()])
            for target, ((code, programme), _) in batch.items():
                url, error = made[target]
                known[f"{programme}:{code}"] = {"target": target, "url": url, "error": error}
        if todo:
            _spend_link_budget(conn, len(todo))
        kept = {f"{p}:{code}": known[f"{p}:{code}"] for code, p in targets if f"{p}:{code}" in known}
        value = json.dumps({str(project): kept} if kept else {}, sort_keys=True)
        if value != (db.get_meta(conn, DESTINATION_LINKS) or "{}"):
            db.set_meta(conn, DESTINATION_LINKS, value)
    return {(code, p): url for code, p in targets if (url := stored(code, p))}


LINK_RETENTION = timedelta(days=30)   # partner_links rows older than this are pruned


@dataclass(frozen=True)
class LowLinks:
    urls: dict[int, str]     # observation id -> tracked link (website Project)
    created: int             # links created in this call
    pending: int             # low prices still without a link (cap reached or API failure)


LINK_BUDGET = "site.link_budget"   # meta: {"run": collection run id, "used": links requested}


def _budget_used(conn: sqlite3.Connection) -> tuple[int | None, int, list[int]]:
    """Run, total requested and calendar attempts (including failures) on that run."""
    run_id = db.latest_completed_run_id(conn)
    spent = db.get_meta_json(conn, LINK_BUDGET)
    if spent.get("run") != run_id:
        return run_id, 0, []
    return run_id, spent.get("used", 0), spent.get("calendar", [])


def link_budget(ctx: Context, conn: sqlite3.Connection) -> int:
    """New low-price links still allowed for the latest collection run (D24, D27): the export
    spends first, the site build after it gets the rest; the next run starts a new budget."""
    return max(0, ctx.config.site.max_new_links_per_build - _budget_used(conn)[1])


def _spend_link_budget(conn: sqlite3.Connection, requested: int, *, calendar: tuple[int, ...] = ()) -> None:
    run_id, used, attempted = _budget_used(conn)
    db.set_meta(conn, LINK_BUDGET, json.dumps({"run": run_id, "used": used + requested,
                                             "calendar": [*attempted, *calendar]}))


def calendar_partner_links(ctx: Context, conn: sqlite3.Connection, offers: list[Observation],
                           low_ids: set[int], now: datetime, *, create: bool) -> dict[int, str]:
    """Reuse the website Project's links. Spend only a bounded part of the remainder.

    The route's minimum comes first, then each month's minimum, then other dates.
    Never retry a low-price failure here, or an earlier calendar failure in this run.
    """
    project = ctx.config.affiliate.project_for("website")
    valid = [o for o in offers if o.id is not None
             and calendar_search_matches(o, ctx.config.collector.booking_base)]
    if project is None or not valid:
        return {}
    if create:
        db.prune_partner_links(conn, now - LINK_RETENTION)
    stored = db.partner_links(conn, project, [o.id for o in valid])
    _, _, tried = _budget_used(conn)
    limit = min(link_budget(ctx, conn), ctx.config.site.max_new_calendar_links_per_run - len(tried))
    if create and limit > 0:
        skip = low_ids | set(tried) | {oid for oid, (url, _) in stored.items() if url}
        cheapest, months, rest = [], [], []
        seen_routes, seen_months = set(), set()
        for o in sorted(valid, key=lambda o: (o.price, o.departure_date, o.id)):
            month = (o.route_key, o.departure_date.replace(day=1))
            if o.id not in skip:
                bucket = cheapest if o.route_key not in seen_routes else months if month not in seen_months else rest
                bucket.append((o.id, o))
            seen_routes.add(o.route_key)
            seen_months.add(month)
        todo = (cheapest + months + rest)[:limit]
        if todo:
            _spend_link_budget(conn, len(todo), calendar=tuple(oid for oid, _ in todo))
            made = _partner_links(ctx, "website", todo, "site-calendar")
            db.save_partner_links(conn, project, made)
            stored |= made
    return {oid: url for oid, (url, _) in stored.items() if valid_partner_url(url)}


def low_price_links(ctx: Context, conn: sqlite3.Connection, lows: list[detector.LowPrice],
                    now: datetime | None = None, create: bool = True) -> LowLinks:
    """A tracked booking link per low price, from the website's Travelpayouts Project (D24).

    Each link is created once per (observation, Project) through `PartnerLinksClient`
    (sub_id `site-low-<observation id>`) and stored in `partner_links`, so a build only asks
    the API for new low prices, biggest discounts first, within one budget per collection
    run: `site.max_new_links_per_build` links in all, shared by the run's site data export
    and site build (`link_budget`; 10 links per request, API limit 100 requests/min). Failed
    ones are retried on later runs. Low prices without a link are shown without a booking
    button; never a hand-built `marker=` URL. `create=False` only reads the stored links (no
    API request, nothing written).
    """
    now = now or db.utcnow()
    project = ctx.config.affiliate.project_for("website")
    usable = [lp.observation for lp in sorted(lows, key=lambda lp: -lp.discount_pct)
              if lp.observation.deep_link and lp.observation.id is not None]
    if project is None or not usable:
        return LowLinks({}, 0, len(lows))
    if create:
        db.prune_partner_links(conn, now - LINK_RETENTION)
    stored = db.partner_links(conn, project, [o.id for o in usable])
    todo = [o for o in usable if not stored.get(o.id, (None, None))[0]]
    todo = todo[: link_budget(ctx, conn)] if create else []
    if todo:
        made = _partner_links(ctx, "website", [(o.id, o) for o in todo], "site-low")
        db.save_partner_links(conn, project, made)
        _spend_link_budget(conn, len(todo))
        stored |= made
    urls = {oid: url for oid, (url, _) in stored.items() if url}
    return LowLinks(urls, sum(1 for o in todo if urls.get(o.id)),
                    sum(1 for lp in lows if lp.observation.id not in urls))


def other_dates(conn: sqlite3.Connection, deal: Deal) -> tuple[OtherDate, ...]:
    """The other live dates of the deal's promotion (D53), cheapest first, for its caption and
    post; nothing for an ungrouped deal."""
    if deal.promotion_id is None:
        return ()
    return tuple(other_date(d, shown_observation(conn, d, o))
                 for d, o in promotion_dates(conn, deal.promotion_id)
                 if d.id != deal.id)


def route_airports(route: Route) -> tuple[str, ...]:
    """The route's arrival airports ('LCY,LGW' -> ('LCY', 'LGW')), as `routes.json` `airports`."""
    return tuple(a for a in (route.destination_airports or "").split(",") if a)


def deal_view(ctx: Context, conn: sqlite3.Connection, deal: Deal, obs: Observation,
              priced: Observation | None = None) -> tuple[DealView, Path | None]:
    """What a deal's slides and caption show (with its destination photo, if cached); `priced`:
    the observation of the price shown, when it is not the detected one (D66)."""
    route = route_for(ctx, conn, obs.route_key)
    credit, photo_path = _photo(ctx, conn, obs.destination)
    view = build_deal_view(deal, obs, origin_city=ctx.config.origin_name(obs.origin),
                           destination_city=route.city_pt, photo=credit,
                           other_dates=other_dates(conn, deal),
                           route_airports=route_airports(route), priced=priced)
    return view, photo_path


def text_view(ctx: Context, conn: sqlite3.Connection, deal: Deal, obs: Observation) -> DealView:
    """`deal_view` for texts only (caption, WhatsApp, posts): the photo's credit without its
    file, so a runner downloads nothing (D25)."""
    route = route_for(ctx, conn, obs.route_key)
    return build_deal_view(deal, obs, origin_city=ctx.config.origin_name(obs.origin),
                           destination_city=route.city_pt,
                           photo=PhotoCredit.from_photo(db.get_photo(conn, obs.destination), None),
                           other_dates=other_dates(conn, deal),
                           route_airports=route_airports(route), priced=shown_observation(conn, deal, obs))


def deal_caption_text(ctx: Context, view: DealView) -> str:
    """A deal's Instagram caption, exactly as `render deals` writes it to caption.txt."""
    return deal_caption(view, brand_name=ctx.config.brand.handle.lstrip("@"))


WHATSAPP_STATUSES = ("approved", "published")   # a human approved it and it never expired


def whatsapp_for(deal: Deal, view: DealView) -> str | None:
    """The WhatsApp text of an approved (or published) promotion with a stored partner link,
    else None: an open, rejected or expired deal gets none (D32)."""
    if deal.status not in WHATSAPP_STATUSES or not deal.affiliate_url:
        return None
    return whatsapp_text(view)


def deal_whatsapp_text(ctx: Context, conn: sqlite3.Connection, deal: Deal,
                       obs: Observation) -> str | None:
    return whatsapp_for(deal, text_view(ctx, conn, deal, obs))


def run_render_deals(ctx: Context, conn: sqlite3.Connection, status: str = "new",
                     deal_id: int | None = None) -> list[tuple[Path, Deal]]:
    """Render slides + caption + meta per deal. Returns (folder, deal) to report link status."""
    pairs = [db.get_deal(conn, deal_id)] if deal_id else db.deals_with_status(conn, status)
    return render_pairs(ctx, conn, pairs)


def run_rerender_stale(ctx: Context, conn: sqlite3.Connection,
                       pairs: list[tuple[Deal, Observation]]) -> list[tuple[Path, Deal]]:
    """Render again the deals among `pairs` (the site's, `site_data.exported_deals`) whose
    slides show another price than their page (D66, `stale_renders`); their status stays."""
    return render_pairs(ctx, conn, stale_renders(conn, pairs))


def render_pairs(ctx: Context, conn: sqlite3.Connection,
                 pairs: list[tuple[Deal, Observation]]) -> list[tuple[Path, Deal]]:
    """Slides, caption and meta from the same observation as the page (D88).
    A new deal becomes rendered."""
    pairs = [db.get_deal(conn, d.id) for d, _ in pairs]   # fresh rows (status may have moved)
    if not pairs:
        return []
    pairs = ensure_affiliate_links(ctx, conn, pairs)
    out_root = ctx.output_dir / lisbon_today().isoformat()
    written = []
    with SlideRenderer(ctx.assets_dir, ctx.config.brand) as renderer:
        for deal, detected in pairs:
            obs = shown_observation(conn, deal, detected)
            view, photo_path = deal_view(ctx, conn, deal, detected, priced=obs)
            out_dir = out_root / f"deal-{obs.origin}-{obs.destination}-{deal.id}"
            renderer.render_deal(view, photo_path, out_dir)
            _write_text(out_dir / "caption.txt", deal_caption_text(ctx, view))
            meta = view.meta(deal, obs, ctx.config.collector.booking_base)
            meta["archive_key"] = db.run_archive_key(conn, obs.run_id)   # raw payload of run_id
            _write_text(out_dir / "meta.json", json.dumps(meta, ensure_ascii=False, indent=2))
            output_files(ctx).put_tree(out_dir)            # the site build may run elsewhere
            db.set_deal_output_path(conn, deal.id, str(out_dir), obs.id)
            if deal.status == "new":
                db.set_deal_status(conn, deal.id, "rendered")
            written.append((out_dir, deal))
    return written


def run_render_guide(ctx: Context, conn: sqlite3.Connection, slug: str) -> tuple[Path, bool]:
    guide = load_guide(ctx.guides_dir, slug)
    credit, photo_path = _photo(ctx, conn, guide.photo_destination)
    out_dir = ctx.output_dir / lisbon_today().isoformat() / f"guia-{guide.slug}"
    with SlideRenderer(ctx.assets_dir, ctx.config.brand) as renderer:
        renderer.render_guide(guide, credit, photo_path, out_dir)
    _write_text(out_dir / "caption.txt", guide_caption(guide, credit))
    _write_text(out_dir / "meta.json", json.dumps(
        {"guide": guide.slug, "reviewed": guide.reviewed, "sources": guide.sources,
         "photo": None if credit.photographer is None else asdict(credit)},
        ensure_ascii=False, indent=2))
    output_files(ctx).put_tree(out_dir)
    return out_dir, guide.reviewed
