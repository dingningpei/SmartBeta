"""Spec v3 (campaigns/3.md §8): stratified selection and whole-share execution, synthetic."""

from __future__ import annotations

import numpy as np
import pandas as pd

from smart_beta.portfolio import construct, execute


def _month(n: int = 400, seed: int = 0):
    rng = np.random.default_rng(seed)
    keys = [f"k{i}" for i in range(n)]
    w = pd.Series(np.sort(rng.pareto(1.2, n) + 0.05)[::-1], index=keys)
    w = w / w.sum()
    rank = pd.Series(np.arange(1, n + 1), index=keys)
    div = pd.Series(rng.choice(["a", "b", "c"], n, p=[.5, .3, .2]), index=keys)
    beta = pd.Series(rng.normal(1, .3, n), index=keys)
    z = pd.Series(rng.normal(size=n), index=keys).clip(-3, 3)
    return construct.tilt_month(w, z, 0.6), z, w, rank, div, beta


def test_quota_is_proportional_and_respects_room():
    q = construct.quota(10, pd.Series({"a": 5.0, "b": 3.0, "c": 2.0}), pd.Series({"a": 9, "b": 1, "c": 9}))
    assert q.to_dict() == {"a": 6, "b": 1, "c": 3}
    assert construct.quota(10, pd.Series({"a": 1.0, "b": 1.0}), pd.Series({"a": 2, "b": 3})).sum() == 5


def test_no_n_is_the_full_tilt_and_selection_matches_the_margins():
    t, z, w, rank, div, beta = _month()
    assert construct.stratified_month(t, z, w, rank, div, beta, None, set()).equals(t)
    x = construct.stratified_month(t, z, w, rank, div, beta, 60, set())
    rest = rank > construct.KEEP_TOP
    assert int((x[rest] > 0).sum()) == 60
    np.testing.assert_allclose(x[~rest], t[~rest], rtol=1e-9)                       # core untouched
    np.testing.assert_allclose((x * beta).sum(), (t * beta).sum(), atol=1e-6)        # beta exposure by construction
    bucket = pd.cut(rank[rest], list(construct.SAT_BUCKETS), labels=False)
    np.testing.assert_allclose(x[rest].groupby(bucket).sum(), t[rest].groupby(bucket).sum(), atol=2e-3)
    np.testing.assert_allclose(x[rest].groupby(div[rest]).sum(), t[rest].groupby(div[rest]).sum(), atol=2e-3)


def test_buffer_keeps_an_incumbent_inside_twice_the_quota():
    t, z, w, rank, div, beta = _month()
    first = construct.stratified_month(t, z, w, rank, div, beta, 60, set())
    held = set(first.index[(first > 0) & (rank > construct.KEEP_TOP)])
    z2 = z + np.random.default_rng(1).normal(0, 0.3, len(z))
    fresh = construct.stratified_month(t, z2, w, rank, div, beta, 60, set())
    buffered = construct.stratified_month(t, z2, w, rank, div, beta, 60, held)
    stay = lambda x: len(held & set(x.index[x > 0]))
    assert stay(buffered) > stay(fresh)


def test_whole_shares_rounds_bands_and_stays_inside_the_account():
    target = pd.Series({"a": 0.50, "b": 0.30, "c": 0.196, "d": 0.004})
    price = pd.Series({"a": 100.0, "b": 30.0, "c": 7.0, "d": 90.0})
    new, traded = execute.whole_shares(target, pd.Series(dtype=float), price, 10_000.0)
    assert "d" not in new.index                                                    # 0.4 of a share rounds to none
    np.testing.assert_allclose(new * 10_000 / price[new.index] % 1, 0, atol=1e-9)   # whole shares
    assert new.sum() <= 1 and len(traded) == 3
    third = pd.Series({"x": 1 / 3, "y": 1 / 3, "z": 1 / 3})
    full, _ = execute.whole_shares(third, pd.Series(dtype=float), pd.Series({"x": 25.0, "y": 25.0, "z": 25.0}), 100.0)
    np.testing.assert_allclose(sorted(full), [0.25, 0.25, 0.5])                    # the idle quarter buys one more share
    again, traded2 = execute.whole_shares(target, new * 1.0005, price, 10_000.0)   # drift under the band: no order
    assert len(traded2) == 0 and again.equals(new * 1.0005)
    gone, traded3 = execute.whole_shares(target.drop("c"), new, price, 10_000.0)   # a closed position is always ordered
    assert "c" not in gone.index and "c" in traded3.index


def test_a_very_large_account_holds_the_target():
    target = pd.Series({"a": 0.5, "b": 0.3, "c": 0.2})
    new, _ = execute.whole_shares(target, pd.Series(dtype=float), pd.Series({"a": 100.0, "b": 30.0, "c": 7.0}), 1e12)
    np.testing.assert_allclose(new, target, atol=1e-9)


def test_dollar_lots_ignore_the_share_price():
    target = pd.Series({"a": 0.5, "b": 0.4996, "c": 0.0004})
    new, traded = execute.whole_shares(target, pd.Series(dtype=float), None, 1_000.0, lot_dollars=1.0)
    assert "c" not in new.index and len(traded) == 2                              # 40 cents is under the one-dollar minimum
    np.testing.assert_allclose(new * 1_000 % 1, 0, atol=1e-9)
