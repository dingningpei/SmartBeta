"""Unified evaluation v1, supplement to the calibration (2026-11-20).  Changes no verdict.
(1) The two report-only items of the frozen text the cards lack: the IC of the raw (un-neutralised) rank
inside the benchmark, and the IC of the raw rank over the whole universe.  (2) A planted-signal check that
the code can pass a real-sized signal on the real panel: value = z-scored next-month return x b + noise,
with b chosen for a rank IC near 0.03; no card, not in the ledger.
Run from main/:  .venv/bin/python -m scripts.evaluate_supplement"""
import json
from pathlib import Path
import numpy as np, pandas as pd
from smart_beta import factors
from smart_beta.evaluate import unified as un
from smart_beta.evaluate.stats import mean_nw_t
from smart_beta.factors.compute import FUNCTIONS

DS = Path("../data_store")
m = pd.read_parquet(DS / "monthly/m_v1_1/monthly.parquet")
ents = pd.read_parquet(DS / "edgar_fundamentals/derived/fields_v1_1/entities.parquet")
prep = un.prepare(m, ents)
ms = prep["ms"]; u = ms[ms["universe"]]
idx = pd.MultiIndex.from_arrays([u["date"], u["key"]])
bench_idx = pd.MultiIndex.from_frame(prep["bench"][["date", "key"]])
one = {1: prep["fwd"][1]}
stat = lambda s: (lambda ic: (float(ic.mean()), float(mean_nw_t(ic.to_numpy(), un.LAGS)[1])))(un.ic_table(s.dropna(), one)[1].dropna())
out = {}
spec = factors.by_name()
for n in [s["name"] for s in factors.load("classic")] + ["margin_mix"]:
    v = (FUNCTIONS[spec[n]["fn"]](u) * spec[n]["direction"]).replace([np.inf, -np.inf], np.nan)
    v.index = idx
    rb, ru = stat(v.reindex(bench_idx)), stat(v)
    out[n] = {"raw_benchmark_ic": rb[0], "raw_benchmark_t": rb[1], "raw_universe_ic": ru[0], "raw_universe_t": ru[1]}
    print(f"{n:14s} raw in benchmark IC {rb[0]:+.4f} t {rb[1]:+.2f} | raw whole universe IC {ru[0]:+.4f} t {ru[1]:+.2f}", flush=True)
rng = np.random.default_rng(0)
r = u["ret_fwd"].to_numpy()
z = pd.Series(r, index=idx).groupby(level=0).transform(lambda x: (x - x.mean()) / x.std()).clip(-5, 5)
planted = (0.03 * z + rng.normal(size=len(z))).where(z.notna())
nr, cov, col = un.neutral_rank(planted, prep["bench"])
ic = un.ic_table(nr, one)[1].dropna()
out["_planted"] = {"target_ic": 0.03, "ic": float(ic.mean()), "nw_t": float(mean_nw_t(ic.to_numpy(), un.LAGS)[1]), "months": int(len(ic))}
print("planted signal (IC about 0.03):", out["_planted"])
(DS / "evaluation/v1/_supplement.json").write_text(json.dumps(out, indent=1))
