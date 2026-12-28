"""One refusal stops access to that source, including live price checks.

The duration is a floor. A provider can ask us to wait longer using seconds
or an HTTP date, up to a week (`LONGEST`). More is a timestamp or a mistake, and the
floor applies: it must not stop the prices for days (D112). Pauses never constitute
evidence that a fare disappeared.
"""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime

from escapadinha.collector import ryanair, travelpayouts
from escapadinha.storage import db

LONGEST = timedelta(days=7)
RATE_WINDOW = timedelta(minutes=1)       # both Travelpayouts APIs count requests per minute
# The one date form servers may send (RFC 9110). live-check.ts reads the same.
HTTP_DATE = re.compile(r"[A-Z][a-z]{2}, [0-9]{2} [A-Z][a-z]{2} [0-9]{4} [0-9]{2}:[0-9]{2}:[0-9]{2} GMT")


def _key(source: str) -> str:
    if source in ryanair.AIRLINE_SOURCES:
        return f"airlines.{source}.blocked"  # D47
    return f"collector.{source}.blocked"


def active(conn: sqlite3.Connection, source: str, now: datetime) -> datetime | None:
    until = db.get_meta_json(conn, _key(source)).get("until")
    if until:
        end = datetime.fromisoformat(until)
        if end > now:
            return end
    return None


def retry_at(now: datetime, retry_after: str | None, minimum: timedelta) -> datetime:
    """`now` + `minimum`, or the later moment the provider asked for when it is a readable wait
    of at most `LONGEST`."""
    earliest = asked = now + minimum
    value = (retry_after or "").strip()
    try:
        if value.isascii() and value.isdecimal():
            asked = now + timedelta(seconds=int(value))
        elif HTTP_DATE.fullmatch(value):
            asked = parsedate_to_datetime(value)
    except (ValueError, OverflowError):
        pass
    return asked if earliest < asked <= now + LONGEST else earliest


def _record(conn: sqlite3.Connection, source: str, now: datetime, until: datetime,
            status: int | None) -> datetime:
    existing = active(conn, source, now)
    if existing is not None and existing >= until:
        return existing
    db.set_meta(conn, _key(source), json.dumps(
        {"at": now.isoformat(), "until": until.isoformat(), "status": status}))
    return until


def cache_refusal(conn: sqlite3.Connection, exc: Exception, now: datetime,
                  source: str = travelpayouts.SOURCE) -> datetime | None:
    """Pause the Travelpayouts API that refused: the prices, or the GraphQL one (D112). Each has
    its own limit, so one never silences the other."""
    if not (isinstance(exc, travelpayouts.TravelpayoutsError)
            and exc.kind == "http" and exc.status in {403, 429}):
        return None
    # Rate limit: one full rate window. Forbidden: wait through the collection cycle.
    minimum = RATE_WINDOW if exc.status == 429 else timedelta(minutes=30)
    until = retry_at(now, exc.retry_after, minimum)
    return _record(conn, source, now, until, exc.status)


def airline_refusal(conn: sqlite3.Connection, exc: ryanair.RyanairError, now: datetime,
                    hours: int) -> datetime:
    until = retry_at(now, exc.retry_after, timedelta(hours=hours))
    return _record(conn, ryanair.SOURCE, now, until, exc.status)
