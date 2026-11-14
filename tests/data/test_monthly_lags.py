"""monthly.lag_columns: the lag is the period one year before the current period, not an as-of lookup."""

from __future__ import annotations

import numpy as np
import pandas as pd

from smart_beta.data import monthly as mo


def test_lag_is_matched_on_the_period_end():
    ev = pd.DataFrame([
        # FY2018 filed late (March), FY2019 filed early (February): at 2020-02-28 an as-of lookup one year
        # back would return the Q3-2018 TTM, a 15-month gap
        {"key": "A", "field": "revenue", "available": pd.Timestamp("2018-11-05"), "period_end": pd.Timestamp("2018-09-30"), "value": 90.0, "concept": "Revenues"},
        {"key": "A", "field": "revenue", "available": pd.Timestamp("2019-03-15"), "period_end": pd.Timestamp("2018-12-31"), "value": 100.0, "concept": "Revenues"},
        {"key": "A", "field": "revenue", "available": pd.Timestamp("2020-02-10"), "period_end": pd.Timestamp("2019-12-31"), "value": 130.0, "concept": "SalesRevenueNet"},
    ])
    for f in ("cogs", "net_income"):
        ev = pd.concat([ev, ev[ev.field == "revenue"].assign(field=f)])
    g = mo.lag_columns(ev, pd.DatetimeIndex(["2019-06-28", "2020-02-28"]), ["A"])
    assert np.isnan(g["revenue_l12"][0, 0])                                  # no period one year before FY2018
    assert g["revenue_l12"][1, 0] == 100.0                                   # FY2018, not the Q3-2018 TTM
    assert pd.Timestamp(g["revenue_pe_l12"][1, 0]) == pd.Timestamp("2018-12-31")
    assert g["revenue_cc"][1, 0] != g["revenue_cc_l12"][1, 0]                # the concept switched
