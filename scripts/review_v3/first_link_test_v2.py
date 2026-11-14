"""First-link test, stricter version (FIRST_LINK_TEST_2026-11-13.md §3, preregistered at acd74aa).

One change from v1: control variables.  Per cross-section OLS (HC1):
  T1: profit_{t+1} ~ profit_t + rank(rev/TA) + rank(asset growth) + rank(log TA) + rank(X)
  T2: profit_{t+1} ~ profit_t + rank(rev/TA) + rank(log TA) + rank(sales growth) + rank(X)
A variable passes when, under both denominators, at least 2 of 3 cross-sections have the predicted sign
(controls: one common sign) with |t| >= 2.  Secondary: pooled, year dummies, firm-clustered t.
Run from main/:  .venv/bin/python scripts/review_v3/first_link_test_v2.py [--shuffle]
"""
import sys
import numpy as np, pandas as pd
import statsmodels.api as sm

sys.path.insert(0, ".")
from smart_beta.factors.compute import FUNCTIONS

DS = "../data_store"
SHUFFLE = "--shuffle" in sys.argv
LOGICS = {"accruals": ("T1", -1), "gpa": ("T1", +1), "asset_growth": ("T2", -1)}
CONTROLS = [f"c_{a}_{b}" for b in ("ta", "rev") for a in ("cogs", "sga", "int", "eq", "ltd")]
CTRL = {"T1": ["rev_ta", "asset_growth", "log_ta"], "T2": ["rev_ta", "log_ta", "sales_growth"]}


def wins(s):
    return s.clip(s.quantile(.01), s.quantile(.99))


def design(d, x, y, p, ctrl):
    cols = list(dict.fromkeys([x, y, p] + ctrl))
    d = d[cols].replace([np.inf, -np.inf], np.nan).dropna()
    X = pd.DataFrame({"p": wins(d[p])})
    for c in ctrl:
        if c != x:
            X[c] = d[c].rank(pct=True)
    X["x"] = d[x].rank(pct=True)
    return wins(d[y]), X, d.index


def one(d, x, y, p, ctrl):
    yy, X, _ = design(d, x, y, p, ctrl)
    if len(yy) < 200:
        return np.nan, np.nan, len(yy)
    f = sm.OLS(yy, sm.add_constant(X)).fit(cov_type="HC1")
    return float(f.params["x"]), float(f.tvalues["x"]), len(yy)


def pooled(panel, by, firm, x, y, p, ctrl):
    ys, Xs, gs = [], [], []
    for k, g in panel.groupby(by):
        yy, X, idx = design(g, x, y, p, ctrl)
        X[f"fe_{k}"] = 1.0
        ys.append(yy); Xs.append(X); gs.append(panel.loc[idx, firm])
    X = pd.concat(Xs).fillna(0.0)
    f = sm.OLS(pd.concat(ys), X).fit(cov_type="cluster", cov_kwds={"groups": pd.concat(gs).astype("category").cat.codes.to_numpy()})
    return float(f.tvalues["x"])


def hits(c, t, sign):
    if sign:
        return int(np.sum((np.sign(c) == sign) & (np.abs(t) >= 2)))
    return int(max(np.sum((c > 0) & (t >= 2)), np.sum((c < 0) & (t <= -2))))


def run(panel, by, firm, names, test, need, label):
    rows = []
    for name in names:
        cls, sign = ("logic", LOGICS[name][1]) if name in LOGICS else (("logic*", -1) if name == "net_issuance" else ("control", 0))
        row = {"sample": label, "test": test, "name": name, "class": cls, "pred": {1: "+", -1: "-", 0: "any"}[sign]}
        ok = True
        for spec in ("i", "ii"):
            res = [one(g, name, f"y_{spec}", f"p_{spec}", CTRL[test]) for _, g in panel.groupby(by)]
            c = np.array([r[0] for r in res]); t = np.array([r[1] for r in res])
            h = hits(c, t, sign)
            row[f"n_{spec}"] = int(np.nanmean([r[2] for r in res]))
            row[f"hits_{spec}"] = f"{h}/{len(res)}"; row[f"tmed_{spec}"] = round(float(np.nanmedian(t)), 1)
            row[f"tpool_{spec}"] = round(pooled(panel, by, firm, name, f"y_{spec}", f"p_{spec}", CTRL[test]), 1)
            ok &= h >= need
        row["pass"] = bool(ok)
        rows.append(row)
    return pd.DataFrame(rows)


def shuffle(panel, by):
    rng = np.random.default_rng(20261114)
    out = panel.copy()
    for _, idx in panel.groupby(by).groups.items():
        perm = rng.permutation(len(idx))
        out.loc[idx, ["y_i", "y_ii"]] = panel.loc[idx, ["y_i", "y_ii"]].to_numpy()[perm]
    return out


# ------------------------------------------------------------------ pre-sample: fiscal years 2012-2014 from 10-K values
ev = pd.read_parquet(f"{DS}/edgar_fundamentals/derived/fields_v1_1/events.parquet",
                     columns=["cik", "field", "period_end", "value", "form", "method"])
