"""Shared fixtures, and what keeps the suite fast (D115): SQLite without waiting for the disk,
one TLS context, a worker per core. None of it changes what a test checks."""

import contextlib
import os
import sqlite3
from functools import cache

import httpx
import pytest

import clock
import project as test_project

_connect = sqlite3.connect


def _connect_in_memory_journal(*args, **kwargs) -> sqlite3.Connection:
    """The same database file, without the two fsyncs and the journal file of every commit. A
    test never survives a power cut, and rollback works the same."""
    conn = _connect(*args, **kwargs)
    with contextlib.suppress(sqlite3.DatabaseError):     # not a database: the code under test says so
        conn.execute("PRAGMA synchronous = OFF")
        conn.execute("PRAGMA journal_mode = MEMORY")
    return conn


def pytest_configure(config):
    """Pin the clock before collection, so module-level dates (`FIXTURE`'s found date, `NOW`)
    read the same clock as the tests (D54, `clock.py`)."""
    clock.pin()
    # On Linux, readline in the main process hands its workers COLUMNS=80 and LINES=24, and the
    # CLI's console keeps the size it finds at import: a test that sets a wider one had no effect.
    for size in ("COLUMNS", "LINES"):
        os.environ.pop(size, None)
    sqlite3.connect = _connect_in_memory_journal
    # Every httpx.Client loads the CA bundle again (8 ms on this PC); no test opens a connection.
    transports = httpx._transports.default
    transports.create_ssl_context = cache(transports.create_ssl_context)


def pytest_unconfigure(config):
    sqlite3.connect = _connect
    clock.unpin()


def pytest_xdist_auto_num_workers(config):
    """`-n auto` (pyproject.toml): no workers for a file or a `-k`, where starting them costs
    more than they save; else one per core, at most 8, since other sessions share the PC."""
    chosen = [arg for arg in config.args if arg not in config.getini("testpaths")]
    if config.option.keyword or (chosen and len(chosen) < 4):
        return 0
    return min(os.cpu_count() or 1, 8)


@cache
def _project_config() -> str:
    # The real config, minus the curated long-haul list: tests that need long-haul routes
    # add their own, so route counts here stay the 10 seeded routes. No website Project either:
    # tests that need one set it, so link assertions don't follow the repo's real Project id
    # (nor the search widget, which must carry that Project). The day's pass asks the same months
    # as every run, so a run here is routes × 3 requests (the far months: test_daily_pass.py).
    config = test_project.repo_config()
    config["routes"]["long_haul"] = []
    config["routes"]["overrides"] = {}       # the per-destination stays (D52): tests set their own
    config["collector"]["daily_months_ahead"] = config["collector"]["months_ahead"]
    config["affiliate"]["projects"]["website"] = None
    config["site"]["search_widget"] = None   # the real widget carries the real Project
    config["photos"]["pins"] = {}            # the photos chosen by hand (D80): test_photo_pins.py
    return test_project.dump(config)


@pytest.fixture
def project(tmp_path, monkeypatch):
    """A complete isolated project. Never inherit live storage or publisher settings."""
    monkeypatch.setenv("TRAVELPAYOUTS_TOKEN", "test-token")
    monkeypatch.setenv("TRAVELPAYOUTS_MARKER", "424242")
    for name in ("R2_ENDPOINT", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET",
                 "CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID", "PIXABAY_API_KEY",
                 "INSTAGRAM_ACCESS_TOKEN", "INSTAGRAM_ACCOUNT_ID", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHANNEL"):
        monkeypatch.delenv(name, raising=False)
    return test_project.lay_out(tmp_path, _project_config())


@pytest.fixture
def collection_clock(monkeypatch):
    """Keep collection, recheck and export on the same second until a test advances it."""
    from escapadinha.collector import graphql, ryanair, travelpayouts
    from escapadinha.storage import db

    def set_time(when):
        for module in (db, graphql, ryanair, travelpayouts):
            monkeypatch.setattr(module, "utcnow", lambda: when)

    set_time(db.utcnow())
    return set_time


@pytest.fixture
def s3_store():
    """S3ObjectStore on moto's in-process S3 mock (no network). moto honours the
    conditional headers (If-None-Match / If-Match) the lock relies on."""
    import boto3                    # here, not above: moto and boto3 take 1.7 s to import
    from moto import mock_aws

    from escapadinha.storage.s3 import S3ObjectStore

    with mock_aws():
        client = boto3.client("s3", region_name="us-east-1", aws_access_key_id="test",
                              aws_secret_access_key="test")
        client.create_bucket(Bucket="escapadinha")
        yield S3ObjectStore(client, "escapadinha")
