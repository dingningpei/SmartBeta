"""Campaign 2: is the monthly margin_mix the characteristic the first link tested?  Inputs only.
At a fiscal year end the TTM value is the annual value, so for the same CIK the monthly-layer value at a
row whose revenue period end is that fiscal year end should equal the annual-panel value.
Line fixed before running: at least 95% of the pairs agree within 1e-6.
Run from main/:  .venv/bin/python -m scripts.campaign2_l011_fidelity"""
import numpy as np, pandas as pd
from smart_beta.evaluate import gates
from smart_beta.factors.compute import FUNCTIONS

DS = "../data_store"
ev = pd.read_parquet(f"{DS}/edgar_fundamentals/derived/fields_v1_1/events.parquet", columns=["cik", "field", "period_end", "value", "form", "method", "concept"])
p = gates.annual_panel(ev, pd.read_parquet(f"{DS}/edgar_fundamentals/derived/fields_v1_1/entities.parquet"), years=(2016, 2024),
                       lags=("revenue", "cogs", "net_income"))
same = np.logical_and.reduce([p[f"{f}_same"] for f in ("revenue", "cogs", "net_income")])
pos = (p.revenue > 0) & (p.revenue_l > 0)
p["annual"] = (2 * ((p.revenue - p.cogs) / p.revenue - (p.revenue_l - p.cogs_l) / p.revenue_l)
               - (p.net_income / p.revenue - p.net_income_l / p.revenue_l)).where(pos & same)
m = pd.read_parquet(f"{DS}/monthly/m_v1_1/monthly.parquet")
m["monthly"] = FUNCTIONS["margin_mix"](m)
first = m.dropna(subset=["revenue_pe"]).sort_values("date").drop_duplicates(["cik", "revenue_pe"])
x = p[["cik", "period_end", "annual"]].merge(first[["cik", "revenue_pe", "monthly"]], left_on=["cik", "period_end"], right_on=["cik", "revenue_pe"])
both = x.dropna(subset=["annual", "monthly"])
agree = np.isclose(both.annual, both.monthly, rtol=1e-6, atol=1e-9)
print(f"fiscal-year rows matched to a monthly row: {len(x)}; annual has a value {int(x.annual.notna().sum())}; monthly has a value {int(x.monthly.notna().sum())}; both {len(both)}")
print(f"agree within 1e-6: {agree.mean():.2%};  rank correlation on the rest of the pairs: {both.annual.corr(both.monthly, method='spearman'):.4f}")
print("annual value but monthly missing:", int((x.annual.notna() & x.monthly.isna()).sum()), "| monthly value but annual missing:", int((x.annual.isna() & x.monthly.notna()).sum()))
