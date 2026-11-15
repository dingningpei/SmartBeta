"""Month-end unadjusted close for the benchmark keys (campaigns/3.md §8): the lot size of one real share.
Run from main/:  .venv/bin/python -m scripts.campaign3_raw_close"""
import gzip, json
from multiprocessing import get_context
from pathlib import Path
import pandas as pd
from smart_beta.portfolio import backtest as bt, construct

DS = "../data_store"
PRICES = f"{DS}/discovery_dataset_v1/raw/b-c21b48190918f21f"
ASSIGN = f"{DS}/discovery_dataset_v1/derived/identity/i-a21f1e46621dee94/identity_assignment.parquet"


def load(job):
    key, path, start, end = job
    if not Path(path).exists():
        return None
    with gzip.open(path, "rt") as f:
        df = pd.DataFrame(json.load(f), columns=["date", "adjClose", "close"])
    df["date"] = pd.to_datetime(df["date"].str[:10])
    df = df[(df["date"] >= start) & (df["date"] <= end) & (pd.to_numeric(df["adjClose"], errors="coerce") > 0)].sort_values("date")
    last = df.groupby(df["date"].dt.to_period("M"))["close"].last()
    return pd.DataFrame({"key": key, "month": last.index, "raw": pd.to_numeric(last, errors="coerce").to_numpy()})


if __name__ == "__main__":
    m = pd.read_parquet(f"{DS}/monthly/m_v1_1/monthly.parquet", columns=["date", "key", "px", "universe", "rank", "company_mcap"])
    ms = bt.sample(m)
    keys = sorted(construct.benchmark(ms)["key"].unique())
    asg = pd.read_parquet(ASSIGN)
    tick = dict(zip(asg["security_key"], asg["ticker"]))
    asg = asg.drop_duplicates("security_key").set_index("security_key")
    ts = lambda v, d: d if pd.isna(pd.to_datetime(v, errors="coerce")) else pd.to_datetime(v)
    span = {k: (ts(asg.at[k, "listed_start"], pd.Timestamp.min), ts(asg.at[k, "listed_end"], pd.Timestamp.max)) for k in keys}
    with get_context("spawn").Pool(8) as pool:
        parts = pool.map(load, [(k, f"{PRICES}/{tick.get(k)}.json.gz", *span[k]) for k in keys], chunksize=32)
    raw = pd.concat([p for p in parts if p is not None])
    x = ms[["date", "key", "px"]].assign(month=ms["date"].dt.to_period("M")).merge(raw, on=["key", "month"], how="inner")
    x[["date", "key", "raw"]].to_parquet(f"{DS}/campaign3/raw_close.parquet", index=False)
    b = construct.benchmark(ms).merge(x, on=["date", "key"], how="left")
    ratio = (b["raw"] / b["px"])
    print("benchmark rows", len(b), "missing raw", int(b["raw"].isna().sum()), "raw<px*0.999", int((ratio < 0.999).sum()),
          "ratio==1 share", round(float((ratio.sub(1).abs() < 1e-6).mean()), 3), "last-month ratio!=1", int((ratio[b.date == b.date.max()].sub(1).abs() > 1e-6).sum()))
