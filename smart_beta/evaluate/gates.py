"""Gates a logic card passes before any return is read (DECISIONS D20; none of this uses returns).

* :func:`redundancy_r2` — how much of a new characteristic the registered ones already explain.
* :func:`annual_panel` — fiscal-year fundamentals (10-K values, same CIK and period end, no as-of),
  the pre-sample for first-link tests: it needs no prices.
* :func:`first_link` — does a characteristic predict next year's profitability beyond a generic
  baseline and the card's alternative explanation?  Trial status: see
  ``docs/planning/FIRST_LINK_TEST_2026-11-13.md`` §4 for what the two runs on the ten classic factors
  could and could not show.

The first-link regression, per cross-section (OLS, HC1), under both denominators::

    profit_{t+1} = a + b profit_t + sum_k g_k rank(control_k) + c rank(X)

``(i)`` profit = net income / average total assets of its own year; ``(ii)`` both years' net income over
total assets at t.  A variable passes when, under both, at least ``need`` cross-sections have the
predicted sign with |t| >= 2.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import statsmodels.api as sm

BASELINE = ("rev_ta", "asset_growth", "log_ta")     # generic predictors of next year's profitability
R2_LINE = 0.5                                       # a new characteristic above this is not a new logic
PRE_SAMPLE_YEARS = (2012, 2014)                     # outcome through fiscal 2015, before the return sample
MIN_ASSETS = 1e8
T_LINE = 2.0


def redundancy_r2(ranks: pd.DataFrame, target: str, fill: float = 0.5) -> float:
    """Mean over dates of the R^2 of ``target`` on every other column of ``ranks`` ((date, key)-indexed
    percentile ranks); rows without the target are dropped, missing regressors count as ``fill``."""
    out = []
    for _, g in ranks.groupby(level=0):
        g = g[g[target].notna()]
        if len(g) < 30:
            continue
        y = g[target].to_numpy()
        X = np.column_stack([np.ones(len(g)), g.drop(columns=target).fillna(fill).to_numpy()])
        res = y - X @ np.linalg.lstsq(X, y, rcond=None)[0]
        out.append(1 - res.var() / y.var())
    return float(np.mean(out))


def _shift(a: pd.DataFrame, d: int, cols: list[str]) -> pd.DataFrame:
    b = a[["cik", "fy", "period_end"] + cols].copy()
    b["fy"] = b["fy"] - d
    return b.rename(columns={c: f"{c}_{'f' if d > 0 else 'l'}" for c in cols + ["period_end"]})


def annual_panel(events: pd.DataFrame, entities: pd.DataFrame, years: tuple[int, int] = PRE_SAMPLE_YEARS,
                 min_assets: float = MIN_ASSETS, lags: tuple[str, ...] = ()) -> pd.DataFrame:
    """One row per (cik, fiscal year t) for non-financials with total assets >= ``min_assets``: the
    year's 10-K fields, total assets of t-1 and t+1, revenue of t-1, net income of t+1 (consecutive
    fiscal years only), the two profit pairs ``p_i, y_i`` / ``p_ii, y_ii`` and the baseline controls.

    ``lags`` (needs the ``concept`` column) adds ``<field>_l`` = the field one fiscal year earlier and
    ``<field>_same`` = both years report it under the same XBRL concept: a difference across a concept
    switch is not a change in the business.  Rows are never dropped for a missing lag."""
    k = events[events["form"].str.startswith("10-K")].drop_duplicates(["cik", "field", "period_end", "method"])
    flow = k[k["method"] == "FY"].pivot_table(index=["cik", "period_end"], columns="field", values="value", aggfunc="first")
    stock = k[(k["method"] == "INSTANT") & (k["field"] != "shares")].pivot_table(
        index=["cik", "period_end"], columns="field", values="value", aggfunc="first")
    a = flow.join(stock, how="inner").reset_index()
    a["fy"] = a["period_end"].dt.year
    a = a.sort_values(["cik", "period_end"]).drop_duplicates(["cik", "fy"], keep="last")
    p = a.merge(_shift(a, 1, ["net_income", "total_assets"]), on=["cik", "fy"]).merge(
        _shift(a, -1, ["total_assets", "revenue"]), on=["cik", "fy"])
    gap_f, gap_l = (p["period_end_f"] - p["period_end"]).dt.days, (p["period_end"] - p["period_end_l"]).dt.days
    p = p[gap_f.between(350, 380) & gap_l.between(350, 380)].merge(entities[["cik", "is_financial"]], on="cik", how="left")
    if lags:
        conc = k[k["field"].isin(lags)].pivot_table(index=["cik", "period_end"], columns="field", values="concept",
                                                    aggfunc="first").add_suffix("_concept").reset_index()
        b = a.merge(conc, on=["cik", "period_end"], how="left")
        cols = [c for f in lags for c in (f, f"{f}_concept") if c in b]
        prev = b[["cik", "fy"] + cols].assign(fy=lambda x: x["fy"] + 1).rename(columns={c: f"{c}_l" for c in cols})
        p = p.merge(b[["cik", "fy"] + [c for c in cols if c.endswith("_concept")]], on=["cik", "fy"], how="left")
        p = p.merge(prev[["cik", "fy"] + [c for c in prev if c.endswith("_l") and c not in p]], on=["cik", "fy"], how="left")
        for f in lags:
            if f"{f}_concept" in p:
                p[f"{f}_same"] = p[f"{f}_concept"].notna() & (p[f"{f}_concept"] == p[f"{f}_concept_l"])
    p = p[(p["is_financial"] == False) & (p["total_assets"] >= min_assets) & (p["total_assets_l"] > 0)  # noqa: E712
          & p["fy"].between(*years)].reset_index(drop=True)
    avg, avg_f = (p["total_assets"] + p["total_assets_l"]) / 2, (p["total_assets_f"] + p["total_assets"]) / 2
    p["p_i"], p["y_i"] = p["net_income"] / avg, p["net_income_f"] / avg_f
    p["p_ii"], p["y_ii"] = p["net_income"] / p["total_assets"], p["net_income_f"] / p["total_assets"]
    p["avg_assets"] = avg
    p["rev_ta"], p["log_ta"] = p["revenue"] / p["total_assets"], np.log(p["total_assets"])
    p["asset_growth"] = p["total_assets"] / p["total_assets_l"] - 1
    p["sales_growth"] = (p["revenue"] / p["revenue_l"] - 1).where(p["revenue_l"] > 0)
    return p


def _wins(s: pd.Series) -> pd.Series:
    return s.clip(s.quantile(.01), s.quantile(.99))


def _one(d: pd.DataFrame, x: str, y: str, p: str, controls: list[str]) -> tuple[float, float, int]:
    d = d[list(dict.fromkeys([x, y, p] + controls))].replace([np.inf, -np.inf], np.nan).dropna()
    if len(d) < 200:
        return np.nan, np.nan, len(d)
    X = pd.DataFrame({"p": _wins(d[p])})
    for c in controls:
        if c != x:
            X[c] = d[c].rank(pct=True)
    X["x"] = d[x].rank(pct=True)
    f = sm.OLS(_wins(d[y]), sm.add_constant(X)).fit(cov_type="HC1")
    return float(f.params["x"]), float(f.tvalues["x"]), len(d)


def first_link(panel: pd.DataFrame, x: str, sign: int, controls: tuple[str, ...] | list[str] = BASELINE,
               by: str = "fy", need: int = 2) -> dict:
    """Hits per denominator and the verdict for characteristic ``x`` with predicted ``sign`` (+1 / -1;
    0 = either direction, for a negative control)."""
    out: dict = {"x": x, "sign": sign, "controls": list(controls), "pass": True}
    for spec in ("i", "ii"):
        res = [_one(g, x, f"y_{spec}", f"p_{spec}", list(controls)) for _, g in panel.groupby(by)]
        c, t = np.array([r[0] for r in res]), np.array([r[1] for r in res])
        if sign:
            hits = int(np.sum((np.sign(c) == sign) & (np.abs(t) >= T_LINE)))
        else:
            hits = int(max(np.sum((c > 0) & (t >= T_LINE)), np.sum((c < 0) & (t <= -T_LINE))))
        out[spec] = {"hits": hits, "of": len(res), "t": [round(float(v), 2) for v in t], "n": int(np.nanmean([r[2] for r in res])), "n_min": int(min(r[2] for r in res))}
        out["pass"] = bool(out["pass"] and hits >= need)
    return out