ent = pd.read_parquet(f"{DS}/edgar_fundamentals/derived/fields_v1_1/entities.parquet")
k = ev[ev.form.str.startswith("10-K")].drop_duplicates(["cik", "field", "period_end", "method"])
flow = k[k.method == "FY"].pivot_table(index=["cik", "period_end"], columns="field", values="value", aggfunc="first")
stock = k[(k.method == "INSTANT") & (k.field != "shares")].pivot_table(index=["cik", "period_end"], columns="field", values="value", aggfunc="first")
a = flow.join(stock, how="inner").reset_index()
a["fy"] = a.period_end.dt.year
a = a.sort_values(["cik", "period_end"]).drop_duplicates(["cik", "fy"], keep="last")


def shift(a, d, cols):
    b = a[["cik", "fy", "period_end"] + cols].copy()
    b["fy"] = b["fy"] - d
    return b.rename(columns={c: f"{c}_{'f' if d > 0 else 'l'}" for c in cols + ["period_end"]})


p = a.merge(shift(a, 1, ["net_income", "total_assets"]), on=["cik", "fy"]).merge(shift(a, -1, ["total_assets", "revenue"]), on=["cik", "fy"])
gap_f, gap_l = (p.period_end_f - p.period_end).dt.days, (p.period_end - p.period_end_l).dt.days
p = p[gap_f.between(350, 380) & gap_l.between(350, 380)].merge(ent[["cik", "is_financial"]], on="cik", how="left")
p = p[(p.is_financial == False) & (p.total_assets >= 1e8) & (p.total_assets_l > 0) & p.fy.between(2012, 2014)].reset_index(drop=True)  # noqa: E712
avg, avg_f = (p.total_assets + p.total_assets_l) / 2, (p.total_assets_f + p.total_assets) / 2
p["p_i"], p["y_i"] = p.net_income / avg, p.net_income_f / avg_f
p["p_ii"], p["y_ii"] = p.net_income / p.total_assets, p.net_income_f / p.total_assets
p["accruals"] = (p.net_income - p.cfo) / avg
p["gpa"] = (p.revenue - p.cogs) / p.total_assets
p["asset_growth"] = p.total_assets / p.total_assets_l - 1
p["rev_ta"], p["log_ta"] = p.revenue / p.total_assets, np.log(p.total_assets)
p["sales_growth"] = (p.revenue / p.revenue_l - 1).where(p.revenue_l > 0)
num = {"cogs": p.cogs, "sga": p.sga, "int": p.interest_expense, "eq": p.equity, "ltd": p.lt_debt}
for nm, v in num.items():
    p[f"c_{nm}_ta"], p[f"c_{nm}_rev"] = v / p.total_assets, (v / p.revenue).where(p.revenue > 0)
if SHUFFLE:
    p = shuffle(p, "fy")
print("shuffled outcome" if SHUFFLE else "real outcome", "| pre-sample firms per fiscal year:", p.groupby("fy").size().to_dict())
out = [run(p, "fy", "cik", ["accruals", "gpa"] + CONTROLS, "T1", 2, "pre"),
       run(p, "fy", "cik", ["asset_growth"] + CONTROLS, "T2", 2, "pre")]

# ------------------------------------------------------------------ in-sample (not blind, not counted): net issuance, T1
m = pd.read_parquet(f"{DS}/monthly/m_v1/monthly.parquet")
m["ym"] = m.date.dt.to_period("M")
fut = m[["key", "ym", "net_income", "total_assets"]].copy(); fut["ym"] = fut["ym"] - 12
m = m.merge(fut.rename(columns={"net_income": "ni_f", "total_assets": "ta_f"}), on=["key", "ym"], how="left")
j = m[m.universe & ~m.is_financial & (m.date.dt.month == 6) & m.date.dt.year.between(2016, 2025)
      & (m.total_assets > 0) & (m.total_assets_l12 > 0)].reset_index(drop=True)
avg, avg_f = (j.total_assets + j.total_assets_l12) / 2, (j.ta_f + j.total_assets) / 2
j["p_i"], j["y_i"] = j.net_income / avg, j.ni_f / avg_f
j["p_ii"], j["y_ii"] = j.net_income / j.total_assets, j.ni_f / j.total_assets
j["net_issuance"], j["asset_growth"] = FUNCTIONS["net_issuance"](j), FUNCTIONS["asset_growth"](j)
j["rev_ta"], j["log_ta"], j["yr"] = j.revenue / j.total_assets, np.log(j.total_assets), j.date.dt.year
if SHUFFLE:
    j = shuffle(j, "yr")
out.append(run(j, "yr", "key", ["net_issuance"], "T1", 8, "in (not blind)"))

res = pd.concat(out, ignore_index=True)
pd.set_option("display.width", 220)
print(res.to_string(index=False))
c1 = res[(res["class"] == "control") & (res.test == "T1")]; c2 = res[(res["class"] == "control") & (res.test == "T2")]
print(f"\nk (controls passing T1) = {int(c1['pass'].sum())}/{len(c1)};  controls passing T2 = {int(c2['pass'].sum())}/{len(c2)};  "
      f"L (logics passing) = {int(res[res['class'] == 'logic']['pass'].sum())}/3")
