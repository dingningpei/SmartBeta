"""S0: measurement-level validation of the OHLC-derived estimators (no factor returns involved).

Questions answered, per estimator and window w:

1. **Variance accuracy.**  For every stock-month, compare the estimator of the
   month's variance (window w = 21 sessions) with the *realised* variance of the
   same 21 sessions from daily close-to-close returns: the close-to-close
   estimator itself, Parkinson (range), Garman-Klass and the overnight-adjusted
   sum GK + overnight variance.  Reported: cross-sectional rank correlation with a
   longer-window (63-session, centred) realised variance "truth", and the
   dispersion (IQR of log ratio) of each estimator around that truth.  A
   lower-noise estimator sits closer to the long-window truth.
2. **Predictive stability.**  Rank correlation between the estimator at
   formation f (lagged, as the factor inputs are) and the realised variance over
   the next 21 sessions, per formation, averaged.  Measurement, not alpha: the
   target is variance, not return.
3. **Beta stability.**  Rank correlation between consecutive non-overlapping
   252-session betas, and between 126- and 252-session betas.

Everything is computed on universe members only (top-1000), IS formations.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from smart_beta.backtest.stats import ic_series
from smart_beta.expr.evaluate import _roll_exact
from smart_beta.panel.panel import Panel
from smart_beta.search.construction import beta_matrix, member_mask_daily


def _rank_corr_rows(a: np.ndarray, b: np.ndarray) -> float:
    ic = ic_series(a, b, rank=True)
    return float(np.nanmean(ic))


def run_s0(panel: Panel, out_dir: Path | str, *, fold=("2016-01-29", "2020-07-31")) -> dict:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    mask = member_mask_daily(panel)
    f0, f1 = panel.row_of(pd.Timestamp(fold[0]).date()), panel.row_of(pd.Timestamp(fold[1]).date())
    f_w = panel.formations("w")
    f_w = f_w[(f_w >= f0) & (f_w < f1)]
    realized = np.asarray(panel.realized("ret"))
    r2 = np.where(np.isfinite(realized), realized ** 2, np.nan)
    # unlagged OHLC-derived daily terms (inputs are lagged one row: shift back)
    def unlag(name):
        a = np.asarray(panel.input(name), dtype=np.float64)
        o = np.full_like(a, np.nan)
        o[:-1] = a[1:]
        return o
    rng = unlag("range")
    gk = unlag("gk_var")
    on = unlag("overnight")
    park = (np.log1p(rng)) ** 2 / (4.0 * np.log(2.0))   # Parkinson daily variance term from (h-l)/c ~ ln(h/l)
    on2 = np.where(np.isfinite(on), on ** 2, np.nan)
    w = 21
    est = {
        "close_to_close": _roll_exact(r2, w, "mean"),
        "parkinson": _roll_exact(park, w, "mean"),
        "garman_klass": _roll_exact(gk, w, "mean"),
        "gk_plus_overnight": _roll_exact(gk, w, "mean") + _roll_exact(on2, w, "mean"),
    }
    # truth: centred 63-session realised variance (21 before + the 21 + 21 after) -> less noisy same-period target
    truth63 = _roll_exact(r2, 63, "mean")
    truth_c = np.full_like(truth63, np.nan)
    truth_c[:-21] = truth63[21:]          # window ending 21 sessions later == centred on the 21-session block
    fwd21 = np.full_like(r2, np.nan)
    m21 = _roll_exact(r2, 21, "mean")
    fwd21[:-21] = m21[21:]                # realised variance over the next 21 sessions
    rows = []
    for name, e in est.items():
        ef = e[f_w]
        mf = mask[f_w]
        ef = np.where(mf, ef, np.nan)
        tc = np.where(mf, truth_c[f_w], np.nan)
        fw = np.where(mf, fwd21[f_w], np.nan)
        with np.errstate(invalid="ignore", divide="ignore"):
            lr = np.log(ef / tc)
        lr = lr[np.isfinite(lr)]
        rows.append({
            "estimator": name, "window": w,
            "rank_corr_with_centred_63d_truth": _rank_corr_rows(ef, tc),
            "log_ratio_median": float(np.median(lr)), "log_ratio_IQR": float(np.quantile(lr, .75) - np.quantile(lr, .25)),
            "rank_corr_with_next_21d_realised_var": _rank_corr_rows(ef, fw),
            "coverage": float(np.isfinite(ef).sum() / mf.sum()),
        })
    var_tbl = pd.DataFrame(rows)
    # beta stability
    b252 = beta_matrix(panel, mask, 252)
    b126 = beta_matrix(panel, mask, 126)
    f_m = panel.formations("m")
    f_m = f_m[(f_m >= f0) & (f_m < f1)]
    um = np.asarray(panel.universe(1000, "m"))[(panel.formations("m") >= f0) & (panel.formations("m") < f1)]
    # consecutive non-overlapping 252-session betas: formation i vs formation i+12
    bb = np.where(um, b252[f_m], np.nan)
    b1 = np.where(um, b126[f_m], np.nan)
    cons = _rank_corr_rows(bb[:-12], bb[12:])
    cross = _rank_corr_rows(bb, b1)
    beta_tbl = pd.DataFrame([{"beta_252_vs_252_one_year_later_rank_corr": cons, "beta_252_vs_126_same_date_rank_corr": cross,
                              "beta_252_cross_sectional_IQR": float(np.nanquantile(bb, .75) - np.nanquantile(bb, .25))}])
    res = {"variance_estimators": var_tbl.to_dict("records"), "beta": beta_tbl.to_dict("records")[0], "n_weekly_formations": int(len(f_w))}
    (out / "s0.json").write_text(json.dumps(res, indent=1))
    from smart_beta.atlas.report import md_table

    md = ["# S0 measurement validation (IS, top-1000 members)", "",
          "## 21-session variance estimators vs a centred 63-session realised-variance truth", "", md_table(var_tbl, index=False, digits=3), "",
          "- `log_ratio_IQR`: dispersion of log(estimator / truth) across stock-weeks; smaller = less measurement noise.",
          "- `rank_corr_with_next_21d_realised_var`: how well the (lagged) estimator orders stocks by their *coming* variance.", "",
          "## Beta stability", "", md_table(beta_tbl, index=False, digits=3), ""]
    (out / "s0.md").write_text("\n".join(md))
    return res


if __name__ == "__main__":
    import argparse

    from smart_beta.panel import load_panel

    ap = argparse.ArgumentParser()
    ap.add_argument("--panel", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    r = run_s0(load_panel(a.panel), a.out)
    print((Path(a.out) / "s0.md").read_text())
