"""Campaign 3: spec v3 on implementation metrics only (campaigns/3.md §8).  Layer 1 = the account-free
target for n satellite names; layer 2 = whole-share execution over a round grid of account sizes.
Never computes, prints or stores a mean active return or an information ratio.
Run from main/:  .venv/bin/python -m scripts.campaign3_v3"""
import json
import numpy as np, pandas as pd
from smart_beta.data.qc import read_french
from smart_beta.portfolio import backtest as bt, composite as comp, construct, execute
from smart_beta.portfolio.specs import MONTH_BANDS

DS, K = "../data_store", 0.6
NS, ACCOUNTS = (50, 100, 150, 200), (3e4, 1e5, 3e5, 1e6, 3e6)
TE_MAX, COST_MAX, DEV_MAX, CASH_MAX = 0.03, 20e-4, 0.005, 0.01
m = pd.read_parquet(f"{DS}/monthly/m_v1_1/monthly.parquet")
ents = pd.read_parquet(f"{DS}/edgar_fundamentals/derived/fields_v1_1/entities.parquet")
rf = read_french(f"{DS}/reference_french_2026-10-27/F-F_Research_Data_5_Factors_2x3.csv")["RF"]
raw = pd.read_parquet(f"{DS}/campaign3/raw_close.parquet").set_index(["date", "key"])["raw"]
ms = bt.sample(m)
score = comp.composite(comp.spec_ranks(ms, "v1.1+L-011"), fill=0.5)
sec_map, div_map = construct.sic2(ents.set_index("cik")["sic"]), bt.sic_division(ents.set_index("cik")["sic"])
c0 = json.load(open(f"{DS}/campaign3/grid.json"))["0.0"]["cost_drag_ann"]
bench = construct.benchmark(ms).merge(ms[["date", "key", "cik", "rank", "beta252"]], on=["date", "key"])
bench["div"] = bench["cik"].map(div_map).fillna("unknown")
bench["bucket"] = pd.cut(bench["rank"], [0, 10, 50, 200, 500, 1000], labels=False)


def shape(w: pd.DataFrame) -> dict:
    x = bench.merge(w.rename(columns={"w": "wp"}), on=["date", "key"], how="left").fillna({"wp": 0.0})
    x["act"] = x["wp"] - x["w"]
    g = x.groupby("date")
    div = x.groupby(["date", "div"])["act"].sum().unstack(fill_value=0.0)
    mo = {"beta": g.apply(lambda d: abs((d.act * d.beta252.fillna(1.0)).sum()), include_groups=False).max(),
          "bucket": x.groupby(["date", "bucket"])["act"].sum().abs().groupby("date").max().max(), "single": x["act"].abs().max()}
    held = {d: set(v.index[v > 0]) for d, v in x.set_index("key").groupby("date")["wp"]}
    ds = sorted(held)
    names = pd.Series({d: len(held[d]) for d in ds})
    return {"division_worst_mean_abs_active": float(div.abs().mean().max()), "monthly_worst": {k: float(v) for k, v in mo.items()},
            "months_in_bands": bool(mo["beta"] <= MONTH_BANDS["active_beta_abs"] and mo["bucket"] <= MONTH_BANDS["size_bucket_worst_abs_active"]
                                    and mo["single"] <= MONTH_BANDS["single_name_max_abs_active"]),
            "names_min": int(names.min()), "names_max": int(names.max()),
            "membership_churn_monthly": float(np.mean([len(held[b] - held[a]) / len(held[b]) for a, b in zip(ds[:-1], ds[1:])]))}


