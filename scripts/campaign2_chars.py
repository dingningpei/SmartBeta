"""Campaign 2 batch-1 characteristics on the fiscal-year pre-sample panel (definitions: docs/campaigns/2.md)."""
import numpy as np
import pandas as pd
from smart_beta.evaluate import gates

DS = "../data_store/edgar_fundamentals/derived/fields_v1_1"
LAGS = ("revenue", "cogs", "net_income", "lt_debt", "interest_expense", "total_assets", "sga", "equity")


def build() -> pd.DataFrame:
    ev = pd.read_parquet(f"{DS}/events.parquet", columns=["cik", "field", "period_end", "value", "form", "method", "concept"])
    p = gates.annual_panel(ev, pd.read_parquet(f"{DS}/entities.parquet"), lags=LAGS)
    same = lambda *fs: np.logical_and.reduce([p[f"{f}_same"] for f in fs])
    pos = (p.revenue > 0) & (p.revenue_l > 0)
    gm, gm_l = (p.revenue - p.cogs) / p.revenue, (p.revenue_l - p.cogs_l) / p.revenue_l
    nm, nm_l = p.net_income / p.revenue, p.net_income_l / p.revenue_l
    p["margin_mix"] = (2 * (gm - gm_l) - (nm - nm_l)).where(pos & same("revenue", "cogs", "net_income"))
    p["d_turnover"] = (p.revenue / p.total_assets - p.revenue_l / p.total_assets_l).where(same("revenue"))
    p["debt_growth"] = ((p.lt_debt - p.lt_debt_l) / p.total_assets_l).where(same("lt_debt"))
    p["d_interest"] = ((p.interest_expense - p.interest_expense_l) / p.total_assets_l).where(same("interest_expense"))
    r = p[["debt_growth", "d_interest"]].groupby(p.fy).rank(pct=True)
    p["debt_family"] = r.mean(axis=1)                                   # mean of the available ranks
    p["d_profit"] = (p.net_income / p.total_assets - p.net_income_l / p.total_assets_l).where(same("net_income"))
    p["d_sga_rev"] = (p.sga / p.revenue - p.sga_l / p.revenue_l).where(pos & same("revenue", "sga"))   # critic's alternative for L-011
    # second group (L-014 .. L-016)
    p["net_payout"] = ((p.net_income - (p.equity - p.equity_l)) / p.total_assets_l).where(same("equity"))
    avg_debt = (p.lt_debt + p.lt_debt_l) / 2
    p["implied_rate"] = (p.interest_expense / avg_debt).where((avg_debt > 0) & (p.interest_expense > 0) & same("lt_debt"))
    p["coverage"] = (p.operating_income / p.interest_expense).where(p.interest_expense > 0)
    p["alt_cash_backing"] = (p.cfo - p.net_income) / p.total_assets_l                       # critic, L-014
    p["alt_int_burden"] = (p.interest_expense / p.operating_income).where(p.operating_income != 0)   # critic, L-015
    p["alt_leverage"] = p.lt_debt / p.total_assets                                          # critic, L-016
    p["accruals"] = (p.net_income - p.cfo) / p.avg_assets
    p["gpa"] = (p.revenue - p.cogs) / p.total_assets
    p["op"] = ((p.operating_income - p.interest_expense.fillna(0)) / p.equity).where(p.equity > 0)
    return p
