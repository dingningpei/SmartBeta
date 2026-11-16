"""Crowding instrument, first run (2026-11-16).  Everything below is written before any price is read.

Question: for a type of public document, how much of the market's (unsigned) reaction is already over
by the session we could first trade?  A false "not crowded" lets a late idea through, so the verdicts
are asymmetric and "未见拥挤" means only "no evidence of crowding".

Events: archived EDGAR submissions (smart_beta.crowding.events), filed 2016-02 .. 2026-07, issuer in
the monthly-layer universe at the month-end before filing (cik -> its largest key that month).
* types: 8-K 2.02 (positive control), 8-K 3.01, 1.01, 2.03, 3.02, DEFM14A, NT 10-K, 424B5,
  13D (SC 13D or SCHEDULE 13D), 144 (filed 2023-05 or later only: electronic filing).
* an 8-K of a candidate type that also carries 2.02 is dropped; any event whose issuer has another
  8-K / 10-Q / 10-K accepted within sessions [-5, +20] of its day 0 is dropped (clean events).
* at most 20,000 events per type (random, seed 0).
* placebo: per sampled 2.02 event, one session of the same stock drawn at random (seed 0) with no
  8-K / 10-Q / 10-K of the issuer within [-25, +25] sessions.
Day 0: first session whose 16:00 New York close is after the EDGAR acceptance time (UTC in the
archive, confirmed against one filing header).  Entry E = day 0 + 1 session (primary: a daily run and
hand-entered orders); E = day 0 is also reported.
Prices: Tiingo daily adjClose / adjVolume on disk (to 2026-08-31).  Market return: benchmark
(top-1000 by company_mcap at the previous month-end) cap-weighted daily return.
Measures: smart_beta.crowding.measure (P, Q, L; R; A; bootstrap by day-0 date, 1,000 reps, seed 0).

Stage 1, calibration (full sample and the recent window 2024-08 .. 2026-07), pass only if all hold:
  (a) placebo: 0 inside the 95% interval of R;
  (b) 8-K 2.02: R's lower bound above the placebo's upper bound;
  (c) 8-K 2.02: A >= 0.6 (owner-set: earnings releases are absorbed by the entry session).
  If stage 1 fails, nothing in stage 2 is run or reported as a verdict; no tuning.
Stage 2, candidate types, verdict on the recent window 2024-08 .. 2026-07 (A_c = the control's A
in the same window; line 0.5 x A_c is owner-set):
  样本不足 n < 100; 无法判断（无反应） R_lo <= placebo R_hi; 拥挤 A_lo >= 0.5 A_c;
  未见拥挤 A_hi < 0.5 A_c; otherwise 不确定.  Full-sample values, A by year and the pre-acceptance
  share are reported, not judged.  Volume profiles are reported, not judged.
Not blind: this price sample has been read by every earlier campaign (signed returns); unsigned
reaction profiles are a different readout.  13D is listed under the subject's submissions as
archived (not checked).  October 2026 events need a new price fetch and are not measured here.
Output: ../data_store/crowding/run1/{stage1,stage2}.json.

Run from main/:  .venv/bin/python -m scripts.crowding_run [--stage2]"""
import json, sys
from multiprocessing import get_context
from pathlib import Path
import gzip
import numpy as np, pandas as pd
from smart_beta.crowding import events as ev, measure
from smart_beta.portfolio import construct

DS = Path("../data_store")
PRICES = DS / "discovery_dataset_v1/raw/b-c21b48190918f21f"
ASSIGN = DS / "discovery_dataset_v1/derived/identity/i-a21f1e46621dee94/identity_assignment.parquet"
OUT = DS / "crowding/run1"
TYPES = ("8-K 2.02", "8-K 3.01", "8-K 1.01", "8-K 2.03", "8-K 3.02", "DEFM14A", "NT 10-K", "424B5", "13D", "144")
RECENT = ("2024-08-01", "2026-07-31")
CAP, SEED = 20000, 0
OTHER = {"8-K", "10-Q", "10-K"}


