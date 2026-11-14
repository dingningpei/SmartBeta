import glob, gzip, json, sys, os
import numpy as np, pandas as pd
from multiprocessing import get_context
DS = "../data_store"
DATES = ["2016-12-30", "2019-12-31", "2022-12-30", "2025-12-31"]

def dv(path):
    try:
        with gzip.open(path, "rt") as f:
            df = pd.DataFrame(json.load(f), columns=["date", "close", "volume"])
    except Exception:
        return None
    if df.empty: return None
    df["date"] = pd.to_datetime(df["date"].str[:10])
    df["dv"] = pd.to_numeric(df["close"], errors="coerce") * pd.to_numeric(df["volume"], errors="coerce")
    out = {}
    for d in DATES:
        w = df[(df.date <= d)].tail(63)
        if len(w) >= 40 and (pd.Timestamp(d) - w.date.iloc[-1]).days <= 5:
            out[d] = float(w.dv.median())
    return os.path.basename(path)[:-8], out

if __name__ == "__main__":
    files = sorted(glob.glob(f"{DS}/discovery_dataset_v1/raw/b-c21b48190918f21f/*.json.gz"))
    with get_context("spawn").Pool(8) as p:
        res = [r for r in p.map(dv, files, chunksize=64) if r]
    t = pd.DataFrame({k: v for k, v in res}).T
    m = pd.read_parquet(f"{DS}/monthly/m_v1/monthly.parquet")
    asg = pd.read_parquet(sorted(glob.glob(f"{DS}/discovery_dataset_v1/derived/identity/i-*/identity_assignment.parquet"))[-1])
    m["ticker"] = m["key"].map(dict(zip(asg["security_key"], asg["ticker"])))
    e = pd.read_parquet(f"{DS}/edgar_fundamentals/derived/eligibility_v1_1/eligibility.parquet")
    e["ticker"] = e["key"].map(dict(zip(asg["security_key"], asg["ticker"])))
    idm = pd.read_parquet(f"{DS}/edgar_fundamentals/derived/identity_v2/identity_map.parquet")
    idm["ticker"] = idm["security_key"].map(dict(zip(asg["security_key"], asg["ticker"])))
    for d in DATES:
        top = t[d].dropna().sort_values(ascending=False).head(300)
        dd = m[m.date <= d].date.max()
        inb = set(m[(m.date == dd) & m.universe & (m["rank"] <= 1000)].ticker)
        ee = e[e.date == dd]
        common_any = set(ee[ee.common].ticker); alle = set(ee.ticker)
        miss = [x for x in top.index if x not in inb]
        other_class = [x for x in miss if x in common_any]          # in eligibility as common but not primary (second share class)
        nonrow = [x for x in miss if x not in alle]
        print(d, "top-300 by dollar volume: missing from benchmark", len(miss), "| other share class of an included company", len(other_class),
              "| no eligibility row at all", len(nonrow))
        st = idm.set_index("ticker")["status"]
        by = pd.Series([st.get(x, "NOT_IN_IDENTITY") if not isinstance(st.get(x, "NOT_IN_IDENTITY"), pd.Series) else st.get(x).iloc[-1] for x in nonrow]).value_counts().to_dict()
        print("   no row, by identity_v2 status:", by)
        print("   MAPPED but no market cap at this date:", " ".join(x for x in nonrow if (st.get(x) if not isinstance(st.get(x), pd.Series) else st.get(x).iloc[-1]) == "MAPPED"))
        print("   no row:", " ".join(nonrow[:60]))
        print("   row but not common/primary:", " ".join(x for x in miss if x in alle and x not in common_any))
