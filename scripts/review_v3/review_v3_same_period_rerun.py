"""REVIEW_V3 §1.5 item 4: mask factor inputs that are from different reporting periods (> 5 days apart)
or older than 15 months, then rerun portfolio spec v1.1.  Run from main/ (read-only)."""
import sys
import numpy as np, pandas as pd
import statsmodels.api as sm
sys.path.insert(0, ".")
from smart_beta import factors
from smart_beta.data.sources.edgar_fields import asof_matrix
from smart_beta.data.qc import read_french
from smart_beta.portfolio import composite as comp, backtest as bt

DS = "../data_store"
ev = pd.read_parquet(f"{DS}/edgar_fundamentals/derived/fields_v1_1/events.parquet")
m = pd.read_parquet(f"{DS}/monthly/m_v1/monthly.parquet")
u = bt.sample(m); u = u[u.universe]
dates = np.array(sorted(u.date.unique())).astype("datetime64[ns]"); keys = sorted(u.key.unique())
r = u.date.map({d: i for i, d in enumerate(dates)}).to_numpy(); c = u.key.map({k: j for j, k in enumerate(keys)}).to_numpy()
pe = {f: asof_matrix(ev, f, dates, keys, column="period_end")[r, c]
      for f in ("revenue", "cogs", "operating_income", "equity", "total_assets", "net_income", "cfo")}
dn = u.date.to_numpy().astype("datetime64[ns]")
days = lambda a, b: np.abs((a - b).astype("timedelta64[D]").astype(float))
age = lambda f: (dn - pe[f]).astype("timedelta64[D]").astype(float)
bad = {"cogs": (days(pe["cogs"], pe["revenue"]) > 5) | (age("cogs") > 456) | (days(pe["revenue"], pe["total_assets"]) > 5),
       "operating_income": (days(pe["operating_income"], pe["equity"]) > 5) | (age("operating_income") > 456),
       "cfo": (days(pe["net_income"], pe["cfo"]) > 5) | (days(pe["net_income"], pe["total_assets"]) > 5) | (age("net_income") > 456)}
m2 = m.copy()
for col, mask in bad.items():
    print(f"{col}: masked {100 * (mask & u[col].notna().to_numpy()).sum() / u[col].notna().sum():.1f}% of universe rows with a value")
    m2.loc[u.index[mask], col] = np.nan
ff = read_french(f"{DS}/reference_french_2026-10-27/F-F_Research_Data_5_Factors_2x3.csv")
specs = factors.load("classic"); out = {}
for name, mm in (("as built", m), ("same-period + 15-month cap", m2)):
    s, _ = bt.run(mm, comp.composite(comp.ranks(bt.sample(mm), specs), fill=0.5)); out[name] = s
    x = bt.metrics(s); rf = ff["RF"].reindex(s.index)
    f = sm.OLS(s["net"] - rf, sm.add_constant(s["bench"] - rf)).fit()
    print(f"{name:<28} net active {x['net_active_ann']*100:6.2f}%  IR {x['ir_net']:6.3f}  beta {f.params.iloc[1]:.3f}")
print("corr of active returns:", round(float(out["as built"]["active"].corr(out["same-period + 15-month cap"]["active"])), 4))
