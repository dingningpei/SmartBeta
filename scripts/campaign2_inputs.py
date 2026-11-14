"""Campaign 2, before the freeze: do the batch-1 characteristics have enough inputs?  Looks at inputs
only (characteristics and controls); never reads next year's profit.  Run from main/."""
import sys
import pandas as pd
sys.path.insert(0, ".")
from scripts.campaign2_chars import build

p = build()
ctrl = ["p_i", "rev_ta", "asset_growth", "log_ta", "d_profit"]
for x in ("margin_mix", "d_turnover", "debt_growth", "d_interest", "debt_family"):
    ok = p[[x] + ctrl].notna().all(axis=1)
    print(f"{x:<12}", {int(k): int(v) for k, v in ok.groupby(p.fy).sum().items()})
for x, extra in (("margin_mix", ["d_sga_rev"]), ("d_turnover", ["sales_growth"])):
    ok = p[[x] + ctrl + extra].notna().all(axis=1)
    print(f"{x:<12} with the critic's control", {int(k): int(v) for k, v in ok.groupby(p.fy).sum().items()})
for f in ("revenue", "cogs", "net_income", "lt_debt", "interest_expense"):
    have = p[f].notna() & p[f"{f}_l"].notna()
    print(f"{f:<17} both years {int(have.sum()):5d}; same concept {p.loc[have, f'{f}_same'].mean():.1%}")
