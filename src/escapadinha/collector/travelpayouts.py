"""Travelpayouts / Aviasales Data API client (v3 prices_for_dates).

Data is a cache of prices Aviasales users found recently, so it is not live. Each response
is archived verbatim with the run; each offer is stored once with our own fetched_at
timestamp and the day the price was actually found (`search_date` in the item's link),
which can be days earlier.
"""

from __future__ import annotations

import json
import re
import threading
import time
from collections import deque
from collections.abc import Callable
from datetime import date, datetime, timedelta
from decimal import Decimal
from urllib.parse import parse_qs, urlsplit

import httpx

from escapadinha.collector.base import Fetched, NotAttempted
from escapadinha.models import Observation, RouteRules, valid_amount, valid_stops
from escapadinha.storage.db import utcnow

API_URL = "https://api.travelpayouts.com/aviasales/v3/prices_for_dates"
DEFAULT_BOOKING_BASE = "https://www.aviasales.pt"   # euros, 24h clock, EU dates
SOURCE = "travelpayouts"


def search_codes(city: str, arrival: str | None) -> tuple[str, ...]:
    """Only explicit search-area exceptions, never an arbitrary code in a payload.

    The Dubai search can return a Sharjah ticket with SHJ in *both* the airport
    and the partner URL. Keep SHJ as the airport on screen and on rechecks.
    """
    return (city, "SHJ") if city == "DXB" and arrival == "SHJ" else (city,)


def calendar_search_matches(o: Observation, base: str) -> bool:
    """Only convert a search supplied by the cache for this one adult, dates and EUR fare.

    Aviasales usually identifies the search city in the path. Even
    with a matching expected price the link is a new search, never a guaranteed ticket.
    Historical records can predate our stricter ingestion checks.
    """
    if (o.source != SOURCE or not o.deep_link or o.currency.upper() != "EUR"
            or not o.found_date or not 0 < (o.departure_date - o.found_date).days < 365
            or o.return_date <= o.departure_date or not valid_amount(o.price)):
        return False
    try:
        url = urlsplit(o.deep_link)
        params = parse_qs(url.query, keep_blank_values=True, max_num_fields=50)
    except ValueError:
        return False
    paths = {f"/search/{o.origin}{o.departure_date:%d%m}{code}{o.return_date:%d%m}1"
             for code in search_codes(o.destination, o.destination_airport)}
    if (url.scheme != "https" or not url.netloc or "@" in url.netloc or url.fragment
            or url.netloc != urlsplit(base).netloc or url.path not in paths
            or params.get("search_date") != [o.found_date.strftime("%d%m%Y")]
            or [c.upper() for c in params.get("expected_price_currency", [])] != ["EUR"]):
        return False
    price = params.get("expected_price", [])
    return (len(price) == 1 and bool(re.fullmatch(r"[0-9]{1,9}(?:\.[0-9]{1,2})?", price[0]))
            and Decimal(price[0]) == Decimal(str(o.price)))


class TravelpayoutsError(RuntimeError):
    """The message is technical (logs, run errors). `kind` says what failed, for a pt-PT reason
    shown to a reviewer (`pipeline.check_failure`): "http" (`status` set), "api" (the payload
    says success false), "token" (no API token) or "error"."""

    def __init__(self, message: str, *, kind: str = "error", status: int | None = None,
                 retry_after: str | None = None):
        super().__init__(message)
        self.kind = kind
        self.status = status
        self.retry_after = retry_after


# "/search/LIS1811LON22111?..." -> local departure 18/11 and return 22/11 (then passengers).
_LINK_DATES = re.compile(r"^/search/[A-Z]{3}(\d{2})(\d{2})[A-Z]{3}(\d{2})(\d{2})\d")


def _near(day: int, month: int, utc_day: date) -> date | None:
    """The date with this day/month that is within one day of the UTC date, if any."""
    for year in (utc_day.year - 1, utc_day.year, utc_day.year + 1):
        try:
            candidate = date(year, month, day)
        except ValueError:
            continue
        if abs(candidate - utc_day) <= timedelta(days=1):
            return candidate
    return None


