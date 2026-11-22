"""Unified evaluation v1 of one queued logic (one factor value), as the next trial in the ledger.
Written and committed before the run.  One run per factor: the card is never overwritten.
Passed factors so far: none (calibration), so the overlap test has nothing to compare with.
Run from main/:  .venv/bin/python -m scripts.evaluate_one <factor name>"""
import json
import sys
from pathlib import Path
import pandas as pd
from smart_beta import factors
from smart_beta.evaluate import unified as un

DS = Path("../data_store")
OUT = DS / "evaluation/v1"

if __name__ == "__main__":
    name = sys.argv[1]
    spec = factors.by_name()[name]
    card = next(c for c in factors.load_logic() if c["id"] == spec["card"])
    assert card["status"] == "queued", f"{card['id']} is {card['status']}, not queued"
    trial = un.trials_so_far() + 1
    assert trial > un.ALREADY_READ
    T = un.bar(trial)
    m = pd.read_parquet(DS / "monthly/m_v1_3/monthly.parquet")
    ents = pd.read_parquet(DS / "edgar_fundamentals/derived/fields_v1_1/entities.parquet")
    c, _ = un.evaluate(spec, un.prepare(m, ents), {}, trial, T, OUT)
    print(json.dumps(c, indent=1, ensure_ascii=False))
