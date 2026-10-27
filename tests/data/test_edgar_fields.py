"""Unit tests for the EDGAR point-in-time field builder (synthetic companyfacts, no data_store)."""

from __future__ import annotations

import gzip
import json
import os
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from smart_beta.data.sources import edgar_fields as ef

# Sessions: weekdays of 2019-2021 minus a holiday used below (2020-05-25, Memorial Day)
CAL = np.array([d for d in pd.bdate_range("2019-01-01", "2021-12-31").to_numpy().astype("datetime64[D]")
                if d != np.datetime64("2020-05-25")])


def fact(val, end, filed, start=None, form="10-Q", accn=None, fy=2099, fp="FY", frame=None):
    r = {"end": end, "val": val, "accn": accn or f"acc-{filed}", "fy": fy, "fp": fp, "form": form, "filed": filed}
    if start:
        r["start"] = start
    if frame:
        r["frame"] = frame
    return r


def cf(cik=1, **concepts):
    """concepts: name -> list of facts; 'dei:Name' puts it under dei with unit shares."""
    facts: dict = {"us-gaap": {}, "dei": {}}
    for name, recs in concepts.items():
        if name.startswith("dei_"):
            facts["dei"][name[4:]] = {"units": {"shares": recs}}
        else:
            facts["us-gaap"][name] = {"units": {"USD": recs}}
    return {"cik": cik, "entityName": "X", "facts": facts}


def events(doc, field):
    ev = ef.company_events(doc, CAL)
    return ev[ev.field == field].reset_index(drop=True)


def test_first_report_wins_and_restatement_ignored():
    doc = cf(Assets=[fact(100.0, "2020-03-31", "2020-05-01"),
                     fact(110.0, "2020-03-31", "2021-05-03", form="10-Q", frame="CY2020Q1I")])  # restated later
    ev = events(doc, "total_assets")
    assert len(ev) == 1 and ev.value[0] == 100.0
    assert ev.available[0] == pd.Timestamp("2020-05-04")      # filed Fri -> next session Mon


def test_available_is_next_session_skipping_holiday():
    doc = cf(Assets=[fact(1.0, "2020-03-31", "2020-05-22")])   # Fri before Memorial Day
    assert events(doc, "total_assets").available[0] == pd.Timestamp("2020-05-26")


def test_non_periodic_forms_excluded():
    doc = cf(Assets=[fact(1.0, "2020-03-31", "2020-04-10", form="8-K"),
                     fact(2.0, "2020-03-31", "2020-05-01", form="10-Q")])
    ev = events(doc, "total_assets")
    assert list(ev.value) == [2.0]


def test_ttm_from_fy_and_ytd_differences():
    rev = [
        fact(400.0, "2020-12-31", "2021-02-20", start="2020-01-01", form="10-K"),          # FY2020
        fact(100.0, "2020-03-31", "2020-05-01", start="2020-01-01"),                       # Q1 2020 YTD
        fact(200.0, "2020-06-30", "2020-08-03", start="2020-01-01"),                       # H1 2020 YTD
        fact(105.0, "2020-06-30", "2020-08-03", start="2020-04-01"),                       # Q2 2020 discrete
        fact(120.0, "2021-03-31", "2021-05-03", start="2021-01-01"),                       # Q1 2021 YTD
        fact(250.0, "2021-06-30", "2021-08-02", start="2021-01-01"),                       # H1 2021 YTD
        fact(130.0, "2021-06-30", "2021-08-02", start="2021-04-01"),                       # Q2 2021 discrete
    ]
    ev = events(cf(Revenues=rev), "revenue").set_index("period_end")
    assert ev.loc["2020-12-31", "value"] == 400.0 and ev.loc["2020-12-31", "method"] == "FY"
    assert ev.loc["2021-03-31", "value"] == 420.0 and ev.loc["2021-03-31", "method"] == "YTD"
    assert ev.loc["2021-06-30", "value"] == 450.0
    assert ev.loc["2021-06-30", "period_start"] == pd.Timestamp("2020-07-01")
    assert ev.loc["2021-06-30", "available"] == pd.Timestamp("2021-08-03")
    # 2020 quarters have no prior FY in the data -> no TTM
    assert pd.Timestamp("2020-06-30") not in ev.index


def test_ttm_handles_52_53_week_years():
    rev = [
        fact(371.0, "2020-10-03", "2020-11-02", start="2019-09-29", form="10-K"),           # 53-week FY
        fact(90.0, "2019-12-28", "2020-01-29", start="2019-09-29"),
        fact(95.0, "2020-12-26", "2021-01-28", start="2020-10-04"),
    ]
    ev = events(cf(Revenues=rev), "revenue").set_index("period_end")
    assert ev.loc["2020-12-26", "value"] == 371.0 + 95.0 - 90.0


def test_concept_switch_earliest_filed_then_priority():
    # SalesRevenueNet reported first for FY2019; the 2020 10-K re-tags 2019 as RevenueFromContract
    doc = cf(SalesRevenueNet=[fact(300.0, "2019-12-31", "2020-02-20", start="2019-01-01", form="10-K")],
             RevenueFromContractWithCustomerExcludingAssessedTax=[
                 fact(301.0, "2019-12-31", "2021-02-22", start="2019-01-01", form="10-K"),
                 fact(400.0, "2020-12-31", "2021-02-22", start="2020-01-01", form="10-K")],
             Revenues=[fact(399.0, "2020-12-31", "2021-02-22", start="2020-01-01", form="10-K")])
    ev = events(doc, "revenue").set_index("period_end")
    assert ev.loc["2019-12-31", "value"] == 300.0 and ev.loc["2019-12-31", "concept"] == "SalesRevenueNet"
    assert ev.loc["2020-12-31", "concept"] == "Revenues"                 # same filing: priority wins


