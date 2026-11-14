"""Spec v2 construction (campaigns/3.md): what holds by construction, and the replay of the 2026-11-12 audit."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from smart_beta.portfolio import backtest as bt
from smart_beta.portfolio import composite as comp
from smart_beta.portfolio import construct

DS = Path(__file__).resolve().parents[2] / ".." / "data_store"


def _month(n=400, seed=0):
    rng = np.random.default_rng(seed)
    idx = pd.Index([f"K{i}" for i in range(n)], name="key")
    mcap = pd.Series(np.exp(rng.normal(23, 1.5, n)), index=idx)
    sector = pd.Series(rng.choice(list("ABCDE"), n), index=idx)
    beta = pd.Series(rng.normal(1, 0.4, n), index=idx)
    score = pd.Series(0.5 + 0.2 * (beta - 1) + rng.normal(0, 0.1, n), index=idx)   # a score loaded on beta
    return score, mcap / mcap.sum(), sector, beta, mcap


def test_residual_has_no_sector_beta_or_size_exposure_before_clipping(monkeypatch):
    score, w, sector, beta, mcap = _month()
    monkeypatch.setattr(construct, "Z_CLIP", 1e9)
    z = construct.neutral_z(score, w, sector, beta, mcap)
    np.testing.assert_allclose((w * z).groupby(sector).sum(), 0.0, atol=1e-10)
    np.testing.assert_allclose([(w * z * beta).sum(), (w * z * np.log(mcap)).sum()], 0.0, atol=1e-9)


def test_missing_score_or_beta_keeps_the_benchmark_weight_and_weights_are_a_portfolio():
    score, w, sector, beta, mcap = _month()
    score.iloc[:20], beta.iloc[20:40] = np.nan, np.nan
    z = construct.neutral_z(score, w, sector, beta, mcap)
    assert (z.iloc[:40] == 0).all() and z.abs().max() <= construct.Z_CLIP
    t = construct.tilt_month(w, z, 0.5)
    assert (t >= 0).all() and np.isclose(t.sum(), 1.0)
    np.testing.assert_allclose(construct.tilt_month(w, z, 0.0), w)                 # k = 0 is the benchmark


def test_sample_keeps_the_top_names_the_bucket_totals_and_nearly_the_sector_totals():
    score, w, sector, beta, mcap = _month(n=1000, seed=3)
    rank = w.rank(ascending=False, method="first")
    t = construct.tilt_month(w, construct.neutral_z(score, w, sector, beta, mcap), 0.6)
    assert construct.sample_month(t, w, rank, sector, 1.0, 0.0) is t
    x = construct.sample_month(t, w, rank, sector, 0.4, 2e-4)
    assert (x >= 0).all() and np.isclose(x.sum(), 1.0) and (x > 0).sum() < 0.6 * (t > 0).sum()
    top = rank <= construct.KEEP_TOP
    np.testing.assert_allclose(x[top], t[top], rtol=1e-12)
    bucket = pd.cut(rank, [0, 50, 200, 500, 1000], labels=False)
    np.testing.assert_allclose(x.groupby(bucket).sum(), t.groupby(bucket).sum(), rtol=1e-9)
    np.testing.assert_allclose(x.groupby(sector).sum(), t.groupby(sector).sum(), atol=2e-3)
    assert x[(x > 0) & ~top].min() >= 2e-4 * 0.9


def test_sic2_labels():
    assert list(construct.sic2(pd.Series([3674, 6021, None]))) == ["36", "60", "unknown"]


@pytest.mark.realdata
@pytest.mark.skipif(not (DS / "monthly" / "m_v1" / "monthly.parquet").exists(), reason="needs ../data_store")
def test_packaged_tilt_replays_the_audit_counterfactual():
    """REVIEW_V3 §1.1 layer 2: ten cards, SIC divisions, k = 0.5, no costs -> TE 1.25%, beta 0.993."""
    import statsmodels.api as sm
    from smart_beta.data.qc import read_french
    m = pd.read_parquet(DS / "monthly" / "m_v1" / "monthly.parquet")
    ents = pd.read_parquet(DS / "edgar_fundamentals" / "derived" / "fields_v1_1" / "entities.parquet")
    score = comp.composite(comp.spec_ranks(bt.sample(m), "v1.1"), fill=0.5)
    div = bt.sic_division(ents.set_index("cik")["sic"])
    s, _ = bt.run(m, None, targets=construct.tilt_targets(bt.sample(m), score, div, 0.5))
    rf = read_french(DS / "reference_french_2026-10-27" / "F-F_Research_Data_5_Factors_2x3.csv")["RF"].reindex(s.index)
    te = s["active_gross"].std() * np.sqrt(12)
    beta = sm.OLS(s["gross"] - rf, sm.add_constant(s["bench"] - rf)).fit().params.iloc[1]
    assert round(te * 100, 2) == 1.25 and round(beta, 3) == 0.993


@pytest.mark.realdata
@pytest.mark.skipif(not (DS / "campaign3" / "portfolio_spec_v2_1" / "weights.parquet").exists(), reason="needs ../data_store/campaign3")
def test_full_coverage_is_spec_v2_1_value_for_value():
    from smart_beta.portfolio.specs import PORTFOLIO
    m = pd.read_parquet(DS / "monthly" / "m_v1_1" / "monthly.parquet")
    ents = pd.read_parquet(DS / "edgar_fundamentals" / "derived" / "fields_v1_1" / "entities.parquet")
    ms = bt.sample(m)
    score = comp.composite(comp.spec_ranks(ms, "v1.1+L-011"), fill=0.5)
    t = construct.tilt_targets(ms, score, construct.sic2(ents.set_index("cik")["sic"]), 0.6, coverage=1.0, floor=0.0)
    got = pd.concat(t, names=["date", "key"]).rename("w").reset_index()
    old = pd.read_parquet(DS / "campaign3" / "portfolio_spec_v2_1" / "weights.parquet")
    np.testing.assert_array_equal(got["w"].to_numpy(), old["w"].to_numpy())
