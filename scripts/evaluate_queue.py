"""Unified evaluation v1 of the four queued logics, in card order (L-012, L-013, L-014, L-016), as trials 13-16.
Written and committed before the run; one run; cards are never overwritten.  A factor that passes joins
``passed`` and the later ones are tested for overlap with it.  Expectation written beforehand (D25): most fail.
Run from main/:  .venv/bin/python -m scripts.evaluate_queue"""
from pathlib import Path
import pandas as pd
from smart_beta import factors
from smart_beta.evaluate import unified as un

DS = Path("../data_store")
OUT = DS / "evaluation/v1"
QUEUE = ["d_turnover", "debt_expansion", "net_payout", "coverage"]

if __name__ == "__main__":
    spec, cards = factors.by_name(), {c["id"]: c for c in factors.load_logic()}
    assert all(cards[spec[n]["card"]]["status"] == "queued" for n in QUEUE) and un.trials_so_far() == 12
    m = pd.read_parquet(DS / "monthly/m_v1_3/monthly.parquet")
    ents = pd.read_parquet(DS / "edgar_fundamentals/derived/fields_v1_1/entities.parquet")
    prep, passed = un.prepare(m, ents), {}
    for n in QUEUE:
        trial = un.trials_so_far() + 1
        c, nr = un.evaluate(spec[n], prep, passed, trial, un.bar(trial), OUT)
        if c["verdict"] == "通过":
            passed[n] = nr
        h, lo = c["half_life"], c["long_only"]
        print(f"{trial} {n:15s} T {c['threshold']:.2f} IC {c['ic']['mean']:+.4f} t {c['ic']['nw_t']:+.2f} ICIR {c['ic']['icir']:+.2f} hit {c['ic']['hit_rate']:.2f} "
              f"recent36 {c['ic']['recent_36m_mean']:+.4f} halves {c['ic']['halves_icir'][0]:+.2f}/{c['ic']['halves_icir'][1]:+.2f} cover {c['coverage_median']:.2f} "
              f"overlap {c['overlap_r2']:.2f} half-life {h['half_life_months'] if h['half_life_months'] else h.get('undefined')} "
              f"long-only net {lo['net_active_ann']*100:+.2f}% gross {lo['gross_active_ann']*100:+.2f}% turnover {lo['turnover_one_way_ann']*100:.0f}% "
              f"vetoes {[k for k, v in c['vetoes'].items() if v]} -> {c['verdict']}", flush=True)
    print("passed:", list(passed))
