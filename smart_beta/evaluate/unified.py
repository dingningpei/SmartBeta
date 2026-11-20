"""Unified factor evaluation v1 (``docs/planning/EVALUATION_2026-11-20.md``, frozen 2026-11-20).

One call per factor writes one card; a card is never overwritten and every evaluation is appended to
``ledger.jsonl`` next to this file (the trial count comes from it).

Choices the frozen text leaves open, fixed here before any return was read through this module:
* Newey-West lags for the IC t: 6 (the project's ``classic.LAGS``).  The error table in the text assumed
  independent months.
* Neutralising regression: the construction's own (least squares weighted by benchmark weight on two-digit
  SIC dummies, beta252 and log market cap), on the factor's rank inside the benchmark; no clipping.
* A name without beta252 or without a factor value takes no part in the IC.
* Overlap: R^2 of the neutral rank on the neutral ranks of the factors already *passed*, in the order
  they were evaluated (calibration: registry order).  With nothing passed it is reported as 0.
* Half-life: IC(h) means over the formation dates that have all twelve horizons; grid of 200 half-lives
  from 0.25 to 60 months (log-spaced), least squares with IC(1) fixed at its mean.  "Undefined" when the
  IC(1) t on those dates is under 2, or the rank correlation of IC(h) with h is above -0.5, or the fit
  explains under half of the variance of IC(h).
* Calibration bar: the eleven factors already read on this sample are all read against T(12) = 2.64.
* ``collinear_r2``: R^2 of the raw rank on the controls.  A factor that is itself a control (beta) has
  nothing left after neutralising; its failure is by construction, not a finding.
* Long-only veto: the factor's universe percentile rank alone as the score (one real rank is enough),
  through ``construct.stratified_targets(k = 0.6, n = 200)`` and ``backtest.run``; target level, tiered costs."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import norm

from smart_beta.evaluate.classic import FIRST_FORMATION, LAGS, LAST_FORMATION
from smart_beta.evaluate.stats import mean_nw_t
from smart_beta.factors.compute import FUNCTIONS
from smart_beta.portfolio import backtest as bt
from smart_beta.portfolio import construct

LEDGER = Path(__file__).with_name("ledger.jsonl")
HORIZONS = 12
COVERAGE_MIN, HALF_LIFE_MIN, RECENT, OVERLAP_R2 = 0.60, 1.0, 36, 0.5
K, N_SAT = 0.6, 200
ALREADY_READ = 11                    # the ten classic factors and margin_mix: trials 1..11, calibration only


def bar(trials: int) -> float:
    """The IC-t threshold for the ``trials``-th evaluation: one-sided 5% family-wise, never under 2."""
    return float(max(2.0, norm.ppf(1 - 0.05 / max(trials, 1))))


def trials_so_far() -> int:
    return sum(1 for _ in LEDGER.open()) if LEDGER.exists() else 0


def prepare(m: pd.DataFrame, ents: pd.DataFrame) -> dict:
    """Everything that does not depend on the factor: the sample, benchmark rows with controls, and the
    (formation date x key) returns of months t+1 .. t+12."""
    ms = m[(m["date"] >= FIRST_FORMATION) & (m["date"] <= LAST_FORMATION)]
    sic = ents.set_index("cik")["sic"]
    b = construct.benchmark(ms).merge(ms[["date", "key", "cik", "company_mcap", "beta252"]], on=["date", "key"])
    b["sector"] = b["cik"].map(construct.sic2(sic)).fillna("unknown")
    R = m.pivot_table(index="date", columns="key", values="ret", aggfunc="first").sort_index()
    fwd = {h: R.shift(-h) for h in range(1, HORIZONS + 1)}
    return {"m": m, "ms": ms, "bench": b, "fwd": fwd, "sector_of_cik": construct.sic2(sic), "division_of_cik": bt.sic_division(sic)}


def _resid(y: np.ndarray, X: np.ndarray, w: np.ndarray) -> tuple[np.ndarray, float]:
    sw = np.sqrt(w)[:, None]
    coef = np.linalg.lstsq(X * sw, y * sw[:, 0], rcond=None)[0]
    res = y - X @ coef
    tot = ((y - np.average(y, weights=w)) ** 2 * w).sum()
    return res, float(1 - (res ** 2 * w).sum() / tot) if tot > 0 else np.nan


def neutral_rank(value: pd.Series, bench: pd.DataFrame) -> tuple[pd.Series, float, float]:
    """((date, key)-indexed neutral rank over the benchmark, median monthly coverage, mean R^2 on the controls).
    ``value`` is (date, key)-indexed and already direction-signed."""
    x = bench.assign(v=value.reindex(pd.MultiIndex.from_frame(bench[["date", "key"]])).to_numpy())
    out, cov, r2 = [], [], []
    for d, g in x.groupby("date", sort=True):
        ok = g["v"].notna() & g["beta252"].notna()
        cov.append(g["v"].notna().mean())
        g = g[ok]
        if len(g) < 100:
            continue
        X = pd.get_dummies(g["sector"], dtype=float)
        X["beta"] = g["beta252"] - g["beta252"].mean()
        X["lme"] = np.log(g["company_mcap"]) - np.log(g["company_mcap"]).mean()
        res, r = _resid(g["v"].rank(pct=True).to_numpy(), X.to_numpy(), g["w"].to_numpy())
        r2.append(r)
        out.append(pd.Series(res, index=pd.MultiIndex.from_arrays([g["date"], g["key"]])))
    return pd.concat(out), float(np.median(cov)), float(np.mean(r2))


def ic_table(nr: pd.Series, fwd: dict[int, pd.DataFrame]) -> pd.DataFrame:
    """Spearman rank IC per formation date (rows) and horizon 1..12 (columns)."""
    rows = {}
    for d, s in nr.groupby(level=0):
        s = s.droplevel(0)
        rec = {}
        for h, F in fwd.items():
            r = F.loc[d].reindex(s.index) if d in F.index else pd.Series(np.nan, index=s.index)
            ok = r.notna().to_numpy()
            rec[h] = float(np.corrcoef(s[ok].rank(), r[ok].rank())[0, 1]) if ok.sum() >= 100 else np.nan
        rows[d] = rec
    return pd.DataFrame(rows).T.sort_index()


def half_life(ic: pd.DataFrame) -> dict:
    """Signal half-life in months from the mean IC by horizon, or undefined (see the module docstring)."""
    full = ic.dropna()
    prof = full.mean()
    t1 = mean_nw_t(full[1].to_numpy(), LAGS)[1] if len(full) > 12 else np.nan
    out = {"dates": int(len(full)), "ic_by_horizon": [round(float(v), 5) for v in prof], "ic1_t": float(t1), "half_life_months": None}
    h = np.arange(1, HORIZONS + 1)
    if not (np.isfinite(t1) and abs(t1) >= 2):
        return out | {"undefined": "IC(1) t under 2"}
    if pd.Series(prof.to_numpy() * np.sign(prof[1])).corr(pd.Series(h), method="spearman") > -0.5:
        return out | {"undefined": "IC(h) not decreasing"}
    grid = np.exp(np.linspace(np.log(0.25), np.log(60), 200))
    fit = prof[1] * 2.0 ** (-(h[None, :] - 1) / grid[:, None])
    sse = ((fit - prof.to_numpy()[None, :]) ** 2).sum(1)
    i = int(sse.argmin())
    r2 = 1 - sse[i] / ((prof - prof.mean()) ** 2).sum()
    if r2 < 0.5:
        return out | {"undefined": "fit explains under half"}
    return out | {"half_life_months": float(grid[i]), "fit_r2": float(r2)}


def monitor(forward_ic: np.ndarray) -> str:
    """Exhaustion state from the ICs recorded after the factor's definition was committed, looked at every
    month: 退役 once the cumulative mean is <= 0 at or after month 24; 观察 once the cumulative t is <= -1 at
    or after month 12 (and not retired); else 正常."""
    x = np.asarray(forward_ic, float)
    x = x[np.isfinite(x)]
    n = np.arange(1, len(x) + 1)
    c = np.cumsum(x)
    if ((c <= 0) & (n >= 24)).any():
        return "退役"
    if len(x) >= 12:
        sd = np.array([x[:k].std(ddof=1) if k > 1 else np.nan for k in n])
        t = c / n / (sd / np.sqrt(n))
        if ((t <= -1) & (n >= 12)).any():
            return "观察"
    return "正常"


def evaluate(spec: dict, prep: dict, passed: dict[str, pd.Series], trial: int, threshold: float,
             out_dir: Path | None = None, calibration: bool = False) -> tuple[dict, pd.Series]:
    """The card of one factor and its neutral rank.  ``passed``: name -> neutral rank of the factors already
    passed.  Writes ``<out_dir>/<name>.json`` (never overwrites) and appends to the ledger."""
    name = spec["name"]
    if out_dir is not None and (out_dir / f"{name}.json").exists():
        raise SystemExit(f"{name} already has a card in {out_dir}: one evaluation per factor")
    ms, m = prep["ms"], prep["m"]
    u = ms[ms["universe"]]
    v = (FUNCTIONS[spec["fn"]](u) * spec["direction"]).replace([np.inf, -np.inf], np.nan)
    v.index = pd.MultiIndex.from_arrays([u["date"], u["key"]])
    nr, coverage, collinear = neutral_rank(v, prep["bench"])
    ic = ic_table(nr, prep["fwd"])
    ic1 = ic[1].dropna()
    mean, t, n = mean_nw_t(ic1.to_numpy(), LAGS)
    sd = float(ic1.std(ddof=1))
    q = np.array_split(ic1.to_numpy(), 4)
    halves = np.array_split(ic1.to_numpy(), 2)
    icir = lambda a: float(a.mean() / a.std(ddof=1) * np.sqrt(12))
    hl = half_life(ic)
    overlap = 0.0
    if passed:
        P = pd.DataFrame(passed).reindex(nr.index)
        ok = P.notna().all(axis=1)
        if ok.sum() > 1000:
            _, overlap = _resid(nr[ok].to_numpy(), np.column_stack([np.ones(int(ok.sum())), P[ok].to_numpy()]), np.ones(int(ok.sum())))
    score = v.groupby(level=0).rank(pct=True)
    targets = construct.stratified_targets(ms, score, prep["sector_of_cik"], prep["division_of_cik"], K, N_SAT)
    s, w = bt.run(m, None, targets=targets)
    b = prep["bench"][["date", "key", "w"]].merge(w.rename(columns={"w": "wp"}), on=["date", "key"], how="left").fillna({"wp": 0.0})
    active_share = float((b["wp"] - b["w"]).abs().groupby(b["date"]).sum().mean() / 2)
    assert active_share > 0.01, f"{name}: the single-factor portfolio is the benchmark (active share {active_share})"
    lo = bt.metrics(s)
    recent = float(ic1.iloc[-RECENT:].mean())
    vetoes = {"coverage": bool(coverage < COVERAGE_MIN),
              "half_life": bool(hl["half_life_months"] is not None and hl["half_life_months"] < HALF_LIFE_MIN),
              "recent_36m": bool(recent <= 0), "long_only": bool(lo["net_active_ann"] <= 0)}
    decides = bool(t >= threshold)
    verdict = "并入已通过因子" if (decides and not any(vetoes.values()) and overlap >= OVERLAP_R2) else ("通过" if decides and not any(vetoes.values()) else "不通过")
    card = {"name": name, "trial": trial, "calibration": calibration, "evaluated": date.today().isoformat(), "threshold": threshold,
            "ic": {"mean": float(mean), "nw_t": float(t), "months": int(n), "sd": sd, "icir": float(mean / sd * np.sqrt(12)),
                   "hit_rate": float((ic1 > 0).mean()), "recent_36m_mean": recent,
                   "quarters_mean": [float(a.mean()) for a in q], "halves_icir": [icir(a) for a in halves]},
            "coverage_median": coverage, "collinear_r2": collinear, "overlap_r2": float(overlap), "half_life": hl,
            "long_only": {"net_active_ann": lo["net_active_ann"], "gross_active_ann": lo["gross_active_ann"], "tracking_error_ann": lo["tracking_error_ann"],
                          "ir_net": lo["ir_net"], "turnover_one_way_ann": lo["turnover_one_way_ann"], "cost_drag_ann": lo["cost_drag_ann"],
                          "longest_active_drawdown_months": lo["longest_active_drawdown_months"], "active_share": active_share},
            "decides": decides, "vetoes": vetoes, "verdict": verdict}
    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / f"{name}.json").write_text(json.dumps(card, indent=1, ensure_ascii=False))
        with LEDGER.open("a") as f:
            f.write(json.dumps({"trial": trial, "name": name, "evaluated": card["evaluated"], "calibration": calibration,
                                "threshold": round(threshold, 4), "ic_t": round(float(t), 4), "verdict": verdict}, ensure_ascii=False) + "\n")
    return card, nr
