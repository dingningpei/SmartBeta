"""Monthly layer for the base-factor campaign (``docs/campaigns/1.md``; user decision 2026-10-28).

One row per (month-end session, key) for every key that is ``primary`` in eligibility that month.
The daily Panel is not used: it covers the v1 top-1000 keys only (user 2026-10-28: opening it to
every key waits for phase 2).

* **universe** (D-6 / user 2026-10-28): ``company_mcap`` rank <= 3,000 among the primary keys and
  ``dv63`` (63-session *median* dollar volume) >= $2M.
* **returns**: Tiingo raw ``adjClose`` inside the key's identity interval.  ``ret`` is month t,
  ``ret_fwd`` month t+1; a month with no price is NaN (no delisting return, T0).  The last price
  of a month counts as its month-end, so a key that stops trading mid-month gets a partial month.
* **momentum** ``mom_12_1``: compounded ``ret`` over months t-11 .. t-1, all 11 present.
* **vol252 / beta252**: over the last 252 sessions to t, at least 189 returns.  The market is the
  universe of month m-1 weighted by its ``company_mcap`` at the end of m-1.
* **net-issuance inputs**: ``px`` is the split-adjusted close without dividends; ``me_l12`` and
  ``px_l12`` are the key's values 12 month-ends earlier.
* **fundamentals**: the latest ``fields`` value with ``available`` <= t (flows are TTM);
  ``total_assets_l12`` is the as-of value one calendar year earlier.  ``is_financial`` is the
  CIK's current SIC 6000-6999.

Usage (from main/)::

    .venv/bin/python -m smart_beta.data.monthly \\
        --eligibility ../data_store/edgar_fundamentals/derived/eligibility_v1_1/eligibility.parquet \\
        --fields ../data_store/edgar_fundamentals/derived/fields_v1_1 \\
        --identity ../data_store/edgar_fundamentals/derived/identity_v2/identity_map.parquet \\
        --assignment '../data_store/discovery_dataset_v1/derived/identity/i-*/identity_assignment.parquet' \\
        --prices ../data_store/discovery_dataset_v1/raw/b-c21b48190918f21f \\
        --out ../data_store/monthly/m_v1
"""

from __future__ import annotations

import argparse
import gzip
import json
from datetime import datetime, timezone
from multiprocessing import get_context
from pathlib import Path

import numpy as np
import pandas as pd

from smart_beta.data.sources.edgar_fields import _git_head, _latest, _sha256, asof_matrix

UNIVERSE_TOP = 3000
DV_FLOOR = 2e6
WINDOW = 252
MIN_DAYS = 189
FIELDS = ("equity", "total_assets", "revenue", "cogs", "operating_income", "interest_expense", "net_income", "cfo")
LAG_FIELDS = ("revenue", "cogs", "net_income")       # m_v1_1: value, period end and XBRL concept now and one year earlier
Q1_FIELDS = ("net_income", "revenue")                 # m_v1_3 (D26): the TTM value one quarter earlier, suffix ``_q1``
Y1_FIELDS = ("total_assets", "equity", "interest_expense", "lt_debt")   # m_v1_2 (DECISIONS D25): the same, suffix ``_y1``


