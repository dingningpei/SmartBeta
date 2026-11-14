"""First-link test on the ten classic factors (FIRST_LINK_TEST_2026-11-13.md §1, preregistered).

Per cross-section: profit_{t+1} = a + b profit_t + c rank(X_t), HC1; report the sign and t of c.
Denominators: (i) contemporaneous average total assets, (ii) both years' net income over TA_t.
Run from main/:  .venv/bin/python scripts/review_v3/first_link_test.py
"""
import sys
import numpy as np, pandas as pd
import statsmodels.api as sm

sys.path.insert(0, ".")
from smart_beta.data.sources.edgar_fields import asof_matrix
from smart_beta.factors.compute import FUNCTIONS

DS = "../data_store"
FACTORS = {  # name: (class, predicted sign)
    "accruals": ("A", -1), "gpa": ("A", +1), "asset_growth": ("A", -1), "net_issuance": ("A", -1),
    "op": ("B", +1), "mom_12_1": ("B", +1), "bm": ("B", -1)}
CONTROLS = ("c_sga_ta", "c_int_ta", "c_ltd_ta", "c_rev_ta", "c_log_shares")


def wins(s):
    return s.clip(s.quantile(.01), s.quantile(.99))


def one(d, x, y, p):
    d = d[[x, y, p]].replace([np.inf, -np.inf], np.nan).dropna()
    if len(d) < 200:
        return np.nan, np.nan, len(d)
    X = sm.add_constant(pd.DataFrame({"p": wins(d[p]), "x": d[x].rank(pct=True)}))
    f = sm.OLS(wins(d[y]), X).fit(cov_type="HC1")
    return float(f.params["x"]), float(f.tvalues["x"]), len(d)


def run(panel, by, names, label, need):
    rows = []
    for name in names:
        if name not in panel:
            continue
        for spec in ("i", "ii"):
            res = [one(g, name, f"y_{spec}", f"p_{spec}") for _, g in panel.groupby(by)]
            c = np.array([r[0] for r in res]); t = np.array([r[1] for r in res]); n = int(np.nanmean([r[2] for r in res]))
            cls, sign = FACTORS.get(name, ("control", 0))
            if sign:
                hits = int(np.sum((np.sign(c) == sign) & (np.abs(t) >= 2)))
            else:
                hits = int(max(np.sum((c > 0) & (t >= 2)), np.sum((c < 0) & (t <= -2))))
            rows.append({"sample": label, "name": name, "class": cls, "pred": {1: "+", -1: "-", 0: "any"}[sign], "denom": spec,
                         "n": n, "c_mean": round(float(np.nanmean(c)), 4), "t_min": round(float(np.nanmin(t)), 1),
                         "t_med": round(float(np.nanmedian(t)), 1), "t_max": round(float(np.nanmax(t)), 1),
                         "hits": f"{hits}/{len(res)}", "pass": hits >= need})
    return pd.DataFrame(rows)


# ------------------------------------------------------------------ pre-sample: fiscal years 2012-2014 from 10-K values
ev = pd.read_parquet(f"{DS}/edgar_fundamentals/derived/fields_v1_1/events.parquet",
                     columns=["cik", "field", "period_end", "value", "form", "method", "accn"])
ent = pd.read_parquet(f"{DS}/edgar_fundamentals/derived/fields_v1_1/entities.parquet")
k = ev[ev.form.str.startswith("10-K")].drop_duplicates(["cik", "field", "period_end", "method"])
flow = k[k.method == "FY"].pivot_table(index=["cik", "period_end"], columns="field", values="value", aggfunc="first")
stock = k[(k.method == "INSTANT") & (k.field != "shares")].pivot_table(index=["cik", "period_end"], columns="field", values="value", aggfunc="first")
a = flow.join(stock, how="inner").reset_index()
acc = k[(k.field == "net_income") & (k.method == "FY")][["cik", "period_end", "accn"]]
sh = k[k.field == "shares"].groupby("accn")["value"].last().rename("shares")
a = a.merge(acc, on=["cik", "period_end"], how="left").merge(sh, on="accn", how="left")
a["fy"] = a.period_end.dt.year
a = a.sort_values(["cik", "period_end"]).drop_duplicates(["cik", "fy"], keep="last")
for col in ("interest_expense", "sga", "lt_debt", "cogs", "revenue", "operating_income", "cfo"):
    if col not in a:
        a[col] = np.nan


def shift(a, d, cols):
    b = a[["cik", "fy", "period_end"] + cols].copy()
    b["fy"] = b["fy"] - d
    return b.rename(columns={c: f"{c}_{'f' if d > 0 else 'l'}" for c in cols + ["period_end"]})


