"""Raw Tiingo OHLC extraction (spawn-safe worker, module level)."""

from __future__ import annotations

import gzip
import json
from datetime import date
from pathlib import Path

import numpy as np

FIELDS = ("open", "high", "low", "close")


def read_ohlc(args: tuple[int, str, str, str, str]) -> tuple[int, np.ndarray, np.ndarray]:
    """Return ``(key_idx, days_since_epoch[int32], values[n, 4] float64)`` for one security.

    ``args`` = (key_idx, raw_path, listed_start_iso, listed_end_iso, _unused).
    Rows outside [listed_start, listed_end] are dropped.  Non-positive or
    missing prices become NaN here; consistency rules are applied by the builder.
    """
    key_idx, path, start_iso, end_iso, _ = args
    start = date.fromisoformat(start_iso)
    end = date.fromisoformat(end_iso)
    with gzip.open(path, "rt") as f:
        rows = json.load(f)
    if isinstance(rows, dict):  # defensive: some captures wrap the list
        for v in rows.values():
            if isinstance(v, list):
                rows = v
                break
    days: list[int] = []
    vals: list[tuple[float, float, float, float]] = []
    epoch = date(1970, 1, 1).toordinal()
    for r in rows:
        d = date.fromisoformat(r["date"][:10])
        if d < start or d > end:
            continue
        rec = []
        for fld in FIELDS:
            v = r.get(fld)
            try:
                x = float(v)
            except (TypeError, ValueError):
                x = float("nan")
            rec.append(x if x > 0 else float("nan"))
        days.append(d.toordinal() - epoch)
        vals.append(tuple(rec))  # type: ignore[arg-type]
    return key_idx, np.asarray(days, dtype=np.int32), np.asarray(vals, dtype=np.float64).reshape(-1, 4)