def local_dates(link: str | None, departure_utc: date, return_utc: date) -> tuple[date, date]:
    """Local trip dates from the Aviasales link; API timestamps are UTC, which shifts
    flights just after midnight to the previous day. Falls back to the UTC dates."""
    m = _LINK_DATES.match(link or "")
    if not m:
        return departure_utc, return_utc
    dep = _near(int(m[1]), int(m[2]), departure_utc)
    ret = _near(int(m[3]), int(m[4]), return_utc)
    if dep is None or ret is None:
        return departure_utc, return_utc
    return dep, ret


def found_date(link: str | None) -> date | None:
    """Day an Aviasales user found this price: `search_date=DDMMYYYY` in the link."""
    if not link:
        return None
    values = parse_qs(urlsplit(link).query).get("search_date")
    try:
        return datetime.strptime(values[0], "%d%m%Y").date() if values else None
    except ValueError:
        return None


def parse_response(payload: dict, *, origin: str, destination: str, fetched_at: datetime,
                   min_nights: int, max_nights: int,
                   month: date | None = None,
                   booking_base: str = DEFAULT_BOOKING_BASE) -> list[Observation]:
    """Turn an API payload into round-trip Observations within the nights range.

    Items without a return date or a positive price are dropped, never patched up.
    """
    if not isinstance(payload, dict):
        raise TravelpayoutsError("API error: expected an object", kind="api")
    if payload.get("success") is not True:
        raise TravelpayoutsError(f"API error: {payload.get('error') or 'unknown'}", kind="api")

    currency = str(payload.get("currency", "")).upper()
    if currency != "EUR" or not isinstance(payload.get("data"), list):
        raise TravelpayoutsError("Expected an EUR fare list", kind="api")
    observations = []
    readable = False
    for item in payload["data"]:
        if not isinstance(item, dict):
            continue
        price = item.get("price")
        departure_at, return_at = item.get("departure_at"), item.get("return_at")
        if (not valid_amount(price) or not isinstance(departure_at, str)
                or not isinstance(return_at, str) or not valid_stops(item.get("transfers"))
                or not valid_stops(item.get("return_transfers"))
                or item.get("origin") not in (None, origin)
                or item.get("origin_airport") not in (None, origin)
                or any(not isinstance(item.get(k), (str, type(None)))
                       for k in ("destination_airport", "airline"))
                or str(item.get("currency", currency)).upper() != currency):
            continue
        link = item.get("link")
        if link is not None and not isinstance(link, str):
            continue
        codes = search_codes(destination, item.get("destination_airport"))
        declared = item.get("destination")
        if declared not in (None, destination):
            if not link or declared not in codes:
                continue
            codes = (declared,)
        try:
            departure, ret = local_dates(link, datetime.fromisoformat(departure_at).date(),
                                         datetime.fromisoformat(return_at).date())
            found = found_date(link)
        except ValueError:
            continue
        # A wrong month must not confirm or withdraw another month's fares.
        # Check the LOCAL day (a 00:30 flight can have a UTC stamp in the prior month).
        if month and departure.replace(day=1) != month.replace(day=1):
            continue
        if link:
            # Only the partner's relative search path for the validated return trip
            # may reach a booking CTA. Never attach a price to a different journey.
            path = link.partition("?")[0]
            prefixes = (f"/search/{origin}{departure:%d%m}{code}{ret:%d%m}" for code in codes)
            if not any(path.startswith(p) and re.fullmatch("[0-9]+", path[len(p):]) for p in prefixes):
                continue
        readable = True
        nights = (ret - departure).days
        if not (min_nights <= nights <= max_nights):
            continue
        observations.append(Observation(
            source=SOURCE,
            origin=origin,
            destination=destination,
            origin_airport=item.get("origin_airport"),
            destination_airport=item.get("destination_airport"),
            departure_date=departure,
            return_date=ret,
            price=float(price),
            currency=currency,
            airline=item.get("airline"),
            flight_number=None if item.get("flight_number") is None else str(item["flight_number"]),
            transfers=item.get("transfers"),
            return_transfers=item.get("return_transfers"),
            deep_link=f"{booking_base}{link}" if link else None,
            fetched_at=fetched_at,
            found_date=found,
            raw_json=json.dumps(item, ensure_ascii=False, sort_keys=True),
            departure_at=departure_at,
            return_at=return_at,
        ))
    if payload["data"] and not readable:
        raise TravelpayoutsError("No readable fares for this request", kind="api")
    return observations


