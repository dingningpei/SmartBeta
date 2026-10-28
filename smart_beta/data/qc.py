"""Data QC for EDGAR fundamentals (PLAN_V2 §4 item 5, D-5): the three numbers of the data card.

1. **DOW 30 cross-check.**  Annual values in ``fields_v1`` events against Tiingo's as-reported
   DOW 30 statements (free tier, ~3 fiscal years).  Agreement = |ours / theirs - 1| <= tolerance.
2. **HML / RMW / CMA replication.**  Fama-French 2x3 value-weighted factors built from
   ``fields_v1`` (point-in-time as-of values at the end of June, held July..June) on the keys
   that have a market cap, correlated with the Ken French monthly series.  Breakpoints (median
   size; 30/70 characteristic percentiles) are computed on the 1,000 largest June market caps,
   an NYSE-breakpoint proxy (user decision 2026-10-28, once the universe grew to 3,000+ names);
   the sample's own breakpoints stay as a diagnostic.
3. **Coverage and staleness.**  Per field and year, the share of keys with a market cap that
   have a value; the age of the value in force (date - period end).

Usage (from main/):

    .venv/bin/python -m smart_beta.data.qc edgar \
        --fields ../data_store/edgar_fundamentals/derived/fields_v1 \
        --prices ../data_store/discovery_dataset_v1/raw/b-c21b48190918f21f \
        --assignment '../data_store/discovery_dataset_v1/derived/identity/i-*/identity_assignment.parquet' \
        --identity '../data_store/discovery_dataset_v1/derived/edgar-*/identity_map.parquet' \
        --french ../data_store/reference_french_2026-10-27/F-F_Research_Data_5_Factors_2x3.csv \
        --tiingo ../data_store/reference_tiingo_dow30_2026-10-27 \
        --out ../data_store/edgar_fundamentals/derived/fields_v1/qc.json
"""

from __future__ import annotations

import argparse
import gzip
import json
from pathlib import Path

import numpy as np
import pandas as pd

from smart_beta.data.sources.edgar_fields import FIELDS, _latest, asof_matrix

# --------------------------------------------------------------------------- 1. DOW 30 cross-check

TIINGO_CODES = {"revenue": "revenue", "cogs": "costRev", "sga": "sga", "interest_expense": "intexp",
                "net_income": "netinc", "cfo": "ncfo", "total_assets": "totalAssets", "equity": "equity",
                "shares": "sharesBasic", "lt_debt": "debtNonCurrent", "operating_income": "opinc"}


def tiingo_annual(path: str | Path) -> pd.DataFrame:
    """One Tiingo statements file -> (filed, field, theirs) for annual rows (quarter 0).

    Tiingo's ``date`` is the filing date (AAPL FY2023: 2023-11-03), not the fiscal year end.
    """
    rows = []
    for st in json.loads(Path(path).read_text()):
        if st.get("quarter") != 0:
            continue
        vals = {r["dataCode"]: r["value"] for sec in st["statementData"].values() for r in sec}
        for field, code in TIINGO_CODES.items():
            v = vals.get(code)
            if v is not None and v != 0:
                rows.append((pd.Timestamp(st["date"]), field, float(v)))
    return pd.DataFrame(rows, columns=["filed", "field", "theirs"])


def dow30_crosscheck(events: pd.DataFrame, tiingo_dir: str | Path, ticker_key: dict[str, str],
                     tol: float = 0.01, shares_tol: float = 0.03) -> pd.DataFrame:
    """Pair each Tiingo annual value with our event from the same 10-K (filed within 5 days).

    Flows must be our FY (12-month) value.  Shares: ours is the dei cover-page count, theirs the
    balance-sheet count, hence the looser tolerance.  ``ours`` is NaN when we have no value.
    """
    out = []
    for p in sorted(Path(tiingo_dir).glob("*.json")):
        t = p.stem.upper()
        key = ticker_key.get(t)
        ev = events[events["key"] == key] if key else events.iloc[:0]
        for r in tiingo_annual(p).itertuples(index=False):
            e = ev[(ev["field"] == r.field) & ((ev["filed"] - r.filed).dt.days.abs() <= 5)]
            if FIELDS[r.field].kind == "flow":
                e = e[e["method"] == "FY"]
            e = e.sort_values("period_end").tail(1)
            ours = float(e["value"].iloc[0]) if len(e) else np.nan
            out.append((t, r.field, r.filed, r.theirs, ours, e["concept"].iloc[0] if len(e) else None))
    df = pd.DataFrame(out, columns=["ticker", "field", "filed", "theirs", "ours", "concept"])
    df["rel_err"] = (df["ours"] / df["theirs"] - 1).abs()
    df["agree"] = df["rel_err"] <= np.where(df["field"] == "shares", shares_tol, tol)
    return df


