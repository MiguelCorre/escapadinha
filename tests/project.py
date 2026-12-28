"""The isolated project the tests run on (`conftest.project`), changes to its config.yaml and
database states that no function of the pipeline writes on its own."""

from __future__ import annotations

import shutil
import sqlite3
from collections.abc import Callable
from functools import cache
from pathlib import Path

import yaml

from escapadinha import yamlio
from escapadinha.config import Context
from escapadinha.storage import db

REPO = Path(__file__).resolve().parents[1]
_Dumper = getattr(yaml, "CSafeDumper", yaml.SafeDumper)


def repo_config() -> dict:
    """The repository's config.yaml, a fresh dict each time (callers change it)."""
    return yamlio.load(_repo_config_text())


@cache
def _repo_config_text() -> str:
    return (REPO / "config.yaml").read_text("utf-8")


def set_review(conn: sqlite3.Connection, deal_id: int, *, status: str, note: str | None) -> None:
    """A deal some earlier decision left in `status`. The pipeline writes one only through a
    review event (`db.settle_review_event`, D26)."""
    db._review_update(conn, deal_id, status, note=note, post_url=None, at=db.utcnow())
    conn.commit()


def set_promotion(conn: sqlite3.Connection, deal_id: int, promotion_id: int) -> None:
    """A deal that joined the promotion at its detection."""
    conn.execute("UPDATE deals SET promotion_id = ? WHERE id = ?", (promotion_id, deal_id))
    conn.commit()


def dump(config: dict) -> str:
    return yaml.dump(config, Dumper=_Dumper, allow_unicode=True)


def edit_config(root: Path, change: Callable[[dict], object]) -> Context:
    """Rewrite the test project's config.yaml with `change` applied; returns a fresh Context."""
    path = root / "config.yaml"
    config = yamlio.load(path.read_text("utf-8"))
    change(config)
    path.write_text(dump(config), "utf-8")
    return Context(root=root)


def lay_out(root: Path, config_text: str) -> Context:
    """config.yaml, the assets without photos (logos and fonts) and the content, under `root`."""
    root.mkdir(parents=True, exist_ok=True)
    (root / "config.yaml").write_text(config_text, "utf-8")
    shutil.copytree(REPO / "assets", root / "assets", ignore=shutil.ignore_patterns("photos"))
    shutil.copytree(REPO / "content", root / "content")
    return Context(root=root)
