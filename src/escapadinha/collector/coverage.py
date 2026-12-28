"""What a source actually answered (D84). Pure decisions over stored receipts.

An airline checks airport-months, the cache checks city-months. Neither a
different month nor a failed request says anything about a fare's availability.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping, Set
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from escapadinha import detector
from escapadinha.config import DetectorConfig
from escapadinha.models import Observation, Route


def recovery_offers(route: Route, month: date, quotes: Iterable[Observation], *,
                    source: str, cfg: DetectorConfig, now: datetime) -> list[Observation]:
    """Keep ambiguous answers in the archive only, even alongside a genuine return."""
    if route.kind != "domestic" or route.status != "dormant":
        return []
    airports = (route.destination_airports or route.destination).split(",")
    return [o for o in quotes
            if o.route_key == route.key and o.source == source and o.found_date is not None
            and o.origin_airport == route.origin and o.destination_airport in airports
            and o.departure_date.replace(day=1) == month
            and route.rules.allows(o) and detector.is_fresh(o, cfg, now)]


def key(origin: str, arrival: str, month: date) -> str:
    return f"{origin}-{arrival}/{month:%Y-%m}"


def scope(offer: Observation, *, airline: bool) -> str:
    arrival = offer.destination_airport if airline else offer.destination
    return key(offer.origin, arrival or "", offer.departure_date)


@dataclass(frozen=True)
class Receipts:
    run: int
    latest: Mapping[str, int]
    failed: frozenset[str]
    attempted: Mapping[str, int]

    @classmethod
    def from_log(cls, log: dict) -> Receipts:
        return cls(log.get("run", 0), log.get("latest", {}), frozenset(log.get("failed", ())),
                   log.get("attempted", {}))

    def current(self, offer: Observation, *, airline: bool, tolerate_failure: bool = False) -> bool:
        """A newer empty answer withdraws a quote, a failure can only allow site fallback."""
        name = scope(offer, airline=airline)
        seen = offer.last_run_id or offer.run_id or 0
        return (seen >= self.latest.get(name, 0)
                and (tolerate_failure or name not in self.failed or seen > self.run))

    def confirmation(self, original: Observation, matched: list[Observation], *,
                     floor: int | None, airline: bool) -> int | None:
        """Only this exact scope can confirm or withdraw. Older archives have
        no receipts, so only positive observations can establish an answer.
        The caller must still check that the run completed successfully.
        """
        if floor is None:
            return None
        name = scope(original, airline=airline)
        seen = max((o.last_run_id or o.run_id or 0 for o in matched), default=0)
        answer = max(seen, self.latest.get(name, 0))
        if (answer < floor or answer <= (original.run_id or 0)
                or (name in self.failed and answer <= self.run)):
            return None
        return answer

    def recent_empty(self, quiet: Iterable[str], months: Iterable[date],
                     recent: Set[int]) -> frozenset[str]:
        suffixes = [m.strftime("/%Y-%m") for m in months]
        return frozenset(route for route in quiet if suffixes and all(
            route + s not in self.failed and self.latest.get(route + s) in recent for s in suffixes))

    def group_answered(self, origin: str, airports: Iterable[str], month: date, recent: Set[int]) -> bool:
        """Every member of a newly regrouped request needs its own recent success."""
        names = [key(origin, airport, month) for airport in airports]
        return all(name not in self.failed and self.latest.get(name) in recent for name in names)

    def fallback_runs(self) -> dict[str, int]:
        """Last good answer for each failed request, for site discovery only."""
        return {k: self.latest[k] for k in self.failed if k in self.latest}


def recent_runs(finished: Mapping[int, datetime], now: datetime, age: timedelta) -> set[int]:
    return {run for run, end in finished.items() if timedelta(0) <= now - end < age}


def by_scope(offers: Iterable[Observation], airlines: Set[str]) -> dict[tuple[str, str, str], list[Observation]]:
    indexed: dict[tuple[str, str, str], list[Observation]] = {}
    for o in offers:
        name = scope(o, airline=o.source in airlines)
        indexed.setdefault((o.source, o.route_key, name), []).append(o)
    return indexed


def for_detection(offers: Iterable[Observation], receipts: Mapping[str, Receipts],
                  finished: Mapping[int, datetime], *, since: datetime, airlines: Set[str],
                  comparisons: Set[str]) -> dict[str, list[Observation]]:
    """Only matching successful runs may originate a promotion."""
    by_route: dict[str, list[Observation]] = {}
    for o in offers:
        end = finished.get(o.last_run_id or o.run_id)
        if o.source in comparisons or end is None or end <= since:
            continue
        log = receipts.get(o.source)
        if log is None or log.current(o, airline=o.source in airlines):
            by_route.setdefault(o.route_key, []).append(o)
    return by_route


def visible(offers: Iterable[Observation], receipts: Mapping[str, Receipts], *, cache: str,
            airlines: Set[str], finished: Mapping[int, datetime]) -> list[Observation]:
    """A failed request only permits airline discovery inside its answer window.
    The cache has a separate, shorter fallback window, applied by recovered().
    Comparison sources are kept for display, never for detection.
    """
    shown = []
    for o in offers:
        if (o.last_run_id or o.run_id) not in finished:
            continue
        if o.source == cache and not receipts[cache].current(o, airline=False):
            continue
        if o.source in airlines and not receipts[o.source].current(
                o, airline=True, tolerate_failure=True):
            continue
        shown.append(o)
    return shown


def recovered(offers: Iterable[Observation], fallback: Mapping[str, int],
              finished: Mapping[int, datetime]) -> list[Observation]:
    """Only the failed scopes, from their exact last good response, within the site's cutoff."""
    return [o for o in offers if o.last_run_id in finished
            and fallback.get(scope(o, airline=False)) == o.last_run_id]
