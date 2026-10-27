"""M1-e replay equivalence: the explore engine reproduces the persisted training B metrics.

For the treatment W1 run (55 evaluated proposals, 30 training formations) the
training-window B-T0 / B-TS net mean and HAC t computed by the new path must
equal the ``b-t0_*`` / ``b-ts_*`` metrics the legacy executor persisted.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import numpy as np
import pytest

from smart_beta.panel import load_panel
from smart_beta.search import evaluate_candidates, load_executor_pool, run_origin
from smart_beta.search.pool import status_counts

pytestmark = pytest.mark.realdata

IS_START, IS_END = date(2016, 1, 29), date(2020, 7, 31)


@pytest.fixture(scope="module")
def run_dir(data_store: Path) -> Path:
    p = data_store / "campaign4" / "c4m1e_runs" / "run_root" / "treatment_W1"
    if not (p / "executor_state.json").is_file():
        pytest.skip("M1-e run root not found")
    return p


def test_pool_counts_match_m1e_result(run_dir):
    pool = load_executor_pool(run_dir / "executor_state.json")
    counts = status_counts(pool)
    # docs/campaign4_m1e_result.md table 1, treatment W1: 36 NEAR_DUPLICATE, 5 NOT_CERTIFIED.
    # The executor state carries B metrics for 55 proposals; the legacy report's 50
    # EVALUATED are those whose L-TD envelope rank statistic was also VALID.
    assert counts["NEAR_DUPLICATE"] == 36 and counts["NOT_CERTIFIED"] == 5
    assert len(pool) == 99 and sum(1 for p in pool if any(k.startswith("b-t0") for k in p.metrics)) == 55


def test_training_b_metrics_reproduce(run_dir, panel_root):
    panel = load_panel(panel_root)
    pool = [p for p in load_executor_pool(run_dir / "executor_state.json") if any(k.startswith("b-t0") for k in p.metrics)]
    assert len(pool) == 55
    fold = (panel.row_of(IS_START), panel.row_of(IS_END))
    results = evaluate_candidates([p.factor_spec for p in pool], panel, fold=fold)
    wf = run_origin(results, panel, date(2018, 7, 31))
    assert (wf.n_train, wf.n_test) == (30, 24)
    by_hash = {c["spec_hash"]: c for c in wf.candidates}
    worst_mean = worst_t = 0.0
    for p, r in zip(pool, results):
        assert r.error is None, (p.spec_id, r.error)
        c = by_hash[r.spec_hash]
        pairs = [("T0", "b-t0"), ("TS", "b-ts")] if not r.is_event else [("T0", "b-t0-k0"), ("TS", "b-ts-k0"), ("T0_K1", "b-t0-k1"), ("TS_K1", "b-ts-k1")]
        for sc, name in pairs:
            tr = c["training"][sc]
            exp_mean, n = p.metrics[f"{name}_net_long_short_mean"]
            exp_t, _ = p.metrics[f"{name}_hac_t"]
            assert tr["n"] == n == 30, (p.spec_id, sc, tr["n"], n)
            worst_mean = max(worst_mean, abs(tr["mean"] - exp_mean))
            worst_t = max(worst_t, abs(tr["nw_t"] - exp_t))
    assert worst_mean <= 1e-12 and worst_t <= 1e-9, (worst_mean, worst_t)
    # the explore-tier pick under the B-TD EWC statistic is recorded in the replay report
    assert wf.selected is not None and len(wf.ranking) == 55