# --------------------------------------------------------------------------- 2. FF replication


def monthly_returns(prices_dir: str | Path, key_ticker: dict[str, str]) -> pd.DataFrame:
    """(month, key) -> total return from Tiingo adjClose month-ends."""
    parts = []
    for key, t in key_ticker.items():
        p = Path(prices_dir) / f"{t}.json.gz"
        if not p.exists():
            continue
        with gzip.open(p, "rt") as f:
            df = pd.DataFrame(json.load(f), columns=["date", "adjClose"])
        df["date"] = pd.to_datetime(df["date"].str[:10])
        s = df.set_index("date")["adjClose"].where(lambda x: x > 0).dropna()
        m = s.groupby(s.index.to_period("M")).last()
        r = m.pct_change().dropna()
        # a gap of more than one month is not a monthly return
        r = r[(m.index[1:] - m.index[:-1]).map(lambda d: d.n) == 1] if len(m) > 1 else r
        parts.append(pd.DataFrame({"month": r.index, "key": key, "ret": r.to_numpy()}))
    return pd.concat(parts, ignore_index=True)


def month_end_mcap(mcap: pd.DataFrame) -> pd.DataFrame:
    """(month, key) -> last market cap of the month."""
    m = mcap.dropna(subset=["mcap"]).sort_values("date")
    return (m.assign(month=m["date"].dt.to_period("M")).groupby(["month", "key"])["mcap"].last()
             .rename("me").reset_index())


def june_characteristics(events: pd.DataFrame, me: pd.DataFrame, year: int, profit: str = "op") -> pd.DataFrame:
    """Point-in-time FF characteristics at the end of June ``year`` for keys with a June market cap.

    ``profit="op"`` is operating profitability (reported operating income - interest expense) /
    book equity (user decision 2026-10-27; interest missing counts as 0).  Diagnostics only:
    ``"op_costs"`` is FF's line-item form (revenue - cogs - sga - interest, at least one cost
    present), which our cost lines rebuild poorly (no R&D field); ``"roe"`` is net income / BE.
    """
    june = pd.Period(f"{year}-06", "M")
    asof = np.array([np.datetime64(f"{year}-06-30")])
    asof_ly = np.array([np.datetime64(f"{year - 1}-06-30")])
    size = me[me["month"] == june].set_index("key")["me"]
    dec = me[me["month"] == pd.Period(f"{year - 1}-12", "M")].set_index("key")["me"]
    keys = list(size.index)

    def v(field, d=asof):
        return pd.Series(asof_matrix(events, field, d, keys)[0], index=keys)

    be, ta, ta_ly = v("equity"), v("total_assets"), v("total_assets", asof_ly)
    rev = v("revenue")
    costs = pd.concat([v("cogs"), v("sga"), v("interest_expense")], axis=1)
    if profit == "op":
        op = (v("operating_income") - v("interest_expense").fillna(0)) / be
    elif profit == "op_costs":
        op = (rev - costs.fillna(0).sum(axis=1)).where(costs.notna().any(axis=1) & rev.notna()) / be
    else:
        op = v("net_income") / be
    return pd.DataFrame({"size": size, "bm": be / dec.reindex(keys), "op": op, "inv": ta / ta_ly - 1,
                         "be": be})


BREAKPOINT_TOP = 1000


