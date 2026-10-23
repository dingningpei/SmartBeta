"""Evaluate every template spec once on the Panel and write the atlas table.

Per spec (IS fold, monthly and weekly grids):
* rank-IC series vs 21-session TD returns on the weekly grid: mean, NW t (lags 5), IR, hit rate;
* EW quintile long-short net series (TD, monthly and weekly): mean, NW t, EWC t, positive share;
* T0 and TS monthly net means (sensitivity);
* turnover, break-even cost (gross mean / turnover), coverage.

Rolling results are memoised per sub-expression text (float32) so templates that
share primitives (every T4/T5/T6 reuses T1/T3 matrices) cost one elementwise op.
Series are stored in ``series/`` for S2 (null calibration) and S3 (families).
"""

from __future__ import annotations

import json
import time
from datetime import date
from pathlib import Path
from typing import Any, Callable, Iterable

import numpy as np

from smart_beta.atlas.templates import TemplateSpec, enumerate_templates
from smart_beta.backtest import ewc_t, ic_series, long_short, mean_nw_t
from smart_beta.expr import evaluate, parse
from smart_beta.expr.ast import Expr, to_text
from smart_beta.expr.inputs import inputs_for
from smart_beta.panel.panel import Panel

IS_START, IS_END = date(2016, 1, 29), date(2020, 7, 31)


class _Memo:
    """float32 memo of sub-expression results keyed by their text; bounded by entry count."""

    def __init__(self, max_entries: int = 120):
        self.max = max_entries
        self.d: dict[str, np.ndarray] = {}
        self.hits = self.misses = 0

    def get(self, key: str):
        v = self.d.get(key)
        if v is not None:
            self.hits += 1
            return np.asarray(v, dtype=np.float64)
        self.misses += 1
        return None

    def put(self, key: str, v: np.ndarray) -> None:
        if len(self.d) >= self.max:
            self.d.pop(next(iter(self.d)))
        self.d[key] = np.asarray(v, dtype=np.float32)


def evaluate_memo(expr: Expr, inputs: dict[str, np.ndarray], memo: _Memo) -> np.ndarray:
    """Like :func:`smart_beta.expr.evaluate` but memoises rolling/lag/cross-section nodes.

    Memo values are float32 (a 1e-7 relative perturbation); the atlas is an
    exploration tier, so this is accepted and recorded in the manifest.
    """
    from smart_beta.expr.evaluate import _rank, _roll_exact, _standardize, _finite_or_nan

    shape = next(iter(inputs.values())).shape

    def ev(n: Expr):
        if n.op == "field":
            return inputs[n.role]
        if n.op == "const":
            return float(n.value)
        if n.op in ("add", "sub", "mul", "div"):
            l, r = ev(n.left), ev(n.right)
            with np.errstate(invalid="ignore", divide="ignore", over="ignore"):
                if n.op == "add":
                    return l + r
                if n.op == "sub":
                    return l - r
                if n.op == "mul":
                    return l * r
                return _finite_or_nan(l / r)
        key = to_text(n)
        hit = memo.get(key)
        if hit is not None:
            return hit
        a = ev(n.operand)
        a = np.full(shape, float(a)) if np.ndim(a) == 0 else np.asarray(a, dtype=np.float64)
        if n.op == "lag":
            out = np.full_like(a, np.nan)
            if n.periods:
                out[n.periods:] = a[:-n.periods]
            else:
                out = a
        elif n.op == "rolling":
            out = _roll_exact(a, int(n.window), str(n.fn))
        else:
            out = _rank(a) if n.fn == "rank" else _standardize(a)
        memo.put(key, out)
        return out

    res = ev(expr)
    return np.full(shape, float(res)) if np.ndim(res) == 0 else np.asarray(res, dtype=np.float64)


def _forward_td_matrix(panel: Panel, f_rows: np.ndarray, h: int = 21) -> np.ndarray:
    """(F, K) 21-session forward return per key with terminal-affected names NaN (IC target)."""
    realized = np.asarray(panel.realized("ret"))
    T, K = realized.shape
    out = np.full((len(f_rows), K), np.nan)
    ls = panel.last_session
    for i, f in enumerate(f_rows):
        f = int(f)
        lo, hi = f + 1, min(f + 1 + h, T)
        block = realized[lo:hi]
        if block.shape[0] < h:
            continue
        with np.errstate(invalid="ignore"):
            R = np.prod(1.0 + block, axis=0) - 1.0
        R[ls <= f + h] = np.nan   # terminal-affected: excluded from the IC (TS/TD tau is leg-based)
        out[i] = R
    return out


