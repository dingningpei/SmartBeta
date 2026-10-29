"""Unit tests for the campaign-1 monthly layer (synthetic Tiingo files)."""

from __future__ import annotations

import gzip
import json

import numpy as np
import pandas as pd

from smart_beta.data import monthly as mo


def test_read_daily_split_adjusted_price_and_interval(tmp_path):
    rows = [{"date": "2020-01-02T00:00:00.000Z", "adjClose": 5.0, "close": 100.0, "splitFactor": 1.0},
            {"date": "2020-01-03T00:00:00.000Z", "adjClose": 5.5, "close": 110.0, "splitFactor": 1.0},
            {"date": "2020-01-06T00:00:00.000Z", "adjClose": 5.5, "close": 27.5, "splitFactor": 4.0},   # 4:1 split
            {"date": "2020-01-07T00:00:00.000Z", "adjClose": 6.0, "close": 30.0, "splitFactor": 1.0}]
    with gzip.open(tmp_path / "X.json.gz", "wt") as f:
        json.dump(rows, f)
    d = mo.read_daily(tmp_path / "X.json.gz", pd.Timestamp("2020-01-03"), pd.Timestamp("2020-01-07"))
    assert list(d["date"].dt.day) == [3, 6, 7]                         # clipped to the interval
    np.testing.assert_allclose(d["px"], [27.5, 27.5, 30.0])            # pre-split close / 4
    np.testing.assert_allclose(d["ret"].iloc[1:], [0.0, 6.0 / 5.5 - 1])


def test_universe_rank_and_floor():
    e = pd.DataFrame({"date": pd.Timestamp("2020-01-31"), "key": list("ABCD"), "primary": [True, True, True, False],
                      "company_mcap": [3.0, 2.0, 1.0, 9.0], "dv63": [5e6, 1e6, 5e6, 5e6]})
    u = mo.universe(e, top=2, floor=2e6).set_index("key")
    assert list(u.index) == ["A", "B", "C"]                            # non-primary D dropped
    assert list(u["universe"]) == [True, False, False]                 # B under the floor, C outside the top 2


def test_rolling_vol_beta_matches_ols():
    rng = np.random.default_rng(0)
    mkt = rng.normal(0, 0.01, 300)
    R = np.column_stack([2 * mkt + rng.normal(0, 0.005, 300), np.where(np.arange(300) < 200, np.nan, mkt)])
    vol, beta = mo.rolling_vol_beta(R, mkt, np.array([299]))
    w = slice(300 - mo.WINDOW, 300)
    np.testing.assert_allclose(beta[0, 0], np.polyfit(mkt[w], R[w, 0], 1)[0])
    np.testing.assert_allclose(vol[0, 0], R[w, 0].std(ddof=1))
    assert np.isnan(beta[0, 1])                                        # 100 returns < MIN_DAYS
