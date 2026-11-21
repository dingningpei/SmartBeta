"""L-017 (earnings news), after the definition was committed (6ef0959): build m_v1_3 (m_v1_2 + the TTM value one
quarter earlier for net income and revenue), check the quarter change against the discrete three-month facts in the
raw companyfacts files, and print the inputs-only pre-check.  No return is read.
Check: for a fixed random sample of benchmark companies and every (field, period end) where the layer's rule gives a
quarter change, find the first-reported 3-month fact (84-98 days) of the same concept ending on that day and the one
ending a year earlier (+-15 days); compare their difference with TTM now - TTM one quarter earlier.
Run from main/:  .venv/bin/python -m scripts.l017_build_check"""
import gzip, json
from pathlib import Path
import numpy as np
import pandas as pd
from smart_beta import factors
from smart_beta.data import monthly
from smart_beta.data.sources.edgar_fields import FORMS, _git_head, _sha256
from smart_beta.factors import precheck as pc

DS = Path("../data_store")
OUT = DS / "monthly/m_v1_3"
EV = DS / "edgar_fundamentals/derived/fields_v1_1/events.parquet"
FACTS = DS / "edgar_fundamentals/raw/companyfacts"
SAMPLE, SEED = 300, 20261120


def discrete(cik: int) -> pd.DataFrame:
    p = FACTS / f"CIK{cik:010d}.json.gz"
    if not p.exists():
        return pd.DataFrame()
    gaap = json.load(gzip.open(p)).get("facts", {}).get("us-gaap", {})
    rows = [(c, x["start"], x["end"], float(x["val"]), x["filed"]) for c, node in gaap.items()
            for x in node.get("units", {}).get("USD", []) if x.get("form") in FORMS and x.get("start") and x.get("val") is not None]
    d = pd.DataFrame(rows, columns=["concept", "start", "end", "val", "filed"])
    for c in ("start", "end", "filed"):
        d[c] = pd.to_datetime(d[c])
    d = d[((d["end"] - d["start"]).dt.days + 1).between(84, 98)]
    return d.sort_values(["concept", "end", "filed"]).drop_duplicates(["concept", "end"], keep="first")


if __name__ == "__main__":
    ev = pd.read_parquet(EV, columns=["key", "cik", "field", "available", "value", "period_end", "concept"])
    if not (OUT / "monthly.parquet").exists():
        m = monthly.quarter_lags(pd.read_parquet(DS / "monthly/m_v1_2/monthly.parquet"), ev)
        OUT.mkdir(parents=True)
        m.to_parquet(OUT / "monthly.parquet", index=False)
        (OUT / "manifest.json").write_text(json.dumps({
            "from": "m_v1_2 + data.monthly.quarter_lags (TTM value, period end and concept one quarter earlier for " + ", ".join(monthly.Q1_FIELDS) + ")",
            "m_v1_2_sha256": _sha256(DS / "monthly/m_v1_2/monthly.parquet"), "events_sha256": _sha256(EV),
            "git_head": _git_head(), "sha256": {"monthly": _sha256(OUT / "monthly.parquet")}}, indent=1))
    m = pd.read_parquet(OUT / "monthly.parquet").drop(columns=["ret", "ret_fwd"])
    ents = pd.read_parquet(DS / "edgar_fundamentals/derived/fields_v1_1/entities.parquet")
    u, bench = pc.bench_frame(m, ents)
    spec = factors.by_name()
    for n in ("earnings_news", "d_q_income", "d_q_revenue"):
        print(pc.precheck(spec[n], u, bench), flush=True)

    b = bench[["date", "key"]].merge(m, on=["date", "key"])
    ciks = np.random.default_rng(SEED).choice(np.sort(b["cik"].dropna().unique()), SAMPLE, replace=False)
    code = dict(zip(pd.factorize(ev["concept"])[0], ev["concept"]))            # the layer's integer concept codes
    for f in monthly.Q1_FIELDS:
        x = b[b["cik"].isin(ciks) & b[f"{f}_q1"].notna() & (b[f"{f}_cc"] == b[f"{f}_cc_q1"])
              & (b[f"{f}_pe"] - b[f"{f}_pe_q1"]).dt.days.between(76, 106)]
        x = x.drop_duplicates(["cik", f"{f}_pe"])[["cik", f"{f}_pe", f"{f}_cc", f, f"{f}_q1", "total_assets"]]
        got = []
        for cik, g in x.groupby("cik"):
            d = discrete(int(cik))
            if d.empty:
                continue
            for r in g.itertuples(index=False):
                dc = d[d["concept"] == code[int(r[2])]]
                now = dc[(dc["end"] - r[1]).dt.days.abs() <= 3]
                then = dc[((dc["end"] - (r[1] - pd.DateOffset(years=1))).dt.days).abs() <= 15]
                if len(now) and len(then):
                    got.append((r[3] - r[4], now["val"].iloc[0] - then.sort_values("end")["val"].iloc[-1], r[5]))
        g = pd.DataFrame(got, columns=["layer", "raw", "ta"])
        err = (g["layer"] - g["raw"]).abs() / g["ta"]
        print(f"{f}: quarter changes in the sample {len(x)}, with both discrete facts {len(g)}; |difference| / total assets: "
              f"exact (<1e-6) {float((err < 1e-6).mean()):.3f}, under 0.1% {float((err < 1e-3).mean()):.3f}, under 1% {float((err < 1e-2).mean()):.3f}, "
              f"rank correlation {g['layer'].corr(g['raw'], method='spearman'):.4f}", flush=True)
