"""Option C v2 as a backtest scenario on the IS fold only (DECISIONS.md D18).

Two universes:
* ``c5_mapped`` (primary): top-1000 restricted to keys whose v1.3 identity_map status is MAPPED,
  the Campaign-5 universe (design draft §universe); FOREIGN_FILER / UNMAPPED keys are not sorted.
* ``top1000`` (disclosure): the unrestricted top-1000 used by C3 / S6, where C2's default tau also
  falls on every FOREIGN_FILER and UNMAPPED exit.

Per universe:
* C3's 99 candidates (as D8): monthly h = 21 net long-short, T0 / TDD / TD / C2 (mean, NW t, EWC t);
  weekly h = 63 means.  On ``top1000``, T0 / TDD / TD are cross-checked against D8's parquet.
* The S6 composite (frozen IS selection, k = 3): weekly h = 63 over IS formations whose window closes
  by 2020-07-31, i.e. its own training window -- descriptive, no inference.
* Terminal members of the universe at IS formations: which keys get tau under C2 / TDD, and how many
  ending keys are missing from ``out_v2/exits.csv`` (they would get the default tau).

Every sort uses fold = (2016-01-29, 2020-07-31) (the S6 composite includes the 2020-07-31 session itself);
nothing after 2020-07-31 is read.
Usage (from main/): .venv/bin/python -I docs/exit_classification_2026-10-26/scenario_c_v2.py <out_dir>
"""

import glob
import json
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

MAIN = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(MAIN))
from smart_beta.atlas.null import _nw_t_rows  # noqa: E402
from smart_beta.backtest import ewc_t, mean_nw_t  # noqa: E402
from smart_beta.backtest.keyed import edgar_mask, identity_members, long_short_masked, standard_masks  # noqa: E402
from smart_beta.confirm.tb_read import SELECTION, composite_from_selection, window_rows  # noqa: E402
from smart_beta.expr import evaluate, parse  # noqa: E402
from smart_beta.expr.inputs import inputs_for  # noqa: E402
from smart_beta.panel.panel import load_panel  # noqa: E402

DS = MAIN.parent / "data_store"
PANEL = DS / "panel" / "5c68002534ad93df"
EDGAR = "edgar-f0d0ee1b4f5875b1d8ad970e041ebe73d8278cc283477378af4bb1bf9fa04f54"
IDENTITY = DS / "discovery_dataset_v1" / "derived" / EDGAR / "identity_map.parquet"
EXITS = Path(__file__).resolve().parent / "out_v2" / "exits.csv"
D8 = DS / "atlas" / "c3_99_scenarios_2026-10-23.parquet"
IS_START, IS_END = date(2016, 1, 29), date(2020, 7, 31)
SC = ("T0", "TDD", "TD", "C2")


def c3_specs() -> list[dict]:
    root = next(p for p in (DS / "campaign3").iterdir() if (p / "screen_cache").is_dir())
    have = {json.load(open(f))["diagnostics_hash"] for f in glob.glob(str(root / "screen_cache" / "*.export.json"))}
    provs = [json.load(open(f)) for f in glob.glob(str(root / "diagnostics" / "*.provenance.json"))]
    return sorted((p["factor_spec"] for p in provs if p["diagnostics_hash"] in have), key=lambda s: s["id"])


def c3_table(p, factors, masks, members, fold) -> pd.DataFrame:
    rows = []
    for sid, fac in factors:
        rm = long_short_masked(fac, p, masks, members=members, h=21, freq="m", fold=fold)
        rw = long_short_masked(fac, p, masks, members=members, h=63, freq="w", fold=fold)
        row = {"id": sid}
        for sc in SC:
            net = rm[sc].net[np.isfinite(rm[sc].net)]
            m, t, _ = mean_nw_t(net)
            row |= {f"{sc}_mean": m, f"{sc}_t": t, f"{sc}_ewc": ewc_t(net).t if net.size >= 24 else np.nan,
                    f"{sc}_w63_mean": float(np.nanmean(rw[sc].net))}
        rows.append(row)
    return pd.DataFrame(rows)


def c3_summary(X: pd.DataFrame) -> dict:
    def summ(c, t=None, e=None):
        s = {"median_mean": float(X[c].median()), "positive_share": float((X[c] > 0).mean())}
        if t:
            s |= {"median_t": float(X[t].median()), "t_gt_0_share": float((X[t] > 0).mean()),
                  "ewc_gt_1_share": float((X[e] > 1).mean()), "max_ewc": float(X[e].max())}
        return s

    out = {"monthly_h21": {sc: summ(f"{sc}_mean", f"{sc}_t", f"{sc}_ewc") for sc in SC},
           "weekly_h63": {sc: summ(f"{sc}_w63_mean") for sc in SC}, "diffs": {},
           "rank_corr_t": {f"C2_vs_{r}": float(X["C2_t"].corr(X[f"{r}_t"], method="spearman")) for r in ("T0", "TDD", "TD")}}
    for g, suf in (("monthly_h21", "_mean"), ("weekly_h63", "_w63_mean")):
        for ref in ("T0", "TDD", "TD"):
            dd = X[f"C2{suf}"] - X[f"{ref}{suf}"]
            out["diffs"][f"{g}/C2-{ref}"] = {"median": float(dd.median()), "min": float(dd.min()), "max": float(dd.max()),
                                            "argmax_abs": X.loc[dd.abs().idxmax(), "id"]}
    return out


