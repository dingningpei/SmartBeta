"""Unit tests for the EDGAR data-card checks (synthetic inputs, no data_store)."""

from __future__ import annotations

import json

import numpy as np
import pandas as pd

from smart_beta.data import qc


def statement(date, quarter, **codes):
    return {"date": date, "year": int(date[:4]), "quarter": quarter,
            "statementData": {"incomeStatement": [{"dataCode": k, "value": v} for k, v in codes.items()]}}


def test_dow30_matches_on_filing_date_and_fy(tmp_path):
    (tmp_path / "abc.json").write_text(json.dumps([
        statement("2024-11-01", 0, revenue=400.0, netinc=50.0),
        statement("2024-11-01", 4, revenue=100.0)]))                    # quarterly row ignored
    ev = pd.DataFrame({
        "key": "K", "field": ["revenue", "revenue", "net_income"], "value": [380.0, 410.0, 50.2],
        "method": ["YTD", "FY", "FY"], "filed": pd.to_datetime(["2024-08-01", "2024-10-31", "2024-10-31"]),
        "period_end": pd.to_datetime(["2024-06-29", "2024-09-28", "2024-09-28"]),
        "available": pd.to_datetime(["2024-08-02", "2024-11-01", "2024-11-01"]), "concept": "c"})
    x = qc.dow30_crosscheck(ev, tmp_path, {"ABC": "K"}).set_index("field")
    assert x.loc["revenue", "ours"] == 410.0 and not x.loc["revenue", "agree"]     # FY row, 2.5% off
    assert x.loc["net_income", "agree"]


def test_read_french_monthly_block(tmp_path):
    p = tmp_path / "ff.csv"
    p.write_text("header\n\n,Mkt-RF,SMB,HML,RMW,CMA,RF\n202401,  1.00, 2.00, -3.00, 0.50, 0.10, 0.40\n"
                 "202402,  0.00, 0.00, 1.00, 0.00, 0.00, 0.40\n\n Annual Factors: January-December \n,Mkt-RF\n2024, 9\n")
    ff = qc.read_french(p)
    assert list(ff.index.astype(str)) == ["2024-01", "2024-02"]
    np.testing.assert_allclose(ff["HML"], [-0.03, 0.01])
