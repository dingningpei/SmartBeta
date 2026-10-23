"""Vectorised evaluation of an :class:`Expr` over (T, K) float64 matrices.

Rolling implementations:

* ``mode="exact"`` (default) — true windowed arithmetic (chunked over columns);
  reproduces the legacy B series of all 58 non-event Campaign-3 specs to 5e-13.
* ``mode="legacy"`` — pandas' rolling kernels, the legacy transform layer itself.

A cumulative-sum variant was tried and rejected: on dollar-volume data (dynamic
range 1e-4 .. 1e12) its round-off flips rank-``first`` group boundaries and
changes long-short series by up to 30% on some specs.  Rolling results are
meant to be memoised per (field, fn, window) by the atlas instead.

Rolling windows containing any NaN yield NaN (pandas ``min_periods == window``).
"""

from __future__ import annotations

from typing import Callable, Mapping

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
from scipy.stats import rankdata

from smart_beta.expr.ast import Expr

_CHUNK_COLS = 48


def _finite_or_nan(a: np.ndarray) -> np.ndarray:
    out = np.asarray(a, dtype=np.float64)
    bad = ~np.isfinite(out)
    if bad.any():
        out = out.copy()
        out[bad] = np.nan
    return out


# ----------------------------------------------------------------------------- rolling

def _roll_exact(a: np.ndarray, w: int, fn: str) -> np.ndarray:
    T, K = a.shape
    out = np.full((T, K), np.nan, dtype=np.float64)
    if w > T:
        return out
    for c0 in range(0, K, _CHUNK_COLS):
        blk = a[:, c0:c0 + _CHUNK_COLS]
        win = sliding_window_view(blk, w, axis=0)  # (T-w+1, k, w)
        if fn == "mean":
            r = win.mean(axis=-1)
        elif fn == "sum":
            r = win.sum(axis=-1)
        elif fn == "std":
            m = win.mean(axis=-1, keepdims=True)
            r = np.sqrt(((win - m) ** 2).sum(axis=-1) / (w - 1)) if w > 1 else np.full(win.shape[:-1], np.nan)
        elif fn == "min":
            r = win.min(axis=-1)
        elif fn == "max":
            r = win.max(axis=-1)
        else:
            raise ValueError(fn)
        out[w - 1:, c0:c0 + _CHUNK_COLS] = r
    return out


# ----------------------------------------------------------------------------- cross-section

def _rank(a: np.ndarray) -> np.ndarray:
    out = np.full(a.shape, np.nan, dtype=np.float64)
    nan = np.isnan(a)
    r = rankdata(np.where(nan, np.inf, a), method="average", axis=1)
    # inf placeholders took the top ranks; nothing else is affected because the
    # finite values' relative order and tie structure are unchanged.
    out[~nan] = r[~nan]
    return out


def _standardize(a: np.ndarray) -> np.ndarray:
    with np.errstate(invalid="ignore", divide="ignore"):
        m = np.nanmean(a, axis=1, keepdims=True)
        s = np.nanstd(a, axis=1, ddof=0, keepdims=True)
        r = (a - m) / s
    return _finite_or_nan(r)


# ----------------------------------------------------------------------------- evaluate

def _roll_pandas(a: np.ndarray, w: int, fn: str) -> np.ndarray:
    """The legacy reference arithmetic (pandas' online rolling kernels)."""
    import pandas as pd

    r = pd.DataFrame(a).rolling(window=w, min_periods=w, center=False)
    out = r.std(ddof=1) if fn == "std" else getattr(r, fn)()
    return out.to_numpy(dtype=np.float64)


_MODES = {"exact": _roll_exact, "legacy": _roll_pandas}


def evaluate(expr: Expr, inputs: Mapping[str, np.ndarray], *, mode: str = "exact") -> np.ndarray:
    """Evaluate ``expr`` on role -> (T, K) float64 matrices; returns (T, K) float64.

    ``mode``: "exact" (numpy windowed arithmetic, default) or "legacy" (pandas
    rolling kernels, the legacy transform layer itself).
    """
    if mode not in _MODES:
        raise ValueError(f"mode must be one of {tuple(_MODES)}")
    roll: Callable[[np.ndarray, int, str], np.ndarray] = _MODES[mode]
    shape = None
    for v in inputs.values():
        shape = np.shape(v)
        break

    def ev(n: Expr):
        if n.op == "field":
            if n.role not in inputs:
                raise KeyError(f"expression references role {n.role!r} not supplied")
            return np.asarray(inputs[n.role], dtype=np.float64)
        if n.op == "const":
            return float(n.value)  # type: ignore[arg-type]
        if n.op in ("add", "sub", "mul", "div"):
            l, r = ev(n.left), ev(n.right)  # type: ignore[arg-type]
            with np.errstate(invalid="ignore", divide="ignore", over="ignore"):
                if n.op == "add":
                    return l + r
                if n.op == "sub":
                    return l - r
                if n.op == "mul":
                    return l * r
                return _finite_or_nan(l / r)
        if n.op == "lag":
            a = _as_matrix(ev(n.operand), shape)  # type: ignore[arg-type]
            p = int(n.periods)  # type: ignore[arg-type]
            if p == 0:
                return a
            out = np.full_like(a, np.nan)
            out[p:] = a[:-p]
            return out
        if n.op == "rolling":
            a = _as_matrix(ev(n.operand), shape)  # type: ignore[arg-type]
            return roll(a, int(n.window), str(n.fn))  # type: ignore[arg-type]
        if n.op == "cross_section":
            a = _as_matrix(ev(n.operand), shape)  # type: ignore[arg-type]
            return _rank(a) if n.fn == "rank" else _standardize(a)
        raise ValueError(n.op)

    res = ev(expr)
    return _as_matrix(res, shape)


def _as_matrix(x, shape) -> np.ndarray:
    if np.ndim(x) == 0:
        if shape is None:
            raise ValueError("a constant-only expression needs at least one input to define the shape")
        return np.full(shape, float(x), dtype=np.float64)
    return np.asarray(x, dtype=np.float64)
