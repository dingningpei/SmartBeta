"""Rank-average composite (D-9, ``docs/campaigns/1.md`` §3): the mean of the factors' direction-signed
percentile ranks inside the month's universe, NaN when fewer than ``min_count`` ranks exist."""

from __future__ import annotations

import pandas as pd

from smart_beta.factors.compute import FUNCTIONS

MIN_COUNT = 6


def ranks(m: pd.DataFrame, specs: list[dict]) -> pd.DataFrame:
    """(date, key)-indexed percentile ranks, one column per spec, over the universe rows of ``m``."""
    u = m[m["universe"]]
    out = {}
    for s in specs:
        v = (FUNCTIONS[s["fn"]](u) * s["direction"]).replace([float("inf"), float("-inf")], float("nan"))
        out[s["name"]] = v.groupby(u["date"]).rank(pct=True)
    r = pd.DataFrame(out)
    r.index = pd.MultiIndex.from_arrays([u["date"], u["key"]])
    return r


def composite(r: pd.DataFrame, names: list[str] | None = None, min_count: int = MIN_COUNT) -> pd.Series:
    r = r[names] if names else r
    return r.mean(axis=1).where(r.notna().sum(axis=1) >= min_count)