class RateLimiter:
    """At most `per_minute` calls in any 60-second window (sliding window, injectable clock).

    The v3 API allows 600 requests a minute; at ~300 routes × 3 months a run makes ~900, so
    a fast connection would hit the limit. A 429 ends the pass. Thread-safe: concurrent
    requests share it.
    """

    def __init__(self, per_minute: int, *, clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep):
        self._per_minute = per_minute
        self._clock = clock
        self._sleep = sleep
        self._calls: deque[float] = deque()
        self._lock = threading.Lock()

    def wait(self) -> None:
        with self._lock:                 # a waiting thread holds the others back: that's the point
            self._wait()

    def _wait(self) -> None:
        now = self._clock()
        while self._calls and now - self._calls[0] >= 60:
            self._calls.popleft()
        if len(self._calls) >= self._per_minute:
            self._sleep(60 - (now - self._calls[0]))
            now = self._clock()
            while self._calls and now - self._calls[0] >= 60:
                self._calls.popleft()
        self._calls.append(now)


def request_params(origin: str, destination: str, month: date, rules: RouteRules, *,
                   currency: str, limit: int, market: str | None) -> dict:
    """Query of one route-month request (the token goes in a header, not here). The review
    snapshot carries it so the review Function's live check asks exactly the same (D26).

    The cache keeps one offer per (departure, return) pair, the cheapest. A route whose rules
    discard every offer with a stop asks for nonstop offers only (`direct=true`, D39), so a
    cheaper offer with a stop never hides the nonstop fare of the same dates."""
    params = {
        "origin": origin,
        "destination": destination,
        "departure_at": month.strftime("%Y-%m"),
        "one_way": "false",
        "currency": currency.lower(),
        "sorting": "price",
        "unique": "false",
        "limit": limit,
    }
    if rules.nonstop_only:
        params["direct"] = "true"
    if market:
        params["market"] = market
    return params


class RequestBudget:
    """One per client instance, shared by every worker in the pass.

    Stop *starting* requests after `minutes` (12 for the prices), leaving time for the
    airline, expiry, build and database push. In-flight answers can still complete.
    A genuinely stalled provider should not even take the full time.
    """

    def __init__(self, clock: Callable[[], float] = time.monotonic, *, minutes: float = 12):
        self._clock = clock
        self._until = clock() + minutes * 60
        self._timeouts = 0
        self._stop = ""
        self._lock = threading.Lock()

    def check(self, attempt: int, *, delay: float = 0) -> None:
        with self._lock:
            if self._stop or self._clock() + delay >= self._until:
                reason = self._stop or "collection time budget reached"
                if attempt == 1:
                    raise NotAttempted(reason)
                raise TravelpayoutsError(reason)

    def timeout(self) -> None:
        with self._lock:
            self._timeouts += 1
            if self._timeouts >= 16:
                self._stop = "16 consecutive timeouts"

    def response(self, status: int) -> None:
        with self._lock:
            self._timeouts = 0
            if status in {403, 429}:
                self._stop = f"HTTP {status}"


def _server_delay(response: httpx.Response) -> float | None:
    """Seconds before a server error is asked again; None: not in this pass. Never retry
    before the provider's requested delay."""
    try:
        delay = float(response.headers.get("Retry-After") or 5)
    except ValueError:
        return None
    return delay if 0 <= delay <= 120 else None


