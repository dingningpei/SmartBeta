"""Campaign 3: the execution layer with fractional shares (new external fact, 2026-11-14: the user's US
broker trades fractional shares from one dollar, commission-free, and has no official order API).

Written before the run.  A confirmation, not a test: the lot-free check of campaigns/3.md §9 already
showed the v3 target inside every layer-2 line.

* What runs: the v2.1 target and the v3 target (n = 200) through ``execute.run`` with a one-dollar lot
  for every name, the unchanged 10 bp no-trade band, account sizes 3e4, 1e5, 3e5, 1e6, 3e6.
  v2.1 is back in because D22 left it for lot size and per-order fees, and both are gone here.
* Lines: layer 2 of campaigns/3.md §8, unchanged (beta 0.97-1.03, top-10 <= 1 point, TE <= 3.0%,
  deviation from the spec's own target <= 0.5%, cash <= 1%).
* Choice at an account size: among the specs inside every line, the one with fewer orders a month
  (orders are entered by hand); first-month orders reported.  This criterion is new and was set after
  seeing one-date order counts (v2.1 about 70-650 a month by minimum trade, v3 about 60).
* One run, no changed lines or band.  If nothing passes: stop, as DECISIONS D22 says.
* Never computes, prints or stores a mean active return or an information ratio.
Run from main/:  .venv/bin/python -m scripts.campaign3_fractional [extra account sizes, never stored]"""
import json, sys
import numpy as np, pandas as pd
from smart_beta.data.qc import read_french
from smart_beta.portfolio import backtest as bt, composite as comp, construct, execute

DS, K, N, LOT = "../data_store", 0.6, 200, 1.0
GRID = (3e4, 1e5, 3e5, 1e6, 3e6)
extra = tuple(float(a) for a in sys.argv[1:])
m = pd.read_parquet(f"{DS}/monthly/m_v1_1/monthly.parquet")
ents = pd.read_parquet(f"{DS}/edgar_fundamentals/derived/fields_v1_1/entities.parquet")
rf = read_french(f"{DS}/reference_french_2026-10-27/F-F_Research_Data_5_Factors_2x3.csv")["RF"]
ms = bt.sample(m)
score = comp.composite(comp.spec_ranks(ms, "v1.1+L-011"), fill=0.5)
sic = ents.set_index("cik")["sic"]
targets = {"v2.1": construct.tilt_targets(ms, score, construct.sic2(sic), K),
           "v3": construct.stratified_targets(ms, score, construct.sic2(sic), bt.sic_division(sic), K, N)}
out = {}
for a in GRID + extra:
    res = {}
    for name, tg in targets.items():
        s0, _ = bt.run(m, None, targets=tg) if name not in out.get("_t", {}) else (out["_t"][name], None)
        out.setdefault("_t", {})[name] = s0
        s, w = execute.run(ms, tg, None, a, lot_dollars=LOT)
        r = bt.implementation(s, w, m, ents, rf)
        q = {"beta_realized": r["beta_realized"], "tracking_error_ann": r["tracking_error_ann"], "top10_mean_abs_active": r["top10_mean_abs_active"],
             "deviation_from_target_ann": float((s["active"] - s0["active"]).std() * np.sqrt(12)), "cash_mean": float(s["cash"].mean()),
             "names_mean": float(s["names"].mean()), "orders_per_month": float(s["orders"].iloc[1:].mean()), "orders_first_month": int(s["orders"].iloc[0]),
             "orders_max_month": int(s["orders"].iloc[1:].max()), "turnover_one_way_ann": r["turnover_one_way_ann"], "cost_drag_ann": r["cost_drag_ann"]}
        q["pass"] = bool(0.97 <= q["beta_realized"] <= 1.03 and q["top10_mean_abs_active"] <= 0.01 and q["tracking_error_ann"] <= 0.03
                         and q["deviation_from_target_ann"] <= 0.005 and q["cash_mean"] <= 0.01)
        res[name] = q
        tag = "grid" if a in GRID else "extra (not stored)"
        print(f"{tag} {a:,.0f} {name}: names {q['names_mean']:.0f}  beta {q['beta_realized']:.3f}  TE {q['tracking_error_ann']*100:.2f}%  top10 {q['top10_mean_abs_active']*100:.2f}pp  "
              f"dev vs target {q['deviation_from_target_ann']*100:.2f}%  cash {q['cash_mean']*100:.2f}%  orders/mo {q['orders_per_month']:.0f} (first {q['orders_first_month']}, max {q['orders_max_month']})  "
              f"turnover {q['turnover_one_way_ann']*100:.0f}%  cost {q['cost_drag_ann']*1e4:.1f}bp  PASS {q['pass']}", flush=True)
    ok = [n for n, q in res.items() if q["pass"]]
    print(f"  -> choice at this size:", min(ok, key=lambda n: res[n]["orders_per_month"]) if ok else "none", flush=True)
    if a in GRID:
        out[f"{a:.0f}"] = res
out.pop("_t")
json.dump(out, open(f"{DS}/campaign3/grid_fractional.json", "w"), indent=1)
