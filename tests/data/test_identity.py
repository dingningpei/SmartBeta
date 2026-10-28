"""Unit tests for the v2 identity map and monthly eligibility (synthetic SEC files)."""

from __future__ import annotations

import gzip
import json

import numpy as np
import pandas as pd
import pytest

from smart_beta.data import eligibility as el
from smart_beta.data import identity as ident


def write_sub(d, cik, name, forms, sic="3571", former=(), page=None):
    body = {"cik": str(cik), "name": name, "sic": sic, "formerNames": [
        {"name": n, "from": f, "to": t} for n, f, t in former],
        "filings": {"recent": {"form": [f for f, _ in forms], "filingDate": [x for _, x in forms]},
                    "files": [{"name": page}] if page else []}}
    with gzip.open(d / f"CIK{cik:010d}.json.gz", "wt") as f:
        json.dump(body, f)


def keys(*rows):
    return pd.DataFrame(rows, columns=["security_key", "ticker", "interval_start", "interval_end"]).assign(
        interval_start=lambda x: pd.to_datetime(x["interval_start"]), interval_end=lambda x: pd.to_datetime(x["interval_end"]))


def test_norm_drops_legal_form_and_state_tag():
    assert ident.norm("The Walt Disney Co /DE/") == "walt disney"
    assert ident.norm("Enterprise Products Partners L.P.") == "enterprise products partners"


def test_resolve_routes_and_statuses(tmp_path):
    (tmp_path / "files").mkdir()
    write_sub(tmp_path, 1, "Alpha Inc", [("10-Q", "2021-05-01")])
    write_sub(tmp_path, 2, "Beta Plc", [("20-F", "2020-04-01")])
    # ticker OLD now belongs to CIK 3 (filings start 2022); the 2015-2018 key is CIK 4 by former name
    write_sub(tmp_path, 3, "Newco Inc", [("10-K", "2023-02-01")])
    write_sub(tmp_path, 4, "Renamed Corp", [("10-K", "2016-02-01")], former=[("Oldco Inc", "2001-01-01", "2019-06-30")],
              page="CIK0000000004-submissions-001.json")
    with gzip.open(tmp_path / "files" / "CIK0000000004-submissions-001.json.gz", "wt") as f:
        json.dump({"form": ["10-Q"], "filingDate": ["2015-08-01"]}, f)
    write_sub(tmp_path, 5, "Shell Acquisition Corp", [("10-Q", "2021-08-01")], sic="6770")
    k = keys(("K_A", "AAA", "2020-01-02", "2026-08-31"), ("K_B", "BBB", "2019-01-02", "2026-08-31"),
             ("K_OLD", "OLD", "2015-01-02", "2018-12-31"), ("K_S", "SSS", "2021-01-04", "2022-12-30"),
             ("K_N", "NNN", "2015-01-02", "2016-12-30"))
    tick = {"AAA": (1,), "BBB": (2,), "OLD": (3,), "SSS": (5,)}
    lookup = {"oldco": (4,)}
    names = {"K_OLD": ("Oldco Inc",)}
    cands = ident.candidates(k, tick, lookup, names)
    subs = {c: ident.load_submission(tmp_path, c) for c in cands["cik"].unique()}
    r = ident.resolve(k, cands, subs, names).set_index("security_key")
    assert r.loc["K_A", "status"] == "MAPPED" and r.loc["K_A", "route"] == "TICKER"
    assert r.loc["K_B", "status"] == "FOREIGN_FILER"
    assert r.loc["K_OLD", "status"] == "MAPPED" and r.loc["K_OLD", "route"] == "NAME" and r.loc["K_OLD", "cik"] == 4
    assert r.loc["K_S", "status"] == "MAPPED" and bool(r.loc["K_S", "is_spac"])
    assert r.loc["K_N", "status"] == "NO_CANDIDATE"


