"""Composite by logic card: a multi-implementation card is the mean of its ranks, and spec v1.1 through
cards reproduces the stored campaign-1 run value for value."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from smart_beta import factors
from smart_beta.portfolio import backtest as bt
from smart_beta.portfolio import composite as comp
from smart_beta.portfolio.specs import SPECS

DS = Path(__file__).resolve().parents[2] / ".." / "data_store"


def test_card_with_two_implementations_is_the_mean_of_their_ranks(monkeypatch):
    m = pd.DataFrame({"date": pd.Timestamp("2016-01-29"), "key": list("abcd"), "universe": True,
                      "vol252": [1.0, 2.0, 3.0, 4.0], "beta252": [4.0, 3.0, 1.0, 2.0]})
    cards = [{"id": "L-901", "implementations": ["low_vol", "low_beta"]}, {"id": "L-902", "implementations": ["low_vol"]}]
    monkeypatch.setattr(factors, "load_logic", lambda: cards)
    r = comp.card_ranks(m, ["L-901", "L-902"])
    single = comp.ranks(m, [factors.by_name()[n] for n in ("low_vol", "low_beta")])
    np.testing.assert_allclose(r["L-901"], single.mean(axis=1))
    np.testing.assert_array_equal(r["L-902"], single["low_vol"])
    assert list(r.columns) == ["L-901", "L-902"]


def test_specs_list_registered_cards():
    ids = {c["id"] for c in factors.load_logic()}
    assert all(set(v) <= ids for v in SPECS.values()) and SPECS["v1.1"] == tuple(f"L-{i:03d}" for i in range(1, 11))


@pytest.mark.realdata
@pytest.mark.skipif(not (DS / "campaign1" / "portfolio_spec_v1_1" / "series.parquet").exists(), reason="needs ../data_store")
def test_spec_v1_1_through_cards_equals_the_stored_run():
    m = pd.read_parquet(DS / "monthly" / "m_v1" / "monthly.parquet")
    s, w = bt.run(m, comp.composite(comp.spec_ranks(bt.sample(m), "v1.1"), fill=0.5))
    old = pd.read_parquet(DS / "campaign1" / "portfolio_spec_v1_1" / "series.parquet")
    ow = pd.read_parquet(DS / "campaign1" / "portfolio_spec_v1_1" / "weights.parquet")
    for c in old.columns:
        np.testing.assert_array_equal(s[c].to_numpy(), old[c].to_numpy())
    np.testing.assert_array_equal(w["w"].to_numpy(), ow["w"].to_numpy())
