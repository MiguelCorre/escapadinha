"""The isolated project the tests run on (`conftest.project`) and changes to its config.yaml."""

from __future__ import annotations

import shutil
from collections.abc import Callable
from functools import cache
from pathlib import Path

import yaml

from escapadinha import yamlio
from escapadinha.config import Context

REPO = Path(__file__).resolve().parents[1]
_Dumper = getattr(yaml, "CSafeDumper", yaml.SafeDumper)


def repo_config() -> dict:
    """The repository's config.yaml, a fresh dict each time (callers change it)."""
    return yamlio.load(_repo_config_text())


@cache
def _repo_config_text() -> str:
    return (REPO / "config.yaml").read_text("utf-8")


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
