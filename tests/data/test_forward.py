"""Forward layer: append-only, account-free ledger with the same targets, holdings and returns as the
spec-v3 backtest (stratified targets + one-dollar-lot execution at the nominal account)."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from smart_beta.forward import run_monthly as fw
from smart_beta.portfolio import backtest as bt
from smart_beta.portfolio import composite as comp
from smart_beta.portfolio import construct, execute
from smart_beta.portfolio.specs import PORTFOLIO

DS = Path(__file__).resolve().parents[2] / ".." / "data_store"
M = DS / "monthly" / "m_v1_1" / "monthly.parquet"
needs_data = pytest.mark.skipif(not M.exists(), reason="needs ../data_store/monthly/m_v1_1")


def _inputs():
    m = pd.read_parquet(M)
    sic = pd.read_parquet(DS / "edgar_fundamentals" / "derived" / "fields_v1_1" / "entities.parquet").set_index("cik")["sic"]
    return m, construct.sic2(sic), bt.sic_division(sic)


@needs_data
def test_forward_matches_backtest_over_six_months(tmp_path):
    m, sector, division = _inputs()
    ms = bt.sample(m)
    dates = sorted(ms["date"].unique())[:6]
    for d in dates:
        res = fw.run(m, pd.Timestamp(d), tmp_path, {}, {}, sector, division)
        assert res["manifest"]["checks"]["ok"] and res["manifest"]["spec"] == PORTFOLIO["name"]
    six = ms[ms["date"] <= dates[-1]]
    score = comp.composite(comp.spec_ranks(six, PORTFOLIO["cards"]), fill=PORTFOLIO["fill"])
    tg = construct.stratified_targets(six, score, sector, division, PORTFOLIO["k"], PORTFOLIO["n"])
    s, w = execute.run(six, tg, None, PORTFOLIO["nominal_account"], PORTFOLIO["band"], PORTFOLIO["lot_dollars"])
    real = pd.read_csv(tmp_path / "realized.csv")
    assert len(real) == 5
    clean = True                                 # a held key with no return is cash here but dropped by the backtest: holdings agree until then
    for i, d in enumerate(dates):
        day = tmp_path / pd.Timestamp(d).strftime("%Y-%m-%d")
        got = pd.read_csv(day / "targets.csv").set_index("key")["w"].sort_index()
        want = tg[d].sort_index()
        assert list(got.index) == list(want.index)                                  # the buffer read back from the ledger selects the same names
        np.testing.assert_allclose(got.to_numpy(), want.to_numpy(), rtol=0, atol=1e-12)
        if i > 0:
            row = real.iloc[i - 1]
            clean = clean and row["n_missing"] == 0
            if clean:
                assert row["gross"] == pytest.approx(s["gross"].iloc[i - 1], abs=1e-9)
            if row["n_bench_missing"] == 0:
                assert row["bench"] == pytest.approx(s["bench"].iloc[i - 1], abs=1e-12)
        if clean:
            held = pd.read_csv(day / "weights.csv").set_index("key")["w"].sort_index()
            ref = w[w["date"] == d].set_index("key")["w"].sort_index()
            assert list(held.index) == list(ref.index)
            np.testing.assert_allclose(held.to_numpy(), ref.to_numpy(), rtol=0, atol=1e-9)
            assert len(pd.read_csv(day / "trades.csv")) == s["orders"].iloc[i]
    with pytest.raises(SystemExit):
        fw.run(m, pd.Timestamp(dates[0]), tmp_path, {}, {}, sector, division)       # append-only


@needs_data
def test_month_outside_the_bands_is_refused(tmp_path, monkeypatch):
    m, sector, division = _inputs()
    d = pd.Timestamp(sorted(bt.sample(m)["date"].unique())[0])
    monkeypatch.setitem(fw.MONTH_BANDS, "names_min", 2000)
    with pytest.raises(SystemExit, match="monthly bands"):
        fw.run(m, d, tmp_path, {}, {}, sector, division)
    fw.run(m, d, tmp_path, {}, {}, sector, division, accept_checks=True)


@needs_data
def test_real_account_stays_out_of_the_ledger_and_other_specs_are_not_chained(tmp_path):
    m, sector, division = _inputs()
    d0, d1 = (pd.Timestamp(x) for x in sorted(bt.sample(m)["date"].unique())[:2])
    ledger, orders = tmp_path / "ledger", tmp_path / "orders.csv"
    fw.run(m, d0, ledger, {}, {}, sector, division, account=54321.0, orders_out=orders)
    o = pd.read_csv(orders)
    assert len(o) > 200 and o["dollars"].min() >= 1.0 and abs(o["dollars"].sum() - 54321.0) < 60        # first month: everything is bought
    for f in (ledger / d0.strftime("%Y-%m-%d")).iterdir():
        assert "54321" not in f.read_text()
    man = ledger / d0.strftime("%Y-%m-%d") / "manifest.json"
    man.write_text(json.dumps(json.loads(man.read_text()) | {"spec": "portfolio spec v2.1 (campaigns/3.md)"}))
    fw.run(m, d1, tmp_path / "l2", {}, {}, sector, division, account=54321.0, orders_out=orders)   # (fresh ledger, first month)
    fw.run(m, d0, tmp_path / "l3", {}, {}, sector, division)
    fw.run(m, d1, tmp_path / "l3", {}, {}, sector, division, account=54321.0, orders_out=orders)
    few = len(pd.read_csv(orders))
    fw.run(m, d0, tmp_path / "l4", {}, {}, sector, division)
    fw.run(m, d1, tmp_path / "l4", {}, {}, sector, division, account=54321.0, orders_out=orders, from_cash=True)
    whole = pd.read_csv(orders)
    assert few < 150 < len(whole) and (whole["side"] == "buy").all()                # from cash: the whole target is bought
    with pytest.raises(SystemExit, match="another spec"):
        fw.run(m, d1, ledger, {}, {}, sector, division)
