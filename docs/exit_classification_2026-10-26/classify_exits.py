"""Classify development-period exits by EDGAR filings (rules: RULES.md = v1, RULES_v2.md = v2; no network).

Inputs (all on disk):
  * Panel 5c68002534ad93df              data_store/panel/5c68002534ad93df  (last_session, universe, realized ret)
  * v1.3 identity map                   data_store/discovery_dataset_v1/derived/edgar-f0d0.../identity_map.parquet
  * cached EDGAR submissions (recent + paginated files, 2026-10-09 snapshot)
                                        data_store/discovery_dataset_v1/raw/edgar-f0d0.../submissions/
Only filings with filingDate <= 2023-06-30 are read.

Usage (from main/): .venv/bin/python -I docs/exit_classification_2026-10-26/classify_exits.py <out_dir> [v1|v2]
"""

import json
import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

MAIN = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(MAIN))
from smart_beta.backtest.sort import DISTRESS_WINDOW, distress_terminal  # noqa: E402
from smart_beta.panel.panel import load_panel  # noqa: E402

DS = MAIN.parent / "data_store"
PANEL = DS / "panel" / "5c68002534ad93df"
EDGAR = "edgar-f0d0ee1b4f5875b1d8ad970e041ebe73d8278cc283477378af4bb1bf9fa04f54"
IDENTITY = DS / "discovery_dataset_v1" / "derived" / EDGAR / "identity_map.parquet"
SUBS = DS / "discovery_dataset_v1" / "raw" / EDGAR / "submissions"
CAP = "2023-06-30"
TAU = {"BANKRUPTCY": -0.55, "ACQUIRED": 0.0, "LISTING_FAILURE": -0.55, "CONTINUES": 0.0, "UNCLASSIFIED": -0.55,
       "FOREIGN_FILER": -0.55, "UNMAPPED": -0.55}
CLASSES = list(TAU)
SEED = 20261026


def filings(cik: int) -> tuple[str | None, pd.DataFrame]:
    """All filings of a CIK (recent + paginated), deduplicated, filingDate <= CAP."""
    path = SUBS / f"CIK{cik:010d}.json"
    if not path.exists():
        return None, pd.DataFrame(columns=["accessionNumber", "filingDate", "form", "items"])
    d = json.loads(path.read_text())
    cols = ["accessionNumber", "filingDate", "form", "items"]
    parts = [pd.DataFrame({c: d["filings"]["recent"][c] for c in cols})]
    for f in d["filings"].get("files", []):
        p = SUBS / "files" / f["name"]
        if not p.exists():
            raise FileNotFoundError(p)
        x = json.loads(p.read_text())
        parts.append(pd.DataFrame({c: x[c] for c in cols}))
    df = pd.concat(parts, ignore_index=True).drop_duplicates("accessionNumber")
    return d.get("name"), df[df["filingDate"] <= CAP].reset_index(drop=True)


def classify(status: str, df: pd.DataFrame, L: date, rules: str = "v1") -> tuple[str, dict]:
    if status == "FOREIGN_FILER":
        return "FOREIGN_FILER", {}
    if status != "MAPPED":
        return "UNMAPPED", {}
    fd = pd.to_datetime(df["filingDate"]).dt.date
    days = np.array([(x - L).days for x in fd]) if len(df) else np.array([], dtype=int)
    is25 = df["form"].isin(["25", "25-NSE"]).to_numpy()
    # v2 (R1): window lower bounds are relative to A = min(L, latest Form 25 in [L-200, L+45]); a <= 0 is A - L in days
    f25 = days[is25 & (days >= -200) & (days <= 45)]
    a = min(0, int(f25.max())) if rules == "v2" and f25.size else 0
    eightk = df["form"].isin(["8-K", "8-K/A"]).to_numpy()
    items = [set(s.split(",")) if isinstance(s, str) and s else set() for s in df["items"]]
    has = lambda it, lo, hi: bool(any(e and lo <= dd <= hi and it(s) for e, dd, s in zip(eightk, days, items)))  # noqa: E731
    flags = {
        "anchor_shift_days": a,
        "completion": has(lambda s: {"2.01", "3.01", "5.01"} <= s, a - 60, 45),
        "i103": has(lambda s: "1.03" in s, a - 365, 45),
        "acq": has(lambda s: "5.01" in s or {"2.01", "3.01"} <= s, a - 60, 45),
        "i301": has(lambda s: "3.01" in s, a - 365, 45),
        "form25": bool(((days >= -60) & (days <= 45) & is25).any()),
        "form15": bool(((days >= -60) & (days <= 45) & df["form"].str.startswith("15").to_numpy()).any()),
        "still_reporting": bool(((days > 45) & (days <= 365) & df["form"].isin(["10-K", "10-Q"]).to_numpy()).any()),
    }
    if rules == "v2" and flags["completion"]:
        return "ACQUIRED", flags
    if flags["i103"]:
        return "BANKRUPTCY", flags
    if flags["acq"]:
        return "ACQUIRED", flags
    if flags["i301"]:
        return "LISTING_FAILURE", flags
    if rules == "v2" and flags["still_reporting"]:
        return "CONTINUES", flags
    return "UNCLASSIFIED", flags


