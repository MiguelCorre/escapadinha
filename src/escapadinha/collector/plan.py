"""Which route-months a collection run asks for (D42). Pure: the clock and the routes are passed in.

Every run asks for the next `months_ahead` departure months (1-3). Once a Lisbon day, the first
run at or after `daily_pass_hour` is the day's pass: it also asks for months 4-`daily_months_ahead`,
of every route when no route has a demand figure, else the `deep_routes` busiest routes
by Eurostat passengers (D45) plus a capped set with recurring prices in the cache.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime

from escapadinha import demand
from escapadinha.collector.base import departure_months
from escapadinha.collector.coverage import Receipts, key as scope_key
from escapadinha.i18n_pt import LISBON
from escapadinha.models import Route

COVERAGE_WINDOW = 30
MIN_FOUND_DAYS = 7


def daily_pass_due(last: date | None, now: datetime, hour: int) -> bool:
    """`last`: the Lisbon day of the latest daily pass. Due on the first run at or after `hour`
    (Lisbon) of a later day; on any run when there never was one."""
    if last is None:
        return True
    local = now.astimezone(LISBON)
    return local.date() > last and local.hour >= hour


def first_far_month(today: date, months_ahead: int) -> date:
    """The first departure month only the day's pass asks for: month `months_ahead` + 1 (the
    current month is month 1). The plan and the site's newest prices both start the far months
    here."""
    return departure_months(today, months_ahead + 1)[-1]


@dataclass(frozen=True)
class Plan:
    daily: bool                                 # the day's pass
    months: tuple[date, ...]                    # departure months every asked route gets
    tasks: tuple[tuple[Route, date], ...]       # (route, departure month), in request order
    waiting: tuple[Route, ...] = ()             # never-seen routes left for the day's pass
    n_far_deal_months: int = 0                  # far route-months asked for open promotions
    far_months: tuple[date, ...] = ()           # months only the `deep` routes get (D45)
    deep: frozenset[str] = frozenset()          # keys of the routes asked the far months too
    extra_deep: frozenset[str] = frozenset()    # subset outside the demand ranking
    spaced: frozenset[str] = frozenset()        # recent complete empty cache checks (D96)
    recovery: frozenset[str] = frozenset()      # dormant domestic routes, near months only (D103)
    n_far_retries: int = 0                      # failed scopes from an accepted daily pass

    def describe(self) -> str:
        """For the run log, e.g. "daily pass: months 1–6 of 360 routes", or with the demand
        rank narrowing the far months, "daily pass: months 1–6 of 80 routes, months 1–3 of 280
        routes"."""
        asked = len({r.key for r, m in self.tasks if m in self.months} - self.recovery)
        if self.deep:
            text = (f"daily pass: months 1–{len(self.months) + len(self.far_months)} of "
                    f"{_count(len(self.deep), 'route')}, months 1–{len(self.months)} of "
                    f"{_count(asked - len(self.deep), 'route')}")
        else:
            text = (f"{'daily' if self.daily else 'regular'} pass: months 1–{len(self.months)} of "
                    f"{_count(asked, 'route')}")
        if self.extra_deep:
            text += f" ({len(self.extra_deep)} additional routes by recurring prices)"
        if self.n_far_deal_months:
            text += f" + {_count(self.n_far_deal_months, 'far month')} of open promotions"
        if self.n_far_retries:
            text += f" + {_count(self.n_far_retries, 'failed far month')} to retry"
        if self.waiting:
            text += f"; {_count(len(self.waiting), 'never-seen route')} wait for the daily pass"
        if self.spaced:
            text += f"; {_count(len(self.spaced), 'airline-only route')} checked recently"
        if self.recovery:
            text += f"; checking {_count(len(self.recovery), 'dormant domestic route')}"
        return text


def _count(n: int, noun: str) -> str:
    return f"{n} {noun}{'' if n == 1 else 's'}"


def never_seen(route: Route) -> bool:
    """No price ever stored for the route (it has no `last_observed_at`)."""
    return route.last_observed_at is None


def deep_routes_by_demand(routes: Iterable[Route], limit: int | None) -> frozenset[str]:
    """Keys of the routes the day's pass asks the far months (D45): the `limit` busiest by
    `demand.rank_routes`. Empty when `limit` is None or no route has a figure: then every route
    gets them (D42 as before)."""
    if limit is None:
        return frozenset()
    ranks = demand.rank_routes(routes)
    return frozenset(key for key, rank in ranks.items() if rank <= limit) if ranks else frozenset()


