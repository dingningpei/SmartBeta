"""Rank sorts and long-short series on a Panel (vectorised per formation)."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from smart_beta.panel.panel import Panel

SCENARIOS = ("T0", "TS", "TD", "TDD")
TD_D = -0.55
#: TDD: the TD haircut applied only to *distress-like* terminations, i.e. names whose
#: observed return over their final 20 sessions is below this threshold.  In a top-1000
#: liquidity universe almost every termination is an acquisition / going-private /
#: exchange move whose proceeds equal the last close (observed: 1% distress-like,
#: median final-month return +0.3%), so applying -55% to every terminal is not
#: conservative but a factor-dependent bias (it punishes volume-spike and low-vol
#: factors, where deal targets concentrate).  See DECISIONS.md D7.
DISTRESS_RETURN = -0.30
DISTRESS_WINDOW = 20


class BacktestError(ValueError):
    pass


@dataclass
class LongShortResult:
    formations: np.ndarray      # (F,) panel row indices
    gross: np.ndarray           # (F,) EW top-minus-bottom, NaN where not assessable
    net: np.ndarray             # (F,) gross - cost_rate * turnover
    turnover: np.ndarray        # (F,)
    group_means: np.ndarray     # (F, G)
    n_sortable: np.ndarray      # (F,) members with a finite factor value
    n_returns: np.ndarray       # (F, G) members with a finite scenario return
    groups: np.ndarray          # (F, K) int8, 0 = not a sortable member
    scenario: str
    h: int
    n_groups: int
    cost_bps: float


def _winsor_clip(v: np.ndarray, q: float) -> np.ndarray:
    if q <= 0.0:
        return v
    lo, hi = np.percentile(v, [100.0 * q, 100.0 * (1.0 - q)])  # linear, as pandas
    return np.clip(v, lo, hi)


def assign_groups(values: np.ndarray, n_groups: int) -> np.ndarray:
    """Legacy ``assign_groups``: rank method='first' (stable), bucket floor((r-1)G/n)+1."""
    n = values.shape[0]
    order = np.argsort(values, kind="stable")
    ranks = np.empty(n, dtype=np.int64)
    ranks[order] = np.arange(1, n + 1)
    bucket = (ranks - 1) * n_groups // n + 1
    return np.minimum(bucket, n_groups).astype(np.int8)


def distress_terminal(panel: Panel) -> np.ndarray:
    """(K,) bool: the key ends inside the panel and its final-20-session return < DISTRESS_RETURN."""
    cached = getattr(panel, "_distress_terminal", None)
    if cached is not None:
        return cached
    realized = np.asarray(panel.realized("ret"))
    T = realized.shape[0]
    ls = panel.last_session
    out = np.zeros(panel.K, dtype=bool)
    for j in np.nonzero(ls < T)[0]:
        e = int(ls[j])
        if e < DISTRESS_WINDOW:
            continue
        w = realized[e - DISTRESS_WINDOW: e + 1, j]
        w = w[np.isfinite(w)]
        if w.size:
            out[j] = (np.prod(1.0 + w) - 1.0) < DISTRESS_RETURN
    panel._distress_terminal = out  # type: ignore[attr-defined]
    return out


def long_short(
    factor: np.ndarray,
    panel: Panel,
    *,
    scenario: str = "T0",
    h: int = 21,
    n_groups: int = 5,
    cost_bps: float = 10.0,
    winsor_q: float = 0.01,
    universe: int = 1000,
    freq: str = "m",
    fold: tuple[int, int] | None = None,
    d: float = TD_D,
    sign: int = 1,
) -> LongShortResult:
    """EW long-short series of a (T, K) factor matrix over the Panel's formation grid.

    ``fold`` = (start_row, end_row): formations with ``start_row <= f < end_row``
    are used; a realisation window reaching ``end_row`` or beyond is purged (NaN).
    """
    if scenario not in SCENARIOS:
        raise BacktestError(f"scenario must be one of {SCENARIOS}")
    if sign != 1:
        raise BacktestError("sign=-1 is not supported; negate the expression instead")
    factor = np.asarray(factor, dtype=np.float64)
    T, K = factor.shape
    if (T, K) != (panel.T, panel.K):
        raise BacktestError(f"factor shape {(T, K)} != panel {(panel.T, panel.K)}")
    f_rows = panel.formations(freq)
    masks = panel.universe(universe, freq)
    if fold is not None:
        s, e = fold
        keep = (f_rows >= s) & (f_rows < e)
        f_rows, masks = f_rows[keep], masks[keep]
        end_row = e
    else:
        end_row = T
    realized = panel.realized("ret")
    ls = panel.last_session.astype(np.int64)
    distress = distress_terminal(panel) if scenario == "TDD" else None
    cost_rate = cost_bps / 10000.0
    F = len(f_rows)
    G = n_groups

    gross = np.full(F, np.nan)
    turnover = np.zeros(F)
    gmeans = np.full((F, G), np.nan)
    n_sort = np.zeros(F, dtype=np.int64)
    n_ret = np.zeros((F, G), dtype=np.int64)
    groups_all = np.zeros((F, K), dtype=np.int8)
    prev = np.zeros(K, dtype=np.int8)

    for i, f in enumerate(f_rows):
        f = int(f)
        cols = np.nonzero(masks[i])[0]
        vals = factor[f, cols]
        finite = np.isfinite(vals)
        cols, vals = cols[finite], vals[finite]
        n = cols.shape[0]
        n_sort[i] = n
        if n == 0:
            prev = np.zeros(K, dtype=np.int8)
            continue
        grp = assign_groups(_winsor_clip(vals, winsor_q), G)
        cur = np.zeros(K, dtype=np.int8)
        cur[cols] = grp
        groups_all[i] = cur
        # turnover (membership + group changes over the union, first formation 0)
        if i > 0 and prev.any():
            union = (prev > 0) | (cur > 0)
            changed = union & (prev != cur)
            turnover[i] = changed.sum() / union.sum() if union.any() else 0.0
        prev = cur

        # scenario returns over (f, f+h]
        lo, hi = f + 1, min(f + 1 + h, T)
        block = np.asarray(realized[lo:hi][:, cols], dtype=np.float64)
        if block.shape[0] < h:
            block = np.vstack([block, np.full((h - block.shape[0], n), np.nan)])
        cum = np.cumprod(1.0 + block, axis=0)  # NaN propagates forward
        last = ls[cols]
        # Terminal-affected = series ends inside [f, f+h] (legacy label rule, incl.
        # both ends): the observed path is compounded to the last session and the
        # scenario tau applies.  A member ending exactly on f+h has the full-window
        # return under T0 but is still terminal under TS/TD.
        term = (last >= f) & (last <= f + h)
        full = last > f + h
        R = np.full(n, np.nan)
        R[full] = cum[h - 1, full] - 1.0
        e = np.minimum(last - f, h)  # observed sessions for terminal members
        tm = term & (e >= 1)
        R[tm] = cum[e[tm] - 1, np.nonzero(tm)[0]] - 1.0
        R[term & (e == 0)] = 0.0
        # purge windows that reach the fold end
        endpoint = np.where(full, f + h, np.minimum(last, f + h))
        R[endpoint >= end_row] = np.nan
        if scenario != "T0":
            tau_long, tau_short = (-1.0, 1.0) if scenario == "TS" else (d, -d)
            affected = term if scenario != "TDD" else (term & distress[cols])
            tau = np.zeros(n)
            tau[affected & (grp == G)] = tau_long
            tau[affected & (grp == 1)] = tau_short
            R = (1.0 + R) * (1.0 + tau) - 1.0
        # EW group means ignoring NaN
        ok = np.isfinite(R)
        for g in range(1, G + 1):
            sel = (grp == g) & ok
            c = int(sel.sum())
            n_ret[i, g - 1] = c
            if c:
                gmeans[i, g - 1] = R[sel].mean()
        gross[i] = gmeans[i, G - 1] - gmeans[i, 0]

    net = gross - cost_rate * turnover
    return LongShortResult(
        formations=f_rows, gross=gross, net=net, turnover=turnover, group_means=gmeans,
        n_sortable=n_sort, n_returns=n_ret, groups=groups_all, scenario=scenario, h=h,
        n_groups=G, cost_bps=cost_bps,
    )
