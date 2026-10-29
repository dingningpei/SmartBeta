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


def log_me(m: pd.DataFrame) -> pd.Series:
    return np.log(m["company_mcap"])


FUNCTIONS = {f.__name__: f for f in (bm, ep, gpa, op, asset_growth, mom_12_1, vol252, beta252, accruals, net_issuance, log_me)}
