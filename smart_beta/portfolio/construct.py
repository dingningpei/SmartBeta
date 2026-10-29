"""Benchmark and holdings for portfolio spec v1 (``docs/campaigns/1.md`` §3).

* benchmark: universe keys with ``rank`` <= 1,000, weighted by ``company_mcap``;
* holdings: benchmark keys with a composite score; buy in the top ``BUY`` share, keep a held key while
  it stays in the top ``KEEP`` share; ``company_mcap`` weights with a ``CAP`` single-name limit.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

BENCH_TOP = 1000
BUY = 0.20
KEEP = 0.30
CAP = 0.05


def benchmark(m: pd.DataFrame, top: int = BENCH_TOP) -> pd.DataFrame:
    """(date, key, w) of the cap-weighted top-``top`` universe keys."""
    b = m.loc[m["universe"] & (m["rank"] <= top), ["date", "key", "company_mcap"]]
    return b.assign(w=b["company_mcap"] / b.groupby("date")["company_mcap"].transform("sum"))[["date", "key", "w"]]


def cap_weights(w: np.ndarray, cap: float = CAP) -> np.ndarray:
    """Clip weights at ``cap`` and hand the excess to the uncapped names pro rata, until none exceeds it."""
    w = w / w.sum()
    if cap * len(w) < 1:
        raise ValueError(f"{len(w)} names cannot satisfy a {cap:.0%} cap")
    fixed = np.zeros(len(w), bool)
    while (w > cap + 1e-12).any():
        fixed |= w > cap
        free = ~fixed
        w = np.where(fixed, cap, w * (1 - cap * fixed.sum()) / w[free].sum())
    return w


def holdings_month(score: pd.Series, mcap: pd.Series, held: set, buy: float = BUY, keep: float = KEEP,
                   cap: float = CAP) -> pd.Series:
    """One month's target weights.  ``score`` and ``mcap`` are key-indexed over that month's benchmark;
    ``held`` is last month's holdings (the forward layer reads it from the ledger)."""
    pct = score.dropna().rank(pct=True, method="first")
    names = sorted(set(pct.index[pct > 1 - buy]) | {k for k in held if pct.get(k, 0.0) > 1 - keep})
    return pd.Series(cap_weights(mcap.reindex(names).to_numpy(), cap), index=names)


def holdings(bench: pd.DataFrame, score: pd.Series, mcap: pd.Series, buy: float = BUY, keep: float = KEEP,
             cap: float = CAP) -> dict[pd.Timestamp, pd.Series]:
    """date -> target weights (key-indexed).  ``score`` and ``mcap`` are indexed by (date, key)."""
    out, held = {}, set()
    for d, g in bench.groupby("date", sort=True):
        idx = pd.MultiIndex.from_product([[d], g["key"]])
        out[d] = holdings_month(score.reindex(idx).droplevel(0), mcap.reindex(idx).droplevel(0), held, buy, keep, cap)
        held = set(out[d].index)
    return out
