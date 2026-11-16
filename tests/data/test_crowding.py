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


def _events(abn, d0, kind, size):
    a = abn.copy()
    for t, j in d0:
        if kind == "jump":
            a[t, j] += size * 0.01 * (1 if (t + j) % 2 else -1)
        elif kind == "spell":                                                    # volatile from before -25 to +20, no jump
            a[t - 40: t + 21, j] *= size
        elif kind == "drift":
            a[t + 5: t + 19, j] += size * 0.01 * (1 if (t + j) % 2 else -1)
    return a


def _run2(kind, size, seed=0):
    abn, _ = _panel(T=600, J=200, seed=seed)
    rng = np.random.default_rng(seed + 1)
    d0 = np.column_stack([rng.integers(150, 560, 600), rng.integers(0, 200, 600)])
    pl = np.column_stack([rng.integers(150, 560, 600), rng.integers(0, 200, 600)])
    ev = measure.profile2(_events(abn, d0, kind, size), d0, 1)
    return measure.summarize2(ev, d0[:, 0], measure.profile2(abn, pl, 1), pl[:, 0], reps=200)


def test_run2_share_is_timing_not_size():
    small = _run2("jump", 3)                 # a 3-sigma jump on day 0: small but fully absorbed
    big = _run2("jump", 8)                   # control-sized
    slow = _run2("drift", 1.5)               # spread over days 5..18, after entry
    none = _run2("none", 0)
    spell = _run2("spell", 2.0)
    assert measure.verdict2(spell) != "未见拥挤"
    assert measure.verdict2(small) == "拥挤" and small["A"] > 0.8
    assert big["A"] > 0.85 and measure.verdict2(big) == "拥挤"            # synthetic events overlap on a stock now and then
    assert measure.verdict2(slow) == "未见拥挤" and slow["A"] < 0.2
    assert measure.verdict2(none) == "无法判断（无反应）"
