"""Batch 1 before evaluation (DECISIONS D25): build the monthly layer m_v1_2 (m_v1_1 + period-matched
year-earlier values for total assets, equity, interest expense, long-term debt) and print the inputs-only
checks for the five queued logics.  No return is read.  Run from main/:  .venv/bin/python -m scripts.batch1_precheck"""
import json
from pathlib import Path
import pandas as pd
from smart_beta import factors
from smart_beta.data import monthly
from smart_beta.data.sources.edgar_fields import _git_head, _sha256
from smart_beta.factors import precheck as pc

DS = Path("../data_store")
OUT = DS / "monthly/m_v1_2"
QUEUE = ["d_turnover", "debt_expansion", "net_payout", "implied_rate", "coverage"]      # L-012 .. L-016, one factor per logic

if __name__ == "__main__":
    ev_path = DS / "edgar_fundamentals/derived/fields_v1_1/events.parquet"
    if not (OUT / "monthly.parquet").exists():
        m1 = pd.read_parquet(DS / "monthly/m_v1_1/monthly.parquet")
        ev = pd.read_parquet(ev_path, columns=["key", "field", "available", "value", "period_end", "concept"])
        m = monthly.extend(m1, ev)
        OUT.mkdir(parents=True)
        m.to_parquet(OUT / "monthly.parquet", index=False)
        (OUT / "manifest.json").write_text(json.dumps({
            "from": "m_v1_1 + data.monthly.extend (value, period end, concept and period-matched year-earlier value for " + ", ".join(monthly.Y1_FIELDS) + ")",
            "m_v1_1_sha256": _sha256(DS / "monthly/m_v1_1/monthly.parquet"), "events_sha256": _sha256(ev_path),
            "git_head": _git_head(), "sha256": {"monthly": _sha256(OUT / "monthly.parquet")}}, indent=1))
    m = pd.read_parquet(OUT / "monthly.parquet")
    ents = pd.read_parquet(DS / "edgar_fundamentals/derived/fields_v1_1/entities.parquet")
    u, bench = pc.bench_frame(m, ents)
    spec = factors.by_name()
    for n in QUEUE + ["debt_growth", "d_interest"]:
        print(pc.precheck(spec[n], u, bench), flush=True)