def main(out_dir: str, rules: str = "v1") -> int:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    p = load_panel(PANEL)
    ends = p.last_session < p.T
    fm, fw = p.formations("m"), p.formations("w")
    A_m = p.terminal_affected(fm, 21) & np.asarray(p.universe(1000, "m")) & ends[None, :]
    A_w = p.terminal_affected(fw, 63) & np.asarray(p.universe(1000, "w")) & ends[None, :]
    ever = np.asarray(p.universe(1000, "m")).any(0) & ends
    cols = np.nonzero(ever | A_m.any(0) | A_w.any(0))[0]

    ret = np.asarray(p.realized("ret"))
    distress = distress_terminal(p)
    ident = pd.read_parquet(IDENTITY).set_index("security_key")
    rows = []
    for j in cols:
        key = p.keys[j]
        e = int(p.last_session[j])
        L = p.date(e)
        status = str(ident.loc[key, "status"]) if key in ident.index else "NOT_IN_IDENTITY_MAP"
        cik = int(ident.loc[key, "cik"]) if status in ("MAPPED", "FOREIGN_FILER") else None
        name, df = filings(cik) if cik else (None, pd.DataFrame(columns=["accessionNumber", "filingDate", "form", "items"]))
        cls, flags = classify(status, df, L, rules)
        w = ret[max(e - DISTRESS_WINDOW, 0): e + 1, j]
        w = w[np.isfinite(w)]
        r20 = float(np.prod(1.0 + w) - 1.0) if w.size else np.nan
        last, prior = ret[max(e - 19, 0): e + 1, j], ret[max(e - 79, 0): max(e - 19, 0), j]
        last, prior = last[np.isfinite(last)], prior[np.isfinite(prior)]
        vr = float(np.std(last) / np.std(prior)) if last.size > 5 and prior.size > 20 and np.std(prior) > 0 else np.nan
        rows.append({
            "security_key": key, "cik": cik, "name": name, "status": status, "last_session": L,
            "truncated": (L + timedelta(days=45)).isoformat() > CAP, "cls": cls, "tau_C": TAU[cls],
            **{k: flags.get(k) for k in ("anchor_shift_days", "completion", "i103", "acq", "i301", "form25", "form15", "still_reporting")},
            "r20": r20, "vr": vr, "dealish": bool((vr < 0.5) or (r20 > 0.10)) if np.isfinite(vr) or np.isfinite(r20) else False,
            "tdd_distress": bool(distress[j]), "mf_m21": int(A_m[:, j].sum()), "mf_w63": int(A_w[:, j].sum()), "ever_top1000": bool(ever[j]),
        })
    X = pd.DataFrame(rows)
    X.to_csv(out / "exits.csv", index=False)

    def table(sub: pd.DataFrame, wcol: str) -> pd.DataFrame:
        s = sub[sub[wcol] > 0]
        g = s.groupby("cls")
        t = pd.DataFrame({
            "keys": g.size(), "member_formations": g[wcol].sum(),
            "r20_median": g["r20"].median(), "r20_p10": g["r20"].quantile(0.10),
            "dealish_keys": g["dealish"].sum(), "tdd_distress_keys": g["tdd_distress"].sum(),
        }).reindex(CLASSES).fillna(0)
        t["mf_share"] = t["member_formations"] / t["member_formations"].sum()
        return t

    summary = {"rules": rules, "cap": CAP, "n_rows": len(X)}
    for label, wcol in (("P-m21", "mf_m21"), ("P-w63", "mf_w63")):
        for scope, sub in (("campaign5_mapped", X[X["status"] == "MAPPED"]), ("all_top1000", X)):
            t = table(sub, wcol)
            s = sub[sub[wcol] > 0]
            mf = s[wcol].sum()
            summary[f"{label}/{scope}"] = {
                "table": t.round(4).reset_index().to_dict("records"),
                "keys": int(len(s)), "member_formations": int(mf),
                "tau_share_v25": 1.0,
                "tau_share_tdd": float(s.loc[s["tdd_distress"], wcol].sum() / mf),
                "tau_share_C": float(s.loc[s["tau_C"] != 0, wcol].sum() / mf),
                "G1_classified_share": float(s.loc[s["cls"].isin(["BANKRUPTCY", "ACQUIRED", "LISTING_FAILURE"]), wcol].sum() / mf),
                "G1_classified_share_incl_continues": float(s.loc[s["cls"].isin(["BANKRUPTCY", "ACQUIRED", "LISTING_FAILURE", "CONTINUES"]), wcol].sum() / mf),
                "r2_window_truncated_unclassified_keys": int(((s["cls"] == "UNCLASSIFIED") & (pd.to_datetime(s["last_session"]) > pd.Timestamp("2022-05-16"))).sum()),
                "G2_unclassified_dealish_share": float(s.loc[(s["cls"] == "UNCLASSIFIED") & s["dealish"], wcol].sum() / mf),
                "G3_acquired_r20_lt_-30_keys": s.loc[(s["cls"] == "ACQUIRED") & (s["r20"] < -0.30), "security_key"].tolist(),
                "G4_tdd_distress_acquired_keys": s.loc[s["tdd_distress"] & (s["cls"] == "ACQUIRED"), "security_key"].tolist(),
                "truncated_keys": int(s["truncated"].sum()),
            }
            print(f"\n== {label} / {scope}: {len(s)} keys, {mf} member-formations")
            print(t.round(3).to_string())
            print({k: v for k, v in summary[f"{label}/{scope}"].items() if k != "table"})
    U = X[(X["cls"] == "UNCLASSIFIED") & (X["mf_m21"] > 0)]
    sample = U.sample(n=min(15, len(U)), random_state=SEED)
    summary["unclassified_sample_P-m21"] = sample["security_key"].tolist()
    (out / "summary.json").write_text(json.dumps(summary, indent=1, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1], *(sys.argv[2:3])))
