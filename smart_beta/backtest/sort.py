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

    A thin wrapper of ``keyed.long_short_masked``, the single implementation: T0 = no
    mask; TD = every terminal, haircut ``d``; TS = every terminal, ``d = -1`` (long leg
    -100%, short leg +100%); TDD = distress-like terminals only, haircut ``d``.
    """
    from smart_beta.backtest.keyed import long_short_masked   # keyed imports this module

    if scenario not in SCENARIOS:
        raise BacktestError(f"scenario must be one of {SCENARIOS}")
    if sign != 1:
        raise BacktestError("sign=-1 is not supported; negate the expression instead")
    mask = {"T0": None, "TS": np.ones(panel.K, dtype=bool), "TD": np.ones(panel.K, dtype=bool)}.get(scenario)
    if scenario == "TDD":
        mask = distress_terminal(panel)
    return long_short_masked(factor, panel, {scenario: mask}, h=h, n_groups=n_groups, cost_bps=cost_bps,
                             winsor_q=winsor_q, universe=universe, freq=freq, fold=fold,
                             d=-1.0 if scenario == "TS" else d)[scenario]
