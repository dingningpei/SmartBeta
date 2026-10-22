"""Fixtures for the explore-tier Panel tests (real Dataset v1.2 on disk)."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from smart_beta.panel.sources import DEFAULT_DATA_STORE, DATASET_DIR


def _data_store() -> Path:
    return Path(os.environ.get("SMART_BETA_DATA_STORE", DEFAULT_DATA_STORE))


def _latest_panel(ds: Path) -> Path | None:
    root = ds / "panel"
    if not root.is_dir():
        return None
    cands = [p for p in root.iterdir() if (p / "manifest.json").is_file()]
    if not cands:
        return None
    return max(cands, key=lambda p: json.loads((p / "manifest.json").read_text())["built_utc"])


@pytest.fixture(scope="session")
def data_store() -> Path:
    ds = _data_store()
    if not (ds / DATASET_DIR / "derived").is_dir():
        pytest.skip(f"Dataset v1.2 derived data not found under {ds}")
    return ds


@pytest.fixture(scope="session")
def panel_root(data_store: Path) -> Path:
    p = os.environ.get("SMART_BETA_PANEL")
    root = Path(p) if p else _latest_panel(data_store)
    if root is None or not (root / "manifest.json").is_file():
        pytest.skip("no built panel found; run `python -m smart_beta.panel.build`")
    return root
