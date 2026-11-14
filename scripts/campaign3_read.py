"""Campaign 3: the one full read of spec v2.1 (k = 0.6; campaigns/3.md §3, frozen at 635aa39).
Run from main/:  .venv/bin/python -m scripts.campaign3_read"""
import json
from pathlib import Path
import numpy as np, pandas as pd
from smart_beta.data.qc import read_french
from smart_beta.data.sources.edgar_fields import _git_head, _sha256
from smart_beta.portfolio import backtest as bt, composite as comp, construct

DS = "../data_store"
_g = {float(k): v for k, v in json.load(open(f"{DS}/campaign3/grid.json")).items()}
_ok = [k for k, r in _g.items() if k > 0 and r["turnover_one_way_ann"] <= 1.0 and r["cost_drag_ann"] - _g[0.0]["cost_drag_ann"] <= r["tracking_error_ann"] / 15
       and 0.97 <= r["beta_realized"] <= 1.03 and r["top10_mean_abs_active"] <= 0.01 and r["sic2_worst_mean_abs_active"] <= 0.005]
K = min(_ok, key=lambda k: abs(_g[k]["tracking_error_ann"] - 0.015))        # campaigns/3.md §3: constraints first, then the TE target
assert K == 0.6, K
mp = f"{DS}/monthly/m_v1_1/monthly.parquet"
m = pd.read_parquet(mp)
ents = pd.read_parquet(f"{DS}/edgar_fundamentals/derived/fields_v1_1/entities.parquet")
rf = read_french(f"{DS}/reference_french_2026-10-27/F-F_Research_Data_5_Factors_2x3.csv")["RF"]
ms = bt.sample(m)
score = comp.composite(comp.spec_ranks(ms, "v1.1+L-011"), fill=0.5)
s, w = bt.run(m, None, targets=construct.tilt_targets(ms, score, construct.sic2(ents.set_index("cik")["sic"]), K))
out = Path(f"{DS}/campaign3/portfolio_spec_v2_1"); out.mkdir(parents=True, exist_ok=True)
s.to_parquet(out / "series.parquet"); w.to_parquet(out / "weights.parquet", index=False)
res = {"spec": "v2.1", "k": K, "cards": "v1.1+L-011", "git_head": _git_head(), "monthly_sha256": _sha256(mp),
       "metrics": bt.metrics(s), "implementation": bt.implementation(s, w, m, ents, rf),
       "halves": {h: bt.metrics(x) for h, x in (("first", s.iloc[:len(s) // 2]), ("second", s.iloc[len(s) // 2:]))}}
(out / "result.json").write_text(json.dumps(res, indent=1))
old = pd.read_parquet(f"{DS}/campaign1/portfolio_spec_v1_1/series.parquet")
x = res["metrics"]
print(f"v2.1  net active {x['net_active_ann']*100:.2f}%/yr  gross {x['gross_active_ann']*100:.2f}%  TE {x['tracking_error_ann']*100:.2f}%  IR {x['ir_net']:.3f}  NW t {x['active_nw_t']:.2f}  "
      f"longest active drawdown {x['longest_active_drawdown_months']}m  max {x['max_active_drawdown']*100:.1f}%  cost {x['cost_drag_ann']*1e4:.1f}bp  portfolio {x['portfolio_net_ann']*100:.1f}% vs bench {x['bench_ann']*100:.1f}%")
print("halves IR", round(res["halves"]["first"]["ir_net"], 2), round(res["halves"]["second"]["ir_net"], 2), "| by year active %:",
      {int(y): round(v * 100, 1) for y, v in s["active"].groupby(s.index.year).sum().items()})
print("corr of active returns with v1.1:", round(float(s["active"].corr(old["active"])), 3), "| implementation:", {k: (round(v, 4) if isinstance(v, float) else v) for k, v in res["implementation"].items() if k != "bucket_mean_active"})
