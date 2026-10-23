"""Series statistics: mean with Newey-West t (legacy identity: statsmodels HAC, maxlags=6)."""

from __future__ import annotations

import numpy as np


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
