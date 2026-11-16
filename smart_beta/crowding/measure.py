"""Unsigned reaction profile of an event type (restart, 2026-11-16).

Per event, with abnormal return a_t = r_t - r_market,t, sigma = std of a over sessions [-120, -21]
(at least 60), z_t = a_t / sigma clipped at +-10 and excess variance x_t = z_t^2 - 1:

* P = sum x over [-5, -1]   (the market reacted before EDGAR acceptance)
* Q = sum x over [0, E]     (reacted by the entry session E)
* L = sum x over [E+1, 20]  (left after entry)

Type level: reaction R = mean(P + Q + L); share over by entry A = (sum P + sum Q) / (sum P + sum Q + sum L).
Intervals: bootstrap that resamples day-0 dates (events on one date move together).  Nothing here
computes a signed mean return: only squares of standardized abnormal returns and log volumes."""

from __future__ import annotations

import numpy as np
import pandas as pd

PRE, POST, BASE = (-5, -1), 20, (-120, -21)
MIN_BASE, ZCLIP = 60, 10.0


def profile(abn: np.ndarray, logvol: np.ndarray, day0: np.ndarray, entry: int) -> dict[str, np.ndarray]:
    """``abn`` / ``logvol``: (sessions, stocks) arrays; ``day0``: (n, 2) of (session index, stock index).
    Returns per-event P, Q, L, and mean abnormal log volume pre / to entry / after; NaN where a window
    is incomplete."""
    n = len(day0)
    out = {k: np.full(n, np.nan) for k in ("P", "Q", "L", "vP", "vQ", "vL")}
    T = abn.shape[0]
    for i, (t, j) in enumerate(day0):
        if t + BASE[0] < 0 or t + POST >= T:
            continue
        base = abn[t + BASE[0]: t + BASE[1] + 1, j]
        ok = np.isfinite(base)
        if ok.sum() < MIN_BASE:
            continue
        sd = base[ok].std(ddof=1)
        if not sd > 0:
            continue
        w = abn[t + PRE[0]: t + POST + 1, j]
        if not np.isfinite(w).all():
            continue
        x = np.clip(w / sd, -ZCLIP, ZCLIP) ** 2 - 1
        k0 = -PRE[0]
        out["P"][i], out["Q"][i], out["L"][i] = x[:k0].sum(), x[k0: k0 + entry + 1].sum(), x[k0 + entry + 1:].sum()
        lv = logvol[t + BASE[0]: t + POST + 1, j]
        med = np.nanmedian(lv[: BASE[1] - BASE[0] + 1])
        v = lv[-(POST - PRE[0] + 1):] - med
        out["vP"][i], out["vQ"][i], out["vL"][i] = np.nanmean(v[:k0]), np.nanmean(v[k0: k0 + entry + 1]), np.nanmean(v[k0 + entry + 1:])
    return out


def summarize(P: np.ndarray, Q: np.ndarray, L: np.ndarray, dates: np.ndarray, reps: int = 1000, seed: int = 0) -> dict:
    """R, A and their 95% bootstrap intervals (resampling day-0 dates)."""
    ok = np.isfinite(P) & np.isfinite(Q) & np.isfinite(L)
    P, Q, L, dates = P[ok], Q[ok], L[ok], dates[ok]
    def stats(p, q, l):
        tot = p.sum() + q.sum() + l.sum()
        return (p + q + l).mean(), ((p.sum() + q.sum()) / tot) if tot > 0 else np.nan
    R, A = stats(P, Q, L)
    groups = pd.Series(np.arange(len(dates))).groupby(dates).indices
    keys = list(groups)
    rng = np.random.default_rng(seed)
    bs = []
    for _ in range(reps):
        pick = np.concatenate([groups[keys[i]] for i in rng.integers(0, len(keys), len(keys))])
        bs.append(stats(P[pick], Q[pick], L[pick]))
    bs = np.array(bs)
    lo, hi = np.nanpercentile(bs, 2.5, axis=0), np.nanpercentile(bs, 97.5, axis=0)
    return {"n": int(ok.sum()), "dates": len(keys), "R": float(R), "R_lo": float(lo[0]), "R_hi": float(hi[0]),
            "A": float(A), "A_lo": float(lo[1]), "A_hi": float(hi[1]), "pre_share": float(P.sum() / (P.sum() + Q.sum() + L.sum()))}


def verdict(s: dict, placebo: dict, a_control: float, min_n: int = 100, line: float = 0.5) -> str:
    """Stage-2 verdict of one type (see scripts/crowding_run.py)."""
    if s["n"] < min_n:
        return "样本不足"
    if s["R_lo"] <= placebo["R_hi"]:
        return "无法判断（无反应）"
    if s["A_lo"] >= line * a_control:
        return "拥挤"
    if s["A_hi"] < line * a_control:
        return "未见拥挤"
    return "不确定"
