"""Crowding instrument (synthetic): planted reactions are found, placebo is zero, day 0 follows the close."""

from __future__ import annotations

import numpy as np
import pandas as pd

from smart_beta.crowding import events, measure


def _panel(T=400, J=50, seed=0):
    rng = np.random.default_rng(seed)
    return rng.normal(0, 0.01, (T, J)), np.log(rng.lognormal(10, 0.3, (T, J)))


def test_fast_reaction_is_over_by_entry_and_slow_is_not():
    abn, lv = _panel()
    d0 = np.array([[200 + 3 * (i % 40), i % 50] for i in range(300)])
    fast, slow = abn.copy(), abn.copy()
    for t, j in d0:
        fast[t, j] += 0.08 * (1 if t % 2 else -1)
        slow[t + 5: t + 15, j] += 0.025 * (1 if t % 2 else -1)
    sf = measure.summarize(**{k: v for k, v in measure.profile(fast, lv, d0, 1).items() if k in "PQL"}, dates=d0[:, 0], reps=200)
    ss = measure.summarize(**{k: v for k, v in measure.profile(slow, lv, d0, 1).items() if k in "PQL"}, dates=d0[:, 0], reps=200)
    sp = measure.summarize(**{k: v for k, v in measure.profile(abn, lv, d0, 1).items() if k in "PQL"}, dates=d0[:, 0], reps=200)
    assert sf["A"] > 0.9 and ss["A"] < 0.3
    assert sp["R_lo"] < 0 < sp["R_hi"]
    assert measure.verdict(sf, sp, sf["A"]) == "拥挤" and measure.verdict(ss, sp, sf["A"]) == "未见拥挤"
    assert measure.verdict(sp, sp, sf["A"]) == "无法判断（无反应）"


def test_day0_is_the_first_session_closing_after_acceptance():
    s = pd.DatetimeIndex(["2026-10-01", "2026-10-02", "2026-10-05"])
    acc = pd.Series(pd.to_datetime(["2026-10-01T19:59:00Z", "2026-10-01T20:01:00Z", "2026-10-02T21:00:00Z"], utc=True))
    assert list(events.first_session(acc, s)) == list(pd.to_datetime(["2026-10-01", "2026-10-02", "2026-10-05"]))