p = a.merge(shift(a, 1, ["net_income", "total_assets"]), on=["cik", "fy"]).merge(shift(a, -1, ["total_assets"]), on=["cik", "fy"])
gap_f, gap_l = (p.period_end_f - p.period_end).dt.days, (p.period_end - p.period_end_l).dt.days
p = p[gap_f.between(350, 380) & gap_l.between(350, 380)]
p = p.merge(ent[["cik", "is_financial"]], on="cik", how="left")
p = p[(p.is_financial == False) & (p.total_assets >= 1e8) & (p.total_assets_l > 0) & p.fy.between(2012, 2014)].copy()  # noqa: E712
avg, avg_f = (p.total_assets + p.total_assets_l) / 2, (p.total_assets_f + p.total_assets) / 2
p["p_i"], p["y_i"] = p.net_income / avg, p.net_income_f / avg_f
p["p_ii"], p["y_ii"] = p.net_income / p.total_assets, p.net_income_f / p.total_assets
p["accruals"] = (p.net_income - p.cfo) / avg
p["gpa"] = (p.revenue - p.cogs) / p.total_assets
p["asset_growth"] = p.total_assets / p.total_assets_l - 1
p["op"] = ((p.operating_income - p.interest_expense.fillna(0)) / p.equity).where(p.equity > 0)
p["c_sga_ta"], p["c_int_ta"], p["c_ltd_ta"] = p.sga / p.total_assets, p.interest_expense / p.total_assets, p.lt_debt / p.total_assets
p["c_rev_ta"], p["c_log_shares"] = p.revenue / p.total_assets, np.log(p.shares.where(p.shares > 0))
print("pre-sample firms per fiscal year:", p.groupby("fy").size().to_dict())
pre = run(p, "fy", list(FACTORS) + list(CONTROLS), "pre 2012-14", need=2)

# ------------------------------------------------------------------ in-sample (not blind): June cross-sections 2016-2025
m = pd.read_parquet(f"{DS}/monthly/m_v1/monthly.parquet")
m["ym"] = m.date.dt.to_period("M")
fut = m[["key", "ym", "net_income", "total_assets"]].copy(); fut["ym"] = fut["ym"] - 12
m = m.merge(fut.rename(columns={"net_income": "ni_f", "total_assets": "ta_f"}), on=["key", "ym"], how="left")
j = m[m.universe & ~m.is_financial & (m.date.dt.month == 6) & m.date.dt.year.between(2016, 2025)
      & (m.total_assets > 0) & (m.total_assets_l12 > 0)].copy()
for name in FACTORS:
    j[name] = FUNCTIONS[{"gpa": "gpa", "op": "op", "bm": "bm"}.get(name, name)](j)
dates = np.array(sorted(j.date.unique())).astype("datetime64[ns]"); keys = sorted(j.key.unique())
evk = pd.read_parquet(f"{DS}/edgar_fundamentals/derived/fields_v1_1/events.parquet", columns=["key", "field", "available", "value"])
r = j.date.map({d: i for i, d in enumerate(dates)}).to_numpy(); c = j.key.map({x: i for i, x in enumerate(keys)}).to_numpy()
extra = {f: asof_matrix(evk, f, dates, keys)[r, c] for f in ("sga", "lt_debt", "shares")}
avg, avg_f = (j.total_assets + j.total_assets_l12) / 2, (j.ta_f + j.total_assets) / 2
j["p_i"], j["y_i"] = j.net_income / avg, j.ni_f / avg_f
j["p_ii"], j["y_ii"] = j.net_income / j.total_assets, j.ni_f / j.total_assets
j["c_sga_ta"], j["c_int_ta"], j["c_ltd_ta"] = extra["sga"] / j.total_assets, j.interest_expense / j.total_assets, extra["lt_debt"] / j.total_assets
j["c_rev_ta"], j["c_log_shares"] = j.revenue / j.total_assets, np.log(np.where(extra["shares"] > 0, extra["shares"], np.nan))
j["yr"] = j.date.dt.year
print("in-sample firms per June:", j.dropna(subset=["y_i"]).groupby("yr").size().to_dict())
ins = run(j, "yr", list(FACTORS) + list(CONTROLS), "in 2016-25", need=8)

out = pd.concat([pre, ins], ignore_index=True)
pd.set_option("display.width", 200)
print(out.to_string(index=False))
out.to_csv("/dev/stdout", index=False) if "--csv" in sys.argv else None
