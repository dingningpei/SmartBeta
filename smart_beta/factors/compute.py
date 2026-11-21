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


# ---- batch 1 (definitions in factors/batch1/*.toml, committed 2026-11-14 before any data; DECISIONS D25).
# House conventions for a year-on-year change: both values under the same XBRL concept, the two period ends
# 350-380 days apart, the current period end at most 456 days old; nothing is filled.  Needs m_v1_2.

def _yoy_ok(m: pd.DataFrame, f: str, lag: str = "y1") -> pd.Series:
    span = (m[f"{f}_pe"] - m[f"{f}_pe_{lag}"]).dt.days
    return (m[f"{f}_cc"].notna() & (m[f"{f}_cc"] == m[f"{f}_cc_{lag}"]) & span.between(350, 380)
            & ((m["date"] - m[f"{f}_pe"]).dt.days <= 456))


def _same_end(m: pd.DataFrame, a: str, b: str) -> pd.Series:
    return (m[f"{a}_pe"] - m[f"{b}_pe"]).dt.days.abs() <= 5


def d_turnover(m: pd.DataFrame) -> pd.Series:
    ok = _yoy_ok(m, "revenue", "l12") & _yoy_ok(m, "total_assets") & _same_end(m, "revenue", "total_assets")
    ok &= (m["total_assets"] > 0) & (m["total_assets_y1"] > 0)
    return (m["revenue"] / m["total_assets"] - m["revenue_l12"] / m["total_assets_y1"]).where(ok)


def _change_on_assets(m: pd.DataFrame, f: str) -> pd.Series:
    ok = _yoy_ok(m, f) & _yoy_ok(m, "total_assets") & _same_end(m, f, "total_assets") & (m["total_assets_y1"] > 0)
    return ((m[f] - m[f"{f}_y1"]) / m["total_assets_y1"]).where(ok)


def debt_growth(m: pd.DataFrame) -> pd.Series:
    return _change_on_assets(m, "lt_debt")


def d_interest(m: pd.DataFrame) -> pd.Series:
    return _change_on_assets(m, "interest_expense")


def net_payout(m: pd.DataFrame) -> pd.Series:
    ok = _same_end(m, "net_income", "equity") & ((m["date"] - m["net_income_pe"]).dt.days <= 456)
    return (m["net_income"] / m["total_assets_y1"] - _change_on_assets(m, "equity")).where(ok)


def implied_rate(m: pd.DataFrame) -> pd.Series:
    ok = _yoy_ok(m, "lt_debt") & _same_end(m, "interest_expense", "lt_debt") & (m["lt_debt"] > 0) & (m["lt_debt_y1"] > 0)
    ok &= m["interest_expense"] > 0
    return (m["interest_expense"] / ((m["lt_debt"] + m["lt_debt_y1"]) / 2)).where(ok)


def coverage(m: pd.DataFrame) -> pd.Series:
    return (m["operating_income"] / m["interest_expense"]).where(m["interest_expense"] > 0)


# ---- L-017 earnings news (definitions in batch1/19-21, committed before the columns were built; DECISIONS D26).

def _quarter_change(m: pd.DataFrame, f: str) -> pd.Series:
    """This quarter minus the same quarter a year earlier (= TTM now - TTM one quarter earlier), over the
    average of total assets now and a year earlier.  Same XBRL concept at both ends, period ends 76-106 days
    apart, the current period end at most 456 days old, total assets matched on the period."""
    avg = (m["total_assets"] + m["total_assets_y1"]) / 2
    ok = m[f"{f}_cc"].notna() & (m[f"{f}_cc"] == m[f"{f}_cc_q1"]) & (m[f"{f}_pe"] - m[f"{f}_pe_q1"]).dt.days.between(76, 106)
    ok &= ((m["date"] - m[f"{f}_pe"]).dt.days <= 456) & _yoy_ok(m, "total_assets") & (avg > 0)
    return ((m[f] - m[f"{f}_q1"]) / avg).where(ok)


def d_q_income(m: pd.DataFrame) -> pd.Series:
    return _quarter_change(m, "net_income")


def d_q_revenue(m: pd.DataFrame) -> pd.Series:
    return _quarter_change(m, "revenue")


def earnings_news(m: pd.DataFrame) -> pd.Series:
    return mean_rank(m, (("d_q_income", 1), ("d_q_revenue", 1)))


def mean_rank(m: pd.DataFrame, parts: tuple[tuple[str, int], ...]) -> pd.Series:
    """One logic, several calculations (D25): each calculation is signed, ranked by month inside the rows given,
    and the ranks are averaged over the calculations a name has.  The result is the logic's single factor value."""
    ranks = [(FUNCTIONS[n](m) * d).replace([np.inf, -np.inf], np.nan).groupby(m["date"]).rank(pct=True) for n, d in parts]
    return pd.concat(ranks, axis=1).mean(axis=1)


def debt_expansion(m: pd.DataFrame) -> pd.Series:
    """L-013: high = little borrowing.  Its two calculations are listed on the card."""
    return mean_rank(m, (("debt_growth", -1), ("d_interest", -1)))


FUNCTIONS = {f.__name__: f for f in (bm, ep, gpa, op, asset_growth, mom_12_1, vol252, beta252, accruals, net_issuance, log_me, margin_mix,
                                     d_turnover, debt_growth, d_interest, net_payout, implied_rate, coverage, debt_expansion,
                                     d_q_income, d_q_revenue, earnings_news)}