def read_daily(path: str | Path, start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
    """(date, ret, adj, px) inside [start, end]: daily total return, adjClose, split-adjusted close without dividends."""
    with gzip.open(path, "rt") as f:
        df = pd.DataFrame(json.load(f), columns=["date", "adjClose", "close", "splitFactor"])
    df["date"] = pd.to_datetime(df["date"].str[:10])
    df = df[(df["date"] >= start) & (df["date"] <= end)].sort_values("date").reset_index(drop=True)
    adj = pd.to_numeric(df["adjClose"], errors="coerce").where(lambda s: s > 0)
    close = pd.to_numeric(df["close"], errors="coerce").where(lambda s: s > 0)
    sf = pd.to_numeric(df["splitFactor"], errors="coerce").fillna(1.0).where(lambda s: s > 0, 1.0).to_numpy()
    later = np.cumprod(sf[::-1])[::-1] / sf                 # product of split factors after each date
    return pd.DataFrame({"date": df["date"], "ret": adj / adj.ffill().shift() - 1, "adj": adj, "px": close / later})


def _load(job: tuple[str, str, pd.Timestamp, pd.Timestamp]) -> tuple[str, pd.DataFrame | None]:
    key, path, start, end = job
    return key, (read_daily(path, start, end) if Path(path).exists() else None)


def universe(e: pd.DataFrame, top: int = UNIVERSE_TOP, floor: float = DV_FLOOR) -> pd.DataFrame:
    """Primary rows with ``rank`` (company_mcap, 1 = largest) and the ``universe`` flag."""
    p = e[e["primary"]].dropna(subset=["company_mcap"]).copy()
    p["rank"] = p.groupby("date")["company_mcap"].rank(ascending=False, method="first")
    p["universe"] = (p["rank"] <= top) & (p["dv63"] >= floor)
    return p


def rolling_vol_beta(R: np.ndarray, mkt: np.ndarray, ends: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(len(ends), K) total vol and OLS beta over the WINDOW sessions ending at each row index in ``ends``."""
    vol = np.full((len(ends), R.shape[1]), np.nan)
    beta = np.full_like(vol, np.nan)
    for i, t in enumerate(ends):
        r, m = R[max(0, t - WINDOW + 1):t + 1], mkt[max(0, t - WINDOW + 1):t + 1, None]
        ok = np.isfinite(r) & np.isfinite(m)
        n = ok.sum(0)
        rz, mz = np.where(ok, r, 0.0), np.where(ok, m, 0.0)
        with np.errstate(invalid="ignore", divide="ignore"):
            rbar, mbar = rz.sum(0) / n, mz.sum(0) / n
            cov = (ok * (rz - rbar) * (mz - mbar)).sum(0) / (n - 1)
            var_m = (ok * (mz - mbar) ** 2).sum(0) / (n - 1)
            var_r = (ok * (rz - rbar) ** 2).sum(0) / (n - 1)
            good = n >= MIN_DAYS
            vol[i] = np.where(good, np.sqrt(var_r), np.nan)
            beta[i] = np.where(good, cov / var_m, np.nan)
    return vol, beta


def lag_columns(events: pd.DataFrame, dates: pd.DatetimeIndex, keys: list[str],
                fields: tuple[str, ...] = LAG_FIELDS, tag: str = "l12", days: int = 365, tol: int = 15) -> dict[str, np.ndarray]:
    """(M, K) grids for ``fields`` (the lag suffix is ``tag``; described here for the default ``l12``): ``<f>_pe`` / ``<f>_cc`` = period end and XBRL concept (integer code)
    of the value in force at each date; ``<f>_l12`` / ``<f>_pe_l12`` / ``<f>_cc_l12`` = value, period end and
    concept of the same field for the period ending one year (365 +- 15 days) before that period end, as
    first reported and already available at the date.  The lag is matched on the period, not on the
    calendar: an as-of lookup one year back returns a period 9 or 15 months earlier whenever the two
    years' filings fall on different sides of the date.  ``events`` needs ``period_end`` and ``concept``.
    ``days`` / ``tol`` set the distance between the two period ends (default one year; 91 +- 15 = one quarter)."""
    ev = events.assign(concept_code=pd.factorize(events["concept"])[0].astype(float))
    now = dates.to_numpy().astype("datetime64[ns]")
    kidx = {k: j for j, k in enumerate(keys)}
    out = {}
    for f in fields:
        pe_now = asof_matrix(ev, f, now, keys, column="period_end")
        out[f"{f}_pe"], out[f"{f}_cc"] = pe_now, asof_matrix(ev, f, now, keys, column="concept_code")
        val = np.full(pe_now.shape, np.nan)
        cc = np.full(pe_now.shape, np.nan)
        pel = np.full(pe_now.shape, np.datetime64("NaT", "ns"), dtype="datetime64[ns]")
        e = ev[ev["field"] == f].sort_values(["key", "period_end", "available"]).drop_duplicates(["key", "period_end"])
        for key, g in e.groupby("key", sort=False):
            j = kidx.get(key)
            if j is None:
                continue
            pes = g["period_end"].to_numpy().astype("datetime64[D]")
            avail = g["available"].to_numpy().astype("datetime64[ns]")
            tgt = pe_now[:, j].astype("datetime64[D]") - np.timedelta64(days, "D")
            i = np.clip(np.searchsorted(pes, tgt), 0, len(pes) - 1)
            i = np.where((i > 0) & (np.abs(pes[np.maximum(i - 1, 0)] - tgt) < np.abs(pes[i] - tgt)), i - 1, i)
            ok = ~np.isnat(tgt) & (np.abs(pes[i] - tgt) <= np.timedelta64(tol, "D")) & (avail[i] <= now)
            val[ok, j], cc[ok, j] = g["value"].to_numpy()[i[ok]], g["concept_code"].to_numpy()[i[ok]]
            pel[ok, j] = g["period_end"].to_numpy().astype("datetime64[ns]")[i[ok]]
        out[f"{f}_{tag}"], out[f"{f}_pe_{tag}"], out[f"{f}_cc_{tag}"] = val, pel, cc
    return out


def extend(m: pd.DataFrame, events: pd.DataFrame, fields: tuple[str, ...] = Y1_FIELDS) -> pd.DataFrame:
    """``m_v1_1`` plus, for each of ``fields``: the value in force (when the layer does not have it), its period
    end and concept, and the period-matched value one year earlier under the suffix ``_y1`` (``lag_columns``).
    ``total_assets_l12`` stays the calendar as-of value of m_v1; ``total_assets_y1`` is matched on the period.
    Refuses if a value the layer already has is not reproduced.  Reads no price and no return."""
    dates, keys = pd.DatetimeIndex(sorted(m["date"].unique())), sorted(m["key"].unique())
    r, c = dates.get_indexer(m["date"]), pd.Index(keys).get_indexer(m["key"])
    d64 = dates.to_numpy().astype("datetime64[ns]")
    out = m.copy()
    for f in fields:
        now = asof_matrix(events, f, d64, keys)[r, c]
        if f in m.columns:
            if not np.array_equal(now, m[f].to_numpy(), equal_nan=True):
                raise ValueError(f"{f}: recomputed values differ from the layer; events and layer do not match")
        else:
            out[f] = now
    for name, a in lag_columns(events, dates, keys, fields, "y1").items():
        out[name] = a[r, c]
    return out


def augment(m: pd.DataFrame, events: pd.DataFrame) -> pd.DataFrame:
    """A monthly layer built before ``LAG_FIELDS`` existed, with those columns added (no price reload).
    Refuses if recomputing the columns the layer already has does not give the same values."""
    dates, keys = pd.DatetimeIndex(sorted(m["date"].unique())), sorted(m["key"].unique())
    r, c = dates.get_indexer(m["date"]), pd.Index(keys).get_indexer(m["key"])
    d64 = dates.to_numpy().astype("datetime64[ns]")
    check = {f: asof_matrix(events, f, d64, keys) for f in LAG_FIELDS}
    check["total_assets_l12"] = asof_matrix(events, "total_assets", (dates - pd.DateOffset(years=1)).to_numpy(), keys)
    for name, a in check.items():
        if not np.array_equal(a[r, c], m[name].to_numpy(), equal_nan=True):
            raise ValueError(f"{name}: recomputed values differ from the layer; events and layer do not match")
    out = m.copy()
    for name, a in lag_columns(events, dates, keys).items():
        out[name] = a[r, c]
    return out


def build(e: pd.DataFrame, events: pd.DataFrame, ents: pd.DataFrame, identity: pd.DataFrame,
          key_ticker: dict[str, str], prices_dir: str | Path, jobs: int = 8) -> pd.DataFrame:
    p = universe(e)
    keys = sorted(p["key"].unique())
    kidx = {k: j for j, k in enumerate(keys)}
    dates = pd.DatetimeIndex(sorted(p["date"].unique()))
    span = {k: (pd.Timestamp(str(s)), pd.Timestamp(str(x))) for k, s, x in
            zip(identity["security_key"], identity["interval_start"], identity["interval_end"])}
    todo = [(k, str(Path(prices_dir) / f"{key_ticker.get(k)}.json.gz"), *span.get(k, (pd.Timestamp.min, pd.Timestamp.max)))
            for k in keys]
    with get_context("spawn").Pool(processes=max(1, jobs)) as pool:
        daily = dict(pool.map(_load, todo, chunksize=32))

    sessions = pd.DatetimeIndex(sorted(set().union(*(set(d["date"]) for d in daily.values() if d is not None))))
    sessions = sessions[sessions <= dates[-1]]
    T, K, M = len(sessions), len(keys), len(dates)
    R = np.full((T, K), np.nan)
    adj_m, px_m = np.full((M, K), np.nan), np.full((M, K), np.nan)
    month_of = dates.to_period("M")
    for k, d in daily.items():
        if d is None or d.empty:
            continue
        j = kidx[k]
        d = d[d["date"] <= dates[-1]]
        R[sessions.get_indexer(d["date"]), j] = d["ret"].to_numpy()
        last = d.dropna(subset=["adj"]).groupby(d["date"].dt.to_period("M")).last()
        rows = month_of.get_indexer(last.index)
        ok = rows >= 0
        adj_m[rows[ok], j], px_m[rows[ok], j] = last["adj"].to_numpy()[ok], last["px"].to_numpy()[ok]

    ret = np.full((M, K), np.nan)
    ret[1:] = adj_m[1:] / adj_m[:-1] - 1                  # NaN if either month has no price
    ret_fwd = np.vstack([ret[1:], np.full((1, K), np.nan)])
    mom = np.full((M, K), np.nan)
    for i in range(12, M):
        mom[i] = np.prod(1 + ret[i - 11:i], axis=0) - 1  # months t-11 .. t-1; NaN if any missing

    # market: universe of month m-1 at its month-end company_mcap, applied to the sessions of month m
    W = np.zeros((M, K))
    u = p[p["universe"]]
    W[dates.get_indexer(u["date"]), u["key"].map(kidx).to_numpy()] = u["company_mcap"].to_numpy()
    srow = month_of.get_indexer(sessions.to_period("M")) - 1
    mkt = np.full(T, np.nan)
    for t in np.flatnonzero(srow >= 0):
        w, r = W[srow[t]], R[t]
        ok = (w > 0) & np.isfinite(r)
        mkt[t] = (w[ok] * r[ok]).sum() / w[ok].sum() if ok.any() else np.nan
    ends = sessions.searchsorted(dates, side="right") - 1
    vol, beta = rolling_vol_beta(R, mkt, ends)

    me = np.full((M, K), np.nan)
    me[dates.get_indexer(p["date"]), p["key"].map(kidx).to_numpy()] = p["company_mcap"].to_numpy()
    lag12 = lambda a: np.vstack([np.full((12, K), np.nan), a[:-12]])
    d64 = dates.to_numpy().astype("datetime64[ns]")
    fund = {f: asof_matrix(events, f, d64, keys) for f in FIELDS}
    fund["total_assets_l12"] = asof_matrix(events, "total_assets", (dates - pd.DateOffset(years=1)).to_numpy(), keys)

    grid = {"ret": ret, "ret_fwd": ret_fwd, "mom_12_1": mom, "vol252": vol, "beta252": beta,
            "px": px_m, "px_l12": lag12(px_m), "me_l12": lag12(me), **fund}
    if {"period_end", "concept"} <= set(events.columns):
        grid |= lag_columns(events, dates, keys)
    r, c = dates.get_indexer(p["date"]), p["key"].map(kidx).to_numpy()
    out = p[["date", "key", "cik", "company_mcap", "dv63", "rank", "universe"]].reset_index(drop=True)
    for name, a in grid.items():
        out[name] = a[r, c]
    fin = dict(zip(ents["cik"], ents["is_financial"]))
    out["is_financial"] = out["cik"].map(fin).fillna(False).astype(bool)
    return out.sort_values(["date", "key"]).reset_index(drop=True)


def quarter_lags(m: pd.DataFrame, events: pd.DataFrame, fields: tuple[str, ...] = Q1_FIELDS) -> pd.DataFrame:
    """``m_v1_2`` plus ``<f>_q1`` / ``<f>_pe_q1`` / ``<f>_cc_q1``: the TTM value, period end and concept of the
    period ending one quarter (91 +- 15 days) before the one in force, already available at the date.
    TTM now minus TTM one quarter earlier = this quarter minus the same quarter a year earlier (the prior
    fiscal year and the two year-to-date terms cancel; see ``edgar_fields.ttm``).  Reads no price and no return."""
    dates, keys = pd.DatetimeIndex(sorted(m["date"].unique())), sorted(m["key"].unique())
    r, c = dates.get_indexer(m["date"]), pd.Index(keys).get_indexer(m["key"])
    out = m.copy()
    for name, a in lag_columns(events, dates, keys, fields, "q1", days=91, tol=15).items():
        if name.endswith("_q1"):
            out[name] = a[r, c]
        elif not np.array_equal(a[r, c], m[name].to_numpy(), equal_nan=True):
            raise ValueError(f"{name}: recomputed values differ from the layer; events and layer do not match")
    return out


def qc(m: pd.DataFrame) -> dict:
    """PLAN §4 item 4: universe members and membership turnover per month; return coverage."""
    u = m[m["universe"]]
    members = u.groupby("date")["key"].apply(set)
    turn = [len(b - a) / len(b) for a, b in zip(members[:-1], members[1:])]
    n = members.map(len)
    return {"months": int(len(n)), "members_min": int(n.min()), "members_max": int(n.max()),
            "members_by_year": {str(y): int(v) for y, v in n.groupby(n.index.year).mean().round().items()},
            "membership_turnover_mean": round(float(np.mean(turn)), 4),
            "ret_fwd_missing_share": round(float(u["ret_fwd"].isna().iloc[:-len(members.iloc[-1])].mean()), 4),
            "members": {str(d.date()): int(v) for d, v in n.items()},
            "turnover": {str(d.date()): round(t, 4) for d, t in zip(members.index[1:], turn)}}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for a in ("eligibility", "fields", "identity", "assignment", "prices", "out"):
        ap.add_argument(f"--{a}", required=True)
    ap.add_argument("--jobs", type=int, default=8)
    a = ap.parse_args(argv)
    e = pd.read_parquet(a.eligibility)
    fdir = Path(a.fields)
    events = pd.read_parquet(fdir / "events.parquet", columns=["key", "field", "available", "value", "period_end", "concept"])
    ents = pd.read_parquet(fdir / "entities.parquet")
    idm = pd.read_parquet(a.identity)
    asg_path = _latest(a.assignment)
    asg = pd.read_parquet(asg_path, columns=["security_key", "ticker"])
    m = build(e, events, ents, idm, dict(zip(asg["security_key"], asg["ticker"])), a.prices, a.jobs)
    out = Path(a.out)
    (out / "qc").mkdir(parents=True, exist_ok=True)
    m.to_parquet(out / "monthly.parquet", index=False)
    q = qc(m)
    (out / "qc" / "qc.json").write_text(json.dumps(q, indent=1))
    man = {"built_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "git_head": _git_head(),
           "params": {"universe_top": UNIVERSE_TOP, "dv_floor": DV_FLOOR, "window": WINDOW, "min_days": MIN_DAYS},
           "inputs": {"eligibility_sha256": _sha256(a.eligibility), "events_sha256": _sha256(fdir / "events.parquet"),
                      "identity_sha256": _sha256(a.identity), "assignment": asg_path, "prices": a.prices},
           "sha256": {"monthly": _sha256(out / "monthly.parquet"), "qc": _sha256(out / "qc" / "qc.json")}}
    (out / "manifest.json").write_text(json.dumps(man, indent=1, default=str))
    print(json.dumps({k: v for k, v in q.items() if k not in ("members", "turnover")}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
