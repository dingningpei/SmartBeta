"""Unit tests for the field mapper (synthetic companyfacts, fake classifier, no network)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from smart_beta.agents import field_mapper as fm
from smart_beta.data.sources import edgar_fields as ef


def _f(val, end, filed, start=None, form="10-K", accn="a1"):
    r = {"end": end, "val": val, "accn": accn, "fy": 2020, "fp": "FY", "form": form, "filed": filed}
    if start:
        r["start"] = start
    return r


def company(cik=7):
    usd = {
        "Revenues": [_f(1000.0, "2020-12-31", "2021-02-20", "2020-01-01"),
                     _f(900.0, "2019-12-31", "2021-02-20", "2019-01-01")],
        "FoodAndBeverageCostOfSales": [_f(400.0, "2020-12-31", "2021-02-20", "2020-01-01")],
        "ProfitLoss": [_f(50.0, "2020-12-31", "2021-02-20", "2020-01-01")],
        "Assets": [_f(5000.0, "2020-12-31", "2021-02-20")],
        "ShortTermBorrowings": [_f(10.0, "2020-12-31", "2021-02-20")],
        "IncomeTaxExpenseBenefit": [_f(9.0, "2020-12-31", "2021-02-20", "2020-01-01")],
    }
    labels = {"FoodAndBeverageCostOfSales": "Food and Beverage, Cost of Sales",
              "ProfitLoss": "Net Income (Loss), Including Portion Attributable to Noncontrolling Interest"}
    return {"cik": cik, "facts": {"us-gaap": {k: {"label": labels.get(k, k), "description": "d", "units": {"USD": v}}
                                              for k, v in usd.items()}}}


def test_scan_finds_gaps_and_candidates():
    cov, cand = fm.scan_company(company())
    c = cov.set_index("field")["covered"]
    assert c["revenue"] and c["total_assets"] and c["net_income"]          # ProfitLoss is a rule concept
    assert not c["cogs"] and not c["sga"] and not c["lt_debt"]
    assert cov["report_end"].eq(pd.Timestamp("2020-12-31")).all()
    got = set(zip(cand["field"], cand["concept"]))
    assert ("cogs", "FoodAndBeverageCostOfSales") in got
    assert ("lt_debt", "ShortTermBorrowings") in got                      # shown to the LLM, not accepted
    assert not any(c == "ProfitLoss" for _, c in got)                    # rule concepts never re-offered
    assert not any("Tax" in c for _, c in got)


def test_long_tail_aggregates_across_companies():
    _, c1 = fm.scan_company(company(1))
    _, c2 = fm.scan_company(company(2))
    tail = fm.long_tail(pd.concat([c1, c2]))
    row = tail.set_index("concept").loc["FoodAndBeverageCostOfSales"]
    assert row["n_companies"] == 2 and row["fields"] == ["cogs"] and row["period"] == "duration"


def fake(answers):
    def call(batch):
        return [{"id": i, **answers[b["concept"]]} for i, b in enumerate(batch)]
    return call


def test_classify_validates_period_and_threshold():
    _, cand = fm.scan_company(company())
    tail = fm.long_tail(cand)
    rows = fm.classify(tail, fake({
        "FoodAndBeverageCostOfSales": {"field": "cogs", "confidence": 0.9, "reason": "r"},
        "ShortTermBorrowings": {"field": "revenue", "confidence": 0.95, "reason": "wrong shape"},
    }), model="fake", today="2026-10-27")
    rows = {r["concept"]: r for r in fm.apply_gold(rows, {"items": []})}
    assert rows["FoodAndBeverageCostOfSales"]["accepted"]
    assert rows["ShortTermBorrowings"]["field"] == "none" and not rows["ShortTermBorrowings"]["accepted"]
    assert "period mismatch" in rows["ShortTermBorrowings"]["reason"]


def test_gold_overrides_and_regression():
    rows = [{"taxonomy": "us-gaap", "concept": c, "period": "duration", "label": c, "field": f, "confidence": p,
             "llm_field": f, "llm_confidence": p, "reason": "", "source": "llm", "model": "m", "date": "d",
             "n_companies": n, "n_gap_filings": n}
            for c, f, p, n in (("A", "cogs", 0.6, 5), ("B", "sga", 0.95, 3), ("C", "none", 0.2, 1))]
    gold = fm.review_items(rows, {"items": []}, n=2)
    assert [g["concept"] for g in gold["items"]] == ["C", "A"]          # lowest LLM confidence first
    gold["items"][1]["verdict"] = "cogs"                                 # human confirms A
    gold["items"][0]["verdict"] = "revenue"                              # human corrects C
    out = {r["concept"]: r for r in fm.apply_gold(rows, gold)}
    assert out["A"]["accepted"] and out["A"]["source"] == "human"        # 0.6 < ACCEPT but verified
    assert out["C"]["field"] == "revenue" and out["C"]["llm_field"] == "none"
    reg = fm.regress(list(out.values()), gold)
    assert reg["compared"] == 2 and reg["agree"] == 1
    # a rerun with a new model replaces the LLM answer; the verdict is re-applied
    new = dict(rows[2], llm_field="revenue", llm_confidence=0.7)
    out2 = fm.apply_gold(fm.merge_rows(list(out.values()), [new]), gold)
    assert fm.regress(out2, gold)["agree"] == 2


def test_accepted_rows_extend_edgar_fields():
    cal = np.array(pd.bdate_range("2020-01-01", "2021-12-31").to_numpy().astype("datetime64[D]"))
    concepts = ef.concept_table([{"taxonomy": "us-gaap", "concept": "FoodAndBeverageCostOfSales", "field": "cogs",
                                  "source": "llm"}])
    ev = ef.company_events(company(), cal, concepts)
    cogs = ev[ev.field == "cogs"]
    assert list(cogs.value) == [400.0] and cogs.concept.iloc[0] == "FoodAndBeverageCostOfSales"
    assert ef.company_events(company(), cal)[lambda d: d.field == "cogs"].empty


def test_report_period_ignores_a_stray_forward_dated_fact():
    cf = company()
    cf["facts"]["us-gaap"]["PurchaseObligationDueInNextTwelveMonths"] = {
        "label": "x", "description": "d", "units": {"USD": [_f(1.0, "2021-12-31", "2021-02-20", "2021-01-01")]}}
    cov, _ = fm.scan_company(cf)
    assert cov["report_end"].eq(pd.Timestamp("2020-12-31")).all()
