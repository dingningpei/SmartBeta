"""S5: real composite construction inside the walk-forward.

At each weekly origin the candidate pool is ranked on the training window
(stored atlas series, rule ``ls_t`` by default), the top k specs are
re-evaluated to factor matrices, and a *real* composite factor is built and
backtested on the test window:

* ``single``      — the top-1 factor, sign-aligned (baseline = S4's k=1 but as a true backtest);
* ``rankavg_k``   — per-date cross-sectional rank (among universe members, scaled to [0, 1])
                    of each sign-aligned top-k factor, averaged;
* ``..._neut``    — the composite residualised per date on [1, beta_252, log dv_63] among members
                    (market-beta and size/liquidity neutralisation);
* ``..._h42/h63`` — longer holding periods on the same weekly grid.

Every construction is scored with the same engine (``backtest.long_short``,
TD scenario, top-1000, 10 bps): mean net return per holding period over the
test window, its NW t, turnover, and the share of positive origins.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import numpy as np
import pandas as pd

from smart_beta.atlas.null import _nw_t_rows
from smart_beta.atlas.run import _Memo, evaluate_memo
from smart_beta.atlas.templates import enumerate_templates
from smart_beta.backtest import long_short
from smart_beta.expr import parse
from smart_beta.expr.inputs import inputs_for
from smart_beta.panel.panel import Panel
from smart_beta.search.procedures import RULES

IS_START_ROW_DATE = "2016-01-29"
IS_END_ROW_DATE = "2020-07-31"


# ----------------------------------------------------------------------------- building blocks

def member_mask_daily(panel: Panel, size: int = 1000) -> np.ndarray:
    """(T, K) bool: universe membership of the latest monthly formation <= each session."""
    f_m = panel.formations("m")
    u = np.asarray(panel.universe(size, "m"))
    idx = np.searchsorted(f_m, np.arange(panel.T), side="right") - 1
    out = np.zeros((panel.T, panel.K), dtype=bool)
    ok = idx >= 0
    out[ok] = u[idx[ok]]
    return out


def rank01_rows(x: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """Per-row rank among masked, finite cells scaled to [0, 1]; others NaN."""
    from scipy.stats import rankdata

    out = np.full(x.shape, np.nan)
    m = mask & np.isfinite(x)
    for i in range(x.shape[0]):
        mi = m[i]
        n = int(mi.sum())
        if n >= 10:
            out[i, mi] = (rankdata(x[i, mi], method="average") - 1.0) / (n - 1.0)
    return out


def rank_average(mats: list[np.ndarray], signs: list[float], mask: np.ndarray, rows: np.ndarray) -> np.ndarray:
    """Sign-aligned rank-average composite on the given rows (others NaN)."""
    T, K = mats[0].shape
    comp = np.full((T, K), np.nan)
    acc = np.zeros((len(rows), K))
    cnt = np.zeros((len(rows), K))
    for m, s in zip(mats, signs):
        r = rank01_rows(m[rows] * s, mask[rows])      # sign applied before ranking
        ok = np.isfinite(r)
        acc[ok] += r[ok]
        cnt[ok] += 1
    need = int(np.ceil(len(mats) / 2))
    val = np.where(cnt >= need, acc / np.maximum(cnt, 1), np.nan)
    comp[rows] = val
    return comp


def beta_matrix(panel: Panel, mask_daily: np.ndarray, window: int = 252) -> np.ndarray:
    """(T, K) rolling market beta vs the EW universe return (lagged one session like every input)."""
    realized = np.asarray(panel.realized("ret"))
    mkt_mat = np.where(mask_daily & np.isfinite(realized), realized, np.nan)
    with np.errstate(invalid="ignore"):
        mkt = np.nanmean(mkt_mat, axis=1)                       # EW universe daily return
    r = np.where(np.isfinite(realized), realized, np.nan)
    from smart_beta.expr.evaluate import _roll_exact

    mk = np.repeat(mkt[:, None], 1, axis=1)
    cov_rm = _roll_exact(r * mkt[:, None], window, "mean") - _roll_exact(r, window, "mean") * _roll_exact(mk, window, "mean")
    var_m = _roll_exact(mk, window, "std") ** 2 * (window - 1) / window
    with np.errstate(invalid="ignore", divide="ignore"):
        beta = cov_rm / var_m
    lagged = np.full_like(beta, np.nan)
    lagged[1:] = beta[:-1]
    return lagged


def neutralize_rows(fac: np.ndarray, exposures: list[np.ndarray], mask: np.ndarray, rows: np.ndarray) -> np.ndarray:
    """Per-row OLS residual of fac on [1, exposures...] among masked members; others NaN."""
    out = np.full(fac.shape, np.nan)
    for i in rows:
        y = fac[i]
        X = np.column_stack([np.ones(fac.shape[1])] + [e[i] for e in exposures])
        m = mask[i] & np.isfinite(y) & np.all(np.isfinite(X), axis=1)
        if m.sum() < 30:
            continue
        coef, *_ = np.linalg.lstsq(X[m], y[m], rcond=None)
        out[i, m] = y[m] - X[m] @ coef
    return out


# ----------------------------------------------------------------------------- the walk-forward

@dataclass
class Construction:
    name: str
    k: int
    neutralize: bool = False
    h: int = 21


DEFAULT_CONSTRUCTIONS = (
    Construction("single", 1),
    Construction("single_neut", 1, neutralize=True),
    Construction("rankavg_k3", 3),
    Construction("rankavg_k5", 5),
    Construction("rankavg_k3_neut", 3, neutralize=True),
    Construction("rankavg_k3_h42", 3, h=42),
    Construction("rankavg_k3_h63", 3, h=63),
)


def run_construction(
    atlas_dir: Path | str,
    panel: Panel,
    *,
    rule: str = "ls_t",
    train: int = 104,
    test: int = 52,
    step: int = 6,
    embargo: int = 4,
    constructions: tuple[Construction, ...] = DEFAULT_CONSTRUCTIONS,
    scenario: str = "TDD",
    rank_series: str = "tdd",
    min_coverage: float = 0.7,
    log: Callable[[str], None] | None = print,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    out = Path(atlas_dir)
    t = pd.read_parquet(out / "atlas.parquet")
    if "error" in t:
        t = t[t["error"].isna()]
    ls = np.load(out / "series" / f"ls_{rank_series}_weekly.npy").astype(np.float64)
    ic = np.load(out / "series" / "ic_weekly.npy").astype(np.float64)
    f_w_is = np.load(out / "series" / "formations_w.npy")
    keep = ((t["coverage"] >= min_coverage) & ~t["spec_id"].str.contains("__lag")).to_numpy().copy()
    t = t[keep].reset_index(drop=True)
    ls, ic = ls[keep], ic[keep]
    S, F = ls.shape
    # the atlas's own grid (manifest) so every spec id resolves; JSON lists -> tuples
    man = json.loads((out / "manifest.json").read_text())
    grid = {k: tuple(tuple(x) if isinstance(x, list) else x for x in v) for k, v in (man.get("grids") or {}).items()} or None
    expr_by_id = {s.spec_id: s.expression for s in enumerate_templates(grid)}
    src, fn = RULES[rule]
    X = ic if src == "ic" else ls
    origins = list(range(train, F - test + 1, step))

    mask_d = member_mask_daily(panel)
    inputs = inputs_for(panel, {"tri", "ret", "dv", "range", "overnight", "intraday", "clv", "gk_var", "event_ear_k_kp1", "event_days_since_ea"})
    memo = _Memo(max_entries=60)
    fac_cache: dict[str, np.ndarray] = {}
    beta = None
    logdv = None
    is_end_row = panel.row_of(pd.Timestamp(IS_END_ROW_DATE).date())

    def factor(spec_id: str) -> np.ndarray:
        if spec_id not in fac_cache:
            if len(fac_cache) > 40:
                fac_cache.pop(next(iter(fac_cache)))
            e = parse(expr_by_id[spec_id])
            inp = dict(inputs)
            for r in e.roles():
                if r not in inp:
                    inp[r] = inputs_for(panel, [r])[r]
            fac_cache[spec_id] = evaluate_memo(e, inp, memo)
        return fac_cache[spec_id]

    recs = []
    for o in origins:
        stat = fn(X[:, o - train:o - embargo])
        ok = np.isfinite(stat)
        order = np.argsort(-np.abs(np.where(ok, stat, -np.inf)))
        test_rows = f_w_is[o:o + test]
        fold = (int(test_rows[0]), int(is_end_row))
        for c in constructions:
            top = order[:c.k]
            ids = [t["spec_id"].iloc[i] for i in top]
            signs = [float(np.sign(stat[i]) or 1.0) for i in top]
            mats = [factor(i) for i in ids]
            if c.k == 1:
                comp = np.full_like(mats[0], np.nan)
                comp[test_rows] = mats[0][test_rows] * signs[0]
            else:
                comp = rank_average(mats, signs, mask_d, test_rows)
            if c.neutralize:
                if beta is None:
                    beta = beta_matrix(panel, mask_d)
                    dv = np.asarray(panel.input("dv"))
                    from smart_beta.expr.evaluate import _roll_exact
                    with np.errstate(invalid="ignore", divide="ignore"):
                        logdv = np.log(_roll_exact(dv, 63, "mean"))
                    logdv[~np.isfinite(logdv)] = np.nan
                comp = neutralize_rows(comp, [beta, logdv], mask_d, test_rows)
            res = long_short(comp, panel, scenario=scenario, h=c.h, freq="w", fold=fold)
            net = res.net[:test]
            fin = net[np.isfinite(net)]
            recs.append({
                "origin_idx": o, "origin": str(panel.date(int(f_w_is[o]))), "construction": c.name, "k": c.k, "h": c.h, "neutralize": c.neutralize,
                "picks": json.dumps(ids), "signs": json.dumps(signs),
                "n_test": int(fin.size), "test_mean": float(fin.mean()) if fin.size else np.nan,
                "test_t": float(_nw_t_rows(fin[None, :], lags=max(5, c.h // 5), min_n=12)[0]) if fin.size >= 12 else np.nan,
                "test_pos_share": float((fin > 0).mean()) if fin.size else np.nan,
                "turnover": float(np.nanmean(res.turnover[1:test])) if test > 1 else np.nan,
                "n_sortable": float(np.mean(res.n_sortable[:test])),
            })
        if log:
            log(f"origin {panel.date(int(f_w_is[o]))}: picks {ids[:3]} signs {signs[:3]}")
    per_origin = pd.DataFrame(recs)

    def _t(v):
        v = v.to_numpy(dtype=float)
        v = v[np.isfinite(v)]
        return float(v.mean() / (v.std(ddof=1) / np.sqrt(len(v)))) if len(v) > 2 and v.std(ddof=1) > 0 else np.nan

    rows = []
    for c in constructions:
        sub = per_origin[per_origin["construction"] == c.name]
        rows.append({"construction": c.name, "k": c.k, "h": c.h, "neutralize": c.neutralize, "n_origins": len(sub),
                     "test_mean_per_h": float(sub["test_mean"].mean()), "test_mean_t_over_origins": _t(sub["test_mean"]),
                     "test_mean_annualised": float(sub["test_mean"].mean() * 252 / c.h),
                     "median_within_window_t": float(sub["test_t"].median()), "pos_origins": float((sub["test_mean"] > 0).mean()),
                     "turnover": float(sub["turnover"].mean()), "n_sortable": float(sub["n_sortable"].mean())})
    table = pd.DataFrame(rows)
    table.attrs["config"] = {"scenario": scenario, "rank_series": rank_series, "rule": rule, "train": train, "test": test, "step": step, "embargo": embargo, "n_pool": int(S), "origins": len(origins)}
    return table, per_origin


def render_markdown(table: pd.DataFrame, per_origin: pd.DataFrame) -> str:
    from smart_beta.atlas.report import md_table

    cfg = table.attrs.get("config", {})
    lines = [f"# S5 constructions (walk-forward, scenario {cfg.get('scenario')}, top-1000, 10 bps)", "",
             f"- rule {cfg.get('rule')} on the training-window {cfg.get('rank_series')} series; pool {cfg.get('n_pool')} unlagged specs; train {cfg.get('train')} / test {cfg.get('test')} weekly formations, "
             f"step {cfg.get('step')}, embargo {cfg.get('embargo')}; {cfg.get('origins')} origins (overlapping: the t over origins is descriptive)", "",
             "- `test_mean_per_h`: mean net long-short per holding period in the test window; `annualised` = x 252/h; `median_within_window_t`: NW t inside one test window.", "",
             md_table(table, index=False, digits=4), ""]
    picks = per_origin[per_origin["construction"] == "rankavg_k3"][["origin", "picks", "signs", "test_mean"]]
    lines += ["## rankavg_k3 picks per origin", "", md_table(picks, index=False, digits=4), ""]
    return "\n".join(lines)


def main(argv=None) -> int:
    import argparse

    from smart_beta.panel import load_panel

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--atlas", required=True)
    ap.add_argument("--panel", required=True)
    ap.add_argument("--rule", default="ls_t")
    ap.add_argument("--scenario", default="TDD", choices=("T0", "TD", "TDD"))
    ap.add_argument("--rank-series", default="tdd", choices=("td", "t0", "tdd"))
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    panel = load_panel(a.panel)
    table, per_origin = run_construction(a.atlas, panel, rule=a.rule, scenario=a.scenario, rank_series=a.rank_series)
    out = Path(a.out) if a.out else Path(a.atlas)
    tag = f"{a.scenario}_{a.rule}"
    table.to_parquet(out / f"s5_constructions_{tag}.parquet", index=False)
    per_origin.to_parquet(out / f"s5_origins_{tag}.parquet", index=False)
    md = render_markdown(table, per_origin)
    (out / f"s5_constructions_{tag}.md").write_text(md)
    print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
