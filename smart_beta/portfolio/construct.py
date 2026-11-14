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


# --------------------------------------------------------------------------- spec v2: benchmark-relative tilt (campaigns/3.md)

Z_CLIP = 3.0


def neutral_z(score: pd.Series, w: pd.Series, sector: pd.Series, beta: pd.Series, mcap: pd.Series) -> pd.Series:
    """Key-indexed z over one month's benchmark: the residual of ``score`` on sector dummies, beta and
    log market cap, by least squares weighted with the benchmark weights ``w``; divided by its
    (equal-weight) standard deviation and clipped at +-``Z_CLIP``.  A key without a score or a beta gets
    0, i.e. its benchmark weight.  Before clipping, sum(w * z) is zero within every sector and against
    beta and log cap: the tilt carries no sector, beta or size exposure by construction."""
    ok = score.notna() & beta.notna()
    X = pd.get_dummies(sector[ok], dtype=float)
    X["beta"] = beta[ok] - beta[ok].mean()
    X["lme"] = np.log(mcap[ok]) - np.log(mcap[ok]).mean()
    sw = np.sqrt(w[ok].to_numpy())[:, None]
    coef = np.linalg.lstsq(X.to_numpy() * sw, score[ok].to_numpy() * sw[:, 0], rcond=None)[0]
    res = score[ok] - X.to_numpy() @ coef
    z = pd.Series(0.0, index=score.index)
    z[ok] = (res / res.std()).clip(-Z_CLIP, Z_CLIP)
    return z


def tilt_month(w: pd.Series, z: pd.Series, k: float) -> pd.Series:
    """Benchmark weights tilted by ``1 + k z``, floored at zero and renormalised."""
    t = (w * (1 + k * z)).clip(lower=0.0)
    return t / t.sum()


def tilt_targets(m: pd.DataFrame, score: pd.Series, sector_of_cik: pd.Series, k: float) -> dict[pd.Timestamp, pd.Series]:
    """date -> target weights over the whole benchmark.  ``score`` is (date, key)-indexed; ``sector_of_cik``
    maps cik to a sector label (missing -> "unknown")."""
    bench = benchmark(m)
    x = bench.merge(m[["date", "key", "cik", "company_mcap", "beta252"]], on=["date", "key"])
    x["sector"] = x["cik"].map(sector_of_cik).fillna("unknown")
    x["score"] = score.reindex(pd.MultiIndex.from_frame(x[["date", "key"]])).to_numpy()
    out = {}
    for d, g in x.groupby("date", sort=True):
        g = g.set_index("key")
        out[d] = tilt_month(g["w"], neutral_z(g["score"], g["w"], g["sector"], g["beta252"], g["company_mcap"]), k)
    return out


def sic2(sic: pd.Series) -> pd.Series:
    """Two-digit SIC as a label; missing -> "unknown"."""
    s = (sic.astype("Float64") // 100).astype("Int64").astype("string")
    return s.fillna("unknown")
