"""Campaign 3: choose the coverage c of spec v2.2 on implementation metrics only (campaigns/3.md §6).
Never computes, prints or stores a mean active return or an information ratio.
Run from main/:  .venv/bin/python -m scripts.campaign3_grid_v22"""
import json
import numpy as np, pandas as pd
from smart_beta.data.qc import read_french
from smart_beta.portfolio import backtest as bt, composite as comp, construct
from smart_beta.portfolio.specs import MONTH_BANDS

DS, K, FLOOR = "../data_store", 0.6, 2e-4
m = pd.read_parquet(f"{DS}/monthly/m_v1_1/monthly.parquet")
ents = pd.read_parquet(f"{DS}/edgar_fundamentals/derived/fields_v1_1/entities.parquet")
rf = read_french(f"{DS}/reference_french_2026-10-27/F-F_Research_Data_5_Factors_2x3.csv")["RF"]
ms = bt.sample(m)
score = comp.composite(comp.spec_ranks(ms, "v1.1+L-011"), fill=0.5)
sec_map = construct.sic2(ents.set_index("cik")["sic"])
ref = pd.read_parquet(f"{DS}/campaign3/portfolio_spec_v2_1/series.parquet")
c0 = json.load(open(f"{DS}/campaign3/grid.json"))["0.0"]["cost_drag_ann"]
bench = construct.benchmark(ms).merge(ms[["date", "key", "cik", "rank", "beta252"]], on=["date", "key"])
bench["sic2"] = bench["cik"].map(sec_map).fillna("unknown")
bench["bucket"] = pd.cut(bench["rank"], [0, 10, 50, 200, 500, 1000], labels=False)
rows = {}
for c in (0.5, 0.4, 0.3, 0.2):
    s, w = bt.run(m, None, targets=construct.tilt_targets(ms, score, sec_map, K, coverage=c, floor=FLOOR))
    r = bt.implementation(s, w, m, ents, rf)
    x = bench.merge(w.rename(columns={"w": "wp"}), on=["date", "key"], how="left").fillna({"wp": 0.0})
    x["act"] = x["wp"] - x["w"]
    g = x.groupby("date")
    monthly = pd.DataFrame({"beta": g.apply(lambda d: abs((d.act * d.beta252.fillna(1.0)).sum()), include_groups=False),
                            "sic2": x.groupby(["date", "sic2"])["act"].sum().abs().groupby("date").max(),
                            "bucket": x.groupby(["date", "bucket"])["act"].sum().abs().groupby("date").max(),
                            "single": g["act"].apply(lambda a: a.abs().max()), "names": g["wp"].apply(lambda v: int((v > 0).sum())),
                            "min_w": g["wp"].apply(lambda v: v[v > 0].min())})
    held = {d: set(v.index[v > 0]) for d, v in x.set_index("key").groupby("date")["wp"]}
    ds = sorted(held)
    churn = float(np.mean([len(held[b] - held[a]) / len(held[b]) for a, b in zip(ds[:-1], ds[1:])]))
    in_bands = bool((monthly.beta <= MONTH_BANDS["active_beta_abs"]).all() and (monthly.sic2 <= MONTH_BANDS["sic2_worst_abs_active"]).all()
                    and (monthly.bucket <= MONTH_BANDS["size_bucket_worst_abs_active"]).all() and (monthly.single <= MONTH_BANDS["single_name_max_abs_active"]).all())
    r |= {"names_max": int(monthly.names.max()), "names_min": int(monthly.names.min()), "min_position_median": float(monthly.min_w.median()),
          "monthly_worst": {k: float(monthly[k].max()) for k in ("beta", "sic2", "bucket", "single")}, "months_in_bands": in_bands,
          "deviation_from_v2_1_ann": float((s["active"] - ref["active"]).std() * np.sqrt(12)), "membership_churn_monthly": churn}
    r["executable"] = bool(r["names_max"] <= 300 and r["min_position_median"] >= 2e-4)
    r["pass"] = bool(r["executable"] and 0.97 <= r["beta_realized"] <= 1.03 and r["sic2_worst_mean_abs_active"] <= 0.005 and in_bands
                     and r["turnover_one_way_ann"] <= 1.0 and r["cost_drag_ann"] - c0 <= 7.0e-4 and r["deviation_from_v2_1_ann"] <= 0.005)
    rows[c] = r
    print(f"c {c}: names {r['names_min']}-{r['names_max']}  min pos {r['min_position_median']*1e4:.2f}bp  beta {r['beta_realized']:.3f}  TE {r['tracking_error_ann']*100:.2f}%  "
          f"dev vs v2.1 {r['deviation_from_v2_1_ann']*100:.2f}%  sic2 mean-worst {r['sic2_worst_mean_abs_active']*100:.2f}pp  monthly worst beta {r['monthly_worst']['beta']:.4f} "
          f"sic2 {r['monthly_worst']['sic2']*100:.2f}pp bucket {r['monthly_worst']['bucket']*100:.2f}pp single {r['monthly_worst']['single']*100:.2f}pp  "
          f"turnover {r['turnover_one_way_ann']*100:.0f}%  cost +{(r['cost_drag_ann']-c0)*1e4:.1f}bp  churn {churn*100:.1f}%/mo  executable {r['executable']}  PASS {r['pass']}", flush=True)
ok = [c for c, r in rows.items() if r["pass"]]
print("chosen c:", max(ok) if ok else "none - this family cannot do it")
json.dump({str(k): v for k, v in rows.items()}, open(f"{DS}/campaign3/grid_v2_2.json", "w"), indent=1)
