"""Unit tests for the pre-return gates (synthetic), plus a realdata replay of the recorded first-link
results (docs/planning/FIRST_LINK_TEST_2026-11-13.md §4) so the packaged function stays equal to the run."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from smart_beta.evaluate import gates

FIELDS_DIR = Path("../data_store/edgar_fundamentals/derived/fields_v1_1")


def _panel(n: int = 600, effect: float = 0.0, seed: int = 0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows = []
    for fy in (2012, 2013, 2014):
        p = rng.normal(0.05, 0.05, n)
        x = rng.normal(size=n)
        y = 0.7 * p + effect * x + rng.normal(0, 0.03, n)
        rows.append(pd.DataFrame({"fy": fy, "p_i": p, "y_i": y, "p_ii": p, "y_ii": y, "x": x,
                                  "rev_ta": rng.normal(size=n), "asset_growth": rng.normal(size=n), "log_ta": rng.normal(size=n)}))
    return pd.concat(rows, ignore_index=True)


def test_first_link_finds_a_planted_effect_and_not_noise():
    assert gates.first_link(_panel(effect=0.01), "x", +1)["pass"]
    assert not gates.first_link(_panel(effect=0.01), "x", -1)["pass"]          # right size, wrong predicted sign
    assert not gates.first_link(_panel(effect=0.0), "x", 0)["pass"]


def test_first_link_control_equal_to_x_is_not_entered_twice():
    r = gates.first_link(_panel(effect=0.01), "asset_growth", 0, controls=("rev_ta", "asset_growth", "log_ta"))
    assert r["i"]["of"] == 3 and not r["pass"]


def test_redundancy_r2_duplicate_and_independent():
    rng = np.random.default_rng(1)
    idx = pd.MultiIndex.from_product([pd.date_range("2016-01-31", periods=3, freq="ME"), range(200)])
    a, b = rng.random(len(idx)), rng.random(len(idx))
    r = pd.DataFrame({"a": a, "b": b, "dup": a, "new": rng.random(len(idx))}, index=idx)
    assert gates.redundancy_r2(r, "dup") > 0.99
    assert gates.redundancy_r2(r, "new") < 0.05
    r.loc[r.index[:50], "b"] = np.nan                                         # missing regressors are filled, rows kept
    assert gates.redundancy_r2(r, "dup") > 0.99


def test_annual_panel_profit_pairs_and_consecutive_years():
    rows = []
    for cik, base in ((1, 100.0), (2, 200.0)):
        for i, fy in enumerate(range(2011, 2016)):
            end = pd.Timestamp(f"{fy}-12-31")
            for field, method, v in (("net_income", "FY", 10.0 + i), ("revenue", "FY", base + 10 * i), ("total_assets", "INSTANT", 2e8 + 1e7 * i)):
                rows.append({"cik": cik, "field": field, "period_end": end, "value": v, "form": "10-K", "method": method})
    ev = pd.DataFrame(rows)
    ev = ev[~((ev.cik == 2) & (ev.period_end.dt.year == 2014))]              # firm 2 skips fiscal 2014
    ents = pd.DataFrame({"cik": [1, 2], "is_financial": [False, False]})
    p = gates.annual_panel(ev, ents).set_index(["cik", "fy"])
    assert sorted(p.index) == [(1, 2012), (1, 2013), (1, 2014), (2, 2012)]    # 2013 and 2014 of firm 2 lack a neighbour
    row = p.loc[(1, 2013)]
    np.testing.assert_allclose(row["p_i"], 12.0 / ((2.2e8 + 2.1e8) / 2))
    np.testing.assert_allclose(row["y_i"], 13.0 / ((2.3e8 + 2.2e8) / 2))
    np.testing.assert_allclose([row["p_ii"], row["y_ii"]], [12.0 / 2.2e8, 13.0 / 2.2e8])
    np.testing.assert_allclose(row["sales_growth"], 120.0 / 110.0 - 1)


def test_annual_panel_lags_and_same_concept_flag():
    rows = []
    for i, fy in enumerate(range(2011, 2016)):
        end = pd.Timestamp(f"{fy}-12-31")
        for field, method, v, concept in (("net_income", "FY", 10.0, "NetIncomeLoss"), ("total_assets", "INSTANT", 2e8, "Assets"),
                                          ("revenue", "FY", 100.0 + 10 * i, "Revenues" if fy < 2013 else "SalesRevenueNet")):
            rows.append({"cik": 1, "field": field, "period_end": end, "value": v, "form": "10-K", "method": method, "concept": concept})
    ents = pd.DataFrame({"cik": [1], "is_financial": [False]})
    p = gates.annual_panel(pd.DataFrame(rows), ents, lags=("revenue", "net_income")).set_index("fy")
    assert list(p.index) == [2012, 2013, 2014]                                   # same rows as without lags
    np.testing.assert_allclose(p["revenue_l"], [100.0, 110.0, 120.0])
    np.testing.assert_allclose(p["net_income_l"], [10.0, 10.0, 10.0])
    assert list(p["revenue_same"]) == [True, False, True]                        # 2013 switches concept
    assert list(p["net_income_same"]) == [True, True, True]


@pytest.mark.realdata
@pytest.mark.skipif(not FIELDS_DIR.exists(), reason="needs ../data_store")
def test_packaged_first_link_reproduces_the_recorded_v2_run():
    ev = pd.read_parquet(FIELDS_DIR / "events.parquet", columns=["cik", "field", "period_end", "value", "form", "method"])
    p = gates.annual_panel(ev, pd.read_parquet(FIELDS_DIR / "entities.parquet"))
    assert p.groupby("fy").size().to_dict() == {2012: 1323, 2013: 1516, 2014: 1610}
    p["accruals"] = (p["net_income"] - p["cfo"]) / p["avg_assets"]
    p["gpa"] = (p["revenue"] - p["cogs"]) / p["total_assets"]
    acc, gpa = gates.first_link(p, "accruals", -1), gates.first_link(p, "gpa", +1)
    ag = gates.first_link(p, "asset_growth", -1, controls=("rev_ta", "log_ta", "sales_growth"))
    assert (acc["i"]["hits"], acc["ii"]["hits"], acc["pass"]) == (3, 3, True)
    assert (gpa["i"]["hits"], gpa["ii"]["hits"], gpa["pass"]) == (2, 2, True)
    assert (ag["i"]["hits"], ag["ii"]["hits"], ag["pass"]) == (1, 2, False)
