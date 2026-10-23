"""Series and cross-sectional statistics.

* :func:`mean_nw_t` — mean with a Newey-West (Bartlett, ``maxlags``) t, the
  legacy ``metrics.long_short_mean_tstat`` identity (statsmodels HAC).
* :func:`ewc_t` — the frozen ``EWC_T23_ONE_SIDED`` fixed-``nu`` test
  (Lazarus-Lewis-Stock-Watson 2018, ``nu = round(T^(2/3))``), ported verbatim
  from ``science/procedures/ewc_t23_one_sided.py``.
* :func:`ic_series` — per-formation Spearman / Pearson IC of a factor against
  realized scenario returns over the eligible members.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

EWC_MIN_PERIODS = 24


def mean_nw_t(series: np.ndarray, lags: int = 6) -> tuple[float, float, int]:
    """(mean, Newey-West t, n_obs) over the finite entries; NaN t when n < 2 or constant."""
    arr = np.asarray(series, dtype=np.float64).ravel()
    arr = arr[np.isfinite(arr)]
    n = int(arr.size)
    if n < 2:
        return float("nan"), float("nan"), n
    mean = float(arr.mean())
    if float(np.ptp(arr)) == 0.0:
        return mean, float("nan"), n
    import statsmodels.api as sm  # lazy: keeps numpy-only callers light

    fit = sm.OLS(arr, np.ones((n, 1))).fit(cov_type="HAC", cov_kwds={"maxlags": int(lags)})
    t = float(fit.tvalues[0])
    return mean, (t if np.isfinite(t) else float("nan")), n


@dataclass(frozen=True)
class EwcResult:
    n: int
    mean: float
    t: float
    p_one_sided: float
    se: float
    nu: int
    failure: str | None = None   # INSUFFICIENT_SAMPLE | NONFINITE_INPUT | DEGENERATE_VARIANCE


def fixed_nu(t_periods: int) -> int:
    return round(t_periods ** (2.0 / 3.0))


def ewc_t(series: np.ndarray, *, sign: float = 1.0, min_periods: int = EWC_MIN_PERIODS) -> EwcResult:
    """One-sided EWC t for H0: mean(sign * x) <= 0 on a complete (NaN-free) series.

    The caller passes the exact period set to test (the legacy procedure refuses a
    NaN anywhere; a series with gaps must be reduced to its complete periods first).
    """
    x = np.asarray(series, dtype=np.float64).ravel()
    T = int(x.size)
    nan = float("nan")
    if T < min_periods:
        return EwcResult(T, nan, nan, nan, nan, 0, "INSUFFICIENT_SAMPLE")
    if not np.all(np.isfinite(x)):
        return EwcResult(T, nan, nan, nan, nan, 0, "NONFINITE_INPUT")
    z = sign * x
    mean = math.fsum(z.tolist()) / T
    nu = fixed_nu(T)
    t_idx = np.arange(1, T + 1, dtype=np.float64)
    centred = z - mean
    scale = math.sqrt(2.0 / T)
    lambdas = []
    for j in range(1, nu + 1):
        cos = np.cos(np.pi * j * (t_idx - 0.5) / T)
        lambdas.append(scale * math.fsum((cos * centred).tolist()))
    omega2 = math.fsum(l * l for l in lambdas) / nu
    omega = math.sqrt(omega2) if omega2 > 0 else 0.0
    if not (omega > 0.0) or not math.isfinite(omega):
        return EwcResult(T, mean, nan, nan, nan, nu, "DEGENERATE_VARIANCE")
    from scipy.stats import t as student_t

    stat = math.sqrt(T) * mean / omega
    p = float(1.0 - student_t.cdf(stat, nu))
    return EwcResult(T, mean, float(stat), p, omega / math.sqrt(T), nu)


def _rank_rows(a: np.ndarray) -> np.ndarray:
    from scipy.stats import rankdata

    out = np.full(a.shape, np.nan)
    nan = np.isnan(a)
    r = rankdata(np.where(nan, np.inf, a), method="average", axis=1)
    out[~nan] = r[~nan]
    return out


def ic_series(factor_f: np.ndarray, ret_f: np.ndarray, *, rank: bool = True, min_pairs: int = 10) -> np.ndarray:
    """Per-row correlation between (F, K) factor values and (F, K) realized returns.

    NaN cells are dropped pairwise per row; rows with fewer than ``min_pairs`` give
    NaN.  ``rank=True`` gives the Spearman (rank) IC.
    """
    x = np.asarray(factor_f, dtype=np.float64).copy()
    y = np.asarray(ret_f, dtype=np.float64).copy()
    m = np.isfinite(x) & np.isfinite(y)
    x[~m] = np.nan
    y[~m] = np.nan
    if rank:
        x, y = _rank_rows(x), _rank_rows(y)
    n = m.sum(axis=1)
    with np.errstate(invalid="ignore", divide="ignore"):
        mx = np.nanmean(x, axis=1, keepdims=True)
        my = np.nanmean(y, axis=1, keepdims=True)
        cov = np.nansum((x - mx) * (y - my), axis=1)
        sx = np.sqrt(np.nansum((x - mx) ** 2, axis=1))
        sy = np.sqrt(np.nansum((y - my) ** 2, axis=1))
        ic = cov / (sx * sy)
    ic[n < min_pairs] = np.nan
    return ic
