"""Offline replay of the Campaign-4 M1-e runs on the explore engine.

For every run directory (``<run_root>/<arm>_<origin>/executor_state.json``):

1. load the persisted pool (proposals, statuses, metrics);
2. evaluate every proposal that the run evaluated (status EVALUATED or
   NOT_ASSESSED with metrics) on the Panel;
3. **equivalence**: the training-window B-T0 / B-TS net mean and HAC t must
   reproduce the persisted ``b-t0_*`` / ``b-ts_*`` metrics;
4. **re-selection**: rank the VALID candidates by the training B-TD EWC t
   (the explore-tier statistic) and report the pick, the top-5 and their
   test-window statistics next to the legacy L-TD pick.

Usage::

    python -m smart_beta.search.replay_m1e --run-root ../data_store/campaign4/c4m1e_runs/run_root \
        --legacy-out ../data_store/campaign4/c4m1e_runs --panel <panel dir> --out <report dir>
"""

from __future__ import annotations

import argparse
import json
import time
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np

from smart_beta.panel import load_panel
from smart_beta.search.pool import load_executor_pool, status_counts
from smart_beta.search.walkforward import evaluate_candidates, run_origin, spec_hash

IS_START, IS_END = date(2016, 1, 29), date(2020, 7, 31)
ORIGINS = {"W1": date(2018, 7, 31), "W2": date(2019, 7, 31)}
RUNS = ("treatment_W1", "treatment_W2", "control_W1", "control_W2")


def _legacy_selection(legacy_out: Path, arm: str, origin: str) -> dict[str, Any] | None:
    p = legacy_out / f"out_{arm}" / f"selection_{arm}_{origin}.json"
    return json.loads(p.read_text()) if p.is_file() else None


def _legacy_report_run(legacy_out: Path, arm: str, origin: str) -> dict[str, Any] | None:
    p = legacy_out / f"out_{arm}" / "c4_walkforward_report.json"
    if not p.is_file():
        return None
    rep = json.loads(p.read_text())
    for r in rep.get("runs", []):
        if r.get("arm") == arm and r.get("origin") == origin:
            return r
    return None


def replay_run(run_dir: Path, panel, legacy_out: Path, cache: dict, log, rank_scenario: str = "TDD") -> dict[str, Any]:
    arm, origin = run_dir.name.rsplit("_", 1)
    cut = ORIGINS[origin]
    pool = load_executor_pool(run_dir / "executor_state.json")
    counts = status_counts(pool)
    evaluated = [p for p in pool if p.metrics]           # the run computed B metrics for these
    fold = (panel.row_of(IS_START), panel.row_of(IS_END))
    t0 = time.time()
    results = evaluate_candidates([p.factor_spec for p in evaluated], panel, fold=fold, cache=cache, log=log)
    t_eval = time.time() - t0
    wf = run_origin(results, panel, cut, rank_scenario=rank_scenario)
    by_hash = {c["spec_hash"]: c for c in wf.candidates}
    RS = rank_scenario

    # 3. equivalence of training B-T0 / B-TS metrics
    eq_rows = []
    worst_mean = worst_t = 0.0
    n_cmp = 0
    for p, r in zip(evaluated, results):
        c = by_hash[r.spec_hash]
        if r.error:
            eq_rows.append({"spec_id": p.spec_id, "status": p.status, "error": r.error})
            continue
        row = {"spec_id": p.spec_id, "proposal_id": p.proposal_id, "status": p.status}
        # non-event specs persist 'b-t0_*' / 'b-ts_*'; event specs 'b-t0-k0_*' / 'b-t0-k1_*' etc.
        pairs = [("T0", "b-t0"), ("TS", "b-ts")] if not r.is_event else [("T0", "b-t0-k0"), ("TS", "b-ts-k0"), ("T0_K1", "b-t0-k1"), ("TS_K1", "b-ts-k1")]
        for sc, name in pairs:
            tr = c["training"][sc]
            for stat, key in (("mean", f"{name}_net_long_short_mean"), ("nw_t", f"{name}_hac_t")):
                if key in p.metrics:
                    exp, n_exp = p.metrics[key]
                    got = tr[stat]
                    d = abs(got - exp) if np.isfinite(got) and np.isfinite(exp) else (0.0 if (not np.isfinite(got) and not np.isfinite(exp)) else float("inf"))
                    row[f"{key}:legacy"] = exp
                    row[f"{key}:new"] = got
                    row[f"{key}:absdiff"] = d
                    row[f"{key}:n"] = (tr["n"], n_exp)
                    n_cmp += 1
                    if stat == "mean":
                        worst_mean = max(worst_mean, d)
                    else:
                        worst_t = max(worst_t, d)
        eq_rows.append(row)

    # 4. re-selection vs legacy
    legacy_sel = _legacy_selection(legacy_out, arm, origin)
    legacy_run = _legacy_report_run(legacy_out, arm, origin)
    hash_to_pid = {spec_hash(p.factor_spec): p.proposal_id for p in evaluated}
    pid_to_hash = {v: k for k, v in hash_to_pid.items()}
    top5 = []
    for rank, h in enumerate(wf.ranking[:5], 1):
        c = by_hash[h]
        top5.append({"rank": rank, "spec_id": c["spec_id"], "proposal_id": hash_to_pid.get(h), "rank_stat_btd_ewc": c["rank_stat"],
                     "test_TD": c["test"][RS], "training_TD": c["training"][RS], "test_T0": c["test"]["T0"], "test_TD_legacy": c["test"]["TD"]})
    legacy_pick = None
    if legacy_sel:
        lp = legacy_sel["selection"]["proposal_id"]
        lh = pid_to_hash.get(lp)
        lc = by_hash.get(lh) if lh else None
        legacy_pick = {"proposal_id": lp, "legacy_rank_stat_ltd": legacy_sel["selection"]["rank_stat"],
                       "spec_id": lc["spec_id"] if lc else None,
                       "new_rank_stat_btd": lc["rank_stat"] if lc else None,
                       "new_rank": (wf.ranking.index(lh) + 1) if lh in wf.ranking else None,
                       "test_TD_new": lc["test"][RS] if lc else None}
    # rank correlation legacy L-TD stat vs new B-TD stat over the common VALID set
    spearman = None
    if legacy_run and legacy_sel:
        pass
    legacy_ranks = {}
    if legacy_sel:
        for item in legacy_sel.get("training_ranks_1_5", []):
            legacy_ranks[item["proposal_id"]] = item["rank_stat"]
    return {
        "run": run_dir.name, "arm": arm, "origin": origin, "cut": str(cut), "rank_scenario": RS,
        "pool_counts": counts, "n_evaluated_specs": len(evaluated), "n_unique_specs": len({r.spec_hash for r in results}),
        "eval_seconds": round(t_eval, 1), "n_train": wf.n_train, "n_test": wf.n_test,
        "equivalence": {"n_compared": n_cmp, "worst_abs_diff_mean": worst_mean, "worst_abs_diff_t": worst_t, "rows": eq_rows},
        "valid_candidates": len(wf.ranking),
        "selected_btd": top5[0] if top5 else None, "top5_btd": top5,
        "legacy_pick_ltd": legacy_pick,
        "legacy_counts": (legacy_run or {}).get("counts"),
        "legacy_training_ranks_1_5": legacy_sel.get("training_ranks_1_5") if legacy_sel else None,
        "candidates": wf.candidates,
    }


