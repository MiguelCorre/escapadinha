"""Ryanair's own fare finder (D47): the cheapest round trip per departure day, live.

`roundTripFares` is the JSON behind ryanair.com's "Fare Finder": for an airport pair and an
outbound window it returns, per outbound day, the cheapest return within the requested trip
length, with the price Ryanair itself shows at that moment (`priceUpdated` says when its fare
cache last changed it). Nonstop by construction: the fare finder lists Ryanair's own flights.

The rules of the source (D47, amending D13): low volume (a bounded, rotating hot list and the
open promotions' months), one plain request at a time, a user-agent that names the site, and
never a step around a bot wall: the first 403, 429 or challenge page raises `blocked` and the
pipeline pauses the source for `airlines.ryanair.blocked_hours`. No retries.

Every price stored is the payload's own (`raw_json` keeps the fare); the link goes to
ryanair.com for the same dates (the airline's site, no commission: D47's link rule).
"""

from __future__ import annotations

import calendar
import json
from collections.abc import Callable, Sequence
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlencode

import httpx

from escapadinha.collector.base import Fetched
from escapadinha.collector.hotlist import Group
from escapadinha.collector.travelpayouts import RateLimiter
from escapadinha.models import Observation, RouteRules, valid_amount
from escapadinha.storage.db import utcnow

SOURCE = "ryanair"
# Every source that is an airline's own site (D47): their links go to the airline, no partner.
AIRLINE_SOURCES = frozenset({SOURCE})
AIRLINE = "FR"
SELLER = "Ryanair"
# The fare finder prices the basic fare: "All our fares include one small personal bag" (40 × 30 ×
# 20 cm, under the seat); cabin trolleys and checked bags are paid options. Read 2026-12-25 (D81).
BAG_POLICY = "https://help.ryanair.com/hc/en-gb/articles/12888036565521-Ryanair-s-Bag-Policy"
API_URL = "https://www.ryanair.com/api/farfnd/v4/roundTripFares"
BOOKING_URL = "https://www.ryanair.com/pt/pt/trip/flights/select"
MARKET = "pt-pt"
CURRENCY = "EUR"
MAX_PAGES = 4         # pages of one group's answer (D81); up to 24 airports came in one
MAX_TIMEOUTS = 3      # in a row: a server that hangs costs 90 s, not a pass of 20 requests


class RyanairError(RuntimeError):
    """`kind`: "blocked" (403, 429 or a challenge page instead of JSON: the pipeline pauses the
    source), "http" (any other non-200), "api" (200 but not the expected JSON),
    "limit" (no budget left to finish this answer)."""

    def __init__(self, message: str, *, kind: str, status: int | None = None,
                 retry_after: str | None = None):
        super().__init__(message)
        self.kind = kind
        self.status = status
        self.retry_after = retry_after


def month_end(month: date) -> date:
    return month.replace(day=calendar.monthrange(month.year, month.month)[1])


def request_params(origin: str, airport: str | Sequence[str], month: date, rules: RouteRules) -> dict:
    """One request: every outbound day of `month`, returns `min_nights`–`max_nights` later, to
    one airport or to a list of them (D81: the same fares as one request per airport)."""
    arrival = ({"arrivalAirportIataCode": airport} if isinstance(airport, str)
               else {"arrivalAirportIataCodes": ",".join(airport)})
    start, end = month.replace(day=1), month_end(month)
    return {
        "departureAirportIataCode": origin,
        **arrival,
        "outboundDepartureDateFrom": start.isoformat(),
        "outboundDepartureDateTo": end.isoformat(),
        "inboundDepartureDateFrom": (start + timedelta(days=rules.min_nights)).isoformat(),
        "inboundDepartureDateTo": (end + timedelta(days=rules.max_nights)).isoformat(),
        "durationFrom": rules.min_nights,
        "durationTo": rules.max_nights,
        "market": MARKET,
        "adultPaxCount": 1,
        "currency": CURRENCY,
        "searchMode": "ALL",
        "outboundDepartureTimeFrom": "00:00",
        "outboundDepartureTimeTo": "23:59",
        "inboundDepartureTimeFrom": "00:00",
        "inboundDepartureTimeTo": "23:59",
    }


def booking_url(origin: str, airport: str, departure: date, ret: date) -> str:
    """ryanair.com's flight selection for these dates: the airline's own page, no tracking."""
    return BOOKING_URL + "?" + urlencode({
        "adults": 1, "teens": 0, "children": 0, "infants": 0,
        "dateOut": departure.isoformat(), "dateIn": ret.isoformat(),
        "isConnectedFlight": "false", "isReturn": "true", "discount": 0,
        "originIata": origin, "destinationIata": airport,
    })


