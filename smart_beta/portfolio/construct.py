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


def tilt_targets(m: pd.DataFrame, score: pd.Series, sector_of_cik: pd.Series, k: float,
                 coverage: float = 1.0, floor: float = 0.0) -> dict[pd.Timestamp, pd.Series]:
    """date -> target weights over the whole benchmark.  ``score`` is (date, key)-indexed; ``sector_of_cik``
    maps cik to a sector label (missing -> "unknown").  ``coverage`` / ``floor``: see :func:`sample_month`."""
    bench = benchmark(m)
    x = bench.merge(m[["date", "key", "cik", "company_mcap", "beta252", "rank"]], on=["date", "key"])
    x["sector"] = x["cik"].map(sector_of_cik).fillna("unknown")
    x["score"] = score.reindex(pd.MultiIndex.from_frame(x[["date", "key"]])).to_numpy()
    out = {}
    for d, g in x.groupby("date", sort=True):
        g = g.set_index("key")
        t = tilt_month(g["w"], neutral_z(g["score"], g["w"], g["sector"], g["beta252"], g["company_mcap"]), k)
        out[d] = sample_month(t, g["w"], g["rank"], g["sector"], coverage, floor)
    return out


def sic2(sic: pd.Series) -> pd.Series:
    """Two-digit SIC as a label; missing -> "unknown"."""
    s = (sic.astype("Float64") // 100).astype("Int64").astype("string")
    return s.fillna("unknown")


# --------------------------------------------------------------------------- spec v2.2: an executable sample of v2.1 (campaigns/3.md §6)

KEEP_TOP = 50
SAMPLE_EDGES = (50, 200, 500, 1000)
RAKE_ROUNDS = 30


def sample_month(t: pd.Series, w_bench: pd.Series, rank: pd.Series, sector: pd.Series, coverage: float, floor: float) -> pd.Series:
    """A smaller portfolio that keeps the size and sector shape of the full tilt ``t`` (key-indexed, one month).

    The ``KEEP_TOP`` largest benchmark names keep their weight in ``t`` untouched.  Below them, in each size
    bucket (``SAMPLE_EDGES``), names are kept in descending *benchmark* weight until they cover ``coverage``
    of the bucket's benchmark weight, plus the largest name of every sector that would otherwise vanish.
    The kept names start from their weight in ``t`` and are raked (``RAKE_ROUNDS`` rounds, sectors then
    buckets) so that every bucket has exactly its total in ``t`` and every sector as nearly as possible;
    then positions under ``floor`` are dropped and the rest raked again.  ``coverage = 1, floor = 0`` returns ``t``."""
    if coverage >= 1.0 and floor <= 0.0:
        return t
    rest = rank > KEEP_TOP
    bucket = pd.cut(rank[rest], [KEEP_TOP, *SAMPLE_EDGES[1:]], labels=False)
    kept = pd.Series(False, index=t.index)
    for _, idx in bucket.groupby(bucket).groups.items():
        wb = w_bench[idx].sort_values(ascending=False)
        kept[wb.index[(wb.cumsum() / wb.sum()).shift(fill_value=0.0) < coverage - 1e-12]] = True
    alive = rest & (t > 0)
    kept |= w_bench.where(alive).groupby(sector).transform("max").eq(w_bench) & alive    # one name per sector at least
    kept &= alive
    sec_target, buc_target = t[rest].groupby(sector[rest]).sum(), t[rest].groupby(bucket).sum()

    def rake(x: pd.Series) -> pd.Series:
        for _ in range(RAKE_ROUNDS):
            x = x * (sec_target / x.groupby(sector[x.index]).sum()).reindex(sector[x.index]).to_numpy()
            x = x * (buc_target / x.groupby(bucket[x.index]).sum()).reindex(bucket[x.index]).to_numpy()
        return x

    x = rake(t[kept])
    if floor > 0:
        x = rake(x[x >= floor])
    out = pd.Series(0.0, index=t.index)
    out[~rest], out[x.index] = t[~rest], x
    return out / out.sum()


# --------------------------------------------------------------------------- spec v3: stratified selection (campaigns/3.md §8)

SAT_BUCKETS = (50, 200, 500, 1000)
KEEP_MULT = 2                                    # an incumbent keeps its slot while its z ranks inside KEEP_MULT x the cell's quota


def quota(total: int, share: pd.Series, room: pd.Series) -> pd.Series:
    """``total`` slots over the cells of ``share`` in proportion to it (largest remainder), never more
    than ``room`` in a cell; slots a full cell cannot take go to the next largest remainders."""
    room = room.reindex(share.index).fillna(0).astype(int)
    total = int(min(total, room.sum()))
    raw = total * share / share.sum()
    q = np.minimum(np.floor(raw), room).astype(int)
    while q.sum() < total:
        rem = (raw - q).where(q < room, -np.inf)
        q[rem.idxmax()] += 1
    return q


def stratified_month(t: pd.Series, z: pd.Series, w_bench: pd.Series, rank: pd.Series, division: pd.Series,
                     beta: pd.Series, n: int | None, held: set) -> pd.Series:
    """One month of spec v3 from the full tilt ``t`` (key-indexed).  The ``KEEP_TOP`` largest benchmark
    names keep their weight in ``t``.  Below them ``n`` names are chosen: slots per size bucket in
    proportion to benchmark weight, inside a bucket per SIC division likewise, inside a cell by ``z``
    (NaN = not eligible) with last month's holdings ``held`` kept while they rank inside ``KEEP_MULT`` x
    the cell's slots.  The chosen names start from their weight in ``t`` and are raked to ``t``'s division
    totals, bucket totals and beta exposure below the core.  ``n = None`` returns ``t``."""
    if n is None:
        return t
    rest = rank > KEEP_TOP
    bucket = pd.cut(rank[rest], list(SAT_BUCKETS), labels=False)
    elig = rest & (t > 0) & z.notna()
    qb = quota(n, w_bench[rest].groupby(bucket).sum(), elig[rest].groupby(bucket).sum())
    chosen: list = []
    for b, slots in qb.items():
        idx = bucket.index[bucket == b]
        qd = quota(int(slots), w_bench[idx].groupby(division[idx]).sum(), elig[idx].groupby(division[idx]).sum())
        for dv, q in qd.items():
            if q == 0:
                continue
            cell = z[idx][(division[idx] == dv) & elig[idx]].sort_values(ascending=False, kind="stable")
            keep = [k for k in cell.index[:KEEP_MULT * q] if k in held][:q]
            chosen += keep + [k for k in cell.index if k not in keep][:q - len(keep)]
    sec_t, buc_t = t[rest].groupby(division[rest]).sum(), t[rest].groupby(bucket).sum()
    b_ = beta.fillna(1.0)
    total, beta_t = float(t[rest].sum()), float((t[rest] * b_[rest]).sum())
    x, sec, buc, bx = t[chosen], division[chosen], bucket[chosen], b_[chosen].to_numpy()
    bx = bx - bx.mean()
    for _ in range(RAKE_ROUNDS):
        x = x * (sec_t / x.groupby(sec).sum()).reindex(sec).to_numpy()
        x = x * (buc_t / x.groupby(buc).sum()).reindex(buc).to_numpy()
        want = beta_t / total - float(b_[chosen].mean())          # target weighted mean of the centred beta
        lo, hi = -50.0, 50.0
        for _ in range(60):                                       # bisection on lambda: weighted mean beta is increasing in it
            lam = (lo + hi) / 2
            e = x.to_numpy() * np.exp(lam * bx)
            lo, hi = (lam, hi) if (e * bx).sum() / e.sum() < want else (lo, lam)
        x = pd.Series(e / e.sum() * total, index=x.index)
    out = pd.Series(0.0, index=t.index)
    out[~rest], out[x.index] = t[~rest], x
    return out / out.sum()


def stratified_targets(m: pd.DataFrame, score: pd.Series, sector_of_cik: pd.Series, division_of_cik: pd.Series,
                       k: float, n: int | None, held: set | None = None) -> dict[pd.Timestamp, pd.Series]:
    """date -> spec-v3 target weights.  Formation depends on the previous month's satellite names (the
    buffer); ``held`` seeds it for the first date (the forward layer passes last month's)."""
    bench = benchmark(m)
    x = bench.merge(m[["date", "key", "cik", "company_mcap", "beta252", "rank"]], on=["date", "key"])
    x["sector"] = x["cik"].map(sector_of_cik).fillna("unknown")
    x["division"] = x["cik"].map(division_of_cik).fillna("unknown")
    x["score"] = score.reindex(pd.MultiIndex.from_frame(x[["date", "key"]])).to_numpy()
    out, held = {}, set(held or ())
    for d, g in x.groupby("date", sort=True):
        g = g.set_index("key")
        z = neutral_z(g["score"], g["w"], g["sector"], g["beta252"], g["company_mcap"])
        w = stratified_month(tilt_month(g["w"], z, k), z.where(g["score"].notna() & g["beta252"].notna()), g["w"], g["rank"],
                             g["division"], g["beta252"], n, held)
        out[d] = w[w > 0] if n is not None else w
        held = set(out[d].index[g["rank"].reindex(out[d].index) > KEEP_TOP])
    return out
