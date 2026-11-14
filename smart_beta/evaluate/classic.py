"""Factor card statistics for the classic (base) factors (``docs/campaigns/1.md`` §1).

Per factor, on the monthly layer's universe, formations 2016-01 .. 2026-07 (holding one month):

* quintile sorts with universe breakpoints, EW and VW (weight = formation ``company_mcap``),
  direction-signed so Q5 is the favoured end; long-short = Q5 - Q1;
* **primary statistic** (fixed in §1): VW long-short mean and Newey-West t (6 lags);
* descriptive only: EW long-short, CAPM / FF3 / FF5 alphas (French monthly factors, NW t), FM
  slope on the cross-sectional z-scored rank controlling for z-scored log ME, the two halves of
  the sample, VW long-short inside company_mcap terciles, longest drawdown duration and depth,
  VW one-sided leg turnover and break-even one-way cost, correlation with the other factors;
* empirical-Bayes shrinkage of the VW long-short means across the factors evaluated together
  (normal prior on the cross-section of means, NW standard errors).

Usage (from main/)::

    .venv/bin/python -m smart_beta.evaluate.classic --monthly ../data_store/monthly/m_v1/monthly.parquet \\
        --french5 ../data_store/reference_french_2026-10-27/F-F_Research_Data_5_Factors_2x3.csv \\
        --french-mom ../data_store/reference_french_2026-10-14/F-F_Momentum_Factor.csv \\
        --out ../data_store/campaign1/cards [--only mom_12_1]
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.api as sm

from smart_beta import factors
from smart_beta.evaluate.stats import mean_nw_t
from smart_beta.data.qc import read_french
from smart_beta.data.sources.edgar_fields import _git_head, _sha256
from smart_beta.factors.compute import FUNCTIONS

FIRST_FORMATION = "2016-01-01"
LAST_FORMATION = "2026-07-31"
LAGS = 6
GROUPS = 5


def frame(m: pd.DataFrame, spec: dict) -> pd.DataFrame:
    """Universe rows in the sample with the direction-signed factor value ``v`` (finite only)."""
    u = m[m["universe"] & (m["date"] >= FIRST_FORMATION) & (m["date"] <= LAST_FORMATION)]
    v = FUNCTIONS[spec["fn"]](u) * spec["direction"]
    return u.assign(v=v.replace([np.inf, -np.inf], np.nan)).dropna(subset=["v"])


def bucket(x: pd.Series, by: pd.Series, groups: int) -> pd.Series:
    """1..groups within each ``by`` group, by rank (ties broken by order)."""
    pct = x.groupby(by).rank(method="first", pct=True)
    return np.ceil(pct * groups).astype(int).clip(1, groups)


def portfolio_returns(f: pd.DataFrame, by: list[str], groups: int = GROUPS) -> pd.DataFrame:
    """(date[, extra by], q) -> ew, vw, n over the rows with a forward return."""
    keys = [f[c] for c in by]
    f = f.assign(q=bucket(f["v"], keys if len(keys) > 1 else keys[0], groups)).dropna(subset=["ret_fwd"])
    f = f.assign(wr=f["ret_fwd"] * f["company_mcap"])
    g = f.groupby(by + ["q"])
    out = pd.DataFrame({"ew": g["ret_fwd"].mean(), "vw": g["wr"].sum() / g["company_mcap"].sum(), "n": g.size()})
    return out


def long_short(pr: pd.DataFrame, col: str, groups: int = GROUPS) -> pd.Series:
    w = pr[col].unstack("q")
    return w[groups] - w[1]


def leg_turnover(f: pd.DataFrame, q: int) -> float:
    """Mean one-sided VW turnover of quintile ``q`` (0.5 x sum |w_t - w_t-1|, formation weights)."""
    f = f.assign(q=bucket(f["v"], f["date"], GROUPS))
    leg = f[f["q"] == q]
    w = (leg["company_mcap"] / leg.groupby("date")["company_mcap"].transform("sum")).to_numpy()
    W = pd.Series(w, index=pd.MultiIndex.from_arrays([leg["date"], leg["key"]])).unstack(fill_value=0.0)
    return float((W.diff().abs().sum(axis=1).iloc[1:] / 2).mean())


def alpha(ls: pd.Series, ff: pd.DataFrame, cols: list[str]) -> tuple[float, float]:
    d = pd.concat([ls.rename("y"), ff[cols]], axis=1, join="inner").dropna()
    fit = sm.OLS(d["y"], sm.add_constant(d[cols])).fit(cov_type="HAC", cov_kwds={"maxlags": LAGS})
    return float(fit.params["const"]), float(fit.tvalues["const"])


def fama_macbeth(f: pd.DataFrame) -> tuple[float, float]:
    """Mean monthly slope on z(rank v) with z(log ME) as control, NW t."""
    f = f.dropna(subset=["ret_fwd"])
    z = lambda s: (s - s.groupby(f["date"]).transform("mean")) / s.groupby(f["date"]).transform("std")
    x1, x2 = z(f["v"].groupby(f["date"]).rank()), z(np.log(f["company_mcap"]))
    slopes = []
    for d, idx in f.groupby("date").groups.items():
        X = np.column_stack([np.ones(len(idx)), x1.loc[idx], x2.loc[idx]])
        slopes.append(np.linalg.lstsq(X, f.loc[idx, "ret_fwd"].to_numpy(), rcond=None)[0][1])
    mean, t, _ = mean_nw_t(np.array(slopes), LAGS)
    return mean, t


def drawdown(ls: pd.Series) -> tuple[int, float]:
    """(longest run of months below the previous peak, max drawdown) of the compounded series."""
    w = (1 + ls.fillna(0)).cumprod()
    peak = np.maximum.accumulate(np.r_[1.0, w.to_numpy()])[1:]
    under = w.to_numpy() < peak
    longest = run = 0
    for u in under:
        run = run + 1 if u else 0
        longest = max(longest, run)
    return longest, float((w / peak - 1).min())


def card(m: pd.DataFrame, spec: dict, ff: pd.DataFrame) -> tuple[dict, pd.DataFrame]:
    f = frame(m, spec)
    pr = portfolio_returns(f, ["date"])
    month = lambda s: s.set_axis(s.index.to_period("M") + 1)            # holding month
    vw, ew = month(long_short(pr, "vw")), month(long_short(pr, "ew"))
    mean, t, n = mean_nw_t(vw.to_numpy(), LAGS)
    half = len(vw) // 2
    terc = f.assign(size3=bucket(f["company_mcap"], f["date"], 3))
    ptr = portfolio_returns(terc, ["date", "size3"])
    to_long, to_short = leg_turnover(f, GROUPS), leg_turnover(f, 1)
    dd_months, dd = drawdown(vw)
    s = {"name": spec["name"], "title": spec["title"], "hypothesis": spec["hypothesis"], "direction": spec["direction"],
         "months": n, "stocks_per_month": round(float(f.groupby("date").size().mean())),
         "vw_mean": mean, "vw_t": t, "vw_sharpe_ann": float(vw.mean() / vw.std() * np.sqrt(12)),
         "exists_t_ge_2": bool(t >= 2),
         "ew_mean": float(ew.mean()), "ew_t": mean_nw_t(ew.to_numpy(), LAGS)[1],
         "vw_quintile_means": [float(x) for x in pr["vw"].unstack("q").mean()],
         "capm_alpha": alpha(vw, ff, ["Mkt-RF"]), "ff3_alpha": alpha(vw, ff, ["Mkt-RF", "SMB", "HML"]),
         "ff5_alpha": alpha(vw, ff, ["Mkt-RF", "SMB", "HML", "RMW", "CMA"]),
         "fm_slope": fama_macbeth(f),
         "first_half": mean_nw_t(vw.iloc[:half].to_numpy(), LAGS)[:2], "second_half": mean_nw_t(vw.iloc[half:].to_numpy(), LAGS)[:2],
         "size_terciles_vw": {int(k): mean_nw_t(long_short(g.droplevel("size3"), "vw").to_numpy(), LAGS)[:2]
                              for k, g in ptr.groupby(level="size3")},
         "longest_drawdown_months": dd_months, "max_drawdown": dd,
         "turnover_long": to_long, "turnover_short": to_short,
         "breakeven_cost_bps": float(mean / (2 * (to_long + to_short)) * 1e4)}
    series = pd.DataFrame({"vw_ls": vw, "ew_ls": ew})
    return s, series


def shrink(means: np.ndarray, ses: np.ndarray) -> np.ndarray:
    """Normal-normal empirical Bayes: shrink each mean towards the cross-sectional mean."""
    mu = means.mean()
    tau2 = max(0.0, float(means.var(ddof=1) - (ses ** 2).mean()))
    return mu + tau2 / (tau2 + ses ** 2) * (means - mu)


def read_french_mom(path: str | Path) -> pd.Series:
    lines = Path(path).read_text().splitlines()
    start = next(i for i, l in enumerate(lines) if l.strip().startswith(",Mom"))
    rows = []
    for l in lines[start + 1:]:
        p = l.split(",")
        if len(p) != 2 or len(p[0].strip()) != 6:
            break
        rows.append((p[0].strip(), float(p[1]) / 100))
    return pd.Series(dict(rows)).set_axis(pd.PeriodIndex([r[0] for r in rows], freq="M"))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for a in ("monthly", "french5", "french-mom", "out"):
        ap.add_argument(f"--{a}", required=True)
    ap.add_argument("--only", nargs="*", help="factor names (default: all of the family)")
    ap.add_argument("--family", default="classic", help="factor family directory (classic | batch1)")
    a = ap.parse_args(argv)
    m = pd.read_parquet(a.monthly)
    ff = read_french(a.french5)
    specs = [s for s in factors.load(a.family) if not a.only or s["name"] in a.only]
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    cards, series = [], {}
    for spec in specs:
        s, ser = card(m, spec, ff)
        cards.append(s)
        series[spec["name"]] = ser["vw_ls"]
        ser.to_parquet(out / f"{spec['name']}_series.parquet")
    vw = pd.DataFrame(series)
    if len(cards) > 1:
        ses = np.array([c["vw_mean"] / c["vw_t"] for c in cards])
        for c, x in zip(cards, shrink(np.array([c["vw_mean"] for c in cards]), ses)):
            c["vw_mean_shrunk"] = float(x)
    corr = vw.corr()
    for c in cards:
        c["corr_with_others"] = {k: round(float(v), 3) for k, v in corr[c["name"]].drop(c["name"]).items()}
    mom = read_french_mom(a.french_mom)
    check = {}
    if "mom_12_1" in vw:
        check["mom_vs_french_r"] = float(pd.concat([vw["mom_12_1"], mom], axis=1, join="inner").corr().iloc[0, 1])
    for name, col in (("bm", "HML"), ("op", "RMW"), ("asset_growth", "CMA")):
        if name in vw:
            check[f"{name}_vs_french_{col}_r"] = float(pd.concat([vw[name], ff[col]], axis=1, join="inner").corr().iloc[0, 1])
    res = {"built_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "git_head": _git_head(),
           "monthly_sha256": _sha256(a.monthly), "checks": check, "cards": cards}
    (out / ("cards.json" if not a.only else f"cards_{'_'.join(a.only)}.json")).write_text(json.dumps(res, indent=1, default=float))
    print(json.dumps({"checks": check}, indent=1))
    for c in cards:
        print(f"{c['hypothesis']:>2} {c['name']:<13} VW {c['vw_mean'] * 100:6.2f}%/mo t {c['vw_t']:5.2f} | EW {c['ew_mean'] * 100:6.2f} t {c['ew_t']:5.2f}"
              f" | FF5a {c['ff5_alpha'][0] * 100:6.2f} t {c['ff5_alpha'][1]:5.2f} | DD {c['longest_drawdown_months']:3d}m"
              f" | TO {c['turnover_long']:.2f}/{c['turnover_short']:.2f} | n {c['stocks_per_month']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