out = {"layer1": {}, "layer2": {}}
passed = {}
for n in NS:
    tg = construct.stratified_targets(ms, score, sec_map, div_map, K, n)
    s, w = bt.run(m, None, targets=tg)
    r = bt.implementation(s, w, m, ents, rf) | shape(w)
    r["pass"] = bool(0.97 <= r["beta_realized"] <= 1.03 and r["top10_mean_abs_active"] <= 0.01 and r["division_worst_mean_abs_active"] <= 0.01
                     and r["months_in_bands"] and r["tracking_error_ann"] <= TE_MAX and r["turnover_one_way_ann"] <= 1.0
                     and r["cost_drag_ann"] - c0 <= COST_MAX)
    out["layer1"][n] = r
    if r["pass"]:
        passed[n] = (tg, s)
    print(f"L1 n {n}: names {r['names_min']}-{r['names_max']}  beta {r['beta_realized']:.3f}  TE {r['tracking_error_ann']*100:.2f}%  top10 {r['top10_mean_abs_active']*100:.2f}pp  "
          f"division {r['division_worst_mean_abs_active']*100:.2f}pp  sic2 {r['sic2_worst_mean_abs_active']*100:.2f}pp  monthly worst beta {r['monthly_worst']['beta']:.4f} "
          f"bucket {r['monthly_worst']['bucket']*100:.2f}pp single {r['monthly_worst']['single']*100:.2f}pp  turnover {r['turnover_one_way_ann']*100:.0f}%  "
          f"cost +{(r['cost_drag_ann']-c0)*1e4:.1f}bp  churn {r['membership_churn_monthly']*100:.1f}%/mo  PASS {r['pass']}", flush=True)
for n, (tg, s0) in passed.items():
    for a in ACCOUNTS:
        s, w = execute.run(ms, tg, raw, a)
        r = bt.implementation(s, w, m, ents, rf)
        te = r["tracking_error_ann"]
        orders = float(s["orders"].iloc[1:].mean())
        q = {"beta_realized": r["beta_realized"], "tracking_error_ann": te, "top10_mean_abs_active": r["top10_mean_abs_active"],
             "deviation_from_target_ann": float((s["active"] - s0["active"]).std() * np.sqrt(12)), "cash_mean": float(s["cash"].mean()),
             "off_target_mean": float(s["off_target"].mean()), "names_mean": float(s["names"].mean()), "orders_per_month": orders,
             "turnover_one_way_ann": r["turnover_one_way_ann"], "cost_drag_ann": r["cost_drag_ann"],
             "fee_breakeven": {str(ir): float(ir * te * a / 3 / (12 * orders)) for ir in (0.2, 0.5)}}
        q["pass"] = bool(0.97 <= q["beta_realized"] <= 1.03 and q["top10_mean_abs_active"] <= 0.01 and te <= TE_MAX
                         and q["deviation_from_target_ann"] <= DEV_MAX and q["cash_mean"] <= CASH_MAX)
        out["layer2"][f"{n}@{a:.0f}"] = q
        print(f"L2 n {n} account {a:,.0f}: names {q['names_mean']:.0f}  beta {q['beta_realized']:.3f}  TE {te*100:.2f}%  top10 {q['top10_mean_abs_active']*100:.2f}pp  "
              f"dev vs target {q['deviation_from_target_ann']*100:.2f}%  off-target {q['off_target_mean']*100:.1f}%  cash {q['cash_mean']*100:.2f}%  orders/mo {orders:.0f}  "
              f"turnover {q['turnover_one_way_ann']*100:.0f}%  fee breakeven ${q['fee_breakeven']['0.2']:.2f} / ${q['fee_breakeven']['0.5']:.2f}  PASS {q['pass']}", flush=True)
for a in ACCOUNTS:
    ok = [n for n in passed if out["layer2"][f"{n}@{a:.0f}"]["pass"]]
    print(f"account {a:,.0f}: n =", max(ok) if ok else "none - not executable at this size")
if not passed:
    print("layer 1: no n passes - spec v3 cannot be built")
json.dump({k: {str(a): b for a, b in v.items()} for k, v in out.items()}, open(f"{DS}/campaign3/grid_v3.json", "w"), indent=1)
