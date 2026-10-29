"""mean_nw_t: plain mean, HAC t, and the degenerate cases."""

from __future__ import annotations

import numpy as np

from smart_beta.evaluate.stats import mean_nw_t


def test_mean_nw_t_lag0_is_ols_t_and_degenerates():
    x = np.array([0.01, -0.02, 0.03, 0.00, 0.02, np.nan])
    mean, t, n = mean_nw_t(x, lags=0)
    v = x[np.isfinite(x)]
    assert n == 5 and np.isclose(mean, v.mean())
    assert np.isclose(t, v.mean() / np.sqrt(((v - v.mean()) ** 2).sum() / len(v) / len(v)))   # HAC lag 0 = White, no dof
    assert np.isnan(mean_nw_t(np.array([1.0]))[1]) and np.isnan(mean_nw_t(np.ones(4))[1])