def load_px(job):
    key, path = job
    if not Path(path).exists():
        return key, None
    df = pd.DataFrame(json.load(gzip.open(path)), columns=["date", "adjClose", "adjVolume"])
    df["date"] = pd.to_datetime(df["date"].str[:10])
    return key, df.set_index("date")


def typ(form, items):
    if form == "8-K":
        its = set(str(items).split(","))
        return [f"8-K {i}" for i in ("2.02", "3.01", "1.01", "2.03", "3.02") if i in its and (i == "2.02" or "2.02" not in its)]
    if form in ("SC 13D", "SCHEDULE 13D"):
        return ["13D"]
    return [form] if form in ("DEFM14A", "NT 10-K", "424B5", "144") else []


def main() -> int:
    stage2 = "--stage2" in sys.argv
    OUT.mkdir(parents=True, exist_ok=True)
    e = ev.load(DS / "edgar_fundamentals/raw/submissions")
    e = e[(e["filed"] >= "2016-02-01") & (e["filed"] <= "2026-07-31")]
    m = pd.read_parquet(DS / "monthly/m_v1_1/monthly.parquet", columns=["date", "key", "cik", "universe", "rank", "company_mcap"])
    u = m[m["universe"] & m["cik"].notna()].sort_values("company_mcap", ascending=False).drop_duplicates(["date", "cik"])
    u = u.assign(cik=u["cik"].astype(int), mon=u["date"].dt.to_period("M") + 1)[["cik", "mon", "key"]]
    e["mon"] = e["filed"].dt.to_period("M")
    x = e.merge(u, on=["cik", "mon"])
    keys = sorted(set(x["key"]) | set(construct.benchmark(m)["key"]))
    tick = pd.read_parquet(ASSIGN).drop_duplicates("security_key").set_index("security_key")["ticker"]
    with get_context("spawn").Pool(8) as pool:
        px = dict(pool.map(load_px, [(k, PRICES / f"{tick.get(k)}.json.gz") for k in keys], chunksize=32))
    px = {k: v for k, v in px.items() if v is not None}
    sessions = pd.DatetimeIndex(sorted(set().union(*(set(v.index) for v in px.values()))))
    kidx = {k: j for j, k in enumerate(px)}
    close = np.full((len(sessions), len(px)), np.nan)
    vol = np.full_like(close, np.nan)
    for k, v in px.items():
        r = sessions.get_indexer(v.index)
        close[r, kidx[k]] = pd.to_numeric(v["adjClose"], errors="coerce").where(lambda s: s > 0).to_numpy()
        vol[r, kidx[k]] = np.log(pd.to_numeric(v["adjVolume"], errors="coerce").where(lambda s: s > 0)).to_numpy()
    ret = np.vstack([np.full((1, len(px)), np.nan), close[1:] / close[:-1] - 1])
    b = construct.benchmark(m)
    mkt = np.full(len(sessions), np.nan)
    smon = sessions.to_period("M")
    for d, g in b.groupby("date"):
        rows = np.where(smon == d.to_period("M") + 1)[0]
        cols = [kidx[k] for k in g["key"] if k in kidx]
        w = g.set_index("key")["w"].reindex([k for k in g["key"] if k in kidx]).to_numpy()
        rr = ret[np.ix_(rows, cols)]
        ok = np.isfinite(rr)
        mkt[rows] = np.nansum(rr * w, axis=1) / (ok * w).sum(axis=1)
    abn = ret - mkt[:, None]
    x["day0"] = ev.first_session(x["accepted_utc"], sessions)
    x = x.dropna(subset=["day0"])
    x["t"] = sessions.get_indexer(x["day0"])
    x = x[x["key"].isin(kidx)]
    x["j"] = x["key"].map(kidx)
    other = x[x["form"].isin(OTHER)]
    ot = {c: g["t"].to_numpy() for c, g in other.groupby("cik")}
    oa = {c: g["accession"].to_numpy() for c, g in other.groupby("cik")}

    def clean(df, lo, hi):
        """Drop events with another 8-K / 10-Q / 10-K of the issuer (not the event itself) in [lo, hi]."""
        keep = []
        for c, t, a in zip(df["cik"], df["t"], df["accession"]):
            arr, acc = ot.get(c, np.array([])), oa.get(c, np.array([]))
            keep.append(not ((arr >= t + lo) & (arr <= t + hi) & (acc != a)).any())
        return df[np.array(keep, bool)]

    x["types"] = [typ(f, i) for f, i in zip(x["form"], x["items"])]
    y = x.explode("types").dropna(subset=["types"])
    y = y[(y["types"] != "144") | (y["filed"] >= "2023-05-01")]
    rng = np.random.default_rng(SEED)
    samples = {}
    for t in TYPES:
        g = y[y["types"] == t]
        g = g.iloc[rng.permutation(len(g))[:CAP * 2]]
        g = clean(g, -5, 20).iloc[:CAP]
        samples[t] = g
    pc = samples["8-K 2.02"]
    plac = []
    for c, j in zip(pc["cik"], pc["j"]):
        arr = ot.get(c, np.array([]))
        for _ in range(20):
            t = int(rng.integers(130, len(sessions) - 25))
            if not ((arr >= t - 25) & (arr <= t + 25)).any():
                plac.append((t, j, sessions[t]))
                break
    samples["placebo"] = pd.DataFrame(plac, columns=["t", "j", "day0"])

    def run(df, entry):
        d0 = df[["t", "j"]].to_numpy()
        pr = measure.profile(abn, vol, d0, entry)
        return pr, df["day0"].to_numpy()

    def block(name, df):
        res = {}
        for label, lo, hi in (("full", "2016-02-01", "2026-07-31"), ("recent", *RECENT)):
            w = df[(df["day0"] >= lo) & (df["day0"] <= hi)]
            for entry in (1, 0):
                pr, dates = run(w, entry)
                s = measure.summarize(pr["P"], pr["Q"], pr["L"], dates)
                s["volume"] = {k: float(np.nanmean(pr[k])) for k in ("vP", "vQ", "vL")}
                res[f"{label}_E{entry}"] = s
        pr, dates = run(df, 1)
        yr = pd.Series(pd.DatetimeIndex(dates).year)
        res["A_by_year_E1"] = {int(k): (float((pr["P"][i].sum() + pr["Q"][i].sum()) / (pr["P"][i].sum() + pr["Q"][i].sum() + pr["L"][i].sum())) if len(i) >= 30 else None)
                                for k, i in yr.groupby(yr).indices.items() for i in [i[np.isfinite(pr["P"][i] + pr["Q"][i] + pr["L"][i])]]}
        print(name, {k: (v if not isinstance(v, dict) else {a: (round(b, 3) if isinstance(b, float) else b) for a, b in v.items()}) for k, v in res.items() if k.endswith("E1")}, flush=True)
        return res

    s1 = {"placebo": block("placebo", samples["placebo"]), "8-K 2.02": block("8-K 2.02", pc)}
    checks = {}
    for w in ("full", "recent"):
        p, c = s1["placebo"][f"{w}_E1"], s1["8-K 2.02"][f"{w}_E1"]
        checks[w] = {"a_placebo_zero": bool(p["R_lo"] <= 0 <= p["R_hi"]), "b_control_reacts": bool(c["R_lo"] > p["R_hi"]), "c_control_absorbed": bool(c["A"] >= 0.6)}
    s1["checks"] = checks
    s1["pass"] = bool(all(all(v.values()) for v in checks.values()))
    s1["counts_after_cleaning"] = {t: int(len(v)) for t, v in samples.items()}
    (OUT / "stage1.json").write_text(json.dumps(s1, indent=1, default=str))
    print("STAGE 1", checks, "PASS", s1["pass"], flush=True)
    if not stage2:
        return 0
    if not s1["pass"]:
        print("stage 1 failed: no stage-2 verdicts")
        return 0
    s2 = {}
    a_c = s1["8-K 2.02"]["recent_E1"]["A"]
    for t in TYPES[1:]:
        r = block(t, samples[t])
        r["verdict_recent_E1"] = measure.verdict(r["recent_E1"], s1["placebo"]["recent_E1"], a_c)
        s2[t] = r
        print("  verdict", t, r["verdict_recent_E1"], flush=True)
    (OUT / "stage2.json").write_text(json.dumps(s2, indent=1, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
