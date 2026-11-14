"""margin_mix (L-011) on a synthetic monthly frame: the value, and each validity rule."""

from __future__ import annotations

import numpy as np
import pandas as pd

from smart_beta.factors.compute import FUNCTIONS


def _row(**kw):
    d = pd.Timestamp("2020-06-30")
    base = {"date": d, "is_financial": False, "revenue": 200.0, "cogs": 120.0, "net_income": 20.0,
            "revenue_l12": 100.0, "cogs_l12": 70.0, "net_income_l12": 12.0}
    for f in ("revenue", "cogs", "net_income"):
        base |= {f"{f}_pe": pd.Timestamp("2020-03-31"), f"{f}_pe_l12": pd.Timestamp("2019-03-31"), f"{f}_cc": 1.0, f"{f}_cc_l12": 1.0}
    return base | kw


def test_value_and_validity_rules():
    rows = [_row(),
            _row(is_financial=True),
            _row(cogs_cc_l12=2.0),                                        # concept switch
            _row(revenue_pe_l12=pd.Timestamp("2018-12-31"), cogs_pe_l12=pd.Timestamp("2018-12-31"),
                 net_income_pe_l12=pd.Timestamp("2018-12-31")),            # 15-month gap
            _row(cogs_pe=pd.Timestamp("2019-12-31")),                     # cogs from another period
            _row(date=pd.Timestamp("2021-09-30")),                        # stale
            _row(revenue_l12=0.0)]
    v = FUNCTIONS["margin_mix"](pd.DataFrame(rows))
    np.testing.assert_allclose(v.iloc[0], 2 * (0.40 - 0.30) - (0.10 - 0.12))
    assert v.iloc[1:].isna().all()
