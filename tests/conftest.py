import shutil
from pathlib import Path

import boto3
import pytest
import yaml
from moto import mock_aws

import clock
from escapadinha.config import Context
from escapadinha.storage.s3 import S3ObjectStore


def pytest_configure(config):
    """Pin the clock before collection, so module-level dates (`FIXTURE`'s found date, `NOW`)
    read the same clock as the tests (D54, `clock.py`)."""
    clock.pin()


def pytest_unconfigure(config):
    clock.unpin()


@pytest.fixture
def project(tmp_path, monkeypatch):
    """A complete isolated project. Never inherit live storage or publisher settings."""
    root = Path(__file__).resolve().parents[1]
    # The real config, minus the curated long-haul list: tests that need long-haul routes
    # add their own, so route counts here stay the 10 seeded routes. No website Project either:
    # tests that need one set it, so link assertions don't follow the repo's real Project id
    # (nor the search widget, which must carry that Project). The day's pass asks the same months
    # as every run, so a run here is routes × 3 requests (the far months: test_daily_pass.py).
    config = yaml.safe_load((root / "config.yaml").read_text("utf-8"))
    config["routes"]["long_haul"] = []
    config["routes"]["overrides"] = {}       # the per-destination stays (D52): tests set their own
    config["collector"]["daily_months_ahead"] = config["collector"]["months_ahead"]
    config["affiliate"]["projects"]["website"] = None
    config["site"]["search_widget"] = None   # the real widget carries the real Project
    config["photos"]["pins"] = {}            # the photos chosen by hand (D80): test_photo_pins.py
    (tmp_path / "config.yaml").write_text(yaml.safe_dump(config, allow_unicode=True), "utf-8")
    shutil.copytree(root / "assets", tmp_path / "assets",
                    ignore=shutil.ignore_patterns("photos"))   # logos + self-hosted fonts
    shutil.copytree(root / "content", tmp_path / "content")
    monkeypatch.setenv("TRAVELPAYOUTS_TOKEN", "test-token")
    monkeypatch.setenv("TRAVELPAYOUTS_MARKER", "424242")
    for name in ("R2_ENDPOINT", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET",
                 "CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID", "PIXABAY_API_KEY",
                 "INSTAGRAM_ACCESS_TOKEN", "INSTAGRAM_ACCOUNT_ID", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHANNEL"):
        monkeypatch.delenv(name, raising=False)
    return Context(root=tmp_path)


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
    with mock_aws():
        client = boto3.client("s3", region_name="us-east-1", aws_access_key_id="test",
                              aws_secret_access_key="test")
        client.create_bucket(Bucket="escapadinha")
        yield S3ObjectStore(client, "escapadinha")
