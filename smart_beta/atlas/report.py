"""Summarise an atlas table: per-template distribution, top specs, parameter heat-maps."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd


def md_table(df: pd.DataFrame, index: bool = True, digits: int = 3) -> str:
    """Minimal GitHub-markdown table (no tabulate dependency)."""
    d = df.copy()
    if index:
        d = d.reset_index()
    cols = [str(c) for c in d.columns]

    def fmt(v):
        if isinstance(v, float):
            return "nan" if not np.isfinite(v) else f"{v:.{digits}f}"
        return str(v)

    lines = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for _, row in d.iterrows():
        lines.append("| " + " | ".join(fmt(v) for v in row.tolist()) + " |")
    return "\n".join(lines)


def load_atlas(out_dir: Path | str) -> pd.DataFrame:
    t = pd.read_parquet(Path(out_dir) / "atlas.parquet")
    if "error" in t:
        t = t[t["error"].isna()]
    return t.reset_index(drop=True)


def template_summary(t: pd.DataFrame) -> pd.DataFrame:
    g = t.groupby("template")
    return pd.DataFrame({
        "n": g.size(),
        "ic_t_median": g["ic_t"].median(),
        "ic_t_q90": g["ic_t"].quantile(0.9),
        "ic_t_max": g["ic_t"].max(),
        "abs_ic_t_q90": g["ic_t"].apply(lambda s: np.nanquantile(np.abs(s), 0.9)),
        "ls_m_ewc_max": g["ls_td_m_ewc"].max(),
        "coverage_min": g["coverage"].min(),
    }).round(3)


def heatmap(t: pd.DataFrame, template: str, x: str, y: str, value: str = "ic_t") -> pd.DataFrame:
    sub = t[(t["template"] == template)].copy()
    sub = sub[~sub["spec_id"].str.contains("__lag")]
    p = sub["params"].map(json.loads)
    sub[x] = p.map(lambda d: d.get(x))
    sub[y] = p.map(lambda d: d.get(y))
    return sub.pivot(index=y, columns=x, values=value).round(2)


def render_markdown(out_dir: Path | str, top: int = 20) -> str:
    out = Path(out_dir)
    t = load_atlas(out)
    man = json.loads((out / "manifest.json").read_text())
    lines = [f"# Atlas report ({out.name})", "",
             f"- specs: {man['n_specs']} ({man['n_ok']} evaluated) in {man['elapsed_s']} s; panel {man['panel_id']}; fold {man['fold']}",
             f"- IC target: {man['ic_target']}", ""]
    lines += ["## Per template", "", md_table(template_summary(t)), ""]
    base = t[~t["spec_id"].str.contains("__lag")]
    lines += [f"## Top {top} by |IC t| (unlagged)", ""]
    cols = ["spec_id", "template", "ic_mean", "ic_t", "ic_hit", "ls_td_m_mean", "ls_td_m_ewc", "ls_td_w_ewc", "turnover", "breakeven_bps", "coverage"]
    lines += [md_table(base.reindex(base["ic_t"].abs().sort_values(ascending=False).index)[cols].head(top), index=False), ""]
    lines += ["## T1 heat-map: IC t by skip a (columns) and horizon b (rows)", "", md_table(heatmap(t, "T1", "a", "b"), digits=2), ""]
    lines += ["## T3 heat-map: IC t by short window w1 (columns) and long window w2 (rows)", "", md_table(heatmap(t, "T3", "w1", "w2"), digits=2), ""]
    lines += ["## Reading", "",
              "A real effect shows as a contiguous region of same-signed t across neighbouring parameters; an isolated cell is noise. "
              "No significance is claimed here: the head of the table is selected from the whole grid and must be read against the S2 permutation null.", ""]
    return "\n".join(lines)
