"""S4: method-level walk-forward on an atlas — evaluate *procedures*, not factors.

A procedure = (ranking rule on the training window, k, sign handling).  At every
origin on the weekly grid it ranks the candidate pool by the training-window
statistic of each candidate's stored weekly series, selects the top k
(sign-aware: a candidate enters with the sign of its training statistic), and
is scored on the test window by

* ``spearman``   — rank correlation across the pool between the training rank
                   statistic and the test-window mean (the method's ordering power);
* ``topk_mean``  — mean weekly net long-short of the equal-weighted top-k
                   portfolio of candidates over the test window;
* ``spread``     — top-k minus bottom-k test mean;
* ``hit``        — share of top-k candidates with a positive test mean.

Across origins these give a distribution per procedure; the report shows the
mean and a t over origins (origins overlap, so the t is descriptive).

Inputs are the atlas outputs (``atlas.parquet``, ``series/ls_td_weekly.npy``,
``series/ic_weekly.npy``), so S4 runs in seconds and never touches the Panel.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

from smart_beta.atlas.null import _nw_t_rows


def _mean_rows(x):
    return np.nanmean(x, axis=1)


def _t_rows(x):
    return _nw_t_rows(x, lags=5, min_n=12)


def _sharpe_rows(x):
    with np.errstate(invalid="ignore"):
        return np.nanmean(x, axis=1) / np.nanstd(x, axis=1, ddof=1)


RULES: dict[str, tuple[str, Callable[[np.ndarray], np.ndarray]]] = {
    # name: (series used, statistic over the training window)
    "ic_mean": ("ic", _mean_rows),
    "ic_t": ("ic", _t_rows),
    "ls_mean": ("ls", _mean_rows),
    "ls_t": ("ls", _t_rows),
    "ls_sharpe": ("ls", _sharpe_rows),
    "ic_mean_recent52": ("ic", lambda x: np.nanmean(x[:, -52:], axis=1)),
}


@dataclass
class ProcedureResult:
    rule: str
    k: int
    per_origin: pd.DataFrame
    summary: dict[str, Any]


def _origins(F: int, train: int, test: int, step: int) -> list[int]:
    return list(range(train, F - test + 1, step))


def run_procedures(
    atlas_dir: Path | str,
    *,
    series: str = "tdd",               # "td" | "t0" | "tdd": which stored weekly long-short series to rank/score on
    pool: str = "unlagged",            # "unlagged" | "all" | "families"
    train: int = 104,
    test: int = 52,
    step: int = 6,
    embargo: int = 4,                  # training formations dropped before the origin: a 21-session holding
                                       # window started at o-1 ends inside the test window, so the last ~4
                                       # weekly formations of the training window see test-window returns
    ks: tuple[int, ...] = (1, 3, 5, 10),
    rules: tuple[str, ...] = tuple(RULES),
    min_coverage: float = 0.7,
) -> tuple[pd.DataFrame, list[ProcedureResult]]:
    out = Path(atlas_dir)
    t = pd.read_parquet(out / "atlas.parquet")
    if "error" in t:
        t = t[t["error"].isna()]
    ls = np.load(out / "series" / f"ls_{series}_weekly.npy").astype(np.float64)
    neg_path = out / "series" / f"ls_{series}_weekly_neg.npy"
    if not neg_path.is_file():
        raise FileNotFoundError(f"{neg_path} missing: the atlas must store the negated-orientation series "
                                "(terminal scenarios are not sign-symmetric; flipping a series is wrong)")
    ls_neg = np.load(neg_path).astype(np.float64)
    ic = np.load(out / "series" / "ic_weekly.npy").astype(np.float64)
    keep = (t["coverage"] >= min_coverage).to_numpy().copy()
    if pool == "unlagged":
        keep &= ~t["spec_id"].str.contains("__lag").to_numpy()
    elif pool == "families":
        fam = pd.read_parquet(out / "families.parquet")
        keep &= t["spec_id"].isin(set(fam["representative"])).to_numpy()
    t = t[keep].reset_index(drop=True)
    ls, ls_neg, ic = ls[keep], ls_neg[keep], ic[keep]
    S, F = ls.shape
    origins = _origins(F, train, test, step)
    results: list[ProcedureResult] = []
    rows = []
    for rule in rules:
        src, fn = RULES[rule]
        X = ic if src == "ic" else ls
        for k in ks:
            recs = []
            for o in origins:
                stat = fn(X[:, o - train:o - embargo])
                ok = np.isfinite(stat)
                if ok.sum() < max(2 * k, 10):
                    continue
                sign = np.sign(stat)
                sign[sign == 0] = 1.0
                # sign-aware test series: the *true* negated-orientation backtest, not -series
                test_ls = np.where(sign[:, None] > 0, ls[:, o:o + test], ls_neg[:, o:o + test])
                test_mean = np.nanmean(test_ls, axis=1)
                order = np.argsort(-np.abs(np.where(ok, stat, -np.inf)))
                top = order[:k]
                bottom = order[ok.sum() - k: ok.sum()]
                port = np.nanmean(test_ls[top], axis=0)              # EW portfolio of the k strategies
                m_ok = ok & np.isfinite(test_mean)
                rho = spearmanr(np.abs(stat[m_ok]), test_mean[m_ok]).correlation if m_ok.sum() >= 10 else np.nan
                recs.append({
                    "origin_idx": o, "n_pool": int(ok.sum()),
                    "spearman": float(rho),
                    "topk_mean": float(np.nanmean(port)), "topk_t": float(_nw_t_rows(port[None, :], lags=5, min_n=12)[0]),
                    "spread": float(np.nanmean(test_mean[top]) - np.nanmean(test_mean[bottom])),
                    "hit": float(np.mean(test_mean[top] > 0)),
                    "top_ids": json.dumps([t["spec_id"].iloc[i] for i in top[:5]]),
                })
            po = pd.DataFrame(recs)
            if po.empty:
                continue
            def _t(col):
                v = po[col].to_numpy(dtype=float)
                v = v[np.isfinite(v)]
                return float(v.mean() / (v.std(ddof=1) / np.sqrt(len(v)))) if len(v) > 2 and v.std(ddof=1) > 0 else np.nan
            summ = {"rule": rule, "k": k, "n_origins": len(po), "n_pool": int(po["n_pool"].median()),
                    "spearman_mean": float(po["spearman"].mean()), "spearman_t": _t("spearman"),
                    "topk_mean_weekly": float(po["topk_mean"].mean()), "topk_mean_t": _t("topk_mean"),
                    "topk_pos_origins": float((po["topk_mean"] > 0).mean()),
                    "spread_mean": float(po["spread"].mean()), "spread_t": _t("spread"), "hit_mean": float(po["hit"].mean())}
            rows.append(summ)
            results.append(ProcedureResult(rule, k, po, summ))
    table = pd.DataFrame(rows)
    table.attrs["config"] = {"series": series, "pool": pool, "n_pool": int(S), "F": int(F), "train": train, "test": test, "step": step, "embargo": embargo, "origins": origins}
    return table, results


def render_markdown(table: pd.DataFrame, title: str = "S4 procedures") -> str:
    from smart_beta.atlas.report import md_table

    cfg = table.attrs.get("config", {})
    lines = [f"# {title}", "",
             f"- series: {cfg.get('series')}; pool: {cfg.get('pool')} ({cfg.get('n_pool')} candidates); weekly grid F={cfg.get('F')}; train {cfg.get('train')} / test {cfg.get('test')} formations; "
             f"{len(cfg.get('origins', []))} origins (step {cfg.get('step')}; embargo {cfg.get('embargo')} formations before each origin; overlapping test windows: the t over origins is descriptive)", "",
             "- `spearman`: rank correlation across the pool between |training statistic| and the sign-adjusted test mean; "
             "`topk_mean_weekly`: mean weekly net long-short of the EW top-k portfolio in the test window; `spread`: top-k minus bottom-k test mean.", ""]
    cols = ["rule", "k", "n_origins", "spearman_mean", "spearman_t", "topk_mean_weekly", "topk_mean_t", "topk_pos_origins", "spread_mean", "spread_t", "hit_mean"]
    lines += [md_table(table[cols].sort_values(["rule", "k"]), index=False, digits=3), ""]
    return "\n".join(lines)


def main(argv=None) -> int:
    import argparse

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--atlas", required=True)
    ap.add_argument("--pool", default="unlagged", choices=("unlagged", "all", "families"))
    ap.add_argument("--series", default="tdd", choices=("td", "t0", "tdd"))
    ap.add_argument("--train", type=int, default=104)
    ap.add_argument("--test", type=int, default=52)
    ap.add_argument("--step", type=int, default=6)
    ap.add_argument("--embargo", type=int, default=4)
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    table, results = run_procedures(a.atlas, series=a.series, pool=a.pool, train=a.train, test=a.test, step=a.step, embargo=a.embargo)
    out = Path(a.out) if a.out else Path(a.atlas)
    out.mkdir(parents=True, exist_ok=True)
    tag = f"{a.series}_{a.pool}"
    table.to_parquet(out / f"s4_procedures_{tag}.parquet", index=False)
    (out / f"s4_procedures_{tag}.md").write_text(render_markdown(table, f"S4 procedures ({a.series} series, {a.pool} pool)"))
    pd.concat([r.per_origin.assign(rule=r.rule, k=r.k) for r in results]).to_parquet(out / f"s4_origins_{tag}.parquet", index=False)
    print(render_markdown(table, f"S4 procedures ({a.series} series, {a.pool} pool)"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
