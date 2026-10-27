"""Long-short with a per-key terminal mask (Campaign-5 D-3 option C; DECISIONS.md D18).

``sort.long_short`` hard-codes which terminations get the haircut (TD: every one,
TDD: price-distress only).  Option C decides it per key from EDGAR filings
(``docs/exit_classification_2026-10-26/RULES_v2.md``), so this module takes the
choice as a (K,) bool mask and applies ``d`` / ``-d`` by economic leg exactly as
``sort.long_short`` does.  Everything else (members, winsorisation, buckets,
turnover, terminal compounding, fold purge) is the ``long_short`` loop body,
copied unchanged; ``tests/backtest/test_keyed_equivalence.py`` pins T0 / TD / TS /
TDD to ``sort.long_short`` bit for bit.  ``members`` optionally narrows the universe
to a fixed key set (Campaign-5: top-1000 restricted to EDGAR-mapped filers).

v2 note: the S6 freeze that kept this separate from ``sort.py`` is retired (D19).
``long_short_masked`` is the more general interface and is meant to become the single
implementation, with ``sort.long_short`` as a thin wrapper (PLAN_V2 phase 0).
"""

from __future__ import annotations

from pathlib import Path
from typing import Mapping

import numpy as np
import pandas as pd

from smart_beta.backtest.sort import TD_D, BacktestError, LongShortResult, _winsor_clip, assign_groups, distress_terminal
from smart_beta.panel.panel import Panel

#: exit classes that are treated as proceeds = last close (tau = 0); every other class,
#: and every ending key the classification does not cover, gets the haircut (RULES v2).
NO_TAU_CLASSES = ("ACQUIRED", "CONTINUES")


def standard_masks(panel: Panel) -> dict[str, np.ndarray | None]:
    """The masks that reproduce ``sort.long_short`` scenarios T0 / TD / TDD (TS = TD's mask with d = -1)."""
    return {"T0": None, "TD": np.ones(panel.K, dtype=bool), "TDD": distress_terminal(panel)}


def edgar_mask(panel: Panel, exits_csv: Path | str) -> tuple[np.ndarray, np.ndarray]:
    """(mask, covered), both (K,) bool, from a ``classify_exits.py`` ``exits.csv``.

    ``mask``: the key ends inside the panel and is not classified ACQUIRED / CONTINUES.
    ``covered``: the key appears in the CSV.  Ending keys that are not covered get the
    haircut by default; callers should count how many terminal members that touches.
    """
    x = pd.read_csv(exits_csv, usecols=["security_key", "cls"])
    if x["security_key"].duplicated().any():
        raise BacktestError(f"{exits_csv}: duplicate security_key rows")
    idx = panel.key_index()
    unknown = [k for k in x["security_key"] if k not in idx]
    if unknown:
        raise BacktestError(f"{exits_csv}: {len(unknown)} keys not in the panel, e.g. {unknown[:3]}")
    covered = np.zeros(panel.K, dtype=bool)
    no_tau = np.zeros(panel.K, dtype=bool)
    cols = np.array([idx[k] for k in x["security_key"]], dtype=np.int64)
    covered[cols] = True
    no_tau[cols[x["cls"].isin(NO_TAU_CLASSES).to_numpy()]] = True
    ends = panel.last_session < panel.T
    if (covered & ~ends).any():
        raise BacktestError(f"{exits_csv}: {int((covered & ~ends).sum())} classified keys do not end inside the panel")
    return ends & ~no_tau, covered


def identity_members(panel: Panel, identity_parquet: Path | str) -> np.ndarray:
    """(K,) bool: the key's v1.3 ``identity_map`` status is MAPPED (one status per key, not time-varying)."""
    m = pd.read_parquet(identity_parquet, columns=["security_key", "status"])
    mapped = set(m.loc[m["status"] == "MAPPED", "security_key"])
    return np.array([k in mapped for k in panel.keys], dtype=bool)


