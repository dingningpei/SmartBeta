"""Full-sample backtest of portfolio spec v1 (``docs/campaigns/1.md`` §3) against the cap-weighted
top-1000 benchmark, formations 2016-01 .. 2026-07, monthly.

Each month-end the portfolio trades from its drifted weights to the target weights and pays the
``costs`` tier of every traded name; it starts from cash (the first month buys everything).  A held
name with no next-month return is dropped from the drifted weights (T0, as in campaign 1).

Usage (from main/)::

    .venv/bin/python -m smart_beta.portfolio.backtest --monthly ../data_store/monthly/m_v1/monthly.parquet \\
        --entities ../data_store/edgar_fundamentals/derived/fields_v1_1/entities.parquet \\
        --out ../data_store/campaign1/portfolio_v1 [--fill-missing 0.5]
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from smart_beta.evaluate.stats import mean_nw_t
from smart_beta.data.sources.edgar_fields import _git_head, _sha256
from smart_beta.evaluate.classic import FIRST_FORMATION, LAST_FORMATION, LAGS, drawdown
from smart_beta.portfolio import composite as comp
from smart_beta.portfolio import construct, costs

SIC_DIVISIONS = ((1, "agriculture"), (10, "mining"), (15, "construction"), (20, "manufacturing"), (40, "transport_utilities"),
                 (50, "wholesale"), (52, "retail"), (60, "finance"), (70, "services"), (91, "public_admin"))


def sample(m: pd.DataFrame) -> pd.DataFrame:
    return m[(m["date"] >= FIRST_FORMATION) & (m["date"] <= LAST_FORMATION)]


def run(m: pd.DataFrame, score: pd.Series) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Monthly series (indexed by holding month) and the target weights (date, key, w)."""
    m = sample(m)
    idx = m.set_index(["date", "key"])
    bench = construct.benchmark(m)
    targets = construct.holdings(bench, score, idx["company_mcap"])
    ret, dv = idx["ret_fwd"], idx["dv63"]
    rows, drift = [], pd.Series(dtype=float)
    for d, w in targets.items():
        trade = w.sub(drift, fill_value=0.0).abs()
        c = costs.one_way(dv.reindex(pd.MultiIndex.from_product([[d], trade.index])).to_numpy())
        r = ret.reindex(pd.MultiIndex.from_product([[d], w.index])).droplevel(0)
        ok = r.notna()
        gross = float((w[ok] * r[ok]).sum() / w[ok].sum())
        b = bench[bench["date"] == d].set_index("key")["w"]
        rb = ret.reindex(pd.MultiIndex.from_product([[d], b.index])).droplevel(0)
        okb = rb.notna()
        rows.append({"month": d.to_period("M") + 1, "gross": gross, "cost": float((trade.to_numpy() * c).sum()),
                     "bench": float((b[okb] * rb[okb]).sum() / b[okb].sum()), "turnover": float(trade.sum() / 2),
                     "names": len(w)})
        drift = (w[ok] * (1 + r[ok])) / (w[ok] * (1 + r[ok])).sum()
    s = pd.DataFrame(rows).set_index("month")
    s["net"] = s["gross"] - s["cost"]
    s["active_gross"], s["active"] = s["gross"] - s["bench"], s["net"] - s["bench"]
    weights = pd.concat({d: w for d, w in targets.items()}, names=["date", "key"]).rename("w").reset_index()
    return s, weights


def metrics(s: pd.DataFrame) -> dict:
    a = s["active"]
    mean, t, n = mean_nw_t(a.to_numpy(), LAGS)
    te = float(a.std() * np.sqrt(12))
    dd_months, dd = drawdown(a)
    return {"months": n, "net_active_ann": float(mean * 12), "gross_active_ann": float(s["active_gross"].mean() * 12),
            "tracking_error_ann": te, "ir_net": float(mean * 12 / te), "ir_gross": float(s["active_gross"].mean() * 12 / te),
            "active_nw_t": t, "longest_active_drawdown_months": dd_months, "max_active_drawdown": dd,
            "turnover_one_way_ann": float(s["turnover"].iloc[1:].mean() * 12), "cost_drag_ann": float(s["cost"].iloc[1:].mean() * 12),
            "names_mean": float(s["names"].mean()), "portfolio_net_ann": float(s["net"].mean() * 12),
            "bench_ann": float(s["bench"].mean() * 12), "forward_expected_ir": float(mean * 12 / te / 2)}


def sic_division(sic: pd.Series) -> pd.Series:
    lo = np.array([x for x, _ in SIC_DIVISIONS])
    names = np.array([n for _, n in SIC_DIVISIONS])
    s = (sic.astype("Float64") // 100).to_numpy(dtype=float, na_value=np.nan)
    i = np.searchsorted(lo, s, side="right") - 1
    return pd.Series(np.where(np.isfinite(s) & (i >= 0), names[np.clip(i, 0, None)], "unknown"), index=sic.index)


def active_by_sector(m: pd.DataFrame, weights: pd.DataFrame, ents: pd.DataFrame) -> dict:
    div = sic_division(ents.set_index("cik")["sic"])
    k = sample(m)[["date", "key", "cik"]]
    b = construct.benchmark(sample(m)).merge(k, on=["date", "key"])
    p = weights.merge(k, on=["date", "key"])
    agg = lambda x: x.assign(div=x["cik"].map(div).fillna("unknown")).groupby(["date", "div"])["w"].sum().unstack(fill_value=0.0)
    act = agg(p).sub(agg(b), fill_value=0.0)
    return {k: round(float(v), 4) for k, v in act.mean().sort_values().items()}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for a in ("monthly", "entities", "out"):
        ap.add_argument(f"--{a}", required=True)
    ap.add_argument("--fill-missing", type=float, help="spec v1.1: value for missing ranks (0.5); default v1 (none)")
    ap.add_argument("--spec", default="v1.1", help="card list in portfolio/specs.py (default v1.1 = the ten classic factors)")
    a = ap.parse_args(argv)
    m = pd.read_parquet(a.monthly)
    r = comp.spec_ranks(sample(m), a.spec)
    s, w = run(m, comp.composite(r, fill=a.fill_missing))
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    s.to_parquet(out / "series.parquet")
    w.to_parquet(out / "weights.parquet", index=False)
    res = {"built_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "git_head": _git_head(),
           "monthly_sha256": _sha256(a.monthly), "fill_missing": a.fill_missing, "spec": a.spec, "metrics": metrics(s),
           "active_weight_by_sic_division": active_by_sector(m, w, pd.read_parquet(a.entities)),
           "halves": {h: metrics(x) for h, x in (("first", s.iloc[:len(s) // 2]), ("second", s.iloc[len(s) // 2:]))}}
    (out / "result.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res["metrics"], indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
