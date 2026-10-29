"""Unit tests for the classic factor registry and card statistics (synthetic monthly layer)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from smart_beta import factors
from smart_beta.evaluate import classic as ev
from smart_beta.factors.compute import FUNCTIONS


def test_registry_has_ten_hypotheses_with_functions():
    specs = factors.load("classic")
    assert [s["hypothesis"] for s in specs] == list(range(1, 11))
    assert all(s["fn"] in FUNCTIONS and s["direction"] in (1, -1) for s in specs)


def test_quintile_long_short_signed_and_value_weighted():
    dates = pd.DatetimeIndex(["2016-01-29", "2016-02-29"])
    n = 10
    m = pd.DataFrame({"date": np.repeat(dates, n), "key": [f"K{i}" for i in range(n)] * 2, "universe": True,
                      "vol252": np.tile(np.arange(n, dtype=float), 2), "company_mcap": np.tile([1.0, 3.0] * 5, 2),
                      "ret_fwd": np.tile(np.arange(n) / 100, 2)})
    spec = {"fn": "vol252", "direction": -1}                           # low vol favoured: Q5 = keys 0, 1
    pr = ev.portfolio_returns(ev.frame(m, spec), ["date"])
    ls = ev.long_short(pr, "vw")
    np.testing.assert_allclose(ls, (0.01 * 3) / 4 - (0.08 * 1 + 0.09 * 3) / 4)
    assert ev.leg_turnover(ev.frame(m, spec), 5) == 0.0


def test_drawdown_and_shrink():
    months, depth = ev.drawdown(pd.Series([0.1, -0.5, 0.2, 0.2, 1.0]))
    assert months == 3 and np.isclose(depth, -0.5)
    x = ev.shrink(np.array([0.0, 1.0, 2.0]), np.array([10.0, 10.0, 10.0]))  # noise swamps signal -> all to the mean
    np.testing.assert_allclose(x, [1.0, 1.0, 1.0])
