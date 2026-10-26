"""Probe B: summarise the archived companyfacts responses (no network).

Usage (from main/): .venv/bin/python -I docs/edgar_probe_2026-10-25/companyfacts_summary.py <out.json>
"""

import gzip
import json
import sys
from pathlib import Path

import pandas as pd

PROBE = Path(__file__).resolve().parents[3] / "data_store" / "edgar_probe_2026-10-25"
KEY = ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet", "NetIncomeLoss", "Assets",
       "StockholdersEquity", "OperatingIncomeLoss", "CashAndCashEquivalentsAtCarryingValue", "InterestAndDividendIncomeOperating"]
FORMS = ("10-K", "10-Q", "10-K/A", "10-Q/A")


def main(out_json: str) -> int:
    man = json.loads((PROBE / "manifest.json").read_text())
    out = []
    for c in man["calls"]:
        if not c["name"].startswith("companyfacts_"):
            continue
        d = json.loads(gzip.open(PROBE / "raw" / f"{c['name']}.json.gz").read())
        facts = d.get("facts", {})
        rows = [(ns, cn, unit, e.get("start"), e.get("end"), e.get("val"), e.get("form"), e.get("filed"))
                for ns, cs in facts.items() for cn, cv in cs.items() for unit, arr in cv.get("units", {}).items() for e in arr]
        E = pd.DataFrame(rows, columns=["ns", "concept", "unit", "start", "end", "val", "form", "filed"])
        Q = E[E["form"].isin(FORMS)]
        g = Q.groupby(["ns", "concept", "unit", "start", "end"], dropna=False)
        n = g.size()
        first = g["filed"].min()
        lag = (pd.to_datetime(first.values) - pd.to_datetime(first.index.get_level_values("end"))).days
        out.append({
            "company": d.get("entityName"), "cik": d.get("cik"), "namespaces": {k: len(v) for k, v in facts.items()},
            "entries": len(E), "filed_missing": int(E["filed"].isna().sum()),
            "first_xbrl_10kq_filing": Q["filed"].min(), "last_xbrl_10kq_filing": Q["filed"].max(),
            "earliest_period_end_10KQ": Q["end"].min(), "periods": int(len(n)),
            "periods_reported_in_>1_filing": f"{(n > 1).mean() * 100:.0f}%",
            "periods_with_differing_values": f"{(g['val'].nunique() > 1).mean() * 100:.1f}%",
            "median_days_end_to_first_filing": int(pd.Series(lag).median()),
            "has_EntityPublicFloat": "EntityPublicFloat" in facts.get("dei", {}),
            "key_concepts_present": [k for k in KEY if k in facts.get("us-gaap", {})],
        })
    Path(out_json).write_text(json.dumps(out, indent=1, default=str))
    for o in out:
        print(o["company"], o["first_xbrl_10kq_filing"], o["periods_reported_in_>1_filing"], o["periods_with_differing_values"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]))