def tau_keys(p, masks, members, covered, fold) -> dict:
    """Terminal members of the universe (any factor sorts a subset of these) and the keys that get tau."""
    keys, ls, ends = np.asarray(p.keys), p.last_session, p.last_session < p.T
    everywhere = np.broadcast_to(np.arange(p.K, dtype=np.float64), (p.T, p.K))
    out = {}
    for tag, freq, h in (("m21", "m", 21), ("w63", "w", 63)):
        r = long_short_masked(everywhere, p, {"T0": None}, members=members, h=h, freq=freq, fold=fold)["T0"]
        cnt: dict[int, int] = {}
        for i, f in enumerate(r.formations):
            cols = np.nonzero(r.groups[i])[0]
            for j in cols[(ls[cols] >= f) & (ls[cols] <= f + h) & ends[cols]]:
                cnt[int(j)] = cnt.get(int(j), 0) + 1
        js = np.array(sorted(cnt), dtype=np.int64)
        mf = np.array([cnt[j] for j in js])
        out[tag] = {"terminal_keys": int(js.size), "terminal_member_formations": int(mf.sum()),
                    "uncovered_member_formations": int(mf[~covered[js]].sum())}
        for sc in ("C2", "TDD"):
            hit = masks[sc][js]
            out[tag][f"{sc}_tau_member_formations"] = int(mf[hit].sum())
            out[tag][f"{sc}_tau_share"] = float(mf[hit].sum() / mf.sum())
            out[tag][f"{sc}_tau_keys"] = {str(keys[j]): int(n) for j, n in zip(js[hit], mf[hit])}
    return out


def s6_composite(p, masks, members) -> dict:
    sel = json.loads(SELECTION.read_text())
    rows = window_rows(p, IS_START, IS_END)
    comp = composite_from_selection(p, sel, rows)
    # fold end = row_of(IS_END) + 1 as tb_read's authorized read: window_rows keeps f + 63 == row_of(IS_END), whose
    # window ends on the 2020-07-31 session (T-B windows start after it)
    rs = long_short_masked(comp, p, masks, members=members, h=63, freq="w", fold=(int(rows[0]), p.row_of(IS_END) + 1))
    n = len(rows)
    out = {"meta": {"first": str(p.date(int(rows[0]))), "last": str(p.date(int(rows[-1]))), "n_formations": int(n),
                    "note": "IS formations inside the selection's own training window: descriptive only"}}
    for sc in SC:
        fin = rs[sc].net[:n][np.isfinite(rs[sc].net[:n])]
        out[sc] = {"mean_net_per_63d": float(fin.mean()), "nw_t_13": float(_nw_t_rows(fin[None, :], lags=13, min_n=12)[0]),
                   "positive_share": float((fin > 0).mean()), "n": int(fin.size),
                   "group_means": [float(x) for x in np.nanmean(rs[sc].group_means[:n], axis=0)]}
    return out


def main(out_dir: str) -> int:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    p = load_panel(PANEL)
    fold = (p.row_of(IS_START), p.row_of(IS_END))
    c2, covered = edgar_mask(p, EXITS)
    masks = {**standard_masks(p), "C2": c2}
    mapped = identity_members(p, IDENTITY)
    factors = []
    for spec in c3_specs():
        e = parse(spec["expression"])
        factors.append((spec["id"], evaluate(e, inputs_for(p, e.roles(), event_scenario="K0"), mode="exact")))

    summary = {"fold": [str(IS_START), str(IS_END)], "panel": p.manifest["panel_id"], "exits_csv": str(EXITS.relative_to(MAIN)),
               "n_c3": len(factors), "n_mapped_keys": int(mapped.sum())}
    for uni, members in (("c5_mapped", mapped), ("top1000", None)):
        X = c3_table(p, factors, masks, members, fold)
        X.to_parquet(out / f"c3_99_{uni}.parquet", index=False)
        u = {"c3": c3_summary(X), "terminal": tau_keys(p, masks, members, covered, fold), "s6_composite": s6_composite(p, masks, members)}
        if members is None:
            # D8 computed T0 / TDD / TD with sort.long_short; two C3 ids occur twice (identical specs), so compare row by row
            d8 = pd.read_parquet(D8).sort_values("id", kind="stable").reset_index(drop=True)
            assert d8["id"].tolist() == X["id"].tolist()
            u["d8_crosscheck_max_abs"] = {f"{sc}_{s}": float(np.nanmax(np.abs(X[f"{sc}_{s}"].to_numpy() - d8[f"{sc}_{s}"].to_numpy())))
                                          for sc in ("T0", "TDD", "TD") for s in ("mean", "t", "ewc")}
        summary[uni] = u
    (out / "summary.json").write_text(json.dumps(summary, indent=1, default=str))
    print(json.dumps(summary, indent=1, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]))