def user_agent(base_url: str) -> str:
    """Identifies the site in every request (D47): who is asking and where to write."""
    return f"pontonomada.pt price check (+{base_url.rstrip('/')}/sobre/)"


def _updated(leg: dict) -> datetime | None:
    value = leg.get("priceUpdated")
    if not valid_amount(value):
        return None
    try:
        return datetime.fromtimestamp(value / 1000, tz=timezone.utc)
    except (ValueError, OverflowError, OSError):
        return None


def _airport(leg: dict, key: str) -> str | None:
    place = leg.get(key)
    code = place.get("iataCode") if isinstance(place, dict) else None
    return code if isinstance(code, str) else None


def _flight_number(leg: dict) -> str | None:
    number = leg.get("flightNumber")
    if not isinstance(number, str) or not number:
        return None
    return number[len(AIRLINE):] if number.startswith(AIRLINE) else number


def parse_fares(payload: dict, *, origin: str, destination: str, airport: str,
                fetched_at: datetime, rules: RouteRules, strict: bool = False,
                month: date | None = None) -> list[Observation]:
    """Round-trip Observations from a `roundTripFares` payload: `destination` is the route's
    city code (the route key), `airport` the Ryanair airport the fares land at.

    A fare without both legs, without a positive summary price or outside the route's nights
    range is dropped, never patched up. `found_at`/`found_date` = the newer `priceUpdated` of
    the two legs (when Ryanair last changed the price), the closest thing to a traveller's
    "found" time for a live source.
    """
    fares = payload.get("fares")
    if not isinstance(fares, list):
        raise RyanairError("unexpected payload: no `fares` list", kind="api")
    out = []
    readable = False
    for fare in fares:
        if not isinstance(fare, dict):
            continue
        outbound, inbound, summary = fare.get("outbound"), fare.get("inbound"), fare.get("summary")
        if not (isinstance(outbound, dict) and isinstance(inbound, dict) and isinstance(summary, dict)):
            continue
        money = summary.get("price")
        if not isinstance(money, dict) or not valid_amount(money.get("value")):
            continue
        if str(money.get("currencyCode")).upper() != CURRENCY:
            raise RyanairError("expected an EUR round-trip price", kind="api")
        # A combined request must never attach another airport's fare to this booking URL.
        if (_airport(outbound, "departureAirport") != origin
                or _airport(outbound, "arrivalAirport") != airport
                or _airport(inbound, "departureAirport") != airport
                or _airport(inbound, "arrivalAirport") != origin):
            continue
        price = money["value"]
        departure_at, return_at = outbound.get("departureDate"), inbound.get("departureDate")
        if not isinstance(departure_at, str) or not isinstance(return_at, str):
            continue
        try:
            departure = datetime.fromisoformat(departure_at).date()
            ret = datetime.fromisoformat(return_at).date()
        except ValueError:
            continue
        if month and departure.replace(day=1) != month.replace(day=1):
            continue
        readable = True
        if not rules.min_nights <= (ret - departure).days <= rules.max_nights:
            continue
        updated = [t for t in (_updated(outbound), _updated(inbound)) if t is not None]
        found_at = max(updated) if updated else None
        out.append(Observation(
            source=SOURCE,
            origin=origin,
            destination=destination,
            origin_airport=origin,
            destination_airport=airport,
            departure_date=departure,
            return_date=ret,
            price=float(price),
            currency=CURRENCY,
            airline=AIRLINE,
            flight_number=_flight_number(outbound),
            transfers=0,
            return_transfers=0,
            deep_link=booking_url(origin, airport, departure, ret),
            fetched_at=fetched_at,
            raw_json=json.dumps(fare, ensure_ascii=False, sort_keys=True),
            found_date=found_at.date() if found_at else fetched_at.date(),
            departure_at=departure_at,
            return_at=return_at,
            gate=SELLER,
            with_baggage=False,      # the fare finder's fare is the basic one (BAG_POLICY)
            found_at=found_at,
        ))
    if strict and fares and not readable:
        raise RyanairError("no readable round trip for this airport", kind="api")
    return out


def parse_group(payload: dict, group: Group, *, fetched_at: datetime,
                strict: bool = False, month: date | None = None) -> list[Observation]:
    """The Observations of an answer for a group of pairs: each fare goes to the pair whose
    airport it lands at, under that route's rules; a fare to any other airport is dropped."""
    fares = payload.get("fares")
    if not isinstance(fares, list):
        raise RyanairError("unexpected payload: no `fares` list", kind="api")
    landing: dict[str, list[dict]] = {}
    for fare in fares:
        if isinstance(fare, dict) and isinstance(fare.get("outbound"), dict):
            airport = _airport(fare["outbound"], "arrivalAirport")
            if airport:
                landing.setdefault(airport, []).append(fare)
    if strict and fares and not any(code in landing for code in group.airports):
        raise RyanairError("no readable round trip for these airports", kind="api")
    return [o for p in group.pairs
            for o in parse_fares({"fares": landing.get(p.airport, [])}, origin=group.origin,
                                 destination=p.route.destination, airport=p.airport,
                                 fetched_at=fetched_at, rules=p.route.rules, strict=strict, month=month)]


