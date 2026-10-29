"""Factor registry: one TOML per factor under ``classic/`` (PLAN_V2 §2; TOML instead of YAML because
the standard library reads it).  ``compute`` maps the file's ``fn`` to a function of the monthly layer."""

from __future__ import annotations

import tomllib
from pathlib import Path

REGISTRY = Path(__file__).parent


def load(family: str = "classic") -> list[dict]:
    """Every factor spec of ``family``, ordered by hypothesis number."""
    specs = [tomllib.loads(p.read_text()) | {"file": p.name} for p in sorted((REGISTRY / family).glob("*.toml"))]
    return sorted(specs, key=lambda s: s["hypothesis"])
