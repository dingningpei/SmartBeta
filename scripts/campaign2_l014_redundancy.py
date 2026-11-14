"""Campaign 2, after the L-014 result: is net_payout a renaming of the registered net_issuance (L-010)?
net_issuance needs prices, so the pre-sample redundancy gate could not see it.  Inputs only: June
cross-sections of the monthly layer, no forward profit, no returns.  Line fixed before running: R2 >= 0.5.
Run from main/:  .venv/bin/python -m scripts.campaign2_l014_redundancy"""
import numpy as np, pandas as pd
from smart_beta import factors
from smart_beta.evaluate import gates
from smart_beta.factors.compute import FUNCTIONS

m = pd.read_parquet("../data_store/monthly/m_v1/monthly.parquet")
m["ym"] = m.date.dt.to_period("M")
prev = m[["key", "ym", "equity"]].assign(ym=lambda x: x.ym + 12).rename(columns={"equity": "equity_l12"})
m = m.merge(prev, on=["key", "ym"], how="left")
j = m[m.universe & ~m.is_financial & (m.date.dt.month == 6) & m.date.dt.year.between(2016, 2025) & (m.total_assets_l12 > 0)].copy()
j["net_payout"] = (j.net_income - (j.equity - j.equity_l12)) / j.total_assets_l12
specs = factors.load("classic")
v = pd.DataFrame({s["name"]: FUNCTIONS[s["fn"]](j).replace([np.inf, -np.inf], np.nan) for s in specs})   # raw sign
v["net_payout"] = j["net_payout"]
r = v.groupby(j.date).rank(pct=True)
r.index = pd.MultiIndex.from_arrays([j.date, j.index])
print("firms per June with net_payout:", int(v.net_payout.notna().groupby(j.date).sum().mean()))
print("R2 of net_payout on the ten registered characteristics:", round(gates.redundancy_r2(r, "net_payout"), 3))
c = r.groupby(level=0).corr().xs("net_payout", level=1).mean().drop("net_payout").round(2)
print("mean rank correlation with each registered characteristic (raw sign):"); print(c.to_string())
