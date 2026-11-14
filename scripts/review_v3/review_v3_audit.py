"""Independent audit of the campaign-1 result behind REVIEW_V3_2026-11-12.md (descriptive; nothing here
selects a spec, and the per-factor table at the end must not be used to choose factors).

Run from main/:  .venv/bin/python scripts/review_v3/review_v3_audit.py
Reads ../data_store/{monthly/m_v1, campaign1/portfolio_spec_v1_1, edgar_fundamentals/derived/fields_v1_1, reference_french_*}.
"""
import json, sys
import numpy as np, pandas as pd
import statsmodels.api as sm

sys.path.insert(0, ".")
from smart_beta import factors
from smart_beta.data.qc import read_french
from smart_beta.portfolio import composite as comp, construct, backtest as bt

DS = "../data_store"
m = pd.read_parquet(f"{DS}/monthly/m_v1/monthly.parquet")
s = pd.read_parquet(f"{DS}/campaign1/portfolio_spec_v1_1/series.parquet")
ff = read_french(f"{DS}/reference_french_2026-10-27/F-F_Research_Data_5_Factors_2x3.csv")
lines = open(f"{DS}/reference_french_2026-10-14/F-F_Momentum_Factor.csv").read().splitlines()
rows = [l.split(",") for l in lines if l[:6].strip().isdigit() and len(l.split(",")[0].strip()) == 6]
mom = pd.Series({pd.Period(r[0].strip(), "M"): float(r[1]) / 100 for r in rows if float(r[1]) > -99})
ff["Mom"] = mom


def ann(x):  # mean, vol, sharpe/IR, t
    x = x.dropna()
    mu, sd = x.mean() * 12, x.std() * np.sqrt(12)
    return mu, sd, mu / sd, mu / sd * np.sqrt(len(x) / 12)


def capm(y, x):
    f = sm.OLS(y, sm.add_constant(x)).fit(cov_type="HAC", cov_kwds={"maxlags": 6})
    return f.params.iloc[1], f.params.iloc[0] * 12, f.tvalues.iloc[0]


print("== 1. reproduce the beta diagnosis (spec v1.1) ==")
rf = ff["RF"].reindex(s.index)
b, a, t = capm(s["net"] - rf, s["bench"] - rf)
print(f"beta {b:.3f}  alpha {a*100:.2f}%/yr (t {t:.2f});  active {s['active'].mean()*1200:.2f}%/yr  IR {ann(s['active'])[2]:.2f}")
print(f"bench excess {(s['bench']-rf).mean()*1200:.2f}%/yr sharpe {ann(s['bench']-rf)[2]:.2f}; port sharpe {ann(s['net']-rf)[2]:.2f}")

print("\n== 2. French factors: long history vs the project's 127 months (annualised Sharpe, t) ==")
win = ff.loc["2016-02":"2026-08"]
for name, x in (("1963-07..2015-12", ff.loc[:"2015-12"]), ("1990-01..2015-12", ff.loc["1990-01":"2015-12"]),
                ("2016-02..2026-08", win)):
    print(f"{name}: " + "  ".join(f"{c} {ann(x[c])[0]*100:5.1f}%/SR {ann(x[c])[2]:5.2f}/t {ann(x[c])[3]:5.2f}"
                                  for c in ("Mkt-RF", "SMB", "HML", "RMW", "CMA", "Mom")))
# rolling 127-month Sharpe of an equal-weight HML+RMW+CMA+Mom long-short basket: how unusual is a ~0 decade?
basket = ff[["HML", "RMW", "CMA", "Mom"]].mean(axis=1).dropna()
roll = basket.rolling(127).apply(lambda x: x.mean() / x.std() * np.sqrt(12))
print(f"EW 4-factor L/S basket: full-sample SR {ann(basket)[2]:.2f}; last 127m SR {roll.iloc[-1]:.2f}; "
      f"share of past 127m windows with SR below that: {(roll.dropna() < roll.iloc[-1]).mean():.1%}; "
      f"share with SR<0: {(roll.dropna() < 0).mean():.1%}")

print("\n== 3. power: what a 10.6-year sample can and cannot tell ==")
yrs = 127 / 12
print(f"SE of an IR estimate over {yrs:.1f}y = {1/np.sqrt(yrs):.2f};  IR needed for t=2: {2/np.sqrt(yrs):.2f}")
for ir in (0.2, 0.3, 0.5):
    print(f"  true IR {ir}: P(backtest IR<0) = {__import__('scipy.stats').stats.norm.cdf(-ir*np.sqrt(yrs)):.0%}; "
          f"years of forward ledger for t=2: {(2/ir)**2:.0f}")

print("\n== 4. where the active return sits: size buckets and sectors ==")
ms = bt.sample(m)
w = pd.read_parquet(f"{DS}/campaign1/portfolio_spec_v1_1/weights.parquet")
bench = construct.benchmark(ms)
x = bench.merge(w, on=["date", "key"], how="left", suffixes=("_b", "_p")).fillna({"w_p": 0.0})
x = x.merge(ms[["date", "key", "rank", "ret_fwd", "beta252"]], on=["date", "key"])
x["bucket"] = pd.cut(x["rank"], [0, 10, 50, 200, 500, 1000], labels=["top10", "11-50", "51-200", "201-500", "501-1000"])
xr = x.dropna(subset=["ret_fwd"])
xr = xr.merge(xr.groupby("date").apply(lambda d: (d.w_b * d.ret_fwd).sum() / d.w_b.sum(), include_groups=False).rename("rb"), on="date")
xr["rel"] = (xr.w_p - xr.w_b) * (xr.ret_fwd - xr.rb)                       # contribution relative to the benchmark return
xr["rel_beta"] = (xr.w_p - xr.w_b) * (xr.ret_fwd - xr.beta252.fillna(1) * xr.rb)
g = xr.groupby("bucket", observed=True).agg(rel_pct_yr=("rel", lambda v: v.sum() / 127 * 1200),
                                            beta_adj_pct_yr=("rel_beta", lambda v: v.sum() / 127 * 1200))
