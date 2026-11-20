"""Unified evaluation v1 (synthetic): horizon alignment, half-life, the bar, and the monitor's error rates
as tabulated in docs/planning/EVALUATION_2026-11-20.md section 6."""

from __future__ import annotations

import numpy as np
import pandas as pd

from smart_beta.evaluate import unified as un


def _fwd(T=40, J=300, seed=0):
    rng = np.random.default_rng(seed)
    dates = pd.date_range("2016-01-31", periods=T, freq="ME")
    R = pd.DataFrame(rng.normal(0, 0.05, (T, J)), index=dates, columns=[f"k{j}" for j in range(J)])
    return R, {h: R.shift(-h) for h in range(1, un.HORIZONS + 1)}


def test_ic_is_aligned_to_the_horizon():
    R, fwd = _fwd()
    s = R.shift(-2).iloc[:20].stack()                      # a factor equal to the return two months ahead
    s.index.names = [None, None]
    ic = un.ic_table(s, fwd)
    assert np.allclose(ic[2].dropna(), 1.0) and abs(ic[1].mean()) < 0.05 and abs(ic[3].mean()) < 0.05


def test_half_life_recovers_a_planted_decay_and_can_be_undefined():
    rng = np.random.default_rng(1)
    h = np.arange(1, 13)
    ic = pd.DataFrame(0.05 * 2.0 ** (-(h - 1) / 3.0) + rng.normal(0, 0.01, (120, 12)), columns=h)
    r = un.half_life(ic)
    assert 2.5 < r["half_life_months"] < 3.6
    flat = pd.DataFrame(rng.normal(0, 0.03, (120, 12)), columns=h)
    assert un.half_life(flat)["half_life_months"] is None and "undefined" in un.half_life(flat)


def test_bar_rises_with_the_trial_count():
    assert un.bar(1) == 2.0 and abs(un.bar(12) - 2.64) < 0.01 and abs(un.bar(50) - 3.09) < 0.01


def test_monitor_matches_the_documented_error_rates():
    rng = np.random.default_rng(0)
    def retired(icir, reps=3000):
        return np.mean([un.monitor(rng.normal(icir / np.sqrt(12), 1, 60) * 0.05) == "退役" for _ in range(reps)])
    assert abs(retired(1.0) - 0.13) < 0.03 and abs(retired(0.0) - 0.75) < 0.04
    assert un.monitor(np.full(30, 0.02)) == "正常" and un.monitor(np.full(30, -0.02)) == "退役"
    x = np.r_[np.full(6, 0.05), np.full(9, -0.06)]         # negative but not yet 24 months
    assert un.monitor(x) == "观察"