def render_markdown(reports: list[dict[str, Any]]) -> str:
    lines = ["# M1-e offline replay on the explore engine", ""]
    for r in reports:
        lines += [f"## {r['run']} (cut {r['cut']}; train {r['n_train']} / test {r['n_test']} formations; rank/test scenario {r.get('rank_scenario', 'TD')})", ""]
        lines += [f"- pool: {r['pool_counts']}", f"- legacy counts: {r['legacy_counts']}",
                  f"- evaluated {r['n_evaluated_specs']} specs ({r['n_unique_specs']} unique) in {r['eval_seconds']} s",
                  f"- equivalence of training B-T0/B-TS mean and HAC t vs persisted metrics: {r['equivalence']['n_compared']} values, "
                  f"worst |Δmean| = {r['equivalence']['worst_abs_diff_mean']:.2e}, worst |Δt| = {r['equivalence']['worst_abs_diff_t']:.2e}",
                  f"- VALID candidates under the B-TD EWC rank statistic: {r['valid_candidates']}", ""]
        lp = r["legacy_pick_ltd"]
        if lp:
            t = lp["test_TD_new"] or {}
            lines += [f"- legacy pick (L-TD rank stat {lp['legacy_rank_stat_ltd']:.3f}): `{lp['spec_id']}` -> new B-{r.get('rank_scenario', 'TD')} rank stat "
                      f"{(lp['new_rank_stat_btd'] if lp['new_rank_stat_btd'] is not None else float('nan')):.3f}, new rank {lp['new_rank']}; "
                      f"test TD: mean {t.get('mean', float('nan'))*100:.3f}%/period, EWC t {t.get('ewc_t', float('nan')):.2f}, n {t.get('n')}", ""]
        rs = r.get("rank_scenario", "TD")
        lines += [f"| rank | spec | training B-{rs} EWC t | test {rs} mean %/period | test {rs} EWC t | test positive share | test T0 mean | test TD(legacy) mean |", "|---|---|---|---|---|---|---|---|"]
        for c in r["top5_btd"]:
            t = c["test_TD"]
            t0 = c.get("test_T0", {}).get("mean", float("nan"))
            tl = c.get("test_TD_legacy", {}).get("mean", float("nan"))
            lines.append(f"| {c['rank']} | `{c['spec_id']}` | {c['rank_stat_btd_ewc']:.3f} | {t['mean']*100:.3f} | {t['ewc_t']:.2f} | {t['positive_share']:.2f} | {t0*100:.3f} | {tl*100:.3f} |")
        lines.append("")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run-root", required=True)
    ap.add_argument("--legacy-out", required=True)
    ap.add_argument("--panel", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--runs", nargs="*", default=list(RUNS))
    ap.add_argument("--rank-scenario", default="TDD", choices=("T0", "TD", "TDD"))
    a = ap.parse_args(argv)
    panel = load_panel(a.panel)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    cache: dict = {}
    reports = []
    t0 = time.time()

    def log(msg: str) -> None:
        print(f"[{time.time() - t0:6.0f}s] {msg}", flush=True)

    for name in a.runs:
        log(f"replaying {name}")
        rep = replay_run(Path(a.run_root) / name, panel, Path(a.legacy_out), cache, log, rank_scenario=a.rank_scenario)
        reports.append(rep)
        log(f"{name}: equivalence worst |Δmean| {rep['equivalence']['worst_abs_diff_mean']:.2e}, |Δt| {rep['equivalence']['worst_abs_diff_t']:.2e}; "
            f"VALID {rep['valid_candidates']}; pick {rep['selected_btd']['spec_id'] if rep['selected_btd'] else None}")
    (out / "m1e_replay.json").write_text(json.dumps(reports, indent=1, default=float))
    (out / "m1e_replay.md").write_text(render_markdown(reports))
    log(f"wrote {out}/m1e_replay.{{json,md}}; unique specs evaluated {len(cache)}; total {time.time() - t0:.0f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