def domestic_checks(routes: Iterable[Route], today: date, limit: int) -> list[Route]:
    """One bounded slice per Lisbon day, identical on a retry. No demand ranking."""
    if limit <= 0:
        return []
    pool = sorted((r for r in routes if r.status == "dormant" and r.kind == "domestic"),
                  key=lambda r: r.key)
    if len(pool) <= limit:
        return pool
    start = today.toordinal() * limit % len(pool)
    return (pool[start:] + pool[:start])[:limit]


def plan(routes: list[Route], *, today: date, daily: bool, months_ahead: int,
         daily_months_ahead: int, deal_months: Iterable[tuple[str, date]] = (),
         deep_routes: int | None = None, extra_deep_routes: int = 0,
         found_days: Mapping[str, int] | None = None, recent_empty: frozenset[str] = frozenset(),
         domestic_recovery_routes: int = 0, previous: Receipts | None = None) -> Plan:
    """`today`: the Lisbon date of the run. The day's pass asks every active route; another run leaves
    out the routes that never returned a price, until a daily pass finds their first one.

    `deal_months`: (route key, first day of the departure month) of every open promotion. A run
    that is not the day's pass still asks for those far months, so the recheck judges each
    open promotion on every run against prices asked for its month (D13, D42).

    `deep_routes` (D45): the busiest routes always get the far months. Add up to
    `extra_deep_routes` more with recurring cache results in the near months. None
    or no route with a demand figure: every route gets the far months."""
    recovery = domestic_checks(routes, today, domestic_recovery_routes) if daily else []
    routes = [r for r in routes if r.status == "active"]
    near = tuple(departure_months(today, months_ahead))
    start = first_far_month(today, months_ahead)
    far = tuple(m for m in departure_months(today, daily_months_ahead) if m >= start)
    deep = deep_routes_by_demand(routes, deep_routes) if daily else frozenset()
    extra_deep: frozenset[str] = frozenset()
    if deep and far and extra_deep_routes > 0 and found_days:
        remaining = (r.key for r in routes if r.key not in deep
                     and found_days.get(r.key, 0) >= MIN_FOUND_DAYS)
        ranked = sorted(remaining, key=lambda k: (-found_days[k], k))
        extra_deep = frozenset(ranked[:extra_deep_routes])
        deep |= extra_deep
    months = (near if deep else near + far) if daily else near
    wanted = set(deal_months)
    protected = {key for key, _ in wanted}
    waiting = () if daily else tuple(r for r in routes if never_seen(r) and r.key not in protected)
    left_out = {r.key for r in waiting}
    spaced = frozenset() if daily else frozenset(
        r.key for r in routes if r.key in recent_empty and r.key not in protected and r.key not in left_out)
    # Keep one working pass if every route would be deferred.
    if len(spaced) + len(left_out) == len(routes):
        spaced = frozenset()
    tasks: list[tuple[Route, date]] = []
    extra = 0
    for route in routes:
        if route.key in left_out or route.key in spaced:
            continue
        if deep and route.key in deep:
            tasks += [(route, month) for month in (*months, *far)]
            continue
        deals = [] if daily and not deep else [m for m in far if (route.key, m) in wanted]
        extra += len(deals)
        tasks += [(route, month) for month in (*months, *deals)]
    # A pass with a few missed scopes still counts as the day's pass. Keep just
    # those months on the next regular plan until answered (including empty).
    # Even a route with no prior price can have a failed distant month.
    failed = previous.failed if previous else frozenset()
    retry = [(r, m) for r in routes for m in far if (r.key, m) not in wanted
             and scope_key(r.origin, r.destination, m) in failed] if failed and not daily else []
    tasks.extend(retry)
    if wanted or failed:
        # A fixed retry order would still starve the tail after two interrupted
        # passes. Prefer the least recently answered scope, then the least
        # recently attempted one. Stable order for ties and untouched routes.
        def priority(task: tuple[Route, date]) -> tuple[bool, bool, int, int]:
            route, month = task
            name = scope_key(route.origin, route.destination, month)
            ordinary = (route.key, month) not in wanted
            if previous and name in failed:
                return ordinary, False, previous.latest.get(name, 0), previous.attempted.get(name, 0)
            return ordinary, True, 0, 0

        tasks.sort(key=priority)
    tasks.extend((route, month) for route in recovery for month in near)
    return Plan(daily, months, tuple(tasks), waiting, extra, far if deep else (), deep, extra_deep, spaced,
                frozenset(r.key for r in recovery), len(retry))