g["active_w_pct"] = xr.groupby(["date", "bucket"], observed=True).apply(
    lambda d: (d.w_p - d.w_b).sum(), include_groups=False).groupby("bucket", observed=True).mean() * 100
print(g.round(2).to_string())
wb = x.groupby("date").apply(lambda d: (d.w_b * d.beta252).sum() / d.w_b[d.beta252.notna()].sum(), include_groups=False)
wp = x.groupby("date").apply(lambda d: (d.w_p * d.beta252).sum() / d.w_p[d.beta252.notna()].sum(), include_groups=False)
print(f"ex-ante weighted beta252: bench {wb.mean():.2f}, portfolio {wp.mean():.2f}")

print("\n== 5. one textbook counterfactual: benchmark-relative tilt, beta/sector/size-neutral score ==")
specs = factors.load("classic")
r = comp.ranks(ms, specs)
score = comp.composite(r, fill=0.5).rename("score").reset_index()
ents = pd.read_parquet(f"{DS}/edgar_fundamentals/derived/fields_v1_1/entities.parquet")
div = bt.sic_division(ents.set_index("cik")["sic"])
y = bench.merge(score, on=["date", "key"], how="left").merge(
    ms[["date", "key", "cik", "company_mcap", "ret_fwd", "beta252", "dv63"]], on=["date", "key"])
y["div"] = y["cik"].map(div).fillna("unknown")


def neutral(d):
    ok = d["score"].notna() & d["beta252"].notna()
    X = pd.get_dummies(d.loc[ok, "div"], dtype=float)
    X["beta"] = d.loc[ok, "beta252"] - d.loc[ok, "beta252"].mean()
    X["lme"] = np.log(d.loc[ok, "company_mcap"]) - np.log(d.loc[ok, "company_mcap"]).mean()
    wts = d.loc[ok, "w"]
    res = sm.WLS(d.loc[ok, "score"], X, weights=wts).fit().resid   # cap-weighted residual: zero active beta/sector by construction
    z = pd.Series(0.0, index=d.index)
    z[ok] = (res / res.std()).clip(-3, 3)
    return z


y["z"] = y.groupby("date", group_keys=False).apply(neutral, include_groups=False)
out = {}
for k in (0.25, 0.5, 1.0):
    y["wt"] = (y["w"] * (1 + k * y["z"])).clip(lower=0)
    y["wt"] = y["wt"] / y.groupby("date")["wt"].transform("sum")
    rr = y.dropna(subset=["ret_fwd"])
    port = rr.groupby("date").apply(lambda d: (d.wt * d.ret_fwd).sum() / d.wt.sum(), include_groups=False)
    bm_ = rr.groupby("date").apply(lambda d: (d.w * d.ret_fwd).sum() / d.w.sum(), include_groups=False)
    W = y.pivot(index="date", columns="key", values="wt").fillna(0)
    to = (W.diff().abs().sum(axis=1) / 2).iloc[1:].mean() * 12       # ignores drift: upper-bound-ish
    act = (port - bm_)
    act.index = act.index.to_period("M") + 1
    net = act - to / 12 * 2 * 0.0007                                   # ~7 bps one-way blended
    rfx = ff["RF"].reindex(act.index)
    bx = bm_.copy(); bx.index = act.index
    beta, alpha, ta = capm(net + bx - rfx, bx - rfx)
    mu, te, ir, tt = ann(net)
    print(f"k={k}: active {mu*100:5.2f}%/yr  TE {te*100:4.2f}%  IR {ir:5.2f} (t {tt:5.2f})  beta {beta:.3f}  "
          f"alpha {alpha*100:5.2f}% (t {ta:5.2f})  turnover {to*100:.0f}%/yr  "
          f"halves IR {ann(net.iloc[:63])[2]:.2f}/{ann(net.iloc[63:])[2]:.2f}")
    out[k] = net
# per-factor version of the same construction (landscape, not a selection)
print("per-factor neutral tilt (k=0.5), IR over 127m:")
for sp in specs:
    y["score"] = y.set_index(["date", "key"]).index.map(r[sp["name"]])
    y["z1"] = y.groupby("date", group_keys=False).apply(neutral, include_groups=False)
    y["wt"] = (y["w"] * (1 + 0.5 * y["z1"])).clip(lower=0)
    y["wt"] = y["wt"] / y.groupby("date")["wt"].transform("sum")
    rr = y.dropna(subset=["ret_fwd"])
    act = rr.groupby("date").apply(lambda d: (d.wt * d.ret_fwd).sum() / d.wt.sum() - (d.w * d.ret_fwd).sum() / d.w.sum(), include_groups=False)
    mu, te, ir, tt = ann(act)
    print(f"  {sp['name']:<14} active {mu*100:5.2f}%  TE {te*100:4.2f}%  IR {ir:5.2f}")
