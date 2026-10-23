"""Expression semantics vs pandas (the legacy transform layer's own reference)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from smart_beta.expr import evaluate, parse
from smart_beta.expr.evaluate import _roll_exact, _roll_pandas


@pytest.fixture(scope="module")
def data():
    rng = np.random.default_rng(1)
    a = rng.standard_normal((300, 40))
    a[rng.random(a.shape) < 0.05] = np.nan
    a[:7, 3] = np.nan
    return a


@pytest.mark.parametrize("fn", ["mean", "sum", "std", "min", "max"])
@pytest.mark.parametrize("w", [1, 2, 5, 21])
def test_rolling_matches_pandas(data, fn, w):
    df = pd.DataFrame(data)
    r = df.rolling(window=w, min_periods=w, center=False)
    exp = getattr(r, fn)(ddof=1) if fn == "std" else getattr(r, fn)()
    exp = exp.to_numpy()
    for mode_fn, rtol, atol in ((_roll_exact, 1e-10, 1e-12), (_roll_pandas, 0.0, 0.0)):
        got = mode_fn(data, w, fn)
        assert np.array_equal(np.isnan(got), np.isnan(exp)), (fn, w, mode_fn.__name__)
        m = ~np.isnan(exp)
        np.testing.assert_allclose(got[m], exp[m], rtol=rtol, atol=atol, err_msg=f"{fn} w={w} {mode_fn.__name__}")


def test_rank_matches_pandas(data):
    d = data.copy()
    d[10, :5] = 1.0  # ties
    exp = pd.DataFrame(d).rank(axis=1, method="average", na_option="keep").to_numpy()
    got = evaluate(parse({"op": "cross_section", "fn": "rank", "operand": "x"}), {"x": d})
    assert np.array_equal(np.isnan(got), np.isnan(exp))
    m = ~np.isnan(exp)
    assert np.array_equal(got[m], exp[m])


def test_standardize_matches_pandas(data):
    df = pd.DataFrame(data)
    exp = df.sub(df.mean(axis=1), axis=0).div(df.std(axis=1, ddof=0), axis=0).to_numpy().copy()
    exp[~np.isfinite(exp)] = np.nan
    got = evaluate(parse({"op": "cross_section", "fn": "standardize", "operand": "x"}), {"x": data})
    assert np.array_equal(np.isnan(got), np.isnan(exp))
    m = ~np.isnan(exp)
    np.testing.assert_allclose(got[m], exp[m], rtol=1e-12)


def test_lag_div_const(data):
    e = parse({"op": "div", "left": {"op": "lag", "operand": "x", "periods": 3},
               "right": {"op": "mul", "left": "x", "right": {"op": "const", "value": 0.0}}})
    got = evaluate(e, {"x": data})
    assert np.isnan(got).all()  # division by zero -> NaN everywhere
    e2 = parse({"op": "lag", "operand": "x", "periods": 3})
    got2 = evaluate(e2, {"x": data})
    exp2 = pd.DataFrame(data).shift(3).to_numpy()
    assert np.array_equal(got2, exp2, equal_nan=True)


def test_lookback_and_roles():
    e = parse({"op": "div", "left": {"op": "rolling", "fn": "mean", "operand": "ret", "window": 5},
               "right": {"op": "lag", "operand": {"op": "rolling", "fn": "std", "operand": "ret", "window": 63}, "periods": 2}})
    assert e.lookback() == 64 and e.roles() == {"ret"}
    assert parse(e.to_dict()) == e
