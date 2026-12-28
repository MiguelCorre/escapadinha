"""YAML read with libyaml when PyYAML has it: the same values as `yaml.safe_load`, about four
times faster on config.yaml (D115). Every YAML file of the project is read here."""

from __future__ import annotations

from typing import IO, Any

import yaml

SafeLoader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)


def load(source: str | IO[str]) -> Any:
    return yaml.load(source, Loader=SafeLoader)
