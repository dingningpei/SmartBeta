"""D25: one logic -> one factor value (mean rank of its calculations); the period-matched year-earlier columns."""

from __future__ import annotations

import numpy as np
import pandas as pd

from smart_beta import factors
from smart_beta.data import monthly
from smart_beta.factors import compute


def test_mean_rank_averages_signed_ranks_over_the_calculations_a_name_has(monkeypatch):
    m = pd.DataFrame({"date": ["a"] * 4 + ["b"] * 4, "x": [1, 2, 3, 4, 4, 3, 2, 1], "y": [4, 3, 2, np.nan, 1, 2, 3, 4]})
    monkeypatch.setitem(compute.FUNCTIONS, "x", lambda f: f["x"].astype(float))
    monkeypatch.setitem(compute.FUNCTIONS, "y", lambda f: f["y"])
    got = compute.mean_rank(m, (("x", 1), ("y", -1)))
    assert np.allclose(got[:4], [(0.25 + 1 / 3) / 2, (0.5 + 2 / 3) / 2, (0.75 + 1.0) / 2, 1.0])       # the last name has x only
    assert np.allclose(got[4:], [1.0, 0.75, 0.5, 0.25])                                              # month b: both agree


def test_extend_adds_period_matched_values_and_refuses_a_mismatch():
    ev = pd.DataFrame({"key": "K", "field": "lt_debt", "value": [10.0, 12.0, 15.0],
                       "period_end": pd.to_datetime(["2019-12-31", "2020-12-31", "2021-03-31"]),
                       "available": pd.to_datetime(["2020-02-15", "2021-02-15", "2021-05-10"]), "concept": "LongTermDebt"})
    m = pd.DataFrame({"date": pd.to_datetime(["2021-03-31", "2021-05-31"]), "key": "K"})
    out = monthly.extend(m, ev, ("lt_debt",))
    assert list(out["lt_debt"]) == [12.0, 15.0] and out["lt_debt_y1"].iloc[0] == 10.0
    assert np.isnan(out["lt_debt_y1"].iloc[1])                 # no period ends one year before 2021-03-31
    try:
        monthly.extend(m.assign(lt_debt=[1.0, 1.0]), ev, ("lt_debt",))
    except ValueError:
        return
    raise AssertionError("a layer that disagrees with the events must be refused")


def test_every_logic_with_several_calculations_has_one_factor_that_lists_them():
    spec = factors.by_name()
    for c in factors.load_logic():
        if c["status"] == "queued" and len(c["implementations"]) > 1:
            one = [s for s in spec.values() if s.get("card") == c["id"] and sorted(s.get("parts", [])) == sorted(c["implementations"])]
            assert len(one) == 1 and one[0]["fn"] in compute.FUNCTIONS


def test_quarter_lags_give_this_quarter_minus_the_same_quarter_a_year_earlier():
    # quarters of 10, 11, 12, 13 then 14, 16: TTM 46 at 2020-12-31, 50 at 2021-03-31, 55 at 2021-06-30
    ev = pd.DataFrame({"key": "K", "field": "net_income", "value": [46.0, 50.0, 55.0], "concept": "NetIncomeLoss",
                       "period_end": pd.to_datetime(["2020-12-31", "2021-03-31", "2021-06-30"]),
                       "available": pd.to_datetime(["2021-02-20", "2021-05-05", "2021-08-04"])})
    m = pd.DataFrame({"date": pd.to_datetime(["2021-04-30", "2021-05-31", "2021-08-31"]), "key": "K",
                      "net_income": [46.0, 50.0, 55.0], "net_income_pe": pd.to_datetime(["2020-12-31", "2021-03-31", "2021-06-30"]),
                      "net_income_cc": 0.0})
    out = monthly.quarter_lags(m, ev, ("net_income",))
    assert np.isnan(out["net_income_q1"].iloc[0])                                   # nothing one quarter before the first period
    assert list(out["net_income"] - out["net_income_q1"])[1:] == [4.0, 5.0]         # 14 - 10 and 16 - 11
