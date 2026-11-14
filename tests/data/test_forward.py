"""Forward layer: append-only ledger, and the same targets / returns as the spec-v2.1 backtest."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from smart_beta.forward import run_monthly as fw
from smart_beta.portfolio import backtest as bt
from smart_beta.portfolio import composite as comp
from smart_beta.portfolio import construct
from smart_beta.portfolio.specs import PORTFOLIO

DS = Path(__file__).resolve().parents[2] / ".." / "data_store"
M = DS / "monthly" / "m_v1_1" / "monthly.parquet"


@pytest.mark.skipif(not M.exists(), reason="needs ../data_store/monthly/m_v1_1")
def test_forward_matches_backtest_over_six_months(tmp_path):
    m = pd.read_parquet(M)
    sector = construct.sic2(pd.read_parquet(DS / "edgar_fundamentals" / "derived" / "fields_v1_1" / "entities.parquet").set_index("cik")["sic"])
    dates = sorted(bt.sample(m)["date"].unique())[:6]
    for d in dates:
        res = fw.run(m, pd.Timestamp(d), tmp_path, {}, {}, sector)
        assert res["manifest"]["checks"]["ok"] and res["manifest"]["spec"] == PORTFOLIO["name"]
    ms = bt.sample(m)
    score = comp.composite(comp.spec_ranks(ms, PORTFOLIO["cards"]), fill=PORTFOLIO["fill"])
    s, w = bt.run(m, None, targets=construct.tilt_targets(ms, score, sector, PORTFOLIO["k"]))
    for d in dates:
        got = pd.read_csv(tmp_path / pd.Timestamp(d).strftime("%Y-%m-%d") / "weights.csv").set_index("key")["w"].sort_index()
        want = w[(w["date"] == d) & (w["w"] > 0)].set_index("key")["w"].sort_index()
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
        fw.run(m, pd.Timestamp(dates[0]), tmp_path, {}, {}, sector)  # append-only


def test_month_outside_the_bands_is_refused(tmp_path, monkeypatch):
    if not M.exists():
        pytest.skip("needs ../data_store/monthly/m_v1_1")
    m = pd.read_parquet(M)
    sector = construct.sic2(pd.read_parquet(DS / "edgar_fundamentals" / "derived" / "fields_v1_1" / "entities.parquet").set_index("cik")["sic"])
    d = pd.Timestamp(sorted(bt.sample(m)["date"].unique())[0])
    monkeypatch.setitem(fw.MONTH_BANDS, "names_min", 2000)
    with pytest.raises(SystemExit, match="monthly bands"):
        fw.run(m, d, tmp_path, {}, {}, sector)
    fw.run(m, d, tmp_path, {}, {}, sector, accept_checks=True)
