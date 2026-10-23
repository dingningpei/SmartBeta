"""S2: demeaned block-bootstrap null for the atlas head.

Question answered: "in a grid of S correlated specs, how large does the largest
|IC t| (and the 99th-percentile |IC t|) get when no spec has any true mean IC?"

Method (the standard one for max-statistics over many correlated strategies,
e.g. White 2000 / Harvey-Liu): take the stored weekly IC series of every spec
(S x F), subtract each spec's own mean (imposing H0: mean IC = 0 for every spec),
then draw circular block-bootstrap samples of the *time index* (block length
``block`` formations, default 13 ≈ a quarter) applied identically to all specs,
so cross-spec dependence and within-block autocorrelation are preserved, and
recompute each spec's Newey-West t.  The same is done for the weekly TD
long-short net series.

A time-block *permutation of forward returns* was tried first and rejected:
persistent cross-sectional premia survive it (a factor ranked at f correlates
with returns at an unrelated date through persistent stock characteristics),
so its "null" max|t| exceeded the observed one.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np

from smart_beta.backtest.stats import mean_nw_t


def _nw_t_rows(x: np.ndarray, lags: int = 5, min_n: int = 24) -> np.ndarray:
    """Newey-West t of the mean for every row of x (NaN-aware), vectorised Bartlett kernel."""
    x = np.asarray(x, dtype=np.float64)
    m = np.isfinite(x)
    n = m.sum(axis=1)
    xz = np.where(m, x, 0.0)
    mean = xz.sum(axis=1) / np.maximum(n, 1)
    e = np.where(m, x - mean[:, None], 0.0)
    # long-run variance: gamma0 + 2 * sum_k w_k gamma_k with w_k = 1 - k/(L+1), gamma_k = sum e_t e_{t-k} / n
    lrv = (e * e).sum(axis=1)
    for k in range(1, lags + 1):
        w = 1.0 - k / (lags + 1.0)
        lrv = lrv + 2.0 * w * (e[:, k:] * e[:, :-k]).sum(axis=1)
    lrv = lrv / np.maximum(n, 1)
    with np.errstate(invalid="ignore", divide="ignore"):
        t = mean / np.sqrt(lrv / np.maximum(n, 1))
    t[n < min_n] = np.nan
    return t


def _block_bootstrap_index(F: int, block: int, rng: np.random.Generator) -> np.ndarray:
    starts = rng.integers(0, F, size=int(np.ceil(F / block)))
    idx = np.concatenate([(s + np.arange(block)) % F for s in starts])[:F]
    return idx


def run_null(atlas_dir: Path | str, *, n_boot: int = 1000, block: int = 13, seed: int = 0, log=print) -> dict:
    out = Path(atlas_dir)
    ic = np.load(out / "series" / "ic_weekly.npy").astype(np.float64)
    series = {"ic": ic}
    for sc in ("td", "t0", "tdd"):
        pth = out / "series" / f"ls_{sc}_weekly.npy"
        if pth.is_file():
            series["ls" if sc == "td" else f"ls_{sc}"] = np.load(pth).astype(np.float64)
    S, F = ic.shape
    rng = np.random.default_rng(seed)
    t0 = time.time()
    obs = {k: _nw_t_rows(v) for k, v in series.items()}
    dem = {k: (v - np.nanmean(v, axis=1, keepdims=True)) for k, v in series.items()}
    stats = {k: {"max": [], "q99": [], "q95": []} for k in dem}
    for b in range(n_boot):
        idx = _block_bootstrap_index(F, block, rng)
        for k, v in dem.items():
            t = np.abs(_nw_t_rows(v[:, idx]))
            stats[k]["max"].append(float(np.nanmax(t)))
            stats[k]["q99"].append(float(np.nanquantile(t, 0.99)))
            stats[k]["q95"].append(float(np.nanquantile(t, 0.95)))
        if log and (b + 1) % 200 == 0:
            log(f"[{time.time() - t0:5.0f}s] bootstrap {b + 1}/{n_boot}: max|IC t| {stats['ic']['max'][-1]:.2f}")
    res: dict = {"n_specs": int(S), "n_formations": int(F), "block": block, "n_boot": n_boot, "seed": seed, "method": "demeaned circular block bootstrap, NW lags 5"}
    for k in dem:
        o = np.abs(obs[k])
        mx = np.array(stats[k]["max"])
        res[k] = {
            "observed": {"max_abs_t": float(np.nanmax(o)), "q99_abs_t": float(np.nanquantile(o, 0.99)), "q95_abs_t": float(np.nanquantile(o, 0.95)),
                         "n_abs_t_gt_2": int(np.nansum(o > 2)), "n_abs_t_gt_3": int(np.nansum(o > 3))},
            "null_max_abs_t": {"mean": float(mx.mean()), "q50": float(np.quantile(mx, .5)), "q95": float(np.quantile(mx, .95)), "q99": float(np.quantile(mx, .99))},
            "null_q99_abs_t_q95": float(np.quantile(stats[k]["q99"], .95)),
            "null_q95_abs_t_q95": float(np.quantile(stats[k]["q95"], .95)),
            "p_value_max": float((mx >= np.nanmax(o)).mean()),
            "n_specs_above_null_q95_max": int(np.nansum(o >= np.quantile(mx, .95))),
        }
        np.save(out / "series" / f"null_max_abs_t_{k}.npy", mx)
        np.save(out / "series" / f"obs_t_{k}.npy", obs[k])
    res["elapsed_s"] = round(time.time() - t0, 1)
    (out / "null.json").write_text(json.dumps(res, indent=1))
    if log:
        for k in dem:
            r = res[k]
            log(f"null[{k}]: observed max|t| {r['observed']['max_abs_t']:.2f} vs bootstrap max|t| q95 {r['null_max_abs_t']['q95']:.2f} (p={r['p_value_max']:.3f}); "
                f"specs above that bar: {r['n_specs_above_null_q95_max']}")
    return res