def ff_factors(events: pd.DataFrame, me: pd.DataFrame, rets: pd.DataFrame, years: range,
               exclude: set[str] = frozenset(), profit: str = "op", bp_top: int | None = BREAKPOINT_TOP) -> pd.DataFrame:
    """Monthly HML, RMW, CMA (decimal) for holding months July ``year`` .. June ``year+1``.

    Breakpoints come from the ``bp_top`` largest June sizes (``None``: every name).
    """
    rets = rets.set_index(["month", "key"])["ret"]
    lag_me = me.assign(month=me["month"] + 1).set_index(["month", "key"])["me"]
    out = []
    for y in years:
        ch = june_characteristics(events, me, y, profit).drop(index=list(exclude), errors="ignore")
        bp = ch.nlargest(bp_top, "size").index if bp_top else ch.index
        big = ch["size"] > ch.loc[bp, "size"].median()
        legs = {}
        for name, col, need_be in (("HML", "bm", True), ("RMW", "op", True), ("CMA", "inv", False)):
            c = ch[col].where(ch["be"] > 0) if need_be else ch[col]
            c = c.dropna()
            lo, hi = c[c.index.isin(bp)].quantile([0.3, 0.7])
            groups = {"lo": c.index[c <= lo], "hi": c.index[c >= hi]}
            legs[name] = {(g, b): [k for k in idx if big.get(k) == b] for g, idx in groups.items() for b in (True, False)}
        for m in pd.period_range(f"{y}-07", f"{y + 1}-06", freq="M"):
            row = {"month": m}
            for name, L in legs.items():
                vw = {}
                for gb, ks in L.items():
                    idx = pd.MultiIndex.from_product([[m], ks])
                    r, w = rets.reindex(idx), lag_me.reindex(idx)
                    ok = r.notna() & w.notna()
                    vw[gb] = float((r[ok] * w[ok]).sum() / w[ok].sum()) if ok.any() else np.nan
                hi = (vw[("hi", True)] + vw[("hi", False)]) / 2
                lo = (vw[("lo", True)] + vw[("lo", False)]) / 2
                row[name] = hi - lo if name != "CMA" else lo - hi     # CMA: conservative minus aggressive
            out.append(row)
    return pd.DataFrame(out).set_index("month")


def read_french(path: str | Path) -> pd.DataFrame:
    """Monthly block of the Ken French 5-factor CSV, in decimal."""
    lines = Path(path).read_text().splitlines()
    start = next(i for i, l in enumerate(lines) if l.startswith(",Mkt-RF"))
    end = next(i for i, l in enumerate(lines) if "Annual" in l)
    rows = [l.split(",") for l in lines[start + 1:end] if l.strip()]
    df = pd.DataFrame([[float(x) for x in r[1:]] for r in rows], columns=lines[start].split(",")[1:],
                      index=pd.PeriodIndex([r[0].strip() for r in rows], freq="M"))
    return df / 100


# --------------------------------------------------------------------------- 3. coverage and staleness


def coverage_staleness(events: pd.DataFrame, me: pd.DataFrame, top: int = 1000) -> pd.DataFrame:
    """Per field and year-end month: share of keys with a market cap (all; top ``top`` by mcap)
    that have a value in force, and the median / p90 age in days of that value."""
    rows = []
    for m in sorted(me.loc[me["month"].dt.month == 12, "month"].unique()):
        x = me[me["month"] == m].sort_values("me", ascending=False)
        keys = list(x["key"])
        top_keys = set(keys[:top])
        d = np.array([m.to_timestamp(how="end").to_datetime64().astype("datetime64[D]")])
        for field in FIELDS:
            val = asof_matrix(events, field, d, keys)[0]
            pe = asof_matrix(events, field, d, keys, column="period_end")[0]
            age = (d[0].astype("datetime64[ns]") - pe) / np.timedelta64(1, "D")
            has = ~np.isnan(val)
            in_top = np.array([k in top_keys for k in keys])
            rows.append({"year": m.year, "field": field, "keys": len(keys), "cov_all": has.mean(),
                         "cov_top": has[in_top].mean(), "age_median": np.nanmedian(age[has]) if has.any() else np.nan,
                         "age_p90": np.nanpercentile(age[has], 90) if has.any() else np.nan,
                         "stale_gt_400d": float((age[has] > 400).mean()) if has.any() else np.nan})
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- run


def eligible_me(path: str | Path) -> pd.DataFrame:
    """(month, key) -> company market cap of the primary common key (``eligibility.py``)."""
    e = pd.read_parquet(path, columns=["date", "key", "company_mcap", "primary"])
    e = e[e["primary"]].dropna(subset=["company_mcap"])
    return pd.DataFrame({"month": e["date"].dt.to_period("M"), "key": e["key"], "me": e["company_mcap"]})