def request_json(send: Callable[[], httpx.Response], *, budget: RequestBudget,
                 limiter: RateLimiter | None, sleep: Callable[[float], None], max_attempts: int,
                 error: type[TravelpayoutsError] = TravelpayoutsError) -> object:
    """One question to a Travelpayouts API, the prices or the GraphQL one (D108, D112): paced by
    the limiter, under the pass's budget. A broken connection or a server error is asked again; a
    timeout and a refusal (403, 429) are not."""
    for attempt in range(1, max_attempts + 1):
        budget.check(attempt)
        if limiter:
            limiter.wait()
            budget.check(attempt)
        delay: float | None = attempt
        try:
            response = send()
        except httpx.TimeoutException:
            budget.timeout()
            raise
        except httpx.TransportError:
            if attempt == max_attempts:
                raise
        else:
            budget.response(response.status_code)
            if response.status_code < 500:
                return _json(response, error)
            delay = _server_delay(response)
            if attempt == max_attempts or delay is None:
                break
        budget.check(attempt + 1, delay=delay)
        sleep(float(delay))
    raise error(f"HTTP {response.status_code} after {attempt} attempts", kind="http",
                status=response.status_code)


def _json(response: httpx.Response, error: type[TravelpayoutsError]) -> object:
    if response.status_code != 200:
        raise error(f"HTTP {response.status_code}", kind="http", status=response.status_code,
                    retry_after=response.headers.get("Retry-After"))
    try:
        return response.json()
    except ValueError as exc:
        raise error("the answer is not JSON", kind="api") from exc


class TravelpayoutsSource:
    name = SOURCE

    def __init__(self, token: str, *, currency: str, limit: int, market: str | None = None,
                 booking_base: str = DEFAULT_BOOKING_BASE, client: httpx.Client | None = None,
                 now: Callable[[], datetime] | None = None,
                 sleep: Callable[[float], None] = time.sleep, max_attempts: int = 3,
                 limiter: RateLimiter | None = None, budget: RequestBudget | None = None):
        if not token:
            raise TravelpayoutsError("TRAVELPAYOUTS_TOKEN is not set (see .env.example)",
                                     kind="token")
        self._client = client or httpx.Client(timeout=30)
        self._headers = {"X-Access-Token": token, "Accept-Encoding": "gzip, deflate"}
        self._currency = currency.lower()
        self._limit = limit
        self._market = market
        self._booking_base = booking_base.rstrip("/")
        self._now = now or utcnow
        self._sleep = sleep
        self._max_attempts = max_attempts
        self._limiter = limiter
        self._budget = budget or RequestBudget()

    def fetch_round_trips(self, origin: str, destination: str, month: date, *,
                          rules: RouteRules) -> list[Observation]:
        return self.fetch(origin, destination, month, rules=rules).observations

    def fetch(self, origin: str, destination: str, month: date, *, rules: RouteRules) -> Fetched:
        params = self.request_params(origin, destination, month, rules)
        payload = self._get(params)
        fetched_at = self._now()
        observations = parse_response(payload, origin=origin, destination=destination,
                                      fetched_at=fetched_at, min_nights=rules.min_nights,
                                      max_nights=rules.max_nights, month=month,
                                      booking_base=self._booking_base)
        return Fetched(observations, {
            "origin": origin, "destination": destination, "month": month.strftime("%Y-%m"),
            "fetched_at": fetched_at.isoformat(), "params": params, "payload": payload})

    def request_params(self, origin: str, destination: str, month: date,
                       rules: RouteRules) -> dict:
        return request_params(origin, destination, month, rules, currency=self._currency,
                              limit=self._limit, market=self._market)

    def _get(self, params: dict) -> dict:
        return request_json(
            lambda: self._client.get(API_URL, params=params, headers=self._headers),
            budget=self._budget, limiter=self._limiter, sleep=self._sleep,
            max_attempts=self._max_attempts)