def test_late_filing_for_older_period_does_not_override():
    doc = cf(Assets=[fact(200.0, "2020-06-30", "2020-08-03"),
                     fact(100.0, "2020-03-31", "2020-09-01")])         # Q1 first appears after Q2
    ev = events(doc, "total_assets")
    assert list(ev.value) == [200.0]


def test_attach_keys_carry_in_and_interval_end():
    doc = cf(Assets=[fact(1.0, "2019-03-31", "2019-05-01"), fact(2.0, "2019-06-30", "2019-08-01"),
                     fact(3.0, "2020-06-30", "2020-08-03"), fact(4.0, "2021-06-30", "2021-08-02")])
    ev = ef.company_events(doc, CAL)
    idm = pd.DataFrame({"security_key": ["K1", "K2"], "cik": [1, 1], "status": ["MAPPED", "AMBIGUOUS"],
                        "interval_start": pd.to_datetime(["2020-01-02", "2020-01-02"]).date,
                        "interval_end": pd.to_datetime(["2021-01-29", "2021-01-29"]).date})
    k = ef.attach_keys(ev, idm)
    assert set(k.key) == {"K1"}
    assert list(k.value) == [2.0, 3.0]
    assert k.available.iloc[0] == pd.Timestamp("2020-01-02")


def test_asof_matrix():
    ev = pd.DataFrame({"key": ["A", "A", "B"], "field": "x", "value": [1.0, 2.0, 5.0],
                       "available": pd.to_datetime(["2020-01-02", "2020-01-06", "2020-01-03"]),
                       "period_end": pd.to_datetime(["2019-12-31", "2020-01-01", "2019-12-31"])})
    d = np.array(["2020-01-01", "2020-01-02", "2020-01-03", "2020-01-06"], dtype="datetime64[D]")
    m = ef.asof_matrix(ev, "x", d, ["A", "B", "C"])
    np.testing.assert_array_equal(m[:, 0], [np.nan, 1.0, 1.0, 2.0])
    np.testing.assert_array_equal(m[:, 1], [np.nan, np.nan, 5.0, 5.0])
    assert np.isnan(m[:, 2]).all()


def test_market_cap_carries_shares_through_split():
    sh = pd.DataFrame({"available": pd.to_datetime(["2020-08-03"]), "period_end": pd.to_datetime(["2020-07-17"]),
                       "value": [100.0]})
    px = pd.DataFrame({"date": pd.to_datetime(["2020-07-31", "2020-08-03", "2020-08-28", "2020-08-31"]),
                       "close": [400.0, 410.0, 500.0, 125.0], "split_factor": [1.0, 1.0, 1.0, 4.0]})
    mc = ef.market_cap(sh, px)
    assert list(mc.date) == list(pd.to_datetime(["2020-08-03", "2020-08-28", "2020-08-31"]))
    np.testing.assert_allclose(mc.mcap, [41000.0, 50000.0, 50000.0])
    np.testing.assert_allclose(mc.shares, [100.0, 100.0, 400.0])


def test_split_before_cover_date_not_double_counted():
    sh = pd.DataFrame({"available": pd.to_datetime(["2020-09-02"]), "period_end": pd.to_datetime(["2020-09-01"]),
                       "value": [400.0]})
    px = pd.DataFrame({"date": pd.to_datetime(["2020-08-31", "2020-09-02"]), "close": [125.0, 130.0],
                       "split_factor": [4.0, 1.0]})
    np.testing.assert_allclose(ef.market_cap(sh, px).shares, [400.0])


def test_entities_sic_flag(tmp_path):
    for cik, sic in ((1, "6021"), (2, "3571"), (3, "")):
        with gzip.open(tmp_path / f"CIK{cik:010d}.json.gz", "wt") as f:
            json.dump({"cik": str(cik), "name": f"N{cik}", "sic": sic}, f)
    e = ef.entities(tmp_path, [1, 2, 3, 4]).set_index("cik")
    assert bool(e.loc[1, "is_financial"]) and not bool(e.loc[2, "is_financial"])
    assert pd.isna(e.loc[3, "sic"]) and pd.isna(e.loc[3, "is_financial"]) and pd.isna(e.loc[4, "name"])


# --------------------------------------------------------------------------- real samples

PROBE = Path(os.environ.get("SMART_BETA_DATA_STORE", Path(__file__).resolve().parents[3] / "data_store")) \
    / "edgar_probe_2026-10-25" / "raw"


@pytest.mark.realdata
@pytest.mark.skipif(not PROBE.is_dir(), reason="EDGAR probe samples not on disk")
def test_aapl_sample_matches_reported_figures():
    ev = ef.company_events(ef.load_companyfacts(PROBE / "companyfacts_AAPL_320193.json.gz"), CAL)
    v = ev.set_index(["field", "period_end"])["value"]
    assert v[("revenue", pd.Timestamp("2021-09-25"))] == 365_817e6            # FY2021 10-K
    assert v[("net_income", pd.Timestamp("2019-09-28"))] == 55_256e6
    assert v[("cfo", pd.Timestamp("2021-09-25"))] == 104_038e6
    assert v[("revenue", pd.Timestamp("2021-12-25"))] == 378_323e6            # TTM at Q1 FY2022
