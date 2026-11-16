"""Crowding instrument, run 2 of 2 (2026-11-16).  Written after run 1 failed stage 1 and before any
price is read again.  If stage 1 fails again, the daily-price instrument is recorded as not buildable.

What changed from run 1 (scripts/crowding_run.py), and why (all visible in run 1's construction):
* Statistic: the share of the *excess over the placebo* that is over by entry.  Per event, z = a /
  (1.4826 x MAD of a over [-120, -21]) clipped at +-10, the event's own level lvl = mean z^2 over
  [-25, -6]; early = sum (z^2 - lvl) over [-5, E], late = sum (z^2 - lvl) over [E+1, 20] (a volatile
  spell covering the whole window adds nothing; reaction earlier than -5 is treated as level).  Type level: X_e = mean early - placebo mean early, X_l likewise, reaction X = X_e +
  X_l, share A = X_e / X (measure.profile2 / summarize2 / verdict2).  Run 1's A used sigma from a
  baseline that spanned the previous release and went above 1; a share of the raw window (an
  intermediate draft) measured size as much as timing.  Synthetic checks before any price
  (tests/data/test_crowding.py): a small fully absorbed jump reads 拥挤 (A 0.92), a control-sized
  jump 拥挤 (A 1.00), a drift after entry 未见拥挤 (A 0.01), no event 无法判断, a volatile spell over the
  whole window 无法判断 (not 未见拥挤).
* Cleaning: candidate types drop an event when the issuer has another 8-K (not the event itself),
  10-Q or 10-K accepted within sessions [-5, +20] (strict: errs toward 拥挤 / 不确定, not 未见拥挤);
  the 8-K 2.02 control allows a 10-Q / 10-K after day 0 (the 10-Q follows the release; run 1's rule
  removed 96% of the control).  One event per issuer per type per window: within a type, an event
  is kept only if the issuer's previous kept event of that type is more than 45 sessions earlier
  (overlapping Form 144s otherwise count as separate events).  The cap of 20,000 per type now
  applies after cleaning; the count before the cap is reported.
* Placebo: per cleaned control event, the same stock at day 0 + an offset drawn from +-30..120
  sessions (dates follow the control's), in a month the issuer is in the universe, with no material
  filing (8-K, 10-Q, 10-K, DEF 14A, DEFM14A, 424B*, S-1, SC TO-*, 13D) by the issuer within [-25, +25]
  sessions; up to 20 draws per event.  Insider forms (3/4/5/144) are not material for this filter.
* Price panel cached to ../data_store/crowding/panel.npz; ``--counts`` builds it and prints survival
  counts only (no statistic).
Unchanged: event types, universe, day 0, entry E = day 0 + 1 (E = 0 reported), market return,
recent window 2024-08 .. 2026-07, bootstrap by day-0 date (control and placebo resampled independently).

Stage 1 (full sample and recent window), pass only if all hold:
  (a) sizes: control and placebo n >= 5,000 in the full sample, >= 1,000 in the recent window;
  (b) placebo range check: its level-adjusted per-day mean over [-5, E] and over [E+1, 20] both within +-0.10;
  (c) control reacts: X_lo > 0;
  (d) control absorbed: 0.6 <= A <= 1.1 (owner-set, set after seeing run 1's control numbers; above
      1.1 the post-entry window is quieter than the placebo, i.e. the instrument misbehaves).
Stage 2 (only if stage 1 passes), verdict on the recent window, line 0.5 (owner-set):
  样本不足 n < 100; 无法判断 X_lo <= 0; 拥挤 A_lo >= 0.5; 未见拥挤 A_hi < 0.5; else 不确定.
Reported, not judged: survival per type, full-sample values, E = 0, A by year.  Volume is not computed.
Placebo coverage: in the counting pass it placed 9,441 of 20,000 control events (47%), skewed to
issuers with few filings; stated, not fixed.
Not blind: run 1's control / placebo outputs (incl. volume, which separated them) were seen; candidate
types were never read (run 1 had no stage 2).  The price sample was read by earlier campaigns.
Output: ../data_store/crowding/run2/{counts,stage1,stage2}.json.

Run from main/:  .venv/bin/python -m scripts.crowding_run2 --counts | (no flag: stage 1) | --stage2"""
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
OUT = DS / "crowding/run2"
PANEL = DS / "crowding/panel.npz"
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
    e_all = ev.load(DS / "edgar_fundamentals/raw/submissions")
    e = e_all[(e_all["filed"] >= "2016-02-01") & (e_all["filed"] <= "2026-07-31")]
    m = pd.read_parquet(DS / "monthly/m_v1_1/monthly.parquet", columns=["date", "key", "cik", "universe", "rank", "company_mcap"])
    u = m[m["universe"] & m["cik"].notna()].sort_values("company_mcap", ascending=False).drop_duplicates(["date", "cik"])
    u = u.assign(cik=u["cik"].astype(int), mon=u["date"].dt.to_period("M") + 1)[["cik", "mon", "key"]]
    e["mon"] = e["filed"].dt.to_period("M")
    x = e.merge(u, on=["cik", "mon"])
    if PANEL.exists():
        z = np.load(PANEL, allow_pickle=True)
        abn, sessions, kidx = z["abn"], pd.DatetimeIndex(z["sessions"]), {k: j for j, k in enumerate(z["keys"])}
    else:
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
        np.savez(PANEL, abn=abn, sessions=sessions.to_numpy(), keys=np.array(list(px), dtype=object))
    x["day0"] = ev.first_session(x["accepted_utc"], sessions)
    x = x.dropna(subset=["day0"])
    x["t"] = sessions.get_indexer(x["day0"])
    x = x[x["key"].isin(kidx)]
    x["j"] = x["key"].map(kidx)
    allf = e_all[e_all["cik"].isin(set(u["cik"])) & e_all["accepted_utc"].notna()].copy()     # the whole archive
    allf["t"] = sessions.get_indexer(ev.first_session(allf["accepted_utc"], sessions))
    allf = allf[allf["t"] >= 0]
    MATERIAL = ("8-K", "10-Q", "10-K", "DEF 14A", "DEFM14A", "S-1", "SC TO-T", "SC TO-I", "SC 13D", "SCHEDULE 13D")
    mat = allf[allf["form"].isin(MATERIAL) | allf["form"].str.startswith("424B")]
    by = lambda d: {c: (g["t"].to_numpy(), g["accession"].to_numpy()) for c, g in d.groupby("cik")}
    t8, tq, tm = by(allf[allf["form"] == "8-K"]), by(allf[allf["form"].isin(("10-K", "10-Q"))]), by(mat)
    none = (np.array([]), np.array([]))

    def clean(df, control):
        keep = []
        for c, t, a in zip(df["cik"], df["t"], df["accession"]):
            x8, a8 = t8.get(c, none)
            xq, aq = tq.get(c, none)
            bad = ((x8 >= t - 5) & (x8 <= t + 20) & (a8 != a)).any()
            bad |= ((xq >= t - 5) & (xq <= (t - 1 if control else t + 20)) & (aq != a)).any()
            keep.append(not bad)
        return df[np.array(keep, bool)]

    x["types"] = [typ(f, i) for f, i in zip(x["form"], x["items"])]
    y = x.explode("types").dropna(subset=["types"])
    y = y[(y["types"] != "144") | (y["filed"] >= "2023-05-01")]
    rng = np.random.default_rng(SEED)
    samples, survival = {}, {}
    for t in TYPES:
        g = y[y["types"] == t]
        g = g.iloc[rng.permutation(len(g))]
        cg = clean(g, t == "8-K 2.02").sort_values(["cik", "t"])
        last, keep = {}, []
        for c, tt in zip(cg["cik"], cg["t"]):
            keep.append(tt - last.get(c, -10**9) > 45)
            if keep[-1]:
                last[c] = tt
        cg = cg[np.array(keep, bool)]
        before_cap = len(cg)
        cg = cg.iloc[rng.permutation(len(cg))[:CAP]]
        rec = lambda d: int(((d["day0"] >= RECENT[0]) & (d["day0"] <= RECENT[1])).sum())
        survival[t] = {"events": int(len(g)), "events_recent": rec(g), "kept_before_cap": int(before_cap), "kept": int(len(cg)), "kept_recent": rec(cg)}
        samples[t] = cg
    pc = samples["8-K 2.02"]
    months = u.groupby("cik")["mon"].apply(set).to_dict()
    smon_all = sessions.to_period("M")
    plac, tries = [], 0
    for c, j, t0 in zip(pc["cik"], pc["j"], pc["t"]):
        arr = tm.get(c, none)[0]
        ok_m = months.get(c, set())
        for _ in range(20):
            tries += 1
            off = int(rng.integers(30, 121)) * (1 if rng.random() < 0.5 else -1)
            t = t0 + off
            if 130 <= t < len(sessions) - 25 and smon_all[t] in ok_m and not ((arr >= t - 25) & (arr <= t + 25)).any():
                plac.append((t, j, sessions[t]))
                break
    samples["placebo"] = pd.DataFrame(plac, columns=["t", "j", "day0"])
    survival["placebo"] = {"control_events": int(len(pc)), "placed": len(plac), "draws": tries,
                           "placed_recent": int(((samples["placebo"]["day0"] >= RECENT[0]) & (samples["placebo"]["day0"] <= RECENT[1])).sum())}
    print("survival", json.dumps(survival, indent=1), flush=True)
    if "--counts" in sys.argv:
        (OUT / "counts.json").write_text(json.dumps(survival, indent=1))
        return 0
    pl_full = {e: measure.profile2(abn, samples["placebo"][["t", "j"]].to_numpy(), e) for e in (1, 0)}

    def block(name, df):
        res = {}
        P = samples["placebo"]
        for label, lo, hi in (("full", "2016-02-01", "2026-07-31"), ("recent", *RECENT)):
            w = df[(df["day0"] >= lo) & (df["day0"] <= hi)]
            pm = ((P["day0"] >= lo) & (P["day0"] <= hi)).to_numpy()
            for entry in (1, 0):
                pr = measure.profile2(abn, w[["t", "j"]].to_numpy(), entry)
                pp = {k: v[pm] for k, v in pl_full[entry].items()}
                res[f"{label}_E{entry}"] = measure.summarize2(pr, w["day0"].to_numpy(), pp, P["day0"].to_numpy()[pm])
        pr = measure.profile2(abn, df[["t", "j"]].to_numpy(), 1)
        yr, pyr = pd.DatetimeIndex(df["day0"].to_numpy()).year, pd.DatetimeIndex(P["day0"].to_numpy()).year
        res["A_by_year_E1"] = {}
        for k in sorted(set(yr)):
            i1, i0 = np.where(yr == k)[0], np.where(pyr == k)[0]
            if len(i1) >= 30 and len(i0) >= 30:
                s_ = measure.summarize2({a: b[i1] for a, b in pr.items()}, df["day0"].to_numpy()[i1], {a: b[i0] for a, b in pl_full[1].items()}, P["day0"].to_numpy()[i0], reps=0)
                res["A_by_year_E1"][int(k)] = s_["A"]
        print(name, {k: {a: round(b, 3) if isinstance(b, float) else b for a, b in v.items()} for k, v in res.items() if k.endswith("E1")}, flush=True)
        return res

    s1 = {"8-K 2.02": block("8-K 2.02", pc), "survival": survival}
    P = samples["placebo"]
    checks = {}
    for w, need, lo, hi in (("full", 5000, "2016-02-01", "2026-07-31"), ("recent", 1000, *RECENT)):
        c = s1["8-K 2.02"][f"{w}_E1"]
        pm = ((P["day0"] >= lo) & (P["day0"] <= hi)).to_numpy()
        pe, pl_ = pl_full[1]["early"][pm], pl_full[1]["late"][pm]
        ok = np.isfinite(pe) & np.isfinite(pl_)
        e_day, l_day = pe[ok].mean() / 7, pl_[ok].mean() / 19          # level-adjusted: about 0 when the placebo is clean
        s1[f"placebo_{w}"] = {"n": int(ok.sum()), "early_per_day": float(e_day), "late_per_day": float(l_day)}
        checks[w] = {"a_sizes": bool(c["n"] >= need and ok.sum() >= need), "b_placebo_flat": bool(abs(e_day) <= 0.10 and abs(l_day) <= 0.10),
                     "c_control_reacts": bool(c["X_lo"] > 0), "d_control_absorbed": bool(0.6 <= c["A"] <= 1.1)}
    s1["checks"] = checks
    s1["pass"] = bool(all(all(v.values()) for v in checks.values()))
    (OUT / "stage1.json").write_text(json.dumps(s1, indent=1, default=str))
    print("STAGE 1", checks, "PASS", s1["pass"], flush=True)
    if "--stage2" not in sys.argv:
        return 0
    if not s1["pass"]:
        print("stage 1 failed: no stage-2 verdicts")
        return 0
    s2 = {}
    for t in TYPES[1:]:
        r = block(t, samples[t])
        r["verdict_recent_E1"] = measure.verdict2(r["recent_E1"])
        s2[t] = r
        print("  verdict", t, r["verdict_recent_E1"], flush=True)
    (OUT / "stage2.json").write_text(json.dumps(s2, indent=1, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
