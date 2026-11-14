"""Campaign 3: choose k for spec v2 on implementation metrics only (campaigns/3.md §1, frozen at 1250f1a).
Never computes, prints or stores the mean active return or the information ratio.
Run from main/:  .venv/bin/python -m scripts.campaign3_grid"""
import json
from pathlib import Path
import numpy as np, pandas as pd
from smart_beta.data.qc import read_french
from smart_beta.portfolio import backtest as bt, composite as comp, construct

DS = "../data_store"
m = pd.read_parquet(f"{DS}/monthly/m_v1_1/monthly.parquet")
ents = pd.read_parquet(f"{DS}/edgar_fundamentals/derived/fields_v1_1/entities.parquet")
rf = read_french(f"{DS}/reference_french_2026-10-27/F-F_Research_Data_5_Factors_2x3.csv")["RF"]
ms = bt.sample(m)
score = comp.composite(comp.spec_ranks(ms, "v1.1+L-011"), fill=0.5)
sec = construct.sic2(ents.set_index("cik")["sic"])
rows = {}
for k in [0.0] + [round(0.1 * i, 1) for i in range(1, 16)]:
    s, w = bt.run(m, None, targets=construct.tilt_targets(ms, score, sec, k))
    r = bt.implementation(s, w, m, ents, rf)
    if k == 0.0:
        r["k0_max_abs_gross_active"] = float(s["active_gross"].abs().max())
    rows[k] = r
    print(f"k {k:3.1f}  TE {r['tracking_error_ann']*100:5.2f}%  beta {r['beta_realized']:.3f}  turnover {r['turnover_one_way_ann']*100:5.1f}%  "
          f"cost {r['cost_drag_ann']*1e4:5.1f}bp  top10 |act| {r['top10_mean_abs_active']*100:4.2f}pp  sic2 worst {r['sic2_worst_mean_abs_active']*100:4.2f}pp  "
          f"names {r['names_mean']:.0f}  min w {r['min_weight_median']*1e4:.3f}bp  small half {r['smallest_half_weight_mean']*100:.1f}%", flush=True)
print("k = 0: max |gross active| per month", rows[0.0]["k0_max_abs_gross_active"])
c0 = rows[0.0]["cost_drag_ann"]
ok = [k for k, r in rows.items() if k > 0 and r["turnover_one_way_ann"] <= 1.0 and r["cost_drag_ann"] - c0 <= r["tracking_error_ann"] / 15]
print("pass the cost budget:", ok)
if ok:
    k = min(ok, key=lambda k: abs(rows[k]["tracking_error_ann"] - 0.015))
    r = rows[k]
    a = {"beta": 0.97 <= r["beta_realized"] <= 1.03, "top10": r["top10_mean_abs_active"] <= 0.01, "sic2": r["sic2_worst_mean_abs_active"] <= 0.005,
         "k0": rows[0.0]["k0_max_abs_gross_active"] <= 1e-10}
    print("chosen k:", k, "correctness:", a)
out = Path(f"{DS}/campaign3"); out.mkdir(exist_ok=True)
(out / "grid.json").write_text(json.dumps({str(k): v for k, v in rows.items()}, indent=1))
