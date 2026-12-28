"""Track which requests actually answered, including successful *empty* answers.

An observation cannot encode a price that has disappeared. One compact entry per
route-month (airport-month for an airline) in meta keeps the last successful run
and, separately, the requests that failed this pass. No fares, links or secrets.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import date

from escapadinha.collector.coverage import Receipts, key, scope  # noqa: F401 (key, scope: read as answers.key)
from escapadinha.storage import db


def read(conn: sqlite3.Connection, source: str) -> dict:
    return db.get_meta_json(conn, f"collector.answers.{source}")


def receipts(conn: sqlite3.Connection, source: str) -> Receipts:
    return Receipts.from_log(read(conn, source))


def record(conn: sqlite3.Connection, source: str, run_id: int, answered: set[str],
           failed: set[str], *, first_month: date, skipped: set[str] | None = None) -> None:
    """A failed request leaves its last good answer untouched. Roll off past months."""
    log = receipts(conn, source)
    prior = log.latest
    latest = {k: v for k, v in prior.items() if k[-7:] >= first_month.strftime("%Y-%m")}
    latest.update(dict.fromkeys(answered, run_id))
    missing = failed - answered
    # Keep only outstanding attempts. A skipped task never takes a turn.
    attempted = {k: log.attempted.get(k, 0) if skipped and k in skipped else run_id for k in missing}
    db.set_meta(conn, f"collector.answers.{source}", json.dumps(
        {"run": run_id, "latest": latest, "failed": sorted(missing), "attempted": attempted},
        sort_keys=True, separators=(",", ":")))
