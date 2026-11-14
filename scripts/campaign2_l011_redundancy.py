"""Campaign 2: L-011 against all ten registered characteristics on the monthly layer (the pre-sample gate
could not see the six price-based ones).  Inputs only; line fixed before running: R2 >= 0.5 closes the card.
Run from main/:  .venv/bin/python -m scripts.campaign2_l011_redundancy"""
import numpy as np, pandas as pd
from smart_beta import factors
from smart_beta.evaluate import gates
from smart_beta.factors.compute import FUNCTIONS

m = pd.read_parquet("../data_store/monthly/m_v1_1/monthly.parquet")
u = m[m.universe & (m.date >= "2016-01-01") & (m.date <= "2026-07-31")]
v = pd.DataFrame({s["name"]: FUNCTIONS[s["fn"]](u).replace([np.inf, -np.inf], np.nan) for s in factors.load("classic")})
v["margin_mix"] = FUNCTIONS["margin_mix"](u)
n = v.margin_mix.notna().groupby(u.date).sum()
print("valid names per month: mean %.0f, min %d (%s), months below 300: %d" % (n.mean(), n.min(), n.idxmin().date(), int((n < 300).sum())))
r = v.groupby(u.date).rank(pct=True)
r.index = pd.MultiIndex.from_arrays([u.date, u.index])
print("R2 of margin_mix on the ten registered characteristics:", round(gates.redundancy_r2(r, "margin_mix"), 3))
print(r.groupby(level=0).corr().xs("margin_mix", level=1).mean().drop("margin_mix").round(2).to_string())