def run_edgar(fields_dir: str, prices: str, assignment_glob: str, identity_glob: str, french: str,
              tiingo: str, out: str | None, eligibility: str | None = None,
              breakpoints: int | None = BREAKPOINT_TOP) -> dict:
    fdir = Path(fields_dir)
    ev = pd.read_parquet(fdir / "events.parquet")
    mc = pd.read_parquet(fdir / "mcap.parquet", columns=["date", "key", "mcap"])
    ent = pd.read_parquet(fdir / "entities.parquet")
    asg = pd.read_parquet(_latest(assignment_glob))
    idm = pd.read_parquet(_latest(identity_glob))
    mapped = idm[idm["status"] == "MAPPED"]
    key_ticker = dict(zip(asg["security_key"], asg["ticker"]))
    key_ticker = {k: key_ticker[k] for k in mapped["security_key"] if k in key_ticker}
    # current ticker -> key: the mapped key whose interval runs latest
    latest = mapped.sort_values("interval_end").drop_duplicates("security_key")
    ticker_key = {key_ticker[k]: k for k in latest["security_key"] if k in key_ticker}

    res: dict = {"inputs": json.loads((fdir / "manifest.json").read_text())["sha256"]}

    x = dow30_crosscheck(ev, tiingo, ticker_key)
    both = x.dropna(subset=["ours"])
    res["dow30"] = {
        "tickers": int(x["ticker"].nunique()), "pairs": len(x), "pairs_with_ours": len(both),
        "agree_rate": float(both["agree"].mean()), "missing_ours_rate": float(x["ours"].isna().mean()),
        "agree_rate_required": float(both.loc[~both["field"].map(lambda f: FIELDS[f].optional), "agree"].mean()),
        "by_field": {f: {"pairs": int(len(g)), "with_ours": int(g["ours"].notna().sum()),
                         "agree": float(g.dropna(subset=["ours"])["agree"].mean()) if g["ours"].notna().any() else None}
                     for f, g in x.groupby("field")},
        "disagreements": both[~both["agree"]].assign(filed=lambda d: d["filed"].astype(str))
                             .sort_values("rel_err", ascending=False).head(40).to_dict("records"),
    }

    # FF and coverage universe: with an eligibility table, the primary common keys at company
    # market cap (one key per CIK, no SPACs or implausible caps); otherwise every key with a mcap
    me = eligible_me(eligibility) if eligibility else month_end_mcap(mc)
    res["universe"] = "eligibility primary keys" if eligibility else "all keys with mcap"
    res["breakpoints"] = f"top {breakpoints} June caps" if breakpoints else "own sample"
    rets = monthly_returns(prices, key_ticker)
    years = range(int(me["month"].min().year) + 1, int(me["month"].max().year) + 1)
    ff = read_french(french)
    fin = set(mapped.merge(ent, on="cik")[lambda d: d["is_financial"].fillna(False).astype(bool)]["security_key"])
    res["ff"] = {}
    for label, excl in (("all", set()), ("ex_financials", fin)):
        ours = ff_factors(ev, me, rets, years, exclude=excl, bp_top=breakpoints).dropna()
        j = ours.join(ff[["HML", "RMW", "CMA"]], rsuffix="_ff", how="inner")
        res["ff"][label] = {"months": [str(j.index.min()), str(j.index.max())], "n": len(j),
                            **{f: {"r": float(j[f].corr(j[f + "_ff"])), "mean_ours": float(j[f].mean()),
                                   "mean_ff": float(j[f + "_ff"].mean())} for f in ("HML", "RMW", "CMA")}}
        for prof in ("op_costs", "roe"):
            d = ff_factors(ev, me, rets, years, exclude=excl, profit=prof)[["RMW"]].dropna().join(
                ff[["RMW"]], rsuffix="_ff", how="inner")
            res["ff"][label][f"diagnostic_RMW_{prof}_r"] = float(d["RMW"].corr(d["RMW_ff"]))
        own = ff_factors(ev, me, rets, years, exclude=excl, bp_top=None).dropna().join(
            ff[["HML", "RMW", "CMA"]], rsuffix="_ff", how="inner")
        res["ff"][label]["diagnostic_own_breakpoints_r"] = {f: float(own[f].corr(own[f + "_ff"]))
                                                           for f in ("HML", "RMW", "CMA")}

    cs = coverage_staleness(ev, me)
    res["coverage"] = cs.round(4).to_dict("records")
    if out:
        Path(out).write_text(json.dumps(res, indent=1, default=str))
    return res


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("edgar")
    for a in ("fields", "prices", "assignment", "identity", "french", "tiingo"):
        e.add_argument(f"--{a}", required=True)
    e.add_argument("--eligibility", default=None, help="eligibility.parquet: restrict FF/coverage to primary keys")
    e.add_argument("--breakpoints", type=int, default=BREAKPOINT_TOP,
                   help="FF breakpoints from the N largest June caps; 0 = the sample's own (fields_v1 card)")
    e.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    res = run_edgar(a.fields, a.prices, a.assignment, a.identity, a.french, a.tiingo, a.out, a.eligibility,
                    a.breakpoints or None)
    print(json.dumps({"dow30": {k: v for k, v in res["dow30"].items() if k != "disagreements"},
                      "ff": res["ff"]}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