class RyanairSource:
    """`fetch_group` is the collector's entry: one request per group of airport pairs and month
    (D81); `fetch_fares` asks one pair (the live check of a promotion). It is not a
    `PriceSource` (those take a city code): both take the airports the fares are for."""

    name = SOURCE

    def __init__(self, *, user_agent: str, client: httpx.Client | None = None,
                 now: Callable[[], datetime] | None = None,
                 request_limit: int | None = None,
                 limiter: RateLimiter | None = None):
        self.request_limit = request_limit
        self.requests = 0
        self._client = client or httpx.Client(timeout=30)
        self._headers = {"User-Agent": user_agent, "Accept": "application/json",
                         "Accept-Language": "pt-PT,pt;q=0.9", "Accept-Encoding": "gzip, deflate"}
        self._now = now or utcnow
        self._limiter = limiter

    def fetch_fares(self, origin: str, destination: str, airport: str, month: date, *,
                    rules: RouteRules) -> Fetched:
        params = request_params(origin, airport, month, rules)
        pages = self._pages(params)
        fetched_at = self._now()
        observations = [o for page in pages
                        for o in parse_fares(page, origin=origin, destination=destination, airport=airport,
                                             fetched_at=fetched_at, rules=rules, strict=True, month=month)]
        return Fetched(observations, {
            "source": SOURCE, "origin": origin, "destination": destination, "airport": airport,
            "month": month.strftime("%Y-%m"), "fetched_at": fetched_at.isoformat(),
            "params": params, "payload": pages[0], "more_pages": pages[1:]})

    def fetch_group(self, group: Group, month: date) -> Fetched:
        """Every pair of the group for one month (D81): one request, plus one per further page when
        the answer is cut (`nextPage`). An answer still cut after `MAX_PAGES` is an error, never
        a short answer: fares left out would read as fares that are gone."""
        params = request_params(group.origin, group.airports, month, group.rules)
        pages = self._pages(params)
        fetched_at = self._now()
        observations = [o for p in pages for o in parse_group(p, group, fetched_at=fetched_at,
                                                               strict=True, month=month)]
        return Fetched(observations, {
            "source": SOURCE, "origin": group.origin, "airports": list(group.airports),
            "month": month.strftime("%Y-%m"), "fetched_at": fetched_at.isoformat(),
            "params": params, "payload": pages[0], "more_pages": pages[1:]})

    def _pages(self, params: dict) -> list[dict]:
        """A live check must read the same complete answer as a collection."""
        payload = self._get(params)
        pages, page = [payload], payload.get("nextPage")
        while page is not None:
            if type(page) is not int or page < 0:
                raise RyanairError("invalid page number", kind="api")
            if len(pages) == MAX_PAGES:
                raise RyanairError(f"more than {MAX_PAGES} pages", kind="api")
            pages.append(self._get(params | {"pageNumber": page}))
            page = pages[-1].get("nextPage")
        return pages

    def _get(self, params: dict) -> dict:
        if self.request_limit is not None and self.requests >= self.request_limit:
            raise RyanairError("incomplete answer at the request limit", kind="limit")
        if self._limiter:
            self._limiter.wait()
        self.requests += 1
        response = self._client.get(API_URL, params=params, headers=self._headers)
        content_type = response.headers.get("content-type", "")
        if response.status_code in (403, 429) or (
                response.status_code == 200 and "json" not in content_type):
            raise RyanairError(f"blocked: HTTP {response.status_code} ({content_type or 'no type'})",
                               kind="blocked", status=response.status_code,
                               retry_after=response.headers.get("Retry-After"))
        if response.status_code != 200:
            raise RyanairError(f"HTTP {response.status_code}: {response.text[:200]}",
                               kind="http", status=response.status_code)
        try:
            payload = response.json()
        except ValueError as exc:
            raise RyanairError(f"not JSON: {exc}", kind="api") from exc
        if not isinstance(payload, dict):
            raise RyanairError("unexpected payload: not an object", kind="api")
        return payload


def pause_until(blocked_at: datetime, hours: int) -> datetime:
    return blocked_at + timedelta(hours=hours)


__all__ = ["AIRLINE", "API_URL", "RyanairError", "RyanairSource", "SELLER", "SOURCE",
           "booking_url", "parse_fares", "parse_group", "pause_until", "request_params", "user_agent"]

