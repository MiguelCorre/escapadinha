"""Which airline-site requests a run makes (D47). Pure: routes, history and the clock passed in.

An airline source is never a bulk collector. Each run asks, at most `limit` requests:
1. the months of the open promotions on that airline's flights, always (their recheck and the
   comparison on the review pages need the airline's price every run), then
2. a bounded share for checking the site's published drops (D94),
3. the next tasks of a rotation over every known airport pair.

One request asks a whole `Group` (D81): the pairs that leave from one airport and share a nights
range, at most `size` of them, for one departure month. The airline answers a list of
destinations with the same fares as one request per destination, so the same number of requests
goes round every pair about ten times as often.

A pair is (route, destination airport): routes are city codes (LON) and the airline flies to
airports (STN); the airports come from the offers the cache already showed for the airline.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime

from escapadinha import demand, detector
from escapadinha.config import DetectorConfig
from escapadinha.models import Observation, Route, RouteRules

Trip = tuple[str, str, str | None, date]


@dataclass(frozen=True)
class Pair:
    route: Route
    airport: str                    # the airline's destination airport on this route

    @property
    def key(self) -> tuple[str, str, str]:
        return (self.route.origin, self.route.destination, self.airport)


@dataclass(frozen=True)
class Group:
    """Pairs one request asks together: same origin, same nights range."""

    pairs: tuple[Pair, ...]

    @property
    def origin(self) -> str:
        return self.pairs[0].route.origin

    @property
    def rules(self) -> RouteRules:
        """The nights range of the request, the same for every pair of the group."""
        return self.pairs[0].route.rules

    @property
    def airports(self) -> tuple[str, ...]:
        return tuple(p.airport for p in self.pairs)


@dataclass(frozen=True)
class HotPlan:
    tasks: tuple[tuple[Group, date], ...]   # in request order: promotions' months first
    cursor: int                             # where the next run's rotation starts
    n_deal_tasks: int                       # tasks asked for open promotions
    n_pairs: int                            # airport pairs known for the airline
    n_months: int                           # months of the rotation per pair
    n_groups: int                           # groups of pairs: requests per month
    resume: tuple[int, ...] = ()            # cursor after each possible prefix, including zero
    n_drop_tasks: int = 0                  # groups brought forward for published price drops

    def attempted(self, count: int, *, cut_short: bool = False) -> HotPlan:
        """Paginated replies and a wall can leave the end of the plan untouched.

        Retry a truncated last group with a fresh budget. If even the first
        group in the rotation cannot fit, keep the other months moving.
        """
        retry = cut_short and count > self.n_deal_tasks + self.n_drop_tasks + 1
        position = self.resume[count - int(retry)] if self.resume else self.cursor
        return replace(self, tasks=self.tasks[:count], cursor=position,
                       n_drop_tasks=min(max(0, count - self.n_deal_tasks), self.n_drop_tasks),
                       n_deal_tasks=min(count, self.n_deal_tasks), resume=self.resume[:count + 1])

    def describe(self) -> str:
        rotation = len(self.tasks) - self.n_deal_tasks - self.n_drop_tasks
        text = (f"{rotation} of {self.n_groups * self.n_months} tasks in rotation "
                f"({self.n_pairs * self.n_months} pair-months)")
        if self.n_deal_tasks:
            text += f" + {self.n_deal_tasks} for open promotions"
        if self.n_drop_tasks:
            text += f" + {self.n_drop_tasks} for published drops"
        return text


def pairs(routes: Iterable[Route], seen: Iterable[tuple[str, str, str, int]]) -> list[Pair]:
    """`seen`: (origin, destination city, destination airport, offers seen) for the airline's
    offers. Pairs on active routes only, busiest first: demand rank (`demand.rank_routes`,
    routes without a figure last), then offers seen, then the key (stable)."""
    active = {r.key: r for r in routes if r.status == "active"}
    counts: dict[tuple[str, str, str], int] = {}
    for origin, destination, airport, n in seen:
        if not airport or f"{origin}-{destination}" not in active:
            continue
        counts[(origin, destination, airport)] = counts.get((origin, destination, airport), 0) + n
    ranks = demand.rank_routes(active.values())
    ordered = sorted(counts, key=lambda k: (ranks.get(f"{k[0]}-{k[1]}", len(active) + 1),
                                            -counts[k], k))
    return [Pair(active[f"{o}-{d}"], a) for o, d, a in ordered]


def _group_key(pair: Pair) -> tuple[str, int, int]:
    rules = pair.route.rules
    return pair.route.origin, rules.min_nights, rules.max_nights


def fill_groups(known: list[Pair], routes: Iterable[Route], checked: Mapping[str, str],
                size: int) -> list[Pair]:
    """Try separately verified directions without adding tasks or displacing a known pair.

    Routes are already filtered for exclusions. Refuse an ambiguous mapping where
    the same landing would represent two cities. Prefer the busiest options.
    """
    used = {(p.route.origin, p.airport) for p in known}
    spare = {k: -n % size for k, n in Counter(map(_group_key, known)).items()}
    candidates = [Pair(r, airport) for r in routes if (airport := checked.get(r.key))
                  and airport in (r.destination_airports or "").split(",")
                  and (r.origin, airport) not in used]
    landings = Counter((p.route.origin, p.airport) for p in candidates)
    extra = []
    for candidate in sorted(candidates, key=lambda p: (-(p.route.demand_pax_month or 0), p.key)):
        if landings[candidate.route.origin, candidate.airport] != 1:
            continue
        k = _group_key(candidate)
        if spare.get(k, 0) > 0:
            extra.append(candidate)
            spare[k] -= 1
    return [*known, *extra]


def with_checks(known: list[Pair], routes: Iterable[Route], *, today: date,
                checked_on: date | None, checked: Mapping[str, str], days: int, size: int) -> list[Pair]:
    if not checked_on or not 0 <= (today - checked_on).days < days:
        return known
    return fill_groups(known, routes, checked, size)


def confirmed_routes(group: Group, offers: Iterable[Observation], *, source: str, airline: str,
                     cfg: DetectorConfig, now: datetime) -> set[tuple[str, str]]:
    """A hint gets a seat in the request. Only an eligible new quote reactivates a route."""
    dormant = {p.key: p.route for p in group.pairs if p.route.status == "dormant"}
    return {(o.origin, o.destination) for o in offers
            if (route := dormant.get((o.origin, o.destination, o.destination_airport)))
            and o.source == source and o.airline == airline
            and route.rules.allows(o) and detector.is_fresh(o, cfg, now)}


def groups(known: Iterable[Pair], size: int) -> list[Group]:
    """The pairs in groups of at most `size`, one origin and one nights range each. The order
    depends on the pairs only (never on demand or offers seen), so the rotation's cursor means the
    same place from one run to the next."""
    alike: dict[tuple[str, int, int], list[Pair]] = {}
    for p in sorted(known, key=lambda p: p.key):
        alike.setdefault(_group_key(p), []).append(p)
    return [Group(tuple(alike[key][i:i + size]))
            for key in sorted(alike) for i in range(0, len(alike[key]), size)]


def depth(known: Sequence[Pair], *, size: int, near: int, far: int, budget: int) -> int:
    """Spend spare rotation capacity on whole extra departure months, never extra calls."""
    count = len(groups(known, size))
    return max(near, min(far, budget // count)) if count else near


def plan(known: Sequence[Pair], *, months: Sequence[date],
         deal_trips: Iterable[Trip], cursor: int, limit: int, size: int,
         drop_trips: Iterable[Trip] = (),
         just_answered: Callable[[Group, date], bool] | None = None) -> HotPlan:
    """`deal_trips`: (origin, destination, airport, first day of the departure month) of the
    open promotions on the airline's flights; a trip whose airport is unknown, or whose pair the
    airline has no offers for, is skipped (the cache's recheck still judges it). `cursor`: the
    rotation position stored by the previous run; `limit`: tasks per run in all; `size`: pairs
    per request."""
    grouped = groups(known, size)
    by_key = {p.key: g for g in grouped for p in g.pairs}

    def tasks(trips: Iterable[Trip]):
        for origin, destination, airport, month in trips:
            group = by_key.get((origin, destination, airport or ""))
            if group is not None:
                yield group, month

    rotation = [(g, m) for g in grouped for m in months]
    # The caller puts the least recently verified first in case they exhaust the budget.
    chosen = list(dict.fromkeys(tasks(deal_trips)))[:max(0, limit)]
    n_deal_tasks = len(chosen)
    # A drop can bring forward an existing task only. At most one fifth of
    # spare slots, never an additional request budget or an extra month.
    slots = max(0, limit - n_deal_tasks) // 5
    for task in tasks(drop_trips):
        if not slots:
            break
        if task[1] in months and task not in chosen:
            chosen.append(task)
            slots -= 1
    n_drop_tasks = len(chosen) - n_deal_tasks
    position = cursor % len(rotation) if rotation else 0
    resume = [position] * (len(chosen) + 1)
    taken = 0
    while rotation and taken < len(rotation) and len(chosen) < max(limit, 0):
        task = rotation[(position + taken) % len(rotation)]
        taken += 1
        # A group brought forward in either of the last two passes may now be
        # at the cursor. Skip it only if there are three budgets of work.
        if task not in chosen and not (len(rotation) >= 3 * limit and just_answered and just_answered(*task)):
            chosen.append(task)
            resume.append((position + taken) % len(rotation))
    new_cursor = (position + taken) % len(rotation) if rotation else 0
    resume[-1] = new_cursor
    return HotPlan(tuple(chosen), new_cursor, n_deal_tasks, len(known), len(months),
                   len(grouped), tuple(resume), n_drop_tasks)
