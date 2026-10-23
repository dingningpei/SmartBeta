"""S6: the preregistered T-B read (docs/planning/S6_PREREGISTRATION_2026-10-23.md).

Modes
-----
* ``--dry-run-is``  : exercise the mechanics on a pseudo T-B window *inside the IS*
                      (formations 2019-07-31 .. 2020-07-31) with a selection trained on
                      formations before it.  Reads nothing after 2020-07-31.
* ``--authorized``  : the real read on the T-B fold (formations >= 2020-07-31 whose
                      63-session window closes <= 2023-06-30).  Requires the frozen hashes
                      recorded in DECISIONS.md to match this checkout, and an explicit
                      user authorization in the conversation.  One read; the report is
                      written with its own content hash.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import time
from datetime import date
from pathlib import Path

import numpy as np

from smart_beta.atlas.null import _nw_t_rows
from smart_beta.backtest import long_short
from smart_beta.expr import evaluate, parse
from smart_beta.expr.inputs import inputs_for
from smart_beta.panel import load_panel
from smart_beta.panel.panel import Panel
from smart_beta.search.construction import member_mask_daily, rank_average

ROOT = Path(__file__).resolve().parents[2]
PREREG = ROOT / "docs" / "planning" / "S6_PREREGISTRATION_2026-10-23.md"
POOL = ROOT / "docs" / "planning" / "s6_pool_specs.json"
SELECTION = ROOT / "docs" / "planning" / "s6_selection_is.json"
IS_START, IS_END, DEV_END = date(2016, 1, 29), date(2020, 7, 31), date(2023, 6, 30)
H = 63
K = 3
SCENARIOS = ("TDD", "T0", "TD", "TS")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git_head() -> str:
    return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT).decode().strip()


def composite_from_selection(panel: Panel, selection: dict, rows: np.ndarray) -> np.ndarray:
    mats, signs = [], []
    for pick in selection["picks"][:K]:
        e = parse(pick["expression"])
        mats.append(evaluate(e, inputs_for(panel, e.roles())))
        signs.append(float(pick["sign"]))
    return rank_average(mats, signs, member_mask_daily(panel), rows)


def window_rows(panel: Panel, start: date, end_inclusive: date) -> np.ndarray:
    f_w = panel.formations("w")
    s, e = panel.row_of(start), panel.row_of(end_inclusive)
    return f_w[(f_w >= s) & (f_w + H <= e)]


def read_window(panel: Panel, selection: dict, rows: np.ndarray, fold_end_row: int, placebo: int, seed: int = 0) -> dict:
    comp = composite_from_selection(panel, selection, rows)
    fold = (int(rows[0]), fold_end_row)
    n = len(rows)
    out: dict = {"n_formations": int(n), "first": str(panel.date(int(rows[0]))), "last": str(panel.date(int(rows[-1]))), "scenarios": {}}
    for sc in SCENARIOS:
        r = long_short(comp, panel, scenario=sc, h=H, freq="w", fold=fold)
        net, gross = r.net[:n], r.gross[:n]
        fin = net[np.isfinite(net)]
        t = float(_nw_t_rows(fin[None, :], lags=13, min_n=12)[0]) if fin.size >= 12 else float("nan")
        out["scenarios"][sc] = {
            "mean_net_per_63d": float(fin.mean()) if fin.size else float("nan"), "nw_t_13": t,
            "positive_share": float((fin > 0).mean()) if fin.size else float("nan"), "n": int(fin.size),
            "mean_gross": float(np.nanmean(gross)), "turnover": float(np.nanmean(r.turnover[1:n])),
            "breakeven_bps": float(np.nanmean(gross) / np.nanmean(r.turnover[1:n]) * 1e4) if np.nanmean(r.turnover[1:n]) > 0 else float("nan"),
            "group_means": [float(x) for x in np.nanmean(r.group_means[:n], axis=0)],
        }
    m, t = out["scenarios"]["TDD"]["mean_net_per_63d"], out["scenarios"]["TDD"]["nw_t_13"]
    out["verdict"] = "PASS" if (m > 0 and t >= 1.65) else ("DIRECTION_ONLY" if m > 0 else "FAIL")
    if placebo:
        pool = json.loads(POOL.read_text())["specs"]
        rng = np.random.default_rng(seed)
        means = []
        for _ in range(placebo):
            idx = rng.choice(len(pool), size=K, replace=False)
            sel = {"picks": [{"expression": pool[i]["expression"], "sign": float(rng.choice([-1.0, 1.0]))} for i in idx]}
            c = composite_from_selection(panel, sel, rows)
            r = long_short(c, panel, scenario="TDD", h=H, freq="w", fold=fold)
            means.append(float(np.nanmean(r.net[:n])))
        means = np.array(means)
        out["placebo"] = {"n": int(placebo), "mean_q50": float(np.quantile(means, .5)), "mean_q95": float(np.quantile(means, .95)),
                          "real_percentile": float((means < m).mean())}
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--panel", required=True)
    ap.add_argument("--out", required=True)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run-is", action="store_true")
    g.add_argument("--authorized", action="store_true")
    ap.add_argument("--frozen", default=None, help="JSON with the frozen sha256s {prereg, pool, selection, commit} (required with --authorized)")
    ap.add_argument("--placebo", type=int, default=200)
    a = ap.parse_args(argv)
    panel = load_panel(a.panel)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    hashes = {"prereg": sha256(PREREG), "pool": sha256(POOL), "selection": sha256(SELECTION), "commit": git_head(), "panel": panel.manifest["panel_id"]}
    if a.authorized:
        if not a.frozen:
            raise SystemExit("--authorized needs --frozen <json> with the hashes recorded in DECISIONS.md")
        frozen = json.loads(Path(a.frozen).read_text())
        # The three frozen files and the Panel must match byte for byte; the commit is recorded, not
        # enforced (later unrelated commits must not make the read impossible).
        bad = {k: (hashes[k], frozen.get(k)) for k in ("prereg", "pool", "selection", "panel") if hashes[k] != frozen.get(k)}
        if bad:
            raise SystemExit(f"frozen-hash mismatch, refusing to read T-B: {bad}")
        selection = json.loads(SELECTION.read_text())
        rows = window_rows(panel, IS_END, DEV_END)
        res = read_window(panel, selection, rows, panel.row_of(DEV_END) + 1, a.placebo)
        tag = "TB_READ"
    else:
        # pseudo T-B inside the IS: train before 2019-07-31 (63-session windows closed), test 2019-07-31 .. 2020-07-31
        selection = json.loads(SELECTION.read_text())
        rows = window_rows(panel, date(2019, 7, 31), IS_END)
        res = read_window(panel, selection, rows, panel.row_of(IS_END), min(a.placebo, 20))
        res["note"] = "DRY RUN inside the IS with the frozen IS selection (which saw this window in training): mechanics only, no inference"
        tag = "DRY_RUN_IS"
    report = {"mode": tag, "utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "hashes": hashes, "result": res}
    blob = json.dumps(report, indent=1, sort_keys=True)
    (out / f"s6_{tag.lower()}.json").write_text(blob)
    print(json.dumps({"mode": tag, "verdict": res["verdict"], "TDD": res["scenarios"]["TDD"], "placebo": res.get("placebo"), "content_sha256": hashlib.sha256(blob.encode()).hexdigest()[:16]}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
