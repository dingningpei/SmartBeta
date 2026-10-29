"""Unit tests for portfolio spec v1: cap, buffer, composite floor, cost tiers (synthetic)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from smart_beta.portfolio import composite as comp
from smart_beta.portfolio import construct, costs


def test_cap_weights_redistributes_pro_rata():
    w = construct.cap_weights(np.array([50.0, 30.0] + [1.0] * 20), cap=0.1)
    assert np.isclose(w.sum(), 1) and w.max() <= 0.1 + 1e-12
    np.testing.assert_allclose(w[:2], 0.1)
    np.testing.assert_allclose(w[2:], 0.8 / 20)
    with pytest.raises(ValueError):
        construct.cap_weights(np.ones(5), cap=0.1)


def test_holdings_buy_top_and_keep_inside_buffer():
    d1, d2 = pd.Timestamp("2020-01-31"), pd.Timestamp("2020-02-28")
    keys = [f"K{i}" for i in range(10)]
    bench = pd.DataFrame({"date": [d1] * 10 + [d2] * 10, "key": keys * 2, "w": 0.1})
    s1 = dict(zip(keys, range(10)))                           # K8, K9 top 20%
    s2 = {**s1, "K9": 5.5, "K8": 1.0}                         # K9 slips to the 70-80% band (kept), K8 falls out
    idx = pd.MultiIndex.from_product([[d1, d2], keys])
    score = pd.Series([s1[k] for k in keys] + [s2[k] for k in keys], index=idx, dtype=float)
    h = construct.holdings(bench, score, pd.Series(1.0, index=idx), cap=0.5)
    assert list(h[d1].index) == ["K8", "K9"]
    assert list(h[d2].index) == ["K6", "K7", "K9"]                     # K6, K7 bought; K9 kept by the buffer


def test_composite_needs_min_count():
    r = pd.DataFrame({"a": [0.2, np.nan], "b": [0.4, np.nan], "c": [0.9, 0.5]})
    np.testing.assert_allclose(comp.composite(r, min_count=2), [0.5, np.nan])
    r2 = pd.DataFrame({"a": [0.2, np.nan], "b": [np.nan, 0.9], "c": [0.8, 0.7]})
    np.testing.assert_allclose(comp.composite(r2, min_count=2, fill=0.5), [0.5, 0.7])   # missing counts as 0.5
    np.testing.assert_allclose(comp.composite(r2, min_count=3, fill=0.5), [np.nan, np.nan])   # floor on real ranks


def test_cost_tiers():
    np.testing.assert_allclose(costs.one_way(np.array([2e8, 5e7, 1e6, np.nan])), [5e-4, 1e-3, 2e-3, 2e-3])
