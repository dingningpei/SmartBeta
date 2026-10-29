"""Forward layer: append-only ledger, and the same targets / returns as the backtest on the monthly layer."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from smart_beta import factors
from smart_beta.forward import run_monthly as fw
from smart_beta.portfolio import backtest as bt
from smart_beta.portfolio import composite as comp

M_V1 = Path(__file__).resolve().parents[2] / ".." / "data_store" / "monthly" / "m_v1" / "monthly.parquet"


@pytest.mark.skipif(not M_V1.exists(), reason="needs ../data_store/monthly/m_v1")
def test_forward_matches_backtest_over_six_months(tmp_path):
    m = pd.read_parquet(M_V1)
    dates = sorted(bt.sample(m)["date"].unique())[:6]
    for d in dates:
        fw.run(m, pd.Timestamp(d), tmp_path, {}, {})
    s, w = bt.run(m, comp.composite(comp.ranks(bt.sample(m), factors.load("classic")), fill=0.5))
    for d in dates:
        got = pd.read_csv(tmp_path / pd.Timestamp(d).strftime("%Y-%m-%d") / "weights.csv").set_index("key")["w"].sort_index()
        want = w[w["date"] == d].set_index("key")["w"].sort_index()
        assert list(got.index) == list(want.index)
        np.testing.assert_allclose(got.to_numpy(), want.to_numpy(), rtol=0, atol=1e-12)
    real = pd.read_csv(tmp_path / "realized.csv")
    assert len(real) == 5
    # a held key with no return is cash (0) here but dropped by the backtest (T0): compare only clean months
    missing_in = dict(zip(real["holding_month"], real["n_missing"]))
    for _, row in real.iterrows():
        x = s.loc[pd.Period(row["holding_month"], "M")]
        if row["n_missing"] == 0:
            assert row["gross"] == pytest.approx(x["gross"], abs=1e-12)
        if row["n_bench_missing"] == 0:
            assert row["bench"] == pytest.approx(x["bench"], abs=1e-12)
        if missing_in.get(row["formation"][:7], 0) == 0:            # drift into this formation was clean
            assert row["cost"] == pytest.approx(s.loc[pd.Period(row["formation"], "M") + 1, "cost"], abs=1e-12)
    with pytest.raises(SystemExit):
        fw.run(m, pd.Timestamp(dates[0]), tmp_path, {}, {})          # append-only
