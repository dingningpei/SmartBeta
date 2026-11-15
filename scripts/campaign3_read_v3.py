"""Campaign 3: the one full read of the spec-v3 target (largest n passing layer 1; campaigns/3.md §8).
Run from main/:  .venv/bin/python -m scripts.campaign3_read_v3"""
import json
from pathlib import Path
import pandas as pd
from smart_beta.data.sources.edgar_fields import _git_head, _sha256
from smart_beta.portfolio import backtest as bt, composite as comp, construct

DS = "../data_store"
N = max(int(n) for n, r in json.load(open(f"{DS}/campaign3/grid_v3.json"))["layer1"].items() if r["pass"])
assert N == 200, N
mp = f"{DS}/monthly/m_v1_1/monthly.parquet"
m = pd.read_parquet(mp)
ents = pd.read_parquet(f"{DS}/edgar_fundamentals/derived/fields_v1_1/entities.parquet")
ms = bt.sample(m)
score = comp.composite(comp.spec_ranks(ms, "v1.1+L-011"), fill=0.5)
sic = ents.set_index("cik")["sic"]
s, w = bt.run(m, None, targets=construct.stratified_targets(ms, score, construct.sic2(sic), bt.sic_division(sic), 0.6, N))
out = Path(f"{DS}/campaign3/portfolio_spec_v3"); out.mkdir(parents=True, exist_ok=True)
s.to_parquet(out / "series.parquet"); w.to_parquet(out / "weights.parquet", index=False)
res = {"spec": "v3 target", "n": N, "k": 0.6, "git_head": _git_head(), "monthly_sha256": _sha256(mp), "metrics": bt.metrics(s),
       "halves": {h: bt.metrics(x) for h, x in (("first", s.iloc[:len(s) // 2]), ("second", s.iloc[len(s) // 2:]))}}
(out / "result.json").write_text(json.dumps(res, indent=1))
x = res["metrics"]
ref = pd.read_parquet(f"{DS}/campaign3/portfolio_spec_v2_1/series.parquet")
print(f"v3 n={N}  net active {x['net_active_ann']*100:.2f}%/yr  gross {x['gross_active_ann']*100:.2f}%  TE {x['tracking_error_ann']*100:.2f}%  IR {x['ir_net']:.3f}  NW t {x['active_nw_t']:.2f}  "
      f"longest active drawdown {x['longest_active_drawdown_months']}m  max {x['max_active_drawdown']*100:.1f}%  cost {x['cost_drag_ann']*1e4:.1f}bp")
print("halves IR", round(res["halves"]["first"]["ir_net"], 2), round(res["halves"]["second"]["ir_net"], 2), "| by year active %:",
      {int(y): round(v * 100, 1) for y, v in s["active"].groupby(s.index.year).sum().items()}, "| corr with v2.1:", round(float(s["active"].corr(ref["active"])), 3))