def long_short_masked(
    factor: np.ndarray,
    panel: Panel,
    masks: Mapping[str, np.ndarray | None],
    *,
    members: np.ndarray | None = None,
    h: int = 21,
    n_groups: int = 5,
    cost_bps: float = 10.0,
    winsor_q: float = 0.01,
    universe: int = 1000,
    freq: str = "m",
    fold: tuple[int, int] | None = None,
    d: float = TD_D,
) -> dict[str, LongShortResult]:
    """``sort.long_short`` for several terminal masks at once (one sort per formation).

    ``masks[name]`` is a (K,) bool array: a terminal-affected member whose key is True gets
    ``d`` on the long leg (group G) and ``-d`` on the short leg (group 1).  ``None`` = no haircut.
    ``members`` (K,) bool, if given, is intersected with the top-``universe`` mask of every
    formation (filter after ranking, not a re-ranked top-N).
    The returned ``LongShortResult.scenario`` is the mask's name.
    """
    factor = np.asarray(factor, dtype=np.float64)
    T, K = factor.shape
    if (T, K) != (panel.T, panel.K):
        raise BacktestError(f"factor shape {(T, K)} != panel {(panel.T, panel.K)}")
    for name, m in masks.items():
        if m is not None and np.asarray(m).shape != (K,):
            raise BacktestError(f"mask {name!r} has shape {np.asarray(m).shape}, expected {(K,)}")
    f_rows = panel.formations(freq)
    umasks = panel.universe(universe, freq)
    if members is not None:
        members = np.asarray(members, dtype=bool)
        if members.shape != (K,):
            raise BacktestError(f"members has shape {members.shape}, expected {(K,)}")
        umasks = np.asarray(umasks) & members[None, :]
    if fold is not None:
        s, e = fold
        keep = (f_rows >= s) & (f_rows < e)
        f_rows, umasks = f_rows[keep], umasks[keep]
        end_row = e
    else:
        end_row = T
    realized = panel.realized("ret")
    ls = panel.last_session.astype(np.int64)
    names = list(masks)
    km = {nm: (None if masks[nm] is None else np.asarray(masks[nm], dtype=bool)) for nm in names}
    cost_rate = cost_bps / 10000.0
    F = len(f_rows)
    G = n_groups

    gross = {nm: np.full(F, np.nan) for nm in names}
    gmeans = {nm: np.full((F, G), np.nan) for nm in names}
    n_ret = {nm: np.zeros((F, G), dtype=np.int64) for nm in names}
    turnover = np.zeros(F)
    n_sort = np.zeros(F, dtype=np.int64)
    groups_all = np.zeros((F, K), dtype=np.int8)
    prev = np.zeros(K, dtype=np.int8)

    for i, f in enumerate(f_rows):
        f = int(f)
        cols = np.nonzero(umasks[i])[0]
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
        if i > 0 and prev.any():
            union = (prev > 0) | (cur > 0)
            changed = union & (prev != cur)
            turnover[i] = changed.sum() / union.sum() if union.any() else 0.0
        prev = cur

        # scenario returns over (f, f+h], as sort.long_short
        lo, hi = f + 1, min(f + 1 + h, T)
        block = np.asarray(realized[lo:hi][:, cols], dtype=np.float64)
        if block.shape[0] < h:
            block = np.vstack([block, np.full((h - block.shape[0], n), np.nan)])
        cum = np.cumprod(1.0 + block, axis=0)
        last = ls[cols]
        term = (last >= f) & (last <= f + h)
        full = last > f + h
        R0 = np.full(n, np.nan)
        R0[full] = cum[h - 1, full] - 1.0
        e = np.minimum(last - f, h)
        tm = term & (e >= 1)
        R0[tm] = cum[e[tm] - 1, np.nonzero(tm)[0]] - 1.0
        R0[term & (e == 0)] = 0.0
        endpoint = np.where(full, f + h, np.minimum(last, f + h))
        R0[endpoint >= end_row] = np.nan

        for nm in names:
            R = R0
            if km[nm] is not None:
                affected = term & km[nm][cols]
                tau = np.zeros(n)
                tau[affected & (grp == G)] = d
                tau[affected & (grp == 1)] = -d
                R = (1.0 + R0) * (1.0 + tau) - 1.0
            ok = np.isfinite(R)
            for g in range(1, G + 1):
                sel = (grp == g) & ok
                c = int(sel.sum())
                n_ret[nm][i, g - 1] = c
                if c:
                    gmeans[nm][i, g - 1] = R[sel].mean()
            gross[nm][i] = gmeans[nm][i, G - 1] - gmeans[nm][i, 0]

    return {
        nm: LongShortResult(
            formations=f_rows, gross=gross[nm], net=gross[nm] - cost_rate * turnover, turnover=turnover,
            group_means=gmeans[nm], n_sortable=n_sort, n_returns=n_ret[nm], groups=groups_all, scenario=nm,
            h=h, n_groups=G, cost_bps=cost_bps,
        )
        for nm in names
    }
