"""Explore-tier backtest: monthly/weekly sorts, long-short series, terminal scenarios, statistics.

Semantics replicate the legacy D7b/P7 pipeline (``delisting_bridge`` +
``evaluation/portfolio`` + ``engines/portfolio_sort``) on numpy arrays:
per-formation 1% winsorisation, rank-``first`` buckets ``floor((r-1)G/n)+1``,
equal-weighted group means ignoring NaN, membership turnover, one-way cost per
unit turnover, and terminal scenarios T0 / TS / TD applied by economic leg.
"""

from smart_beta.backtest.sort import LongShortResult, long_short
from smart_beta.backtest.stats import EwcResult, ewc_t, ic_series, mean_nw_t

__all__ = ["LongShortResult", "long_short", "mean_nw_t", "ewc_t", "EwcResult", "ic_series"]
