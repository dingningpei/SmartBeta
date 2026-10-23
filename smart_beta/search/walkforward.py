"""Walk-forward evaluation of candidate specs on the explore engine.

For one origin (``cut`` formation date) every candidate is evaluated once on
the IS fold; the training statistics use formations ``< cut`` and the test
statistics formations ``>= cut`` (legacy ``ranking.window_series`` rule).

Statistics (all on the net long-short B series, monthly grid):
* training: mean, Newey-West t (6 lags), EWC t (needs >= 24 periods);
* test: mean, positive share, EWC t when >= 24 periods.
Scenarios: T0, TS, TD, TDD (explore-tier headline, D7/D8); for event specs the
series are computed under K0 and K1 and the rank statistic takes the minimum.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Callable, Mapping, Sequence

import numpy as np

from smart_beta.backtest import ewc_t, long_short, mean_nw_t
from smart_beta.expr import evaluate, parse
from smart_beta.expr.inputs import inputs_for
from smart_beta.panel.panel import Panel

SCENARIOS = ("T0", "TS", "TD", "TDD")


def spec_hash(spec: Mapping[str, Any]) -> str:
    return hashlib.sha256(json.dumps(spec, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


@dataclass
class CandidateResult:
    spec_id: str
    spec_hash: str
    is_event: bool
    scenarios: dict[str, np.ndarray]           # "T0"/"TS"/"TD" (+ "T0_K1"... for event specs): net series over fold formations
    gross: dict[str, np.ndarray]
    formations: np.ndarray                      # panel rows
    error: str | None = None

    def series(self, scenario: str, k: str = "K0") -> np.ndarray:
        key = scenario if k == "K0" else f"{scenario}_K1"
        return self.scenarios.get(key, self.scenarios[scenario])


def evaluate_candidates(
    specs: Sequence[Mapping[str, Any]],
    panel: Panel,
    *,
    fold: tuple[int, int],
    freq: str = "m",
    h: int = 21,
    n_groups: int = 5,
    cost_bps: float = 10.0,
    universe: int = 1000,
    cache: dict[str, CandidateResult] | None = None,
    log: Callable[[str], None] | None = None,
) -> list[CandidateResult]:
    """Evaluate each spec once (memoised by spec hash) under every scenario."""
    cache = {} if cache is None else cache
    out: list[CandidateResult] = []
    for i, spec in enumerate(specs):
        hsh = spec_hash(spec)
        if hsh in cache:
            out.append(cache[hsh])
            continue
        sid = str(spec.get("id", hsh[:12]))
        try:
            expr = parse(spec["expression"])
            roles = expr.roles()
            is_event = any(r.startswith("event_") for r in roles)
            scen: dict[str, np.ndarray] = {}
            gross: dict[str, np.ndarray] = {}
            formations = None
            for ks in (("K0", "K1") if is_event else ("K0",)):
                fac = evaluate(expr, inputs_for(panel, roles, event_scenario=ks))
                for sc in SCENARIOS:
                    r = long_short(fac, panel, scenario=sc, h=h, n_groups=n_groups, cost_bps=cost_bps,
                                   universe=universe, freq=freq, fold=fold)
                    key = sc if ks == "K0" else f"{sc}_K1"
                    scen[key] = r.net
                    gross[key] = r.gross
                    formations = r.formations
            res = CandidateResult(sid, hsh, is_event, scen, gross, formations)
        except Exception as exc:  # noqa: BLE001 - a bad spec is a result, not a crash
            res = CandidateResult(sid, hsh, False, {}, {}, np.zeros(0, dtype=np.int32), error=f"{type(exc).__name__}: {exc}")
        cache[hsh] = res
        out.append(res)
        if log and (i + 1) % 10 == 0:
            log(f"evaluated {i + 1}/{len(specs)}")
    return out


def _stats(values: np.ndarray) -> dict[str, Any]:
    v = np.asarray(values, dtype=np.float64)
    fin = v[np.isfinite(v)]
    n = int(fin.size)
    mean, nw_t, _ = mean_nw_t(fin) if n >= 2 else (float("nan"), float("nan"), n)
    e = ewc_t(fin) if n >= 24 else None
    return {
        "n": n,
        "mean": float(fin.mean()) if n else float("nan"),
        "positive_share": float((fin > 0).mean()) if n else float("nan"),
        "nw_t": nw_t,
        "ewc_t": (e.t if e is not None and e.failure is None else float("nan")),
        "ewc_status": ("VALID" if e is not None and e.failure is None else (e.failure if e is not None else "INSUFFICIENT_SAMPLE")),
    }


@dataclass
class WalkforwardRun:
    cut: date
    cut_row: int
    n_train: int
    n_test: int
    candidates: list[dict[str, Any]]       # per candidate: training/test stats per scenario, rank stat
    ranking: list[str]                      # spec hashes ordered by rank stat (desc), VALID only
    selected: str | None                    # spec hash of the m=1 pick


def run_origin(
    results: Sequence[CandidateResult],
    panel: Panel,
    cut: date,
    *,
    rank_scenario: str = "TDD",
) -> WalkforwardRun:
    """Training/test split at ``cut`` and the m=1 selection by the training EWC t.

    Rank statistic = EWC t of the training-window net ``rank_scenario`` series
    (minimum over K0/K1 for event specs); VALID only when every needed cell has
    >= 24 training periods and a computable EWC.
    """
    cut_row = panel.row_of(cut)
    cands: list[dict[str, Any]] = []
    for r in results:
        if r.error or r.formations.size == 0:
            cands.append({"spec_id": r.spec_id, "spec_hash": r.spec_hash, "rank_status": "ERROR", "rank_stat": float("nan"), "error": r.error})
            continue
        train = r.formations < cut_row
        test = ~train
        entry: dict[str, Any] = {"spec_id": r.spec_id, "spec_hash": r.spec_hash, "is_event": r.is_event, "training": {}, "test": {}}
        for key, series in r.scenarios.items():
            entry["training"][key] = _stats(series[train])
            entry["test"][key] = _stats(series[test])
        keys = [rank_scenario] + ([f"{rank_scenario}_K1"] if r.is_event else [])
        ts = [entry["training"][k] for k in keys]
        if all(s["ewc_status"] == "VALID" for s in ts):
            entry["rank_status"] = "VALID"
            entry["rank_stat"] = float(min(s["ewc_t"] for s in ts))
        else:
            entry["rank_status"] = next(s["ewc_status"] for s in ts if s["ewc_status"] != "VALID")
            entry["rank_stat"] = float("nan")
        cands.append(entry)
    valid = [c for c in cands if c["rank_status"] == "VALID"]
    # ties -> earlier candidate (stable sort on negative stat)
    valid_sorted = sorted(valid, key=lambda c: -c["rank_stat"])
    ranking = [c["spec_hash"] for c in valid_sorted]
    n_train = int((results[0].formations < cut_row).sum()) if results and results[0].formations.size else 0
    n_test = int((results[0].formations >= cut_row).sum()) if results and results[0].formations.size else 0
    return WalkforwardRun(cut, cut_row, n_train, n_test, cands, ranking, ranking[0] if ranking else None)
