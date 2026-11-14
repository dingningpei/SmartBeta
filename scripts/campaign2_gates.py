"""Campaign 2 batch 1: the two pre-return gates, once each (docs/campaigns/2.md §1, frozen at 97d7ce2).
Run from main/:  .venv/bin/python -m scripts.campaign2_gates"""
import json
import pandas as pd
from smart_beta.evaluate import gates
from scripts.campaign2_chars import build

MIN_N = 300
CARDS = {"L-011": ("margin_mix", +1, "d_sga_rev"), "L-012": ("d_turnover", +1, "sales_growth")}
REGISTERED = ["accruals", "gpa", "op", "asset_growth", "rev_ta", "log_ta", "d_profit"]

p = build()
batch = [v[0] for v in CARDS.values()]
ranks = p[REGISTERED + batch].groupby(p.fy).rank(pct=True)
ranks.index = pd.MultiIndex.from_arrays([p.fy, p.index])
out = {}
for cid, (x, sign, alt) in CARDS.items():
    r2 = gates.redundancy_r2(ranks, x)
    res = {"x": x, "r2": round(r2, 3)}
    if r2 >= gates.R2_LINE:
        res["status"] = "closed_redundant"
    else:
        fl = gates.first_link(p, x, sign, controls=gates.BASELINE + ("d_profit", alt))
        n = min(fl["i"]["n_min"], fl["ii"]["n_min"])                     # any cross-section, as preregistered
        res.update(first_link=fl, status="untestable" if n < MIN_N else ("passed" if fl["pass"] else "failed"))
    out[cid] = res
    print(cid, json.dumps(res))
