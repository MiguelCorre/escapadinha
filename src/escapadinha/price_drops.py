"""An observed change in one return fare, separate from a discount vs a route's typical low.

Only the airline's own basic fares identify both departures, the airports and
the baggage terms consistently. Cache hits and comparison engines can't supply
either side. A new source or wider calendar therefore cannot create a drop.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta

from escapadinha import detector, i18n_pt
from escapadinha.collector import ryanair
from escapadinha.collector.coverage import Receipts, scope
from escapadinha.config import DetectorConfig
from escapadinha.models import Observation, RouteRules

REFERENCE_DAYS = 7
MIN_DAYS = 3
MIN_CENTS = 500
MIN_PERCENT = 10
MAX_HOURS = 6
PUBLISHED = "site.drop_checks"  # observation and sighting on the last successfully built site
RECHECK_AFTER = timedelta(minutes=90)


def needs_check(o: Observation, published_seen: str, log: Receipts, now: datetime) -> bool:
    """One bounded second look at the same sighting. A later empty answer counts too."""
    seen = o.last_seen_at or o.fetched_at
    name = scope(o, airline=True)
    return (o.source == ryanair.SOURCE and o.departure_date > now.astimezone(i18n_pt.LISBON).date()
            and seen.replace(microsecond=0) == datetime.fromisoformat(published_seen)
            and RECHECK_AFTER <= now - seen <= timedelta(hours=MAX_HOURS)
            and name not in log.failed and log.latest.get(name, 0) <= (o.last_run_id or o.run_id or 0))


@dataclass(frozen=True)
class DailyMinimum:
    day: date
    observation: Observation | None
    seen_at: datetime | None


@dataclass(frozen=True)
class Drop:
    current: Observation
    previous: Observation
    days: int
    reference_at: datetime | None = None  # actual sighting inside the reference week
    week: tuple[DailyMinimum, ...] = ()

    @property
    def percent(self) -> int:
        # Floor in cents: never round a reduction up to the next percentage.
        before = round(self.previous.price * 100)
        return (before - round(self.current.price * 100)) * 100 // before if before else 0


def fare_identity(o: Observation) -> tuple | None:
    """The comparable airline product. Prices and times of observation can vary."""
    if (o.source != ryanair.SOURCE or o.airline != ryanair.AIRLINE or not detector.is_direct(o)
            or not o.origin_airport or not o.destination_airport or not o.flight_number
            or not o.departure_at or not o.return_at or o.with_baggage is not False):
        return None
    return (o.source, o.currency, o.route_key, o.origin_airport, o.destination_airport,
            o.departure_date, o.return_date, o.departure_at, o.return_at, o.airline,
            o.flight_number, o.with_baggage, o.baggage_code)


def _lowest(o: Observation) -> tuple:
    return o.price, -o.fetched_at.timestamp(), o.id or 0


def _week(since: date, past: list[Observation]) -> tuple[DailyMinimum, ...]:
    """Keep the seven UTC days, including holes. Never carry a price forward."""
    days = {}
    for offset in range(REFERENCE_DAYS):
        day = since + timedelta(days=offset)
        days[day] = DailyMinimum(day, None, None)
    for o in past:
        for at in (o.fetched_at, o.last_seen_at):
            if not at or at < o.fetched_at or at.date() not in days:
                continue
            row = days[at.date()]
            if row.observation is None or _lowest(o) < _lowest(row.observation):
                days[row.day] = DailyMinimum(row.day, o, at)
    return tuple(days.values())


def find(calendar: list[Observation], history: list[Observation],
         baselines: dict[detector.Month, detector.Baseline], cfg: DetectorConfig,
         now: datetime, rules: RouteRules) -> list[Drop]:
    """Only departure-day winners no dearer than a mature monthly typical low.

    Compare today/yesterday with the minimum in the preceding seven complete
    days. Repeated polls count once. Hold the reference fixed for the second
    day of a drop. Only independent finds first fetched in the week count
    towards sample size. An older quote seen again that week can lower the
    minimum, but we cannot infer any sightings between first and last.
    Suppress a rebound if we already saw a lower fare today or yesterday.
    """
    recent = now.date() - timedelta(days=1)
    since = recent - timedelta(days=REFERENCE_DAYS)
    candidates: dict[tuple, Observation] = {}
    for o in calendar:
        key = fare_identity(o)
        base = baselines.get(detector.month_key(o))
        if (key and base and detector.is_mature(base, cfg) and o.price <= base.median
                and rules.allows(o) and detector.is_fresh(o, cfg, now)
                and recent <= detector.day_key(o) and o.fetched_at <= now
                and now - timedelta(hours=MAX_HOURS) <= (o.last_seen_at or o.fetched_at) <= now):
            candidates[key] = o
    if not candidates:
        return []
    prior: dict[tuple, list[Observation]] = defaultdict(list)
    rebounds: set[tuple] = set()
    for o in history:
        if o.fetched_at > now:
            continue
        last = o.last_seen_at if o.last_seen_at and o.fetched_at <= o.last_seen_at <= now else o.fetched_at
        recent_sighting = recent <= last.date()
        reference = detector.day_key(o) < recent and (since <= o.fetched_at.date() < recent
                                                     or since <= last.date() < recent)
        if not (recent_sighting or reference):
            continue
        key = fare_identity(o)
        if key not in candidates or not rules.allows(o):
            continue
        if recent_sighting and o.price < candidates[key].price:
            rebounds.add(key)
        if reference:
            prior[key].append(o)
    drops = []
    for key, past in prior.items():
        independent = [o for o in past if since <= detector.day_key(o) and since <= o.fetched_at.date()]
        days = min(len({detector.day_key(o) for o in independent}),
                   len({o.fetched_at.date() for o in independent}))
        if key in rebounds or days < MIN_DAYS:
            continue
        lowest = min(past, key=_lowest)
        seen = lowest.fetched_at if since <= lowest.fetched_at.date() else lowest.last_seen_at
        drop = Drop(candidates[key], lowest, days, seen)
        saving = round(lowest.price * 100) - round(drop.current.price * 100)
        if saving >= MIN_CENTS and drop.percent >= MIN_PERCENT:
            drops.append(replace(drop, week=_week(since, past)))
    return sorted(drops, key=lambda d: (-d.percent, d.current.price, d.current.departure_date,
                                        d.current.id or 0))
