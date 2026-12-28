"""SQLite access: plain SQL, one function per query. No ORM."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta, timezone
from importlib.resources import files
from pathlib import Path
from typing import TYPE_CHECKING

from escapadinha.models import Deal, Observation, Photo, Post, Promotion

if TYPE_CHECKING:
    from escapadinha.demand import Demand

SCHEMA_VERSION = 23

# Tracked links per (observation, Travelpayouts Project) for low prices on the website (D24):
# created once through the partner links API, kept in the database because it is synced to
# R2 and a CI runner keeps no local files between runs.
PARTNER_LINKS_TABLE = """CREATE TABLE IF NOT EXISTS partner_links (
    observation_id INTEGER NOT NULL REFERENCES price_observations(id),
    project_id     INTEGER NOT NULL,             -- Travelpayouts Project ("trs")
    partner_url    TEXT,                         -- NULL when the conversion failed
    error          TEXT,
    created_at     TEXT NOT NULL,                -- UTC, last attempt
    PRIMARY KEY (observation_id, project_id)
)"""

POSTING_QUEUE_TABLE = """CREATE TABLE IF NOT EXISTS posting_queue (
    id         INTEGER PRIMARY KEY,
    deal_id    INTEGER NOT NULL REFERENCES deals(id),
    channel    TEXT    NOT NULL CHECK (channel IN ('instagram', 'telegram')),
    due_at     TEXT    NOT NULL,
    status     TEXT    NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued', 'published', 'cancelled')),
    created_at TEXT    NOT NULL,
    event_id   TEXT,
    checked_at TEXT,
    attempts   INTEGER NOT NULL DEFAULT 0,
    last_error TEXT,
    publisher  TEXT,
    result_url TEXT,
    reason     TEXT,
    settled_at TEXT,
    UNIQUE (deal_id, channel)
)"""

ROUTES_TABLE = """CREATE TABLE IF NOT EXISTS routes (
    origin               TEXT NOT NULL,              -- airport IATA (LIS, OPO, ...)
    destination          TEXT NOT NULL,              -- provider city code (LON, PAR, ...)
    destination_airports TEXT,                       -- comma-separated airport codes, if known
    city_pt              TEXT NOT NULL,
    kind                 TEXT NOT NULL CHECK (kind IN ('europe', 'long_haul', 'domestic')),
    direct_only          INTEGER,                    -- rule overrides: NULL = the kind's default
    min_nights           INTEGER,
    max_nights           INTEGER,
    max_transfers        INTEGER,
    price_cap_eur        NUMERIC,
    status               TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'dormant')),
    discovered_at        TEXT NOT NULL,
    last_observed_at     TEXT,
    PRIMARY KEY (origin, destination)
)"""

# Passengers carried per month on a route's airport pair, from Eurostat `avia_par_pt` (D45):
# the twelve months behind `routes.demand_pax_month`, for the seasonal note on the site.
ROUTE_DEMAND_TABLE = """CREATE TABLE IF NOT EXISTS route_demand (
    origin      TEXT NOT NULL,
    destination TEXT NOT NULL,
    month       TEXT NOT NULL,                       -- YYYY-MM
    pax         INTEGER NOT NULL,                    -- 0: no passengers reported that month
    PRIMARY KEY (origin, destination, month),
    FOREIGN KEY (origin, destination) REFERENCES routes (origin, destination)
)"""

# `deals` as v20 rebuilds it (D65): v19's columns, references and order, with `expired_kind`
# taking 'contradicted' (outcomes.EXPIRY_KINDS; the test checks it against schema.sql and this).
# No comments: an older SQLite rewrites a table's text wrongly on DROP COLUMN (D64).
DEALS_V20 = """CREATE TABLE deals (
    id              INTEGER PRIMARY KEY,
    observation_id  INTEGER NOT NULL UNIQUE REFERENCES price_observations(id),
    rule            TEXT    NOT NULL CHECK (rule IN ('median', 'price_cap')),
    baseline_median NUMERIC,
    sample_size     INTEGER NOT NULL,
    discount_pct    NUMERIC,
    threshold       NUMERIC NOT NULL,
    detected_at     TEXT    NOT NULL,
    status          TEXT    NOT NULL DEFAULT 'new'
        CHECK (status IN ('new', 'rendered', 'approved', 'rejected', 'published', 'expired')),
    affiliate_url   TEXT,
    affiliate_error TEXT,
    last_checked_at TEXT,
    last_seen_price NUMERIC,
    expired_reason  TEXT,
    output_path     TEXT,
    reviewed_at     TEXT,
    review_note     TEXT,
    published_at    TEXT,
    post_url        TEXT,
    baseline_span_days      INTEGER,
    baseline_lowest_obs_id  INTEGER REFERENCES price_observations(id),
    baseline_highest_obs_id INTEGER REFERENCES price_observations(id),
    confidence      TEXT CHECK (confidence IN ('low', 'medium', 'high')),
    new_low         INTEGER,
    partner_discount_pct NUMERIC,
    partner_offer_at     TEXT,
    promotion_id    INTEGER REFERENCES promotions(id),
    expired_at      TEXT,
    expired_kind    TEXT CHECK (expired_kind IN ('gone', 'superseded', 'rules', 'contradicted'))
)"""

# Steps that bring an existing database from version N-1 to N.
MIGRATIONS = {
    2: ["ALTER TABLE price_observations ADD COLUMN found_date TEXT"],
    3: ["ALTER TABLE deals ADD COLUMN affiliate_url TEXT",
        "ALTER TABLE deals ADD COLUMN affiliate_error TEXT"],
    # SQLite can't alter a CHECK constraint: rebuild deals with the 'expired' status.
    4: ["""CREATE TABLE deals_v4 (
            id INTEGER PRIMARY KEY,
            observation_id INTEGER NOT NULL UNIQUE REFERENCES price_observations(id),
            rule TEXT NOT NULL CHECK (rule IN ('median', 'price_cap')),
            baseline_median NUMERIC, sample_size INTEGER NOT NULL, discount_pct NUMERIC,
            threshold NUMERIC NOT NULL, detected_at TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'new' CHECK (status IN
                ('new', 'rendered', 'approved', 'rejected', 'published', 'expired')),
            affiliate_url TEXT, affiliate_error TEXT,
            last_checked_at TEXT, last_seen_price NUMERIC, expired_reason TEXT)""",
        """INSERT INTO deals_v4 (id, observation_id, rule, baseline_median, sample_size,
               discount_pct, threshold, detected_at, status, affiliate_url, affiliate_error)
           SELECT id, observation_id, rule, baseline_median, sample_size, discount_pct,
               threshold, detected_at, status, affiliate_url, affiliate_error FROM deals""",
        "DROP TABLE deals",
        "ALTER TABLE deals_v4 RENAME TO deals"],
    5: ["ALTER TABLE fetch_runs ADD COLUMN scope TEXT NOT NULL DEFAULT 'full'",
        "ALTER TABLE deals ADD COLUMN output_path TEXT",
        "ALTER TABLE deals ADD COLUMN reviewed_at TEXT",
        "ALTER TABLE deals ADD COLUMN review_note TEXT",
        "ALTER TABLE deals ADD COLUMN published_at TEXT",
        "ALTER TABLE deals ADD COLUMN post_url TEXT"],
    # Routes move from config.yaml into the database (seeded by routes.sync on first use).
    6: [ROUTES_TABLE],
    # 7 (dedup + raw archive) is a Python step, defined below `_dedupe_observations`.
    # Route discovery: English city name (photo queries) and a key/value table for
    # pipeline bookkeeping such as the last discovery time.
    8: ["ALTER TABLE routes ADD COLUMN city_en TEXT",
        "CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)"],
    # Two publication tiers: cached partner links for low prices on route pages.
    9: [PARTNER_LINKS_TABLE],
    # Posting queue (D32): Instagram slots and Telegram posts queued by approvals.
    10: [POSTING_QUEUE_TABLE,
         "CREATE INDEX IF NOT EXISTS ix_posting_due ON posting_queue (status, due_at)"],
    # Instagram publisher (D36): progress per queue row, so a retry never posts twice.
    11: ["ALTER TABLE posting_queue ADD COLUMN container_id TEXT",
         "ALTER TABLE posting_queue ADD COLUMN media_id TEXT",
         "ALTER TABLE posting_queue ADD COLUMN story_status TEXT "
         "CHECK (story_status IN ('pending', 'published', 'skipped'))",
         "ALTER TABLE posting_queue ADD COLUMN story_container_id TEXT",
         "ALTER TABLE posting_queue ADD COLUMN story_media_id TEXT",
         "ALTER TABLE posting_queue ADD COLUMN story_attempts INTEGER NOT NULL DEFAULT 0",
         "ALTER TABLE posting_queue ADD COLUMN story_note TEXT",
         "ALTER TABLE posting_queue ADD COLUMN caption TEXT"],
    # Telegram publisher (D38): the channel message's id (its link is `result_url`).
    12: ["ALTER TABLE posting_queue ADD COLUMN message_id TEXT"],
    # Mature typical lows (D40): what the reviewer sees of a deal's baseline. Deals detected
    # before keep NULLs (their baseline was never stored beyond the median and days).
    13: ["ALTER TABLE deals ADD COLUMN baseline_span_days INTEGER",
         "ALTER TABLE deals ADD COLUMN baseline_lowest_obs_id INTEGER "
         "REFERENCES price_observations(id)",
         "ALTER TABLE deals ADD COLUMN baseline_highest_obs_id INTEGER "
         "REFERENCES price_observations(id)"],
    # GraphQL enrichment (D43): baggage, agency and exact found time of a matched offer, all
    # nullable (null = unknown, never guessed).
    14: ["ALTER TABLE price_observations ADD COLUMN with_baggage INTEGER",
         "ALTER TABLE price_observations ADD COLUMN baggage_code TEXT",
         "ALTER TABLE price_observations ADD COLUMN gate TEXT",
         "ALTER TABLE price_observations ADD COLUMN found_at TEXT"],
    # Confidence and new low at detection (D44). Deals detected before keep NULLs.
    15: ["ALTER TABLE deals ADD COLUMN confidence TEXT "
         "CHECK (confidence IN ('low', 'medium', 'high'))",
         "ALTER TABLE deals ADD COLUMN new_low INTEGER"],
    # Route demand from Eurostat (D45): passengers per month on the airport pair (mean of the
    # dataset's last twelve months), the last of those months, and the months themselves. Both
    # NULL until a discovery fetched the dataset, or when it has no series for the pair.
    16: ["ALTER TABLE routes ADD COLUMN demand_pax_month NUMERIC",
         "ALTER TABLE routes ADD COLUMN demand_period TEXT",
         ROUTE_DEMAND_TABLE],
    # Aviasales' special-offer discount on a deal (D46): a percentage (their measure), never a
    # price, and when we saw it. Both NULL until a run finds the trip on their list.
    17: ["ALTER TABLE deals ADD COLUMN partner_discount_pct NUMERIC",
         "ALTER TABLE deals ADD COLUMN partner_offer_at TEXT"],
    # D53: promotions group a route's deals (dates); the backfill below groups today's.
    18: ["""CREATE TABLE IF NOT EXISTS promotions (
                id            INTEGER PRIMARY KEY,
                origin        TEXT NOT NULL,
                destination   TEXT NOT NULL,
                opened_at     TEXT NOT NULL,
                closed_at     TEXT,
                closed_reason TEXT)""",
         "ALTER TABLE deals ADD COLUMN promotion_id INTEGER REFERENCES promotions(id)",
         "ALTER TABLE posting_queue ADD COLUMN promotion_id INTEGER REFERENCES promotions(id)"],
    # #77: when a deal expired and why (outcomes.EXPIRY_KINDS); the backfill below fills the
    # deals that expired before.
    19: ["ALTER TABLE deals ADD COLUMN expired_at TEXT",
         "ALTER TABLE deals ADD COLUMN expired_kind TEXT "
         "CHECK (expired_kind IN ('gone', 'superseded', 'rules'))"],
}


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def _ts(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()


def utc_iso(dt: datetime | None, *, minutes: bool = False) -> str | None:
    """UTC with a 'Z' suffix, to the second (or minute): what the JSON contracts carry (review
    events and snapshot, site data) and what the review Function emits too."""
    if dt is None:
        return None
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%MZ" if minutes
                                                else "%Y-%m-%dT%H:%M:%SZ")


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init(conn: sqlite3.Connection) -> None:
    current = conn.execute("PRAGMA user_version").fetchone()[0]
    if current > SCHEMA_VERSION:
        raise RuntimeError(f"Database schema v{current} is newer than this code (v{SCHEMA_VERSION})")
    if current == 0:
        conn.executescript(files("escapadinha.storage").joinpath("schema.sql").read_text("utf-8"))
        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        conn.commit()
        return
    for version in range(current + 1, SCHEMA_VERSION + 1):
        _upgrade(conn, version)


def _upgrade(conn: sqlite3.Connection, version: int) -> None:
    """One version, one transaction: its steps and its `user_version` stamp commit together, so a
    run killed half-way (the job's timeout, a lost runner) leaves the database at the version
    before, with nothing of this one applied, and the next run starts it over instead of failing
    on a column that already exists. DDL runs in autocommit under sqlite3's legacy transaction
    control, hence the explicit BEGIN. A callable step must not commit or roll back by itself
    (`_dedupe_observations`, v7, is the historical exception: it rebuilds a table with foreign
    keys off, which only works outside a transaction, so it commits its own work)."""
    conn.commit()
    conn.execute("BEGIN")
    try:
        for step in MIGRATIONS[version]:
            step(conn) if callable(step) else conn.execute(step)
        conn.execute(f"PRAGMA user_version = {version}")
        conn.commit()
    except BaseException:
        conn.rollback()
        raise


# --- fetch runs -------------------------------------------------------------

def start_run(conn: sqlite3.Connection, source: str, scope: str = "full") -> int:
    cur = conn.execute(
        "INSERT INTO fetch_runs (source, started_at, scope) VALUES (?, ?, ?)",
        (source, _ts(utcnow()), scope),
    )
    conn.commit()
    return cur.lastrowid


def finish_run(conn: sqlite3.Connection, run_id: int, *, status: str, n_requests: int,
               n_observations: int, error: str | None, n_new: int | None = None) -> None:
    """`n_observations`: offers the source returned; `n_new`: of those, not stored before."""
    conn.execute(
        """UPDATE fetch_runs SET finished_at = ?, status = ?, n_requests = ?,
           n_observations = ?, n_new = ?, error = ? WHERE id = ?""",
        (_ts(utcnow()), status, n_requests, n_observations, n_new, error, run_id),
    )
    conn.commit()


def set_run_archive(conn: sqlite3.Connection, run_id: int, key: str) -> None:
    conn.execute("UPDATE fetch_runs SET archive_key = ? WHERE id = ?", (key, run_id))
    conn.commit()


def run_archive_key(conn: sqlite3.Connection, run_id: int) -> str | None:
    row = conn.execute("SELECT archive_key FROM fetch_runs WHERE id = ?", (run_id,)).fetchone()
    return row["archive_key"] if row else None


def run_finished_at(conn: sqlite3.Connection, run_id: int) -> datetime | None:
    row = conn.execute("SELECT finished_at FROM fetch_runs WHERE id = ?", (run_id,)).fetchone()
    return datetime.fromisoformat(row["finished_at"]) if row and row["finished_at"] else None


def completed_results(conn: sqlite3.Connection, run_ids: Iterable[int | None]) -> dict[int, datetime]:
    """Runs with usable results. Items and receipts can be written before a crash or a wall."""
    ids = sorted({run for run in run_ids if run is not None})
    finished = {}
    for offset in range(0, len(ids), 800):
        batch = ids[offset:offset + 800]
        marks = ",".join("?" for _ in batch)
        rows = conn.execute(
            f"""SELECT id, finished_at FROM fetch_runs WHERE id IN ({marks})
                AND status IN ('ok', 'partial') AND finished_at IS NOT NULL""", batch)
        finished.update((row["id"], datetime.fromisoformat(row["finished_at"])) for row in rows)
    return finished


def latest_collection_start(conn: sqlite3.Connection) -> tuple[int, datetime] | None:
    """(id, started_at) of the newest collection run (scope `full`), whatever its status."""
    row = conn.execute(
        "SELECT id, started_at FROM fetch_runs WHERE scope = 'full' ORDER BY id DESC LIMIT 1"
    ).fetchone()
    return (row["id"], datetime.fromisoformat(row["started_at"])) if row else None


def newest_run(conn: sqlite3.Connection) -> tuple:
    """Moves whenever a step stores or changes a price: each one has a run row (D115)."""
    return tuple(conn.execute(
        "SELECT max(id), count(finished_at), max(finished_at) FROM fetch_runs").fetchone())


def run_started_at(conn: sqlite3.Connection, run_id: int) -> datetime | None:
    row = conn.execute("SELECT started_at FROM fetch_runs WHERE id = ?", (run_id,)).fetchone()
    return datetime.fromisoformat(row["started_at"]) if row else None


def latest_completed_run_id(conn: sqlite3.Connection) -> int | None:
    row = conn.execute(
        """SELECT id FROM fetch_runs WHERE status IN ('ok', 'partial') AND scope = 'full'
           AND finished_at IS NOT NULL
           ORDER BY id DESC LIMIT 1"""
    ).fetchone()
    return row["id"] if row else None


# --- observations -------------------------------------------------------------

@dataclass(frozen=True)
class Stored:
    new: int        # offers stored for the first time
    repeated: int   # offers already stored (seen again: last_seen_at, seen_count updated)


def insert_observations(conn: sqlite3.Connection, run_id: int,
                        observations: list[Observation]) -> Stored:
    """Store each offer once (by `dedup_key`). A repeat keeps its first run and first
    fetched_at and gets `last_seen_at`, `last_run_id` and `seen_count` (once per run) updated."""
    new = sum(_store_offer(conn, run_id, o) for o in observations)
    conn.commit()
    return Stored(new=new, repeated=len(observations) - new)


def _store_offer(conn: sqlite3.Connection, run_id: int, o: Observation) -> bool:
    """Keep existing keys and references. A different airport or stop count must
    never renew the original itinerary. Only a collision needs a qualified key.
    Baggage enrichment and seller data may arrive later and aren't identifiers.
    """
    seen = _ts(o.fetched_at)
    identity = (o.origin_airport, o.destination_airport, o.transfers, o.return_transfers,
                o.currency.upper(), float(o.price))
    key = o.dedup_key
    for attempt in range(2):
        inserted = conn.execute(
            """INSERT INTO price_observations (
                   run_id, last_run_id, source, origin, destination, origin_airport,
                   destination_airport, departure_date, return_date, nights, price, currency,
                   airline, flight_number, transfers, return_transfers, deep_link, fetched_at,
                   last_seen_at, found_date, departure_at, return_at, dedup_key, gate, found_at,
                   with_baggage)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT (dedup_key) DO NOTHING""",
            (run_id, run_id, o.source, o.origin, o.destination, o.origin_airport,
             o.destination_airport, o.departure_date.isoformat(), o.return_date.isoformat(),
             o.nights, o.price, o.currency, o.airline, o.flight_number, o.transfers,
             o.return_transfers, o.deep_link, seen, seen,
             o.found_date.isoformat() if o.found_date else None, o.departure_at, o.return_at,
             key, o.gate, _ts(o.found_at) if o.found_at else None,
             None if o.with_baggage is None else int(o.with_baggage)),
        ).rowcount
        if inserted:
            return True
        updated = conn.execute(
            """UPDATE price_observations SET
                   last_seen_at = MAX(last_seen_at, ?),
                   seen_count = seen_count + (last_run_id < ?),
                   last_run_id = MAX(last_run_id, ?)
               WHERE dedup_key = ? AND origin_airport IS ? AND destination_airport IS ?
                 AND transfers IS ? AND return_transfers IS ? AND upper(currency) = ? AND price = ?""",
            (seen, run_id, run_id, key, *identity))
        if updated.rowcount:
            return False
        if not attempt:
            key += "#trip-" + json.dumps(identity, separators=(",", ":"))
    raise ValueError("Inconsistent offer identity for the same qualified observation key")


def _row_to_observation(row: sqlite3.Row) -> Observation:
    return Observation(
        id=row["id"], run_id=row["run_id"], source=row["source"],
        origin=row["origin"], destination=row["destination"],
        origin_airport=row["origin_airport"], destination_airport=row["destination_airport"],
        departure_date=date.fromisoformat(row["departure_date"]),
        return_date=date.fromisoformat(row["return_date"]),
        price=float(row["price"]), currency=row["currency"], airline=row["airline"],
        flight_number=row["flight_number"], transfers=row["transfers"],
        return_transfers=row["return_transfers"], deep_link=row["deep_link"],
        fetched_at=datetime.fromisoformat(row["fetched_at"]),
        found_date=date.fromisoformat(row["found_date"]) if row["found_date"] else None,
        departure_at=row["departure_at"], return_at=row["return_at"],
        last_seen_at=_dt(row["last_seen_at"]), last_run_id=row["last_run_id"],
        seen_count=row["seen_count"],
        with_baggage=None if row["with_baggage"] is None else bool(row["with_baggage"]),
        baggage_code=row["baggage_code"], gate=row["gate"], found_at=_dt(row["found_at"]),
    )


def set_enrichment(conn: sqlite3.Connection, observation_id: int, *, with_baggage: bool | None,
                   baggage_code: str | None, gate: str | None, found_at: datetime | None) -> None:
    """Store what the GraphQL match found for this offer (D43). Never touches the price."""
    conn.execute(
        """UPDATE price_observations SET with_baggage = ?, baggage_code = ?, gate = ?, found_at = ?
           WHERE id = ?""",
        (None if with_baggage is None else int(with_baggage), baggage_code, gate,
         _ts(found_at) if found_at else None, observation_id))
    conn.commit()


def observations_seen_since(conn: sqlite3.Connection, run_id: int) -> list[Observation]:
    """Offers returned by this run or a later one (a live check, say).

    With deduplication an offer is one row whose `last_run_id` moves forward, so "the
    prices of the latest run" are the rows last seen in that run or after it.
    """
    rows = conn.execute(
        "SELECT * FROM price_observations WHERE last_run_id >= ? ORDER BY origin, destination, price",
        (run_id,),
    )
    return [_row_to_observation(r) for r in rows]


def airline_only_routes(conn: sqlite3.Connection, airline: str, cache: str, since: datetime) -> set[str]:
    """Direct source has answered with a fare in the window, cache never did."""
    rows = conn.execute(
        """SELECT origin, destination FROM price_observations WHERE source = ? AND last_seen_at >= ?
             AND last_run_id IN (SELECT id FROM fetch_runs WHERE status IN ('ok', 'partial')
                                 AND finished_at IS NOT NULL)
           EXCEPT
           SELECT origin, destination FROM price_observations WHERE source = ? AND last_seen_at >= ?""",
        (airline, _ts(since), cache, _ts(since)))
    return {f"{origin}-{destination}" for origin, destination in rows}


def route_found_days(conn: sqlite3.Connection, source: str, *, before: date, months: int,
                     days: int) -> dict[str, int]:
    """Distinct dates on which travellers found fares in the regular search window.

    The far pass never rewards itself. Count the day of discovery only once even
    across many offers and polls. Ignore the current partial day and late arrivals
    during a historical replay. This is coverage evidence, never a price baseline.
    """
    rows = conn.execute(
        """SELECT origin, destination, count(DISTINCT found_date)
           FROM price_observations
           WHERE source = ? AND currency = 'EUR' COLLATE NOCASE AND price > 0
             AND run_id IN (SELECT id FROM fetch_runs WHERE status IN ('ok', 'partial')
                            AND finished_at IS NOT NULL)
             AND found_date >= ? AND found_date < ? AND fetched_at < ?
             AND departure_date > substr(fetched_at, 1, 10)
             AND departure_date < date(fetched_at, 'start of month', ?)
           GROUP BY origin, destination""",
        (source, (before - timedelta(days=days)).isoformat(), before.isoformat(),
         before.isoformat(), f"+{months} months"))
    return {f"{o}-{d}": count for o, d, count in rows}


def newest_observations(conn: sqlite3.Connection, run_id: int,
                        far: tuple[int, date] | None = None) -> list[Observation]:
    """The newest prices: the offers of run `run_id` or later (`observations_seen_since`) and,
    with `far` = (a daily pass's run id, first day of the far months), the offers departing from
    that day on that the pass or a later run returned. Far months are asked only on the day's
    pass (D42): a run in between keeps showing that pass's prices for them."""
    if far is None:
        return observations_seen_since(conn, run_id)
    rows = conn.execute(
        """SELECT * FROM price_observations
           WHERE last_run_id >= ? OR (last_run_id >= ? AND departure_date >= ?)
           ORDER BY origin, destination, price""",
        (run_id, far[0], far[1].isoformat()),
    )
    return [_row_to_observation(r) for r in rows]


def newest_answers(conn: sqlite3.Connection, source: str, *, since: datetime) -> list[Observation]:
    """The offers of the newest answer `source` gave for each (origin, arrival airport, departure
    month) it was asked since `since` (D69). An airline source asks a few pair-months a run, in
    rotation (D47): a pair-month the latest run did not ask still has the price its last answer
    gave, while an offer an older answer of the same pair-month had and the newest one dropped
    is gone. An answer is the rows one run returned: the pair-month's highest `last_run_id`."""
    rows = conn.execute(
        """SELECT o.* FROM price_observations o
           JOIN (SELECT origin, destination_airport, substr(departure_date, 1, 7) AS month,
                        MAX(last_run_id) AS run
                 FROM price_observations WHERE source = ? AND last_seen_at >= ?
                 GROUP BY origin, destination_airport, month) newest
             ON newest.origin = o.origin AND newest.destination_airport IS o.destination_airport
            AND newest.month = substr(o.departure_date, 1, 7) AND newest.run = o.last_run_id
           WHERE o.source = ? AND o.last_seen_at >= ?
           ORDER BY o.origin, o.destination, o.price""",
        (source, _ts(since), source, _ts(since)),
    )
    return [_row_to_observation(r) for r in rows]


def offers_in_runs(conn: sqlite3.Connection, source: str, run_ids: set[int], *,
                   since: datetime) -> list[Observation]:
    """Last successful cache responses for a small set of failed requests."""
    if not run_ids:
        return []
    placeholders = ",".join("?" for _ in run_ids)
    rows = conn.execute(
        f"""SELECT * FROM price_observations WHERE last_run_id IN ({placeholders})
            AND source = ? AND last_seen_at >= ? ORDER BY origin, destination, price""",
        (*sorted(run_ids), source, _ts(since)))
    return [_row_to_observation(r) for r in rows]


# A repeated quote has two witnessed times on one row. Either end can belong
# to an interrupted run. Read the proven time(s) without rewriting the archive.
_PROVEN_FROM = """ FROM price_observations o
               LEFT JOIN fetch_runs first ON first.id = o.run_id
                 AND first.status IN ('ok', 'partial') AND first.finished_at IS NOT NULL
               LEFT JOIN fetch_runs last ON last.id = o.last_run_id
                 AND last.status IN ('ok', 'partial') AND last.finished_at IS NOT NULL
               WHERE (first.id IS NOT NULL OR last.id IS NOT NULL) """
_EVIDENCE = "SELECT o.*, first.id AS first_ok, last.id AS last_ok" + _PROVEN_FROM


def _evidence(rows: Iterable[sqlite3.Row]) -> Iterator[Observation]:
    for row in rows:
        o = _row_to_observation(row)
        if row["last_ok"] is None:
            o = replace(o, last_run_id=o.run_id, last_seen_at=o.fetched_at, seen_count=1)
        elif row["first_ok"] is None:
            o = replace(o, run_id=o.last_run_id, fetched_at=o.last_seen_at, seen_count=1)
        yield o


def confirmed_history(conn: sqlite3.Connection) -> Iterator[Observation]:
    """Whole history for the offline replay, with the same evidence as the detector."""
    return _evidence(conn.execute(_EVIDENCE + "ORDER BY o.run_id, o.id"))


def route_history(conn: sqlite3.Connection, origin: str, destination: str, *,
                  since: datetime, exclude_run_id: int | None) -> list[Observation]:
    rows = conn.execute(
        _EVIDENCE + """AND o.origin = ? AND o.destination = ? AND o.last_seen_at >= ?
                       AND COALESCE(first.id, last.id) IS NOT ? ORDER BY o.fetched_at""",
        (origin, destination, _ts(since), exclude_run_id),
    )
    return [o for o in _evidence(rows) if o.fetched_at >= since]


def earlier_confirmations(conn: sqlite3.Connection, origin: str, destination: str, *,
                          before: datetime, seen_since: datetime) -> list[Observation]:
    """Observations outside route_history that have a recent, recorded confirmation."""
    rows = conn.execute(
        _EVIDENCE + """AND o.origin = ? AND o.destination = ? AND o.fetched_at < ?
                       AND o.last_seen_at >= ? AND first.id IS NOT NULL AND last.id IS NOT NULL""",
        (origin, destination, _ts(before), _ts(seen_since)),
    )
    return list(_evidence(rows))


def thin_airline_history(conn: sqlite3.Connection, source: str, *, before: datetime) -> int:
    """Keep one row per trip and found day, the cheapest, among `source`'s offers last seen before
    `before` (D81): the detector's typical low reads each day's cheapest price, so the dearer
    prices the same trip had that day add only size to a database every run downloads. Rows a
    deal or a partner link points to stay. The payloads stay in the run archive. Returns how
    many rows left."""
    gone = conn.execute(
        """DELETE FROM price_observations WHERE id IN (
               SELECT id FROM (
                   SELECT o.id, ROW_NUMBER() OVER (
                       PARTITION BY o.origin, o.destination, o.destination_airport, o.departure_date,
                                    o.return_date, o.found_date ORDER BY o.price, o.id) AS place"""
                    + _PROVEN_FROM + """AND o.source = ? AND o.last_seen_at < ?)
               WHERE place > 1)
           AND id NOT IN (SELECT observation_id FROM deals)
           AND id NOT IN (SELECT baseline_lowest_obs_id FROM deals
                          WHERE baseline_lowest_obs_id IS NOT NULL)
           AND id NOT IN (SELECT baseline_highest_obs_id FROM deals
                          WHERE baseline_highest_obs_id IS NOT NULL)
           AND id NOT IN (SELECT rendered_observation_id FROM deals
                          WHERE rendered_observation_id IS NOT NULL)
           AND id NOT IN (SELECT checked_observation_id FROM deals
                          WHERE checked_observation_id IS NOT NULL)
           AND id NOT IN (SELECT json_extract(fare.value, '$[1]')
                          FROM posting_queue, json_each(quoted_fares) AS fare
                          WHERE quoted_fares IS NOT NULL AND json_type(fare.value, '$[1]') = 'integer')
           AND id NOT IN (SELECT observation_id FROM partner_links)""",
        (source, _ts(before))).rowcount
    conn.commit()
    return gone


def airline_airport_counts(conn: sqlite3.Connection, airline: str, *,
                           since: datetime) -> list[tuple[str, str, str, int]]:
    """(origin, destination city, destination airport, offers) of the airline's offers fetched
    since `since`, any source: the airport pairs an airline source asks for (D47)."""
    rows = conn.execute(
        """SELECT origin, destination, destination_airport, COUNT(*) AS n""" + _PROVEN_FROM +
        """AND airline = ? AND fetched_at >= ? AND destination_airport IS NOT NULL
             AND transfers = 0 AND return_transfers = 0
           GROUP BY origin, destination, destination_airport ORDER BY n DESC""",
        (airline, _ts(since)))
    return [(r["origin"], r["destination"], r["destination_airport"], r["n"]) for r in rows]


def trip_observations_by_source(conn: sqlite3.Connection,
                                o: Observation) -> dict[tuple[str, str | None], Observation]:
    """The newest stored observation of `o`'s trip (route and dates) per (source, seller):
    the comparison next to a promotion (D47; a probe source lists several sellers, D48)."""
    rows = conn.execute(
        _EVIDENCE + """AND o.origin = ? AND o.destination = ?
                       AND o.departure_date = ? AND o.return_date = ?
                       ORDER BY o.source, CASE WHEN last.id IS NULL THEN o.fetched_at
                                               ELSE o.last_seen_at END DESC, o.id DESC""",
        (o.origin, o.destination, o.departure_date.isoformat(), o.return_date.isoformat()))
    out: dict[tuple[str, str | None], Observation] = {}
    for quote in _evidence(rows):
        out.setdefault((quote.source, quote.gate), quote)
    return out


def trip_observations(conn: sqlite3.Connection, o: Observation,
                      sources: frozenset[str] | set[str]) -> list[Observation]:
    """Every stored row of `o`'s trip (route and dates, `trip_observations_by_source`'s match)
    from `sources`, oldest first: all of them, not the newest per seller (D65's probe rule)."""
    if not sources:
        return []
    rows = conn.execute(
        _EVIDENCE + f"""AND o.origin = ? AND o.destination = ?
                        AND o.departure_date = ? AND o.return_date = ?
                        AND o.source IN ({','.join('?' * len(sources))}) ORDER BY o.id""",
        (o.origin, o.destination, o.departure_date.isoformat(), o.return_date.isoformat(),
         *sorted(sources)))
    return list(_evidence(rows))


def deal_observation_ids(conn: sqlite3.Connection) -> set[int]:
    """Observations that already became a deal (any status): never flagged twice."""
    return {r[0] for r in conn.execute("SELECT observation_id FROM deals")}


def confirmation_deadlines(conn: sqlite3.Connection, since: datetime) -> dict[int, datetime]:
    """Unpublished offers withdrawn only because a fresh answer was missing."""
    rows = conn.execute(
        """SELECT observation_id, expired_at FROM deals
           WHERE detected_at >= ? AND status = 'expired' AND confirmation_missing = 1
                 AND expired_at IS NOT NULL AND published_at IS NULL""", (_ts(since),))
    return {r[0]: datetime.fromisoformat(r[1]) for r in rows}


def missing_cache_fares(conn: sqlite3.Connection, source: str, since: datetime) -> dict[int, datetime]:
    """Unpublished fares absent in a successful recheck. An actual rise or an
    old quote has a last_seen_price. Rules, probe verdicts and timeouts are separate."""
    rows = conn.execute(
        """SELECT d.observation_id, d.expired_at FROM deals d
           JOIN price_observations o ON o.id = d.observation_id
           WHERE o.source = ? AND d.detected_at >= ? AND d.status = 'expired'
                 AND d.expired_kind = 'gone' AND d.last_seen_price IS NULL
                 AND d.last_checked_at = d.expired_at AND d.published_at IS NULL""",
        (source, _ts(since)))
    return {r[0]: datetime.fromisoformat(r[1]) for r in rows}


def observation_counts(conn: sqlite3.Connection) -> dict[str, int]:
    """Stored offers per route key ('LIS-LON')."""
    rows = conn.execute("SELECT origin, destination, COUNT(*) AS n FROM price_observations "
                        "GROUP BY origin, destination")
    return {f"{r['origin']}-{r['destination']}": r["n"] for r in rows}


def trip_observation_at(conn: sqlite3.Connection, o: Observation, price: float, *,
                        checked_id: int | None = None, at: datetime | None = None) -> Observation | None:
    """Resolve the actual recheck row. Older records can use only evidence already
    collected at verification, never a later trip, a probe or another source."""
    # A recorded id is a primary-key lookup even on routes with years of quotes.
    # Legacy rows can only use observations already fetched at the time.
    if checked_id is not None:
        evidence, values = "AND o.id = ?", (checked_id,)
    elif at is not None:
        evidence = "AND CASE WHEN first.id IS NULL THEN o.last_seen_at ELSE o.fetched_at END <= ?"
        values = (_ts(at),)
    else:
        evidence, values = "", ()
    rows = conn.execute(
        _EVIDENCE + f"""AND o.origin = ? AND o.destination = ?
           AND o.departure_date = ? AND o.return_date = ? AND o.price = ? AND o.source = ? AND o.currency = ?
           {evidence}
           AND (? IS NULL OR origin_airport = ?)
           AND (? IS NULL OR destination_airport = ?) AND (? IS NULL OR airline = ?)
           AND (? IS NULL OR transfers = ?) AND (? IS NULL OR return_transfers = ?)
           AND (? IS NOT 1 OR with_baggage IS NOT 0)      -- as recheck.recheck: only a lost bag
           ORDER BY CASE WHEN last.id IS NULL THEN o.fetched_at ELSE o.last_seen_at END DESC, o.id DESC LIMIT 1""",
        (o.origin, o.destination, o.departure_date.isoformat(), o.return_date.isoformat(),
         price, o.source, o.currency, *values,
         o.origin_airport, o.origin_airport, o.destination_airport, o.destination_airport,
         o.airline, o.airline, o.transfers, o.transfers, o.return_transfers, o.return_transfers,
         o.with_baggage))
    return next(_evidence(rows), None)


def get_observation(conn: sqlite3.Connection, observation_id: int) -> Observation:
    row = conn.execute("SELECT * FROM price_observations WHERE id = ?", (observation_id,)).fetchone()
    if row is None:
        raise KeyError(f"Observation {observation_id} not found")
    return _row_to_observation(row)


# --- deals --------------------------------------------------------------------

def recently_flagged_offers(conn: sqlite3.Connection, origin: str, destination: str,
                            since: datetime) -> list[Observation]:
    """The offers behind the route's deals detected since `since`, whatever their status: an
    expired deal counts too (D53), so a bouncing fare is flagged again only when clearly cheaper
    (`detector._already_flagged`)."""
    rows = conn.execute(
        """SELECT o.* FROM deals d JOIN price_observations o ON o.id = d.observation_id
           WHERE o.origin = ? AND o.destination = ? AND d.detected_at >= ?""",
        (origin, destination, _ts(since)),
    )
    return [_row_to_observation(r) for r in rows]


def insert_deal(conn: sqlite3.Connection, *, observation_id: int, rule: str,
                baseline_median: float | None, sample_size: int, discount_pct: float | None,
                threshold: float, baseline_span_days: int | None = None,
                baseline_lowest_obs_id: int | None = None,
                baseline_highest_obs_id: int | None = None, confidence: str | None = None,
                new_low: bool | None = None, promotion_id: int | None = None) -> int:
    cur = conn.execute(
        """INSERT INTO deals (observation_id, rule, baseline_median, sample_size,
                              discount_pct, threshold, detected_at, baseline_span_days,
                              baseline_lowest_obs_id, baseline_highest_obs_id, confidence,
                              new_low, promotion_id)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (observation_id, rule, baseline_median, sample_size, discount_pct, threshold,
         _ts(utcnow()), baseline_span_days, baseline_lowest_obs_id, baseline_highest_obs_id,
         confidence, None if new_low is None else int(new_low), promotion_id),
    )
    conn.commit()
    return cur.lastrowid


# --- promotions (D53) -------------------------------------------------------------------

def _row_to_promotion(row: sqlite3.Row) -> Promotion:
    return Promotion(id=row["id"], origin=row["origin"], destination=row["destination"],
                     opened_at=_dt(row["opened_at"]), closed_at=_dt(row["closed_at"]),
                     closed_reason=row["closed_reason"])


def insert_promotion(conn: sqlite3.Connection, origin: str, destination: str,
                     opened_at: datetime) -> int:
    cur = conn.execute("INSERT INTO promotions (origin, destination, opened_at) VALUES (?, ?, ?)",
                       (origin, destination, _ts(opened_at)))
    conn.commit()
    return cur.lastrowid


def get_promotion(conn: sqlite3.Connection, promotion_id: int) -> Promotion:
    row = conn.execute("SELECT * FROM promotions WHERE id = ?", (promotion_id,)).fetchone()
    if row is None:
        raise KeyError(promotion_id)
    return _row_to_promotion(row)


def open_promotion(conn: sqlite3.Connection, origin: str, destination: str) -> Promotion | None:
    """The route's one open promotion (closed_at NULL), or None."""
    row = conn.execute("SELECT * FROM promotions WHERE origin = ? AND destination = ? "
                       "AND closed_at IS NULL ORDER BY id DESC LIMIT 1",
                       (origin, destination)).fetchone()
    return None if row is None else _row_to_promotion(row)


def open_promotions(conn: sqlite3.Connection) -> list[Promotion]:
    return [_row_to_promotion(r) for r in
            conn.execute("SELECT * FROM promotions WHERE closed_at IS NULL ORDER BY id")]


def _deal_pairs(conn: sqlite3.Connection, where: str,
                params: tuple | list) -> list[tuple[Deal, Observation]]:
    """`SELECT * FROM deals <where>`, each deal with its observation."""
    rows = conn.execute(f"SELECT * FROM deals {where}", params).fetchall()
    return [(_row_to_deal(r), get_observation(conn, r["observation_id"])) for r in rows]


def promotion_deals(conn: sqlite3.Connection, promotion_id: int) -> list[tuple[Deal, Observation]]:
    """Every deal (date) of the promotion, oldest first."""
    return _deal_pairs(conn, "WHERE promotion_id = ? ORDER BY id", (promotion_id,))


def close_promotion(conn: sqlite3.Connection, promotion_id: int, *, at: datetime,
                    reason: str) -> None:
    conn.execute("UPDATE promotions SET closed_at = ?, closed_reason = ? "
                 "WHERE id = ? AND closed_at IS NULL", (_ts(at), reason, promotion_id))
    conn.commit()


def set_deal_promotion(conn: sqlite3.Connection, deal_id: int, promotion_id: int) -> None:
    conn.execute("UPDATE deals SET promotion_id = ? WHERE id = ?", (promotion_id, deal_id))
    conn.commit()


def _row_to_deal(row: sqlite3.Row) -> Deal:
    return Deal(
        id=row["id"], observation_id=row["observation_id"], rule=row["rule"],
        baseline_median=None if row["baseline_median"] is None else float(row["baseline_median"]),
        sample_size=row["sample_size"],
        discount_pct=None if row["discount_pct"] is None else float(row["discount_pct"]),
        threshold=float(row["threshold"]),
        detected_at=datetime.fromisoformat(row["detected_at"]), status=row["status"],
        affiliate_url=row["affiliate_url"], affiliate_error=row["affiliate_error"],
        last_checked_at=(datetime.fromisoformat(row["last_checked_at"])
                         if row["last_checked_at"] else None),
        last_seen_price=None if row["last_seen_price"] is None else float(row["last_seen_price"]),
        expired_reason=row["expired_reason"],
        output_path=row["output_path"],
        reviewed_at=_dt(row["reviewed_at"]), review_note=row["review_note"],
        published_at=_dt(row["published_at"]), post_url=row["post_url"],
        baseline_span_days=row["baseline_span_days"],
        baseline_lowest_obs_id=row["baseline_lowest_obs_id"],
        baseline_highest_obs_id=row["baseline_highest_obs_id"],
        confidence=row["confidence"],
        new_low=None if row["new_low"] is None else bool(row["new_low"]),
        partner_discount_pct=(None if row["partner_discount_pct"] is None
                              else float(row["partner_discount_pct"])),
        partner_offer_at=_dt(row["partner_offer_at"]),
        promotion_id=row["promotion_id"],
        expired_at=_dt(row["expired_at"]), expired_kind=row["expired_kind"],
        rendered_observation_id=row["rendered_observation_id"],
        checked_observation_id=row["checked_observation_id"],
    )


def set_partner_offer(conn: sqlite3.Connection, deal_id: int, discount_pct: float | None,
                      at: datetime | None) -> None:
    """D46: the Aviasales special-offer discount seen for this deal's trip (None: not listed
    now). Only these two columns change; a price is never touched."""
    conn.execute("UPDATE deals SET partner_discount_pct = ?, partner_offer_at = ? WHERE id = ?",
                 (discount_pct, _ts(at) if at else None, deal_id))
    conn.commit()


def _dt(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def deals_with_status(conn: sqlite3.Connection, *statuses: str) -> list[tuple[Deal, Observation]]:
    return _deal_pairs(conn, f"WHERE status IN ({','.join('?' * len(statuses))}) ORDER BY id DESC",
                       statuses)


def deals_detected_since(conn: sqlite3.Connection,
                         since: datetime) -> list[tuple[Deal, Observation]]:
    """Every deal detected at or after `since`, oldest first (the survival report, D56)."""
    return _deal_pairs(conn, "WHERE detected_at >= ? ORDER BY id", (_ts(since),))


def month_observations(conn: sqlite3.Connection, o: Observation, *, seen_since: datetime,
                       until: datetime) -> list[Observation]:
    """`o`'s route, source and departure month, first seen by `until` and last seen at or after
    `seen_since`: the dates around a deal at its detection (`outcomes.breadth`, D56)."""
    first = o.departure_date.replace(day=1)
    rows = conn.execute(
        _EVIDENCE + """AND o.origin = ? AND o.destination = ? AND o.source = ? AND o.departure_date >= ?
                       AND o.departure_date < ? AND o.fetched_at <= ? AND o.last_seen_at >= ?""",
        (o.origin, o.destination, o.source, first.isoformat(),
         (first + timedelta(days=32)).replace(day=1).isoformat(), _ts(until), _ts(seen_since)))
    return [q for q in _evidence(rows) if q.fetched_at <= until and q.last_seen_at >= seen_since]


def deal_states(conn: sqlite3.Connection) -> list[tuple[int, str, bool]]:
    """(id, status, has a tracked link) for every deal: what the fast/full decision watches."""
    rows = conn.execute("SELECT id, status, affiliate_url IS NOT NULL AS linked FROM deals "
                        "ORDER BY id").fetchall()
    return [(r["id"], r["status"], bool(r["linked"])) for r in rows]


def fixture_mark_live(conn: sqlite3.Connection, deal_id: int) -> None:
    """Fixture generation only, on an in-memory copy (D27): the deal as if approved when it
    was detected. Real review decisions go through `settle_review_event` (D26)."""
    conn.execute("""UPDATE deals SET status = 'approved', reviewed_at = detected_at,
                    expired_reason = NULL WHERE id = ?""", (deal_id,))
    conn.commit()


def fixture_mark_reviewed(conn: sqlite3.Connection, deal_id: int) -> None:
    """Fixture generation only, on an in-memory copy (D27): an expired deal as if a human had
    approved it before it expired."""
    conn.execute("UPDATE deals SET reviewed_at = detected_at WHERE id = ?", (deal_id,))
    conn.commit()


def deals_with_output(conn: sqlite3.Connection) -> list[Deal]:
    rows = conn.execute("SELECT * FROM deals WHERE output_path IS NOT NULL ORDER BY id").fetchall()
    return [_row_to_deal(r) for r in rows]


def set_deal_output_path(conn: sqlite3.Connection, deal_id: int, path: str,
                         observation_id: int | None = None) -> None:
    """Where the deal's slides are and which observation's price they show (D66)."""
    conn.execute("UPDATE deals SET output_path = ?, rendered_observation_id = ? WHERE id = ?",
                 (path, observation_id, deal_id))
    conn.commit()


def _review_update(conn: sqlite3.Connection, deal_id: int, status: str, *, note: str | None,
                   post_url: str | None, at: datetime) -> None:
    if status == "published":
        conn.execute("UPDATE deals SET status = 'published', published_at = ?, post_url = ? "
                     "WHERE id = ?", (_ts(at), post_url, deal_id))
    else:
        conn.execute("UPDATE deals SET status = ?, reviewed_at = ?, review_note = ? WHERE id = ?",
                     (status, _ts(at), note, deal_id))


def record_review(conn: sqlite3.Connection, deal_id: int, *, status: str,
                  note: str | None) -> None:
    """Test setup only: the pipeline changes review statuses through `settle_review_event`."""
    _review_update(conn, deal_id, status, note=note, post_url=None, at=utcnow())
    conn.commit()


REVIEW_EVENT_KEY = "review_event:"   # meta key prefix: outcome of each applied review event (D26)


def settle_review_event(conn: sqlite3.Connection, event_id: str, outcome: dict, *,
                        deal_id: int | None = None, status: str | None = None,
                        note: str | None = None, post_url: str | None = None,
                        at: datetime | None = None,
                        posts: list[tuple[str, datetime]] = (),
                        checked_at: datetime | None = None) -> None:
    """Record a review event's outcome and, when it was applied, the deal's new status, in one
    transaction: the database alone tells whether an event was already applied. `posts`:
    (channel, due_at) rows an applied approval queues (D32), written in the same transaction
    with the approval's live-check time `checked_at`."""
    with conn:
        if status is not None:
            _review_update(conn, deal_id, status, note=note, post_url=post_url, at=at or utcnow())
            conn.executemany(
                """INSERT INTO posting_queue (deal_id, channel, due_at, created_at, event_id,
                                             checked_at, promotion_id)
                   VALUES (?, ?, ?, ?, ?, ?, (SELECT promotion_id FROM deals WHERE id = ?))
                   ON CONFLICT (deal_id, channel) DO NOTHING""",
                [(deal_id, channel, _ts(due), _ts(utcnow()), event_id,
                  _ts(checked_at) if checked_at else None, deal_id)
                 for channel, due in posts])
        conn.execute("INSERT INTO meta (key, value) VALUES (?, ?) ON CONFLICT (key) DO NOTHING",
                     (REVIEW_EVENT_KEY + event_id, json.dumps(outcome, ensure_ascii=False)))


def review_event_outcome(conn: sqlite3.Connection, event_id: str) -> dict | None:
    value = get_meta(conn, REVIEW_EVENT_KEY + event_id)
    return json.loads(value) if value else None


def review_event_outcomes(conn: sqlite3.Connection) -> list[dict]:
    """Every recorded outcome, newest first."""
    rows = conn.execute("SELECT value FROM meta WHERE key LIKE ?", (REVIEW_EVENT_KEY + "%",))
    return sorted((json.loads(r["value"]) for r in rows), key=lambda o: o["settled_at"],
                  reverse=True)


def get_deal(conn: sqlite3.Connection, deal_id: int) -> tuple[Deal, Observation]:
    row = conn.execute("SELECT * FROM deals WHERE id = ?", (deal_id,)).fetchone()
    if row is None:
        raise KeyError(f"Deal {deal_id} not found")
    return _row_to_deal(row), get_observation(conn, row["observation_id"])


def set_deal_affiliate(conn: sqlite3.Connection, deal_id: int, url: str | None,
                       error: str | None) -> None:
    conn.execute("UPDATE deals SET affiliate_url = ?, affiliate_error = ? WHERE id = ?",
                 (url, error, deal_id))
    conn.commit()


OPEN_STATUSES = ("new", "rendered", "approved")
RECHECKABLE_STATUSES = (*OPEN_STATUSES, "published")
AWAITING_REVIEW = ("new", "rendered")     # open, and no human has approved them yet


def open_deals(conn: sqlite3.Connection) -> list[tuple[Deal, Observation]]:
    """Deals that could still be published, so they must be rechecked."""
    return _deal_pairs(conn, f"WHERE status IN ({','.join('?' * len(OPEN_STATUSES))}) ORDER BY id",
                       OPEN_STATUSES)


def recheckable_deals(conn: sqlite3.Connection) -> list[tuple[Deal, Observation]]:
    """Include already posted deals while the site can still advertise them."""
    return list(reversed(deals_with_status(conn, *RECHECKABLE_STATUSES)))


def record_recheck(conn: sqlite3.Connection, deal_id: int, *, valid: bool,
                   latest_price: float | None, reason: str, kind: str | None = None,
                   at: datetime | None = None, checked_observation_id: int | None = None) -> None:
    """An invalid verdict expires the deal at `at` with its `kind` (`Recheck.kind`, #77)."""
    at_ts = _ts(at or utcnow())
    conn.execute(
        """UPDATE deals SET last_checked_at = ?, last_seen_price = ?, checked_observation_id = ?,
               status = CASE WHEN ? THEN status ELSE 'expired' END,
               expired_reason = CASE WHEN ? THEN NULL ELSE ? END,
               expired_at = CASE WHEN ? THEN NULL ELSE ? END,
               expired_kind = CASE WHEN ? THEN NULL ELSE ? END
           WHERE id = ?""",
        (at_ts, latest_price, checked_observation_id, valid, valid, reason, valid, at_ts, valid,
         kind, deal_id))
    conn.commit()


def expire_deal(conn: sqlite3.Connection, deal_id: int, reason: str, *, kind: str,
                at: datetime | None = None, confirmation_missing: bool = False,
                statuses: tuple[str, ...] = AWAITING_REVIEW) -> None:
    """A pipeline-owned expiry outside the recheck: by default a deal awaiting review that is no
    longer a promotion against its month's current typical low (D40); `statuses=OPEN_STATUSES`
    reaches approved deals too (D65's probe rule). The last recheck's time and price stay, the
    expiry gets its own time and kind (#77), one of `outcomes.EXPIRY_KINDS`."""
    from escapadinha.outcomes import EXPIRY_KINDS
    if kind not in EXPIRY_KINDS:
        raise ValueError(f"unknown expiry kind {kind!r} (one of {', '.join(EXPIRY_KINDS)})")
    with conn:
        updated = conn.execute(
            f"""UPDATE deals SET status = 'expired', expired_reason = ?, expired_at = ?,
                       expired_kind = ?, confirmation_missing = ?
                WHERE id = ? AND status IN ({','.join('?' * len(statuses))})""",
            (reason, _ts(at or utcnow()), kind, confirmation_missing, deal_id, *statuses))
        if updated.rowcount and confirmation_missing:
            # A fresh reply can have exactly the same dedup key, even within
            # one day. Keep the old evidence and deal immutable. Only a *new*
            # insertion can now supply a distinct candidate for this trip.
            conn.execute(
                """UPDATE price_observations SET dedup_key = dedup_key || '#expired-' || id
                   WHERE id = (SELECT observation_id FROM deals
                               WHERE id = ? AND published_at IS NULL)""", (deal_id,))


def set_deal_status(conn: sqlite3.Connection, deal_id: int, status: str) -> None:
    conn.execute("UPDATE deals SET status = ? WHERE id = ?", (status, deal_id))
    conn.commit()


# --- posting queue (D32) -------------------------------------------------------------

def _row_to_post(row: sqlite3.Row) -> Post:
    return Post(
        id=row["id"], deal_id=row["deal_id"], channel=row["channel"],
        due_at=datetime.fromisoformat(row["due_at"]), status=row["status"],
        created_at=datetime.fromisoformat(row["created_at"]), event_id=row["event_id"],
        checked_at=_dt(row["checked_at"]), attempts=row["attempts"], last_error=row["last_error"],
        publisher=row["publisher"], result_url=row["result_url"], reason=row["reason"],
        settled_at=_dt(row["settled_at"]), container_id=row["container_id"],
        media_id=row["media_id"], story_status=row["story_status"],
        story_container_id=row["story_container_id"], story_media_id=row["story_media_id"],
        story_attempts=row["story_attempts"], story_note=row["story_note"],
        caption=row["caption"], message_id=row["message_id"],
        promotion_id=row["promotion_id"],
        quoted_fares=tuple((d, o) for d, o in json.loads(row["quoted_fares"] or "[]")))


def posts(conn: sqlite3.Connection, *statuses: str) -> list[Post]:
    """Queue rows (all, or with these statuses), by due time."""
    where = f"WHERE status IN ({','.join('?' * len(statuses))})" if statuses else ""
    rows = conn.execute(f"SELECT * FROM posting_queue {where} ORDER BY due_at, id", statuses)
    return [_row_to_post(r) for r in rows]


def get_post(conn: sqlite3.Connection, post_id: int) -> Post:
    return _row_to_post(conn.execute("SELECT * FROM posting_queue WHERE id = ?",
                                     (post_id,)).fetchone())


def promotion_posts(conn: sqlite3.Connection, promotion_id: int) -> list[Post]:
    """The posts of a promotion (D53), any status."""
    rows = conn.execute("SELECT * FROM posting_queue WHERE promotion_id = ? ORDER BY id",
                        (promotion_id,))
    return [_row_to_post(r) for r in rows]


def post_due_times(conn: sqlite3.Connection, channel: str) -> list[datetime]:
    """Due times held on `channel`: queued and published posts (a cancelled one frees its slot)."""
    rows = conn.execute("SELECT due_at FROM posting_queue WHERE channel = ? "
                        "AND status IN ('queued', 'published')", (channel,))
    return [datetime.fromisoformat(r["due_at"]) for r in rows]


def settle_post(conn: sqlite3.Connection, post_id: int, status: str, *, at: datetime,
                publisher: str | None = None, result_url: str | None = None,
                reason: str | None = None) -> None:
    """A queued post published or cancelled (final)."""
    conn.execute("""UPDATE posting_queue SET status = ?, settled_at = ?, publisher = ?,
                    result_url = ?, reason = ? WHERE id = ? AND status = 'queued'""",
                 (status, _ts(at), publisher, result_url, reason, post_id))
    conn.commit()


def deal_posts(conn: sqlite3.Connection, deal_id: int) -> list[Post]:
    """A promotion's queue rows, one per channel."""
    rows = conn.execute("SELECT * FROM posting_queue WHERE deal_id = ? ORDER BY due_at, id",
                        (deal_id,))
    return [_row_to_post(r) for r in rows]


def requeue_post(conn: sqlite3.Connection, post_id: int, *, why: str) -> None:
    """A cancelled post queued again (Miguel's `queue retry`, D38): as if new, attempts reset,
    `why` in last_error; its due time stays, so it is due at once."""
    conn.execute("""UPDATE posting_queue SET status = 'queued', settled_at = NULL,
                    publisher = NULL, result_url = NULL, reason = NULL, attempts = 0,
                    last_error = ?, message_id = NULL WHERE id = ? AND status = 'cancelled'""",
                 (why, post_id))
    conn.commit()


def post_waits(conn: sqlite3.Connection, post_id: int, why: str, *, failed: bool) -> int:
    """A queued post stays queued: `why` it waits; a publisher error (`failed`) also counts an
    attempt. Returns the attempts so far."""
    conn.execute("UPDATE posting_queue SET last_error = ?, attempts = attempts + ? WHERE id = ?",
                 (why, int(failed), post_id))
    conn.commit()
    return conn.execute("SELECT attempts FROM posting_queue WHERE id = ?",
                        (post_id,)).fetchone()["attempts"]


# What a publisher records while it works (Instagram D36, Telegram D38): set as soon as known
# and committed at once, so a retry after a crash or a timeout resumes instead of posting twice.
POST_PROGRESS = ("container_id", "media_id", "story_status", "story_container_id",
                 "story_media_id", "story_note", "caption", "message_id", "quoted_fares")


def save_post_progress(conn: sqlite3.Connection, post_id: int,
                       **fields: str | tuple[tuple[int, int], ...] | None) -> None:
    unknown = set(fields) - set(POST_PROGRESS)
    if unknown:
        raise ValueError(f"not a progress column: {sorted(unknown)}")
    if fields.get("quoted_fares") is not None:
        fields["quoted_fares"] = json.dumps(fields["quoted_fares"], separators=(",", ":"))
    if fields:
        sets = ", ".join(f"{name} = ?" for name in fields)
        conn.execute(f"UPDATE posting_queue SET {sets} WHERE id = ?", (*fields.values(), post_id))
        conn.commit()


def story_fails(conn: sqlite3.Connection, post_id: int, why: str) -> int:
    """A story error: one more story attempt, `why` kept. Returns the story attempts so far."""
    conn.execute("UPDATE posting_queue SET story_note = ?, story_attempts = story_attempts + 1 "
                 "WHERE id = ?", (why, post_id))
    conn.commit()
    return conn.execute("SELECT story_attempts FROM posting_queue WHERE id = ?",
                        (post_id,)).fetchone()["story_attempts"]


# --- photos -------------------------------------------------------------------

def get_photo(conn: sqlite3.Connection, destination: str) -> Photo | None:
    row = conn.execute("SELECT * FROM photos WHERE destination = ?", (destination,)).fetchone()
    if row is None:
        return None
    return Photo(**{k: row[k] for k in row.keys() if k != "fetched_at"},
                 fetched_at=datetime.fromisoformat(row["fetched_at"]))


def upsert_photo(conn: sqlite3.Connection, photo: Photo) -> None:
    conn.execute(
        """INSERT INTO photos (destination, file_path, source, source_url, photographer,
                               photographer_url, license, fetched_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(destination) DO UPDATE SET
               file_path = excluded.file_path, source = excluded.source,
               source_url = excluded.source_url, photographer = excluded.photographer,
               photographer_url = excluded.photographer_url, license = excluded.license,
               fetched_at = excluded.fetched_at""",
        (photo.destination, photo.file_path, photo.source, photo.source_url, photo.photographer,
         photo.photographer_url, photo.license, _ts(photo.fetched_at)),
    )
    conn.commit()


def delete_photo(conn: sqlite3.Connection, destination: str) -> None:
    conn.execute("DELETE FROM photos WHERE destination = ?", (destination,))
    conn.commit()


# --- routes -------------------------------------------------------------------

ROUTE_OVERRIDES = ("direct_only", "min_nights", "max_nights", "max_transfers", "price_cap_eur")


def route_rows(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    """All routes in the order they were added."""
    return conn.execute("SELECT * FROM routes ORDER BY rowid").fetchall()


def insert_route(conn: sqlite3.Connection, *, origin: str, destination: str, city_pt: str,
                 kind: str, discovered_at: datetime, city_en: str | None = None,
                 destination_airports: str | None = None) -> bool:
    """Add a route unless it exists. Backfills last_observed_at from stored prices."""
    cur = conn.execute(
        """INSERT INTO routes (origin, destination, city_pt, city_en, kind, destination_airports,
                               discovered_at, last_observed_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, (SELECT MAX(last_seen_at) FROM price_observations
                                         WHERE origin = ? AND destination = ?))
           ON CONFLICT (origin, destination) DO NOTHING""",
        (origin, destination, city_pt, city_en, kind, destination_airports, _ts(discovered_at),
         origin, destination))
    conn.commit()
    return cur.rowcount == 1


def set_route_catalogue(conn: sqlite3.Connection, origin: str, destination: str, *,
                        city_en: str | None, destination_airports: str | None) -> None:
    """Refresh what discovery knows about a stored route (never its name, kind or rules)."""
    conn.execute(
        """UPDATE routes SET city_en = COALESCE(?, city_en),
                             destination_airports = COALESCE(?, destination_airports)
           WHERE origin = ? AND destination = ?""",
        (city_en, destination_airports, origin, destination))
    conn.commit()


def set_route_status(conn: sqlite3.Connection, keys: list[tuple[str, str]], status: str) -> None:
    conn.executemany("UPDATE routes SET status = ? WHERE origin = ? AND destination = ?",
                     [(status, o, d) for o, d in keys])
    conn.commit()


def set_city_name(conn: sqlite3.Connection, destination: str, city_pt: str) -> None:
    conn.execute("UPDATE routes SET city_pt = ? WHERE destination = ?", (city_pt, destination))
    conn.commit()


def set_route_demand(conn: sqlite3.Connection, figures: dict[str, "Demand"]) -> None:
    """Replace every route's demand (D45) with `figures` (route key -> `demand.Demand`): a
    route without one gets NULLs and no months, so a pair the dataset no longer has loses its
    old figure. One transaction."""
    conn.execute("DELETE FROM route_demand")
    conn.execute("UPDATE routes SET demand_pax_month = NULL, demand_period = NULL")
    for row in route_rows(conn):
        figure = figures.get(f"{row['origin']}-{row['destination']}")
        if figure is None:
            continue
        conn.execute("UPDATE routes SET demand_pax_month = ?, demand_period = ? "
                     "WHERE origin = ? AND destination = ?",
                     (figure.pax_month, figure.period, row["origin"], row["destination"]))
        conn.executemany(
            "INSERT INTO route_demand (origin, destination, month, pax) VALUES (?, ?, ?, ?)",
            [(row["origin"], row["destination"], month, pax) for month, pax in figure.months])
    conn.commit()


def route_demand_months(conn: sqlite3.Connection) -> dict[str, list[tuple[str, int]]]:
    """Route key -> [(month, passengers)] ascending, for every route with demand months."""
    out: dict[str, list[tuple[str, int]]] = {}
    for row in conn.execute("SELECT origin, destination, month, pax FROM route_demand "
                            "ORDER BY origin, destination, month"):
        out.setdefault(f"{row['origin']}-{row['destination']}", []).append((row["month"], row["pax"]))
    return out


def set_route_overrides(conn: sqlite3.Connection, origin: str, destination: str,
                        overrides: dict) -> None:
    """Replace the override columns (missing keys become NULL = kind default)."""
    conn.execute(
        f"UPDATE routes SET {', '.join(f'{c} = ?' for c in ROUTE_OVERRIDES)} "
        "WHERE origin = ? AND destination = ?",
        (*(overrides.get(c) for c in ROUTE_OVERRIDES), origin, destination))
    conn.commit()


def touch_routes_observed(conn: sqlite3.Connection, run_id: int) -> None:
    """last_observed_at = newest sighting of a price, for every route that got prices in this run.

    A sighting, not a first sighting: the cache returns the same offers for days, and a route
    whose offers keep coming back is observed (`last_seen_at`, not `fetched_at`; D18).
    """
    conn.execute(
        """UPDATE routes SET last_observed_at = (
               SELECT MAX(last_seen_at) FROM price_observations p
               WHERE p.origin = routes.origin AND p.destination = routes.destination)
           WHERE EXISTS (SELECT 1 FROM price_observations p WHERE p.last_run_id = ?
                         AND p.origin = routes.origin AND p.destination = routes.destination)""",
        (run_id,))
    conn.commit()


# --- meta (pipeline bookkeeping) -------------------------------------------------

def get_meta(conn: sqlite3.Connection, key: str) -> str | None:
    row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else None


def get_meta_json(conn: sqlite3.Connection, key: str) -> dict:
    """A JSON object stored under `key`, {} when there is none."""
    return json.loads(get_meta(conn, key) or "{}")


def set_meta(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute("INSERT INTO meta (key, value) VALUES (?, ?) "
                 "ON CONFLICT (key) DO UPDATE SET value = excluded.value", (key, value))
    conn.commit()


def delete_meta(conn: sqlite3.Connection, key: str) -> None:
    conn.execute("DELETE FROM meta WHERE key = ?", (key,))
    conn.commit()


# --- partner links (low prices on the website) -------------------------------------

def partner_links(conn: sqlite3.Connection, project_id: int,
                  observation_ids: list[int]) -> dict[int, tuple[str | None, str | None]]:
    """observation id -> (partner_url, error) already stored for this Project."""
    out: dict[int, tuple[str | None, str | None]] = {}
    ids = list(dict.fromkeys(observation_ids))
    for start in range(0, len(ids), 500):            # SQLite's bound-parameter limit
        chunk = ids[start:start + 500]
        rows = conn.execute(
            f"""SELECT observation_id, partner_url, error FROM partner_links
                WHERE project_id = ? AND observation_id IN ({','.join('?' * len(chunk))})""",
            (project_id, *chunk))
        out |= {r["observation_id"]: (r["partner_url"], r["error"]) for r in rows}
    return out


def save_partner_links(conn: sqlite3.Connection, project_id: int,
                       links: dict[int, tuple[str | None, str | None]]) -> None:
    """Store each attempt; a later success replaces an earlier failure."""
    now = _ts(utcnow())
    conn.executemany(
        """INSERT INTO partner_links (observation_id, project_id, partner_url, error, created_at)
           VALUES (?, ?, ?, ?, ?)
           ON CONFLICT (observation_id, project_id) DO UPDATE SET
               partner_url = excluded.partner_url, error = excluded.error,
               created_at = excluded.created_at""",
        [(oid, project_id, url, error, now) for oid, (url, error) in links.items()])
    conn.commit()


def prune_partner_links(conn: sqlite3.Connection, before: datetime) -> int:
    """Forget links created before `before`: their offers are long past the freshness window."""
    n = conn.execute("DELETE FROM partner_links WHERE created_at < ?", (_ts(before),)).rowcount
    conn.commit()
    return n


# --- stats --------------------------------------------------------------------

def route_stats(conn: sqlite3.Connection, origin: str, destination: str) -> sqlite3.Row:
    return conn.execute(
        """SELECT COUNT(*) AS n, MIN(price) AS min_price, MAX(price) AS max_price,
                  MIN(fetched_at) AS first_seen, MAX(last_seen_at) AS last_seen,
                  COUNT(DISTINCT run_id) AS runs, SUM(seen_count) AS sightings,
                  MAX(seen_count) AS max_seen
           FROM price_observations WHERE origin = ? AND destination = ?""",
        (origin, destination),
    ).fetchone()


# --- migration 7: deduplicate observations, move raw payloads out --------------------

OBSERVATIONS_V7 = """CREATE TABLE price_observations_v7 (
    id INTEGER PRIMARY KEY, run_id INTEGER NOT NULL REFERENCES fetch_runs(id),
    last_run_id INTEGER NOT NULL REFERENCES fetch_runs(id), source TEXT NOT NULL,
    origin TEXT NOT NULL, destination TEXT NOT NULL, origin_airport TEXT,
    destination_airport TEXT, departure_date TEXT NOT NULL, return_date TEXT NOT NULL,
    nights INTEGER NOT NULL, price NUMERIC NOT NULL CHECK (price > 0), currency TEXT NOT NULL,
    airline TEXT, flight_number TEXT, transfers INTEGER, return_transfers INTEGER,
    deep_link TEXT, fetched_at TEXT NOT NULL, last_seen_at TEXT NOT NULL,
    seen_count INTEGER NOT NULL DEFAULT 1, found_date TEXT, departure_at TEXT, return_at TEXT,
    dedup_key TEXT NOT NULL UNIQUE)"""

_V7_COLUMNS = ("id", "run_id", "last_run_id", "source", "origin", "destination", "origin_airport",
               "destination_airport", "departure_date", "return_date", "nights", "price",
               "currency", "airline", "flight_number", "transfers", "return_transfers",
               "deep_link", "fetched_at", "last_seen_at", "seen_count", "found_date",
               "departure_at", "return_at", "dedup_key")


def _legacy_key(row: sqlite3.Row, raw: dict) -> str:
    return Observation(
        source=row["source"], origin=row["origin"], destination=row["destination"],
        origin_airport=None, destination_airport=None,
        departure_date=date.fromisoformat(row["departure_date"]),
        return_date=date.fromisoformat(row["return_date"]), price=float(row["price"]),
        currency=row["currency"], airline=row["airline"], flight_number=row["flight_number"],
        transfers=None, return_transfers=None, deep_link=None,
        fetched_at=datetime.fromisoformat(row["fetched_at"]),
        found_date=date.fromisoformat(row["found_date"]) if row["found_date"] else None,
        departure_at=raw.get("departure_at"), return_at=raw.get("return_at"),
    ).dedup_key


def _dedupe_observations(conn: sqlite3.Connection) -> None:
    """Collapse identical offers into one row and park every raw payload in `raw_pending`,
    which archive.flush_legacy moves to the object store. A row with a deal keeps its id."""
    conn.commit()
    conn.execute("PRAGMA foreign_keys = OFF")     # the table is rebuilt under deals' feet
    conn.execute(OBSERVATIONS_V7)
    conn.execute("""CREATE TABLE raw_pending (
                        run_id INTEGER NOT NULL, observation_id INTEGER NOT NULL,
                        origin TEXT NOT NULL, destination TEXT NOT NULL, raw_json TEXT NOT NULL)""")
    with_deal = {r[0] for r in conn.execute("SELECT observation_id FROM deals")}
    groups: dict[str, list[tuple[sqlite3.Row, dict]]] = {}
    for row in conn.execute("SELECT * FROM price_observations ORDER BY id"):
        raw = json.loads(row["raw_json"] or "{}")
        groups.setdefault(_legacy_key(row, raw), []).append((row, raw))

    for key, members in groups.items():
        rows = [r for r, _ in members]
        dealt = [r for r in rows if r["id"] in with_deal]
        # Normally one row per offer. Two deals on the same offer (never observed) would
        # both be kept, the second under a suffixed key, so no deal loses its observation.
        keep = [dealt[0] if dealt else rows[0], *dealt[1:]]
        for i, row in enumerate(keep):
            merged = rows if i == 0 else [row]
            new = dict(row)
            new.update(
                run_id=min(r["run_id"] for r in merged),
                last_run_id=max(r["run_id"] for r in merged),
                fetched_at=min(r["fetched_at"] for r in merged),
                last_seen_at=max(r["fetched_at"] for r in merged),
                seen_count=len({r["run_id"] for r in merged}),
                departure_at=members[0][1].get("departure_at"),
                return_at=members[0][1].get("return_at"),
                dedup_key=key if i == 0 else f"{key}#legacy-{row['id']}")
            conn.execute(f"INSERT INTO price_observations_v7 ({', '.join(_V7_COLUMNS)}) "
                         f"VALUES ({', '.join('?' * len(_V7_COLUMNS))})",
                         [new[c] for c in _V7_COLUMNS])
        conn.executemany(
            "INSERT INTO raw_pending VALUES (?, ?, ?, ?, ?)",
            [(r["run_id"], keep[0]["id"], r["origin"], r["destination"], r["raw_json"])
             for r in rows])

    conn.execute("DROP TABLE price_observations")
    conn.execute("ALTER TABLE price_observations_v7 RENAME TO price_observations")
    conn.execute("CREATE INDEX ix_obs_route_time ON price_observations (origin, destination, fetched_at)")
    conn.execute("CREATE INDEX ix_obs_last_run ON price_observations (last_run_id)")
    conn.execute("ALTER TABLE fetch_runs ADD COLUMN n_new INTEGER")
    conn.execute("ALTER TABLE fetch_runs ADD COLUMN archive_key TEXT")
    broken = conn.execute("PRAGMA foreign_key_check").fetchall()
    if broken:
        conn.rollback()
        raise RuntimeError(f"Migration 7 would break references: {[tuple(b) for b in broken][:5]}")
    conn.commit()
    conn.execute("PRAGMA foreign_keys = ON")


MIGRATIONS[7] = [_dedupe_observations]


def _backfill_promotions(conn: sqlite3.Connection) -> None:
    """D53, once: today's deals grouped the way detection groups them from now on. In id order,
    an open deal (new, rendered, approved, published) joins its route's open promotion or opens
    one; an expired deal a human had approved (public: its page exists) gets a closed promotion
    of its own; expired deals nobody approved, and rejected ones, stay ungrouped. Queued posts
    take their deal's promotion."""
    rows = conn.execute(
        """SELECT d.id, d.status, d.detected_at, d.reviewed_at, d.last_checked_at,
                  d.expired_reason, o.origin, o.destination
           FROM deals d JOIN price_observations o ON o.id = d.observation_id
           WHERE d.promotion_id IS NULL ORDER BY d.id""").fetchall()
    open_by_route: dict[tuple[str, str], int] = {}
    for r in rows:
        route = (r["origin"], r["destination"])
        if r["status"] in OPEN_STATUSES or r["status"] == "published":
            pid = open_by_route.get(route)
            if pid is None:
                pid = conn.execute(
                    "INSERT INTO promotions (origin, destination, opened_at) VALUES (?, ?, ?)",
                    (*route, r["detected_at"])).lastrowid
                open_by_route[route] = pid
        elif r["status"] == "expired" and r["reviewed_at"]:
            pid = conn.execute(
                """INSERT INTO promotions (origin, destination, opened_at, closed_at, closed_reason)
                   VALUES (?, ?, ?, ?, ?)""",
                (*route, r["detected_at"], r["last_checked_at"] or r["detected_at"],
                 r["expired_reason"])).lastrowid
        else:
            continue
        conn.execute("UPDATE deals SET promotion_id = ? WHERE id = ?", (pid, r["id"]))
    conn.execute("""UPDATE posting_queue SET promotion_id =
                        (SELECT promotion_id FROM deals WHERE deals.id = posting_queue.deal_id)
                    WHERE promotion_id IS NULL""")


MIGRATIONS[18].append(_backfill_promotions)

# The reasons the expiring code paths wrote up to v18 (`recheck.recheck`,
# `recheck.promotion_expiry`), by kind. Only the v19 backfill reads them: from v19 on the code
# path stores the kind itself.
_V18_REASON_KINDS = (
    ("o preço subiu", "gone"), ("a viagem já não aparece", "gone"),
    ("a fonte já não mostra esta tarifa", "gone"),
    ("o preço foi visto pela última vez", "gone"),
    ("já não é um novo mínimo", "superseded"), ("já não é promoção face ao preço habitual", "superseded"),
    ("preço habitual ainda sem dados suficientes", "superseded"),
    ("fora do intervalo de", "rules"), ("não é ida e volta com voos diretos", "rules"),
    ("tem mais de", "rules"),
)
EXPIRIES_BACKFILLED_KEY = "outcomes.backfilled_before"


def _backfill_expiries(conn: sqlite3.Connection) -> None:
    """#77, once: deals that expired before v19 get `expired_at` from their last check (else
    their detection: the closest the database has) and a kind from their reason's prefix
    (unknown: NULL). The meta key keeps the newest of those times, so the survival report calls
    them approximate; not this clock's time: the first run after the upgrade expires deals at
    its own, earlier `now`, and those are exact."""
    rows = conn.execute("SELECT id, expired_reason, COALESCE(last_checked_at, detected_at) AS at "
                        "FROM deals WHERE status = 'expired' AND expired_at IS NULL").fetchall()
    for r in rows:
        kind = next((k for prefix, k in _V18_REASON_KINDS
                     if (r["expired_reason"] or "").startswith(prefix)), None)
        conn.execute("UPDATE deals SET expired_at = ?, expired_kind = ? WHERE id = ?",
                     (r["at"], kind, r["id"]))
    if rows:
        conn.execute("INSERT INTO meta (key, value) VALUES (?, ?) ON CONFLICT (key) DO NOTHING",
                     (EXPIRIES_BACKFILLED_KEY, max(r["at"] for r in rows)))


MIGRATIONS[19].append(_backfill_expiries)


def _deal_references_broken(conn: sqlite3.Connection) -> set[tuple]:
    """`PRAGMA foreign_key_check` rows from or to `deals` (table, rowid, parent, fk id)."""
    return {tuple(r) for r in conn.execute("PRAGMA foreign_key_check")
            if "deals" in (r[0], r[2])}


def _rebuild_deals(conn: sqlite3.Connection) -> None:
    """D65, v20: SQLite can't alter a CHECK, so `deals` is rebuilt as `DEALS_V20` (its
    `expired_kind` takes 'contradicted'), inside the version's one transaction. `PRAGMA
    foreign_keys` can't change in a transaction, so the references are deferred instead: the
    rows are copied aside, `deals` is dropped (the posts that reference it dangle for a moment)
    and recreated under its own name, and putting every row back under its own id satisfies
    those references again before the commit. A reference the rebuild broke (one the check
    did not find before) raises, and the version rolls back."""
    before = _deal_references_broken(conn)
    old = [r[1] for r in conn.execute("PRAGMA table_info(deals)")]
    conn.execute("PRAGMA defer_foreign_keys = ON")       # off again at the commit
    conn.execute("CREATE TEMP TABLE deals_v19 AS SELECT * FROM deals")
    conn.execute("DROP TABLE deals")
    conn.execute(DEALS_V20)
    # v19's columns (a test's old database made from today's schema has later ones: v21 adds them)
    v20 = {r[1] for r in conn.execute("PRAGMA table_info(deals)")}
    columns = ", ".join(c for c in old if c in v20)
    conn.execute(f"INSERT INTO deals ({columns}) SELECT {columns} FROM temp.deals_v19")
    conn.execute("DROP TABLE temp.deals_v19")
    broken = _deal_references_broken(conn) - before
    if broken:
        raise RuntimeError(f"Migration 20 would break references: {sorted(broken)[:5]}")


MIGRATIONS[20] = [_rebuild_deals]
# D66: the observation a deal's slides were rendered from, so a price the page moved to (the
# recheck's, D53) renders the slides again.
MIGRATIONS[21] = ["ALTER TABLE deals ADD COLUMN rendered_observation_id INTEGER "
                  "REFERENCES price_observations(id)"]
# D81: an airline source's own fare is the basic one, without a checked bag (ryanair.BAG_POLICY):
# the rows stored before the collector said so get the same value.
MIGRATIONS[22] = ["UPDATE price_observations SET with_baggage = 0 "
                  "WHERE source = 'ryanair' AND with_baggage IS NULL"]
# D88: the same price can occur again on another flight. Existing rechecks have
# no unambiguous observation to backfill. All new stored rechecks supply their id.
MIGRATIONS[23] = ["ALTER TABLE deals ADD COLUMN checked_observation_id INTEGER "
                  "REFERENCES price_observations(id)",
                  "ALTER TABLE deals ADD COLUMN confirmation_missing INTEGER NOT NULL DEFAULT 0",
                  "ALTER TABLE posting_queue ADD COLUMN quoted_fares TEXT"]


def expiries_backfilled_before(conn: sqlite3.Connection) -> datetime | None:
    """The newest expiry the v19 backfill wrote: expiry times at or before it are approximate
    (#78); None when it had nothing to fill (a fresh database)."""
    value = get_meta(conn, EXPIRIES_BACKFILLED_KEY)
    return datetime.fromisoformat(value) if value else None


def raw_pending_exists(conn: sqlite3.Connection) -> bool:
    """True until the payloads parked by migration 7 are archived."""
    return conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'raw_pending'").fetchone() is not None


def raw_pending_runs(conn: sqlite3.Connection) -> list[int]:
    """Runs whose raw payloads still wait in `raw_pending`."""
    return [r[0] for r in conn.execute("SELECT DISTINCT run_id FROM raw_pending ORDER BY run_id")]


def raw_pending_items(conn: sqlite3.Connection, run_id: int) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM raw_pending WHERE run_id = ? ORDER BY rowid",
                        (run_id,)).fetchall()


def drop_raw_pending(conn: sqlite3.Connection, run_id: int) -> None:
    conn.execute("DELETE FROM raw_pending WHERE run_id = ?", (run_id,))
    conn.commit()


def finish_raw_pending(conn: sqlite3.Connection) -> None:
    """All payloads archived: drop the table and give the space back."""
    conn.execute("DROP TABLE IF EXISTS raw_pending")
    conn.commit()
    conn.execute("VACUUM")
