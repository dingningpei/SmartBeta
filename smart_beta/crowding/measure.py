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


# --------------------------------------------------------------------------- run 2: share of the excess over the placebo

LEVEL = (-25, -6)      # run 2: each event's own pre-window level of z^2, subtracted per day from both windows


def profile2(abn: np.ndarray, day0: np.ndarray, entry: int) -> dict[str, np.ndarray]:
    """Per event, with z = a / (1.4826 x MAD of a over [-120, -21], at least 60 sessions) clipped at
    +-10 and the event's own level lvl = mean z^2 over [-25, -6]: early = sum (z^2 - lvl) over [-5, E],
    late = sum (z^2 - lvl) over [E+1, 20].  A volatile spell that covers the whole window therefore
    adds nothing.  The excess is then taken against a placebo measured the same way (``summarize2``)."""
    n = len(day0)
    early, late = np.full(n, np.nan), np.full(n, np.nan)
    T = abn.shape[0]
    k0 = -LEVEL[0]
    for i, (t, j) in enumerate(day0):
        if t + BASE[0] < 0 or t + POST >= T:
            continue
        w = abn[t + LEVEL[0]: t + POST + 1, j]
        base = abn[t + BASE[0]: t + BASE[1] + 1, j]
        base = base[np.isfinite(base)]
        if not np.isfinite(w).all() or len(base) < MIN_BASE:
            continue
        mad = 1.4826 * np.median(np.abs(base - np.median(base)))
        if not mad > 0:
            continue
        q = np.clip(w / mad, -ZCLIP, ZCLIP) ** 2
        lvl = q[: LEVEL[1] - LEVEL[0] + 1].mean()
        e0 = k0 + PRE[0]
        early[i] = (q[e0: k0 + entry + 1] - lvl).sum()
        late[i] = (q[k0 + entry + 1:] - lvl).sum()
    return {"early": early, "late": late}


def summarize2(ev: dict, ev_dates: np.ndarray, pl: dict, pl_dates: np.ndarray, reps: int = 1000, seed: int = 0) -> dict:
    """Excess over the placebo: X_e = mean early - placebo mean early, X_l likewise; reaction X = X_e + X_l;
    share over by entry A = X_e / X.  Both samples are resampled by day-0 date, independently."""
    def clean(d, dates):
        ok = np.isfinite(d["early"]) & np.isfinite(d["late"])
        return d["early"][ok], d["late"][ok], dates[ok]
    e1, l1, d1 = clean(ev, ev_dates)
    e0, l0, d0 = clean(pl, pl_dates)
    def stat(a, b, c, d):
        xe, xl = a.mean() - c.mean(), b.mean() - d.mean()
        return xe + xl, (xe / (xe + xl)) if xe + xl > 0 else np.nan
    X, A = stat(e1, l1, e0, l0) if len(e1) and len(e0) else (np.nan, np.nan)
    rng = np.random.default_rng(seed)
    g1, g0 = pd.Series(np.arange(len(d1))).groupby(d1).indices, pd.Series(np.arange(len(d0))).groupby(d0).indices
    k1, k0 = list(g1), list(g0)
    bs = []
    for _ in range(reps if k1 and k0 else 0):
        p1 = np.concatenate([g1[k1[i]] for i in rng.integers(0, len(k1), len(k1))])
        p0 = np.concatenate([g0[k0[i]] for i in rng.integers(0, len(k0), len(k0))])
        bs.append(stat(e1[p1], l1[p1], e0[p0], l0[p0]))
    bs = np.array(bs) if bs else np.full((1, 2), np.nan)
    lo, hi = np.nanpercentile(bs, 2.5, axis=0), np.nanpercentile(bs, 97.5, axis=0)
    return {"n": int(len(e1)), "dates": len(k1), "X": float(X), "X_lo": float(lo[0]), "X_hi": float(hi[0]),
            "A": float(A), "A_lo": float(lo[1]), "A_hi": float(hi[1]),
            "early_per_day": float(e1.mean() / (-PRE[0] + 1 + 1)) if len(e1) else np.nan}


LINE = 0.5            # owner-set: crowded when at least half of the excess reaction is over by entry


def verdict2(s: dict, min_n: int = 100, line: float = LINE) -> str:
    if s["n"] < min_n:
        return "样本不足"
    if not s["X_lo"] > 0:
        return "无法判断（无反应）"
    if s["A_lo"] >= line:
        return "拥挤"
    if s["A_hi"] < line:
        return "未见拥挤"
    return "不确定"
