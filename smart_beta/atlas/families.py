"""S3: cluster atlas specs into families by the correlation of their weekly long-short series.

Average-linkage hierarchical clustering on distance ``1 - |corr|`` with a
cut at ``1 - rho`` (default rho = 0.7).  Each family's representative is the
member with the largest |IC t|; the family table records size, templates,
representative, mean within-family |corr| and the family's own LS/IC summary
(the average of the members' standardised series), which is what S4 ranks.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.cluster.hierarchy import fcluster, linkage
from scipy.spatial.distance import squareform

from smart_beta.atlas.report import load_atlas
from smart_beta.backtest.stats import mean_nw_t


def _corr_nan(x: np.ndarray) -> np.ndarray:
    """Pairwise Pearson correlation of rows with NaN handled pairwise (demeaned per row)."""
    x = np.asarray(x, dtype=np.float64)
    m = np.isfinite(x)
    xz = np.where(m, x, 0.0)
    n = m.astype(np.float64) @ m.T.astype(np.float64)
    sx = xz @ m.T.astype(np.float64)
    sxx = (xz * xz) @ m.T.astype(np.float64)
    sxy = xz @ xz.T
    with np.errstate(invalid="ignore", divide="ignore"):
        mx = sx / n
        my = sx.T / n
        cov = sxy / n - mx * my
        vx = sxx / n - mx * mx
        vy = sxx.T / n - my * my
        c = cov / np.sqrt(vx * vy)
    c[n < 24] = np.nan
    np.fill_diagonal(c, 1.0)
    return c


def _distance(ls: np.ndarray) -> np.ndarray:
    c = _corr_nan(ls)
    c = np.where(np.isfinite(c), c, 0.0)
    d = 1.0 - np.abs(c)
    np.fill_diagonal(d, 0.0)
    return np.clip((d + d.T) / 2.0, 0.0, 2.0), c


def sweep_thresholds(atlas_dir: Path | str, *, series: str = "tdd", rhos=(0.6, 0.7, 0.8, 0.85, 0.9), linkages=("average", "complete"), min_coverage: float = 0.5) -> pd.DataFrame:
    """Family count / largest-family share / singletons for a grid of (linkage, rho)."""
    out = Path(atlas_dir)
    t = load_atlas(out)
    ls = np.load(out / "series" / f"ls_{series}_weekly.npy")
    keep = (t["coverage"] >= min_coverage) & np.isfinite(t["ic_t"]) & (np.isfinite(ls).sum(axis=1) >= 24) & ~t["spec_id"].str.contains("__lag")
    ls = ls[keep.to_numpy()]
    d, _ = _distance(ls)
    rows = []
    for link in linkages:
        z = linkage(squareform(d, checks=False), method=link)
        for rho in rhos:
            lab = fcluster(z, t=1.0 - rho, criterion="distance")
            sizes = np.bincount(lab)[1:]
            rows.append({"linkage": link, "rho": rho, "n_specs": int(len(lab)), "n_families": int(len(sizes)),
                         "largest_share": float(sizes.max() / len(lab)), "singletons": int((sizes == 1).sum()),
                         "families_ge_3": int((sizes >= 3).sum())})
    return pd.DataFrame(rows)


def build_families(atlas_dir: Path | str, *, series: str = "tdd", rho: float = 0.85, linkage_method: str = "complete",
                   min_coverage: float = 0.5, unlagged_only: bool = True) -> pd.DataFrame:
    out = Path(atlas_dir)
    t = load_atlas(out)
    ls = np.load(out / "series" / f"ls_{series}_weekly.npy")
    keep = (t["coverage"] >= min_coverage) & np.isfinite(t["ic_t"]) & (np.isfinite(ls).sum(axis=1) >= 24)
    if unlagged_only:
        keep &= ~t["spec_id"].str.contains("__lag")
    t = t[keep].reset_index(drop=True)
    ls = ls[keep.to_numpy()]
    # sign-align: a factor and its negation are the same bet (|corr| distance)
    d, c = _distance(ls)
    z = linkage(squareform(d, checks=False), method=linkage_method)
    labels = fcluster(z, t=1.0 - rho, criterion="distance")
    t["family"] = labels
    from smart_beta.atlas.null import _nw_t_rows

    ls_t = _nw_t_rows(ls.astype(np.float64), lags=5)     # weekly NW t of the series used for clustering (tdd by default)
    t["ls_series_t"] = ls_t
    fam_rows = []
    for fam, sub in t.groupby("family"):
        idx = sub.index.to_numpy()
        rep = sub.loc[sub["ic_t"].abs().idxmax()]
        sign = np.sign(sub["ic_mean"].to_numpy())
        sign[sign == 0] = 1.0
        # family series: average of sign-aligned, standardised member series
        s = ls[idx] * sign[:, None]
        s = (s - np.nanmean(s, axis=1, keepdims=True)) / np.nanstd(s, axis=1, keepdims=True)
        fs = np.nanmean(s, axis=0)
        within = np.abs(c[np.ix_(idx, idx)])
        fam_rows.append({
            "family": int(fam), "size": int(len(idx)), "templates": ",".join(sorted(set(sub["template"]))),
            "representative": rep["spec_id"], "rep_expression": rep["expression"], "rep_ic_t": float(rep["ic_t"]),
            "rep_ic_mean": float(rep["ic_mean"]), "rep_ls_series_t": float(rep["ls_series_t"]),
            "rep_ls_td_m_ewc": float(rep["ls_td_m_ewc"]),
            "mean_abs_within_corr": float(within[np.triu_indices(len(idx), 1)].mean()) if len(idx) > 1 else 1.0,
            "family_series_nw_t": mean_nw_t(fs[np.isfinite(fs)], lags=5)[1] if np.isfinite(fs).sum() >= 24 else np.nan,
            "members": json.dumps(sub["spec_id"].tolist()[:50]),
        })
    fam = pd.DataFrame(fam_rows).sort_values("rep_ic_t", key=np.abs, ascending=False).reset_index(drop=True)
    fam.attrs["config"] = {"series": series, "rho": rho, "linkage": linkage_method, "unlagged_only": unlagged_only}
    fam.to_parquet(out / "families.parquet", index=False)
    t[["spec_id", "template", "family"]].to_parquet(out / "spec_families.parquet", index=False)
    return fam


def render_markdown(fam: pd.DataFrame, top: int = 30) -> str:
    cfg = fam.attrs.get("config", {})
    lines = [f"# Families ({len(fam)} families; {cfg.get('linkage')} linkage, |corr| >= {cfg.get('rho')}, {cfg.get('series')} series, unlagged={cfg.get('unlagged_only')})", "",
             f"- specs clustered: {int(fam['size'].sum())}; singletons: {int((fam['size'] == 1).sum())}; largest family: {int(fam['size'].max())}", "",
             f"| family | size | templates | representative | rep IC t | rep LS weekly NW t ({cfg.get('series')}) | mean |corr| within |",
             "|---|---|---|---|---|---|---|"]
    for _, r in fam.head(top).iterrows():
        lines.append(f"| {r['family']} | {r['size']} | {r['templates']} | `{r['representative']}` | {r['rep_ic_t']:.2f} | {r['rep_ls_series_t']:.2f} | {r['mean_abs_within_corr']:.2f} |")
    return "\n".join(lines)
