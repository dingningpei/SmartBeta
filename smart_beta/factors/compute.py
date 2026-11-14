"""Factor values from the monthly layer (``data/monthly.py``), raw sign: the spec's ``direction`` is
applied by the evaluator.  Definitions follow ``docs/campaigns/1.md`` §1; NaN = not in the sort."""

from __future__ import annotations

import numpy as np
import pandas as pd


def bm(m: pd.DataFrame) -> pd.Series:
    return (m["equity"] / m["company_mcap"]).where(m["equity"] > 0)


def ep(m: pd.DataFrame) -> pd.Series:
    return m["net_income"] / m["company_mcap"]


def gpa(m: pd.DataFrame) -> pd.Series:
    return ((m["revenue"] - m["cogs"]) / m["total_assets"]).where(~m["is_financial"] & (m["total_assets"] > 0))


def op(m: pd.DataFrame) -> pd.Series:
    return ((m["operating_income"] - m["interest_expense"].fillna(0)) / m["equity"]).where(m["equity"] > 0)


def asset_growth(m: pd.DataFrame) -> pd.Series:
    # v1.1 (campaigns/1.md §1 rule (c)): CGS 2008 excludes financials; v1 had only TA_l12 > 0
    ok = ~m["is_financial"] & (m["total_assets"] > 0) & (m["total_assets_l12"] > 0)
    return (m["total_assets"] / m["total_assets_l12"] - 1).where(ok)


def mom_12_1(m: pd.DataFrame) -> pd.Series:
    return m["mom_12_1"]


def vol252(m: pd.DataFrame) -> pd.Series:
    return m["vol252"]


def beta252(m: pd.DataFrame) -> pd.Series:
    return m["beta252"]


def accruals(m: pd.DataFrame) -> pd.Series:
    avg = (m["total_assets"] + m["total_assets_l12"]) / 2
    return ((m["net_income"] - m["cfo"]) / avg).where(~m["is_financial"] & (avg > 0))


def net_issuance(m: pd.DataFrame) -> pd.Series:
    with np.errstate(invalid="ignore", divide="ignore"):
        return pd.Series(np.log(m["company_mcap"] / m["me_l12"]) - np.log(m["px"] / m["px_l12"]), index=m.index)


def margin_mix(m: pd.DataFrame) -> pd.Series:
    """L-011 (factors/batch1/11_margin_mix.toml): 2 x change in gross margin - change in net margin, TTM
    now against TTM one year earlier.  Valid only when, for revenue, cogs and net income: the concept is
    the same now and then; the three share a period end (5 days) at both dates; the two period ends are
    350-380 days apart; the current one is at most 456 days old.  Non-financials (the first link was run
    on non-financials).  Needs the m_v1_1 lag columns."""
    F = ("revenue", "cogs", "net_income")
    days = lambda a, b: (m[a] - m[b]).dt.days
    ok = ~m["is_financial"] & (m["revenue"] > 0) & (m["revenue_l12"] > 0)
    for f in F:
        ok &= m[f"{f}_cc"].notna() & (m[f"{f}_cc"] == m[f"{f}_cc_l12"])
    for f in F[1:]:
        ok &= (days(f"{f}_pe", "revenue_pe").abs() <= 5) & (days(f"{f}_pe_l12", "revenue_pe_l12").abs() <= 5)
    ok &= days("revenue_pe", "revenue_pe_l12").between(350, 380) & ((m["date"] - m["revenue_pe"]).dt.days <= 456)
    gm, gm_l = (m["revenue"] - m["cogs"]) / m["revenue"], (m["revenue_l12"] - m["cogs_l12"]) / m["revenue_l12"]
    nm, nm_l = m["net_income"] / m["revenue"], m["net_income_l12"] / m["revenue_l12"]
    return (2 * (gm - gm_l) - (nm - nm_l)).where(ok)


def log_me(m: pd.DataFrame) -> pd.Series:
    return np.log(m["company_mcap"])


FUNCTIONS = {f.__name__: f for f in (bm, ep, gpa, op, asset_growth, mom_12_1, vol252, beta252, accruals, net_issuance, log_me, margin_mix)}
