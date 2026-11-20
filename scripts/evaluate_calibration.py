"""Unified evaluation v1: the calibration run on the eleven factors already read on this sample
(the ten classic factors and margin_mix), in registry order, all against T(12) = 2.64.

Written before the run.  This is calibration, not a test: the author knew these factors' rough results
when the thresholds were set.  One run; cards are never overwritten.
Composite membership (DECISIONS D24, written before the run): the 2026-11-30 formation uses the committed
composite whatever this run shows.  From the 2026-12-31 formation the composite holds the factors whose
verdict is 通过; one real rank is enough; with none passed the list is the benchmark (no tilt).
The six batch-1 definitions closed before any return are candidates again (trials 12-17); not run here.
Run from main/:  .venv/bin/python -m scripts.evaluate_calibration"""
import json
from pathlib import Path
import pandas as pd
from smart_beta import factors
from smart_beta.evaluate import unified as un

DS = Path("../data_store")
OUT = DS / "evaluation/v1"
NAMES = [s["name"] for s in factors.load("classic")] + ["margin_mix"]

if __name__ == "__main__":
    assert un.trials_so_far() == 0, "the calibration is the first thing in the ledger"
    m = pd.read_parquet(DS / "monthly/m_v1_1/monthly.parquet")
    ents = pd.read_parquet(DS / "edgar_fundamentals/derived/fields_v1_1/entities.parquet")
    prep = un.prepare(m, ents)
    spec = factors.by_name()
    T = un.bar(un.ALREADY_READ + 1)
    passed = {}
    for i, n in enumerate(NAMES, 1):
        c, nr = un.evaluate(spec[n], prep, passed, i, T, OUT, calibration=True)
        if c["verdict"] == "通过":
            passed[n] = nr
        h = c["half_life"]
        print(f"{i:2d} {n:14s} IC {c['ic']['mean']:+.4f} t {c['ic']['nw_t']:+.2f} ICIR {c['ic']['icir']:+.2f} hit {c['ic']['hit_rate']:.2f} recent36 {c['ic']['recent_36m_mean']:+.4f} "
              f"halves ICIR {c['ic']['halves_icir'][0]:+.2f}/{c['ic']['halves_icir'][1]:+.2f}  cover {c['coverage_median']:.2f} collinear {c['collinear_r2']:.2f} overlap {c['overlap_r2']:.2f}  "
              f"half-life {h['half_life_months'] if h['half_life_months'] else h.get('undefined')}  long-only net {c['long_only']['net_active_ann']*100:+.2f}% TE {c['long_only']['tracking_error_ann']*100:.2f}% "
              f"turnover {c['long_only']['turnover_one_way_ann']*100:.0f}%  vetoes {[k for k, v in c['vetoes'].items() if v]}  -> {c['verdict']}", flush=True)
    print("passed:", list(passed))
