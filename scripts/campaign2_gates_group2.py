"""Campaign 2, second group: the two pre-return gates, once each (docs/campaigns/2.md §3, frozen at cf408e8).
Run from main/:  .venv/bin/python -m scripts.campaign2_gates_group2"""
import json
import pandas as pd
from smart_beta.evaluate import gates
from scripts.campaign2_chars import build

MIN_N = 300
CARDS = {"L-014": ("net_payout", +1, "alt_cash_backing"), "L-015": ("implied_rate", -1, "alt_int_burden")}
REGISTERED = ["accruals", "gpa", "op", "asset_growth", "rev_ta", "log_ta", "d_profit", "margin_mix"]   # L-011 passed: registered

p = build()
ranks = p[REGISTERED + [v[0] for v in CARDS.values()]].groupby(p.fy).rank(pct=True)
ranks.index = pd.MultiIndex.from_arrays([p.fy, p.index])
for cid, (x, sign, alt) in CARDS.items():
    r2 = gates.redundancy_r2(ranks, x)
    res = {"x": x, "r2": round(r2, 3)}
    if r2 >= gates.R2_LINE:
        res["status"] = "closed_redundant"
    else:
        fl = gates.first_link(p, x, sign, controls=gates.BASELINE + ("d_profit", alt))
        n = min(fl["i"]["n_min"], fl["ii"]["n_min"])
        res.update(first_link=fl, status="untestable" if n < MIN_N else ("passed" if fl["pass"] else "failed"))
    print(cid, json.dumps(res))