def test_eligibility_primary_class_and_spac(tmp_path):
    dates = pd.DatetimeIndex(["2020-01-31", "2020-02-28"])
    days = pd.bdate_range("2019-10-01", "2020-02-28")
    for t, vol in (("GOOG", 100), ("GOOGL", 300), ("SPC", 50)):
        with gzip.open(tmp_path / f"{t}.json.gz", "wt") as f:
            json.dump([{"date": d.strftime("%Y-%m-%dT00:00:00.000Z"), "close": 10.0, "volume": vol} for d in days], f)
    idm = pd.DataFrame({"security_key": ["K_GOOG", "K_GOOGL", "K_SPC"], "cik": pd.array([1, 1, 2], "Int64"),
                        "status": "MAPPED", "is_spac": [False, False, True]})
    mcap = pd.DataFrame({"date": list(dates) * 3, "key": ["K_GOOG"] * 2 + ["K_GOOGL"] * 2 + ["K_SPC"] * 2,
                         "mcap": [5.0, 5.0, 6.0, 6.0, 1.0, 1.0]})
    e = el.eligibility(idm, mcap, {"K_GOOG": "GOOG", "K_GOOGL": "GOOGL", "K_SPC": "SPC"}, tmp_path, dates)
    jan = e[e.date == dates[0]].set_index("key")
    assert bool(jan.loc["K_GOOGL", "primary"]) and not bool(jan.loc["K_GOOG", "primary"])
    assert jan.loc["K_GOOG", "company_mcap"] == 6.0
    assert not bool(jan.loc["K_SPC", "common"]) and not bool(jan.loc["K_SPC", "primary"])
    np.testing.assert_allclose(jan.loc["K_GOOGL", "dv63"], 3000.0)


def test_eligibility_flags_implausible_mcap(tmp_path):
    dates = pd.DatetimeIndex(["2020-01-31"])
    days = pd.bdate_range("2019-10-01", "2020-01-31")
    with gzip.open(tmp_path / "HM.json.gz", "wt") as f:
        json.dump([{"date": d.strftime("%Y-%m-%d"), "close": 30.0, "volume": 1000} for d in days], f)
    idm = pd.DataFrame({"security_key": ["K"], "cik": pd.array([1], "Int64"), "status": "MAPPED", "is_spac": [False]})
    ok = el.eligibility(idm, pd.DataFrame({"date": dates, "key": "K", "mcap": [8e8]}), {"K": "HM"}, tmp_path, dates)
    bad = el.eligibility(idm, pd.DataFrame({"date": dates, "key": "K", "mcap": [8e11]}), {"K": "HM"}, tmp_path, dates)
    assert bool(ok.common[0]) and bool(ok.primary[0])                  # turnover 3e4 / 8e8 = 3.75e-5
    assert bool(bad.mcap_suspect[0]) and not bool(bad.common[0]) and not bool(bad.primary[0])


def test_eligibility_ads_ratio_by_share_count_asof(tmp_path):
    dates = pd.DatetimeIndex(["2020-01-31", "2020-02-28", "2020-03-31"])
    idm = pd.DataFrame({"security_key": ["K_ADS", "K_ORD"], "cik": pd.array([1, 2], "Int64"), "status": "MAPPED",
                        "is_spac": [False, False]})
    # K_ADS: the January count predates the ratio change, February and March counts are in new units
    mcap = pd.DataFrame({"date": list(dates) * 2, "key": ["K_ADS"] * 3 + ["K_ORD"] * 3, "mcap": [100.0, 1000.0, 1000.0, 50.0, 50.0, 50.0],
                         "shares_asof": pd.to_datetime(["2019-12-31", "2020-02-15", "2020-03-15"] * 2)})
    path = tmp_path / "ads.csv"
    path.write_text("# test\nkey,ratio,start,end,source,note\nK_ADS,10,2020-02-01,,x,y\nK_ORD,1,,,x,ratio-1 row is a no-op\n")
    e = el.eligibility(idm, mcap, {}, tmp_path, dates, el.read_ads(path)).set_index(["key", "date"])
    np.testing.assert_allclose(e.loc["K_ADS", "ads_ratio"], [1.0, 10.0, 10.0])
    np.testing.assert_allclose(e.loc["K_ADS", "mcap"], [100.0, 100.0, 100.0])
    np.testing.assert_allclose(e.loc["K_ADS", "company_mcap"], [100.0, 100.0, 100.0])
    np.testing.assert_allclose(e.loc["K_ORD", "mcap"], [50.0, 50.0, 50.0])
    path.write_text("key,ratio,start,end,source,note\nK_ADS,10,2020-02-01,,x,y\nK_ADS,5,2020-03-01,,x,overlap\n")
    with pytest.raises(ValueError, match="overlapping"):
        el.eligibility(idm, mcap, {}, tmp_path, dates, el.read_ads(path))
