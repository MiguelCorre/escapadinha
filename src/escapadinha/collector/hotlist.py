"""Which airline-site requests a run makes (D47). Pure: routes, history and the clock passed in.

An airline source is never a bulk collector. Each run asks, at most `limit` requests:
1. the months of the open promotions on that airline's flights, always (their recheck and the
   comparison on the review pages need the airline's price every run), then
2. the next tasks of a rotation over every known airport pair.

One request asks a whole `Group` (D81): the pairs that leave from one airport and share a nights
range, at most `size` of them, for one departure month. The airline answers a list of
destinations with the same fares as one request per destination, so the same number of requests
goes round every pair about ten times as often.

A pair is (route, destination airport): routes are city codes (LON) and the airline flies to
airports (STN); the airports come from the offers the cache already showed for the airline.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date

from escapadinha import demand
from escapadinha.models import Route, RouteRules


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

    def describe(self) -> str:
        rotation = len(self.tasks) - self.n_deal_tasks
        text = (f"{rotation} of {self.n_groups * self.n_months} tasks in rotation "
                f"({self.n_pairs * self.n_months} pair-months)")
        if self.n_deal_tasks:
            text += f" + {self.n_deal_tasks} for open promotions"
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


def groups(known: Iterable[Pair], size: int) -> list[Group]:
    """The pairs in groups of at most `size`, one origin and one nights range each. The order
    depends on the pairs only (never on demand or offers seen), so the rotation's cursor means the
    same place from one run to the next."""
    alike: dict[tuple[str, int, int], list[Pair]] = {}
    for p in sorted(known, key=lambda p: p.key):
        rules = p.route.rules
        alike.setdefault((p.route.origin, rules.min_nights, rules.max_nights), []).append(p)
    return [Group(tuple(alike[key][i:i + size]))
            for key in sorted(alike) for i in range(0, len(alike[key]), size)]


def plan(known: Sequence[Pair], *, months: Sequence[date],
         deal_trips: Iterable[tuple[str, str, str | None, date]], cursor: int,
         limit: int, size: int) -> HotPlan:
    """`deal_trips`: (origin, destination, airport, first day of the departure month) of the
    open promotions on the airline's flights; a trip whose airport is unknown, or whose pair the
    airline has no offers for, is skipped (the cache's recheck still judges it). `cursor`: the
    rotation position stored by the previous run; `limit`: tasks per run in all; `size`: pairs
    per request."""
    grouped = groups(known, size)
    by_key = {p.key: g for g in grouped for p in g.pairs}
    deal_tasks: list[tuple[Group, date]] = []
    for origin, destination, airport, month in deal_trips:
        group = by_key.get((origin, destination, airport or ""))
        if group is not None and (group, month) not in deal_tasks:
            deal_tasks.append((group, month))
    rotation = [(g, m) for g in grouped for m in months]
    chosen = list(deal_tasks)
    position = cursor % len(rotation) if rotation else 0
    taken = 0
    while rotation and taken < len(rotation) and len(chosen) < max(limit, 0):
        task = rotation[(position + taken) % len(rotation)]
        taken += 1
        if task not in chosen:
            chosen.append(task)
    new_cursor = (position + taken) % len(rotation) if rotation else 0
    return HotPlan(tuple(chosen), new_cursor, len(deal_tasks), len(known), len(months),
                   len(grouped))