def run_atlas(
    panel: Panel,
    out_dir: Path | str,
    *,
    specs: Iterable[TemplateSpec] | None = None,
    grid: dict | None = None,
    with_ohlc: bool = True,
    with_lags: bool = True,
    limit: int | None = None,
    log: Callable[[str], None] | None = print,
) -> Path:
    out = Path(out_dir)
    (out / "series").mkdir(parents=True, exist_ok=True)
    fold = (panel.row_of(IS_START), panel.row_of(IS_END))
    f_m = panel.formations("m")
    f_w = panel.formations("w")
    f_m = f_m[(f_m >= fold[0]) & (f_m < fold[1])]
    f_w = f_w[(f_w >= fold[0]) & (f_w < fold[1])]
    u_w = panel.universe(1000, "w")[(panel.formations("w") >= fold[0]) & (panel.formations("w") < fold[1])]
    fwd_w = _forward_td_matrix(panel, f_w)
    fwd_w[~u_w] = np.nan
    memo = _Memo()
    roles_all = {"tri", "ret", "dv", "range", "overnight", "intraday", "clv", "gk_var", "event_ear_k_kp1", "event_days_since_ea"}
    inputs = inputs_for(panel, roles_all)
    specs = list(specs if specs is not None else enumerate_templates(grid, with_ohlc=with_ohlc, with_lags=with_lags))
    if limit:
        specs = specs[:limit]
    rows: list[dict[str, Any]] = []
    series_ls: list[np.ndarray] = []
    series_ic: list[np.ndarray] = []
    series_wk: dict[tuple[str, int], list[np.ndarray]] = {}
    rank_rows: list[np.ndarray] = []      # (F_w, K) int16 ranks among universe members, 0 = not ranked
    from scipy.stats import rankdata
    t0 = time.time()
    for i, ts in enumerate(specs):
        expr = parse(ts.expression)
        roles = expr.roles()
        inp = dict(inputs)
        for r in roles:
            if r not in inp:
                inp[r] = inputs_for(panel, [r])[r]
        try:
            fac = evaluate_memo(expr, inp, memo)
        except Exception as exc:  # noqa: BLE001
            rows.append({"spec_id": ts.spec_id, "template": ts.template, "error": f"{type(exc).__name__}: {exc}"})
            continue
        # IC on the weekly grid (universe members only)
        ic = ic_series(fac[f_w], fwd_w)
        ic_fin = ic[np.isfinite(ic)]
        ic_mean, ic_t, _ = mean_nw_t(ic_fin, lags=5) if ic_fin.size >= 2 else (np.nan, np.nan, 0)
        # long-short on the monthly and weekly grids
        res = {sc: long_short(fac, panel, scenario=sc, fold=fold, freq="m") for sc in ("T0", "TS", "TD")}
        rw = long_short(fac, panel, scenario="TD", fold=fold, freq="w")
        # Terminal scenarios are not sign-symmetric, so every weekly series is stored in both
        # orientations (S4 flips by using the true negated backtest, never -series).
        wk = {("td", +1): rw}
        for sc in ("TD", "T0", "TDD"):
            for sgn in (+1, -1):
                if (sc.lower(), sgn) in wk:
                    continue
                wk[(sc.lower(), sgn)] = long_short(fac if sgn > 0 else -fac, panel, scenario=sc, fold=fold, freq="w")
        rw_neg, rw_t0 = wk[("td", -1)], wk[("t0", +1)]
        td = res["TD"]
        net_fin = td.net[np.isfinite(td.net)]
        m_mean, m_t, _ = mean_nw_t(net_fin) if net_fin.size >= 2 else (np.nan, np.nan, 0)
        e_m = ewc_t(net_fin) if net_fin.size >= 24 else None
        w_fin = rw.net[np.isfinite(rw.net)]
        w_mean, w_t, _ = mean_nw_t(w_fin, lags=5) if w_fin.size >= 2 else (np.nan, np.nan, 0)
        e_w = ewc_t(w_fin) if w_fin.size >= 24 else None
        g_fin = td.gross[np.isfinite(td.gross)]
        turn = float(np.nanmean(td.turnover[1:])) if td.turnover.size > 1 else np.nan
        rows.append({
            "spec_id": ts.spec_id, "template": ts.template, "certifiable": ts.certifiable, "params": json.dumps(dict(ts.params)),
            "expression": to_text(expr), "expression_json": json.dumps(ts.expression, sort_keys=True), "lookback": expr.lookback(),
            "coverage": float(np.mean(td.n_sortable) / 1000.0),
            "ic_mean": ic_mean, "ic_t": ic_t, "ic_ir": float(ic_fin.mean() / ic_fin.std(ddof=1)) if ic_fin.size > 2 and ic_fin.std(ddof=1) > 0 else np.nan,
            "ic_hit": float((ic_fin > 0).mean()) if ic_fin.size else np.nan, "ic_n": int(ic_fin.size),
            "ls_td_m_mean": m_mean, "ls_td_m_t": m_t, "ls_td_m_ewc": (e_m.t if e_m and e_m.failure is None else np.nan),
            "ls_td_m_pos": float((net_fin > 0).mean()) if net_fin.size else np.nan, "ls_td_m_n": int(net_fin.size),
            "ls_td_w_mean": w_mean, "ls_td_w_t": w_t, "ls_td_w_ewc": (e_w.t if e_w and e_w.failure is None else np.nan), "ls_td_w_n": int(w_fin.size),
            "ls_t0_m_mean": float(np.nanmean(res["T0"].net)), "ls_ts_m_mean": float(np.nanmean(res["TS"].net)),
            "ls_td_w_neg_mean": float(np.nanmean(rw_neg.net)), "ls_t0_w_mean": float(np.nanmean(rw_t0.net)),
            "ls_tdd_w_mean": float(np.nanmean(wk[("tdd", 1)].net)), "ls_tdd_w_neg_mean": float(np.nanmean(wk[("tdd", -1)].net)),
            "turnover": turn, "gross_mean": float(g_fin.mean()) if g_fin.size else np.nan,
            "breakeven_bps": float(g_fin.mean() / turn * 1e4) if g_fin.size and turn and turn > 0 else np.nan,
        })
        series_ls.append(rw.net.astype(np.float32))
        for key, r_ in wk.items():
            series_wk.setdefault(key, []).append(r_.net.astype(np.float32))
        series_ic.append(ic.astype(np.float32))
        fw = fac[f_w].copy()
        fw[~u_w] = np.nan
        rk = np.zeros(fw.shape, dtype=np.int16)
        ok = np.isfinite(fw)
        for i_f in range(fw.shape[0]):
            m = ok[i_f]
            if m.sum() >= 10:
                rk[i_f, m] = rankdata(fw[i_f, m], method="average").astype(np.int16)
        rank_rows.append(rk)
        if log and (i + 1) % 50 == 0:
            log(f"[{time.time() - t0:6.0f}s] {i + 1}/{len(specs)} specs; memo hits {memo.hits} misses {memo.misses}")
    import pandas as pd

    table = pd.DataFrame(rows)
    table.to_parquet(out / "atlas.parquet", index=False)
    np.save(out / "series" / "ls_td_weekly.npy", np.vstack(series_ls) if series_ls else np.zeros((0, len(f_w)), np.float32))
    np.save(out / "series" / "ic_weekly.npy", np.vstack(series_ic) if series_ic else np.zeros((0, len(f_w)), np.float32))
    for (sc, sgn), lst in series_wk.items():
        name = f"ls_{sc}_weekly{'' if sgn > 0 else '_neg'}.npy"
        np.save(out / "series" / name, np.vstack(lst) if lst else np.zeros((0, len(f_w)), np.float32))
    np.save(out / "series" / "formations_w.npy", f_w)
    np.save(out / "series" / "member_ranks_w.npy", np.stack(rank_rows) if rank_rows else np.zeros((0, len(f_w), panel.K), np.int16))
    np.save(out / "series" / "fwd_td_w.npy", fwd_w.astype(np.float32))
    manifest = {
        "panel_id": panel.manifest["panel_id"], "fold": [str(IS_START), str(IS_END)], "n_specs": len(specs), "n_ok": int(table["error"].isna().sum()) if "error" in table else len(table),
        "elapsed_s": round(time.time() - t0, 1), "memo": {"hits": memo.hits, "misses": memo.misses, "dtype": "float32"},
        "grids": {k: [list(x) if isinstance(x, tuple) else x for x in v] for k, v in (grid or {}).items()}, "with_ohlc": with_ohlc, "with_lags": with_lags,
        "ic_target": "21-session forward return, terminal-affected names excluded, top-1000 members, weekly grid",
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1))
    if log:
        log(f"atlas: {len(specs)} specs in {time.time() - t0:.0f}s -> {out}")
    return out


def main(argv=None) -> int:
    import argparse

    from smart_beta.panel import load_panel

    ap = argparse.ArgumentParser(description="S1 atlas: enumerate templates and evaluate them on the Panel (IS only).")
    ap.add_argument("--panel", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--no-ohlc", action="store_true")
    ap.add_argument("--no-lags", action="store_true")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--grid", default="coarse", choices=("coarse", "fine"))
    ap.add_argument("--null", type=int, default=0, help="run the S2 demeaned block-bootstrap null with this many draws")
    ap.add_argument("--families", action="store_true", help="run the S3 family clustering after the atlas")
    a = ap.parse_args(argv)
    panel = load_panel(a.panel)
    from smart_beta.atlas.templates import GRIDS

    out = run_atlas(panel, a.out, grid=GRIDS[a.grid], with_ohlc=not a.no_ohlc, with_lags=not a.no_lags, limit=a.limit)
    from smart_beta.atlas.report import render_markdown

    (out / "atlas.md").write_text(render_markdown(out))
    if a.null:
        from smart_beta.atlas.null import run_null

        run_null(out, n_boot=a.null)
    if a.families:
        from smart_beta.atlas.families import build_families, render_markdown as fam_md

        (out / "families.md").write_text(fam_md(build_families(out)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
