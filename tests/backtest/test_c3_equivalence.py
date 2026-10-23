"""Week-2 equivalence: the new expr + backtest path vs the 99 Campaign-3 IS exports.

For every Campaign-3 candidate with a persisted screen export, evaluate its
FactorSpec on the Panel, run the sort under T0 and TS on the IS fold
(TOP_1000, 5 groups, h=21, 10 bps, 1% winsorisation) and compare the
per-period gross and net long-short series with the legacy ``B-T0`` / ``B-TS``
records: the 58 non-event specs in both rolling modes, and the 41 event specs
under both event scenarios (K0 / K1), all at rel 1e-9.

Three legacy semantics this suite pinned down (DECISIONS.md D2): the P-Q
quarantine overlay masks input cells before evaluation; a member whose series
ends exactly on f+h is terminal-affected; realized returns come from
``daily_returns`` (trusted frames drop a few trailing zero-return sessions).
"""

from __future__ import annotations

import glob
import json
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pytest

from smart_beta.backtest import long_short
from smart_beta.expr import evaluate, parse
from smart_beta.expr.inputs import inputs_for
from smart_beta.panel import load_panel

pytestmark = pytest.mark.realdata

EPOCH = date(1970, 1, 1)
IS_START, IS_END = date(2016, 1, 29), date(2020, 7, 31)
EVENT_PREFIX = "event_"


def _c3_root(data_store: Path) -> Path:
    cands = [p for p in (data_store / "campaign3").iterdir() if (p / "screen_cache").is_dir()]
    if not cands:
        pytest.skip("Campaign-3 screen_cache not found")
    return cands[0]


def _load_cases(root: Path):
    by_diag = {}
    for f in glob.glob(str(root / "screen_cache" / "*.export.json")):
        e = json.load(open(f))
        by_diag[e["diagnostics_hash"]] = e["export"]["records"]
    cases = []
    for f in glob.glob(str(root / "diagnostics" / "*.provenance.json")):
        p = json.load(open(f))
        if p["diagnostics_hash"] in by_diag:
            cases.append((p["factor_spec"], by_diag[p["diagnostics_hash"]]))
    cases.sort(key=lambda c: c[0]["id"])
    return cases


@pytest.fixture(scope="module")
def panel(panel_root):
    return load_panel(panel_root)


@pytest.fixture(scope="module")
def is_fold(panel):
    return panel.row_of(IS_START), panel.row_of(IS_END)


@pytest.fixture(scope="module")
def cases(data_store):
    return _load_cases(_c3_root(data_store))


def _records(recs, cell):
    # non-event specs persist 'B-T0'/'B-TS'; event specs 'B-T0-K0'/'B-T0-K1' etc.
    r = next((x for x in recs if x["cell"] == cell), None) or next(x for x in recs if x["cell"] == cell.rsplit("-K", 1)[0])
    return np.asarray(r["gross_series"], dtype=np.float64), np.asarray(r["net_series"], dtype=np.float64), r["periods"]


def _run(spec, panel, fold, mode, event_scenario="K0"):
    expr = parse(spec["expression"])
    roles = expr.roles()
    fac = evaluate(expr, inputs_for(panel, roles, event_scenario=event_scenario), mode=mode)
    out = {}
    for sc in ("T0", "TS"):
        out[sc] = long_short(fac, panel, scenario=sc, h=21, n_groups=5, cost_bps=10.0,
                             winsor_q=0.01, universe=1000, freq="m", fold=fold)
    return roles, out


def _max_rel(a, b):
    m = np.isfinite(a) & np.isfinite(b)
    if not m.any():
        return float("nan")
    return float(np.max(np.abs(a[m] - b[m]) / np.maximum(np.abs(b[m]), 1e-12)))


def test_c3_formations_match(panel, is_fold, cases):
    _, recs = cases[0]
    _, _, periods = _records(recs, "B-T0-K0")
    f_rows = panel.formations("m")
    s, e = is_fold
    got = [str(panel.date(int(r))) for r in f_rows if s <= r < e]
    assert got == periods and len(got) == 54


@pytest.mark.parametrize("mode", ["exact", "legacy"])
def test_c3_non_event_specs_equivalent(panel, is_fold, cases, mode):
    """58 SIMPLE / STD_X_RANK specs: gross and net under T0 and TS."""
    failures = []
    n = 0
    worst = 0.0
    for spec, recs in cases:
        roles, out = _run(spec, panel, is_fold, mode)
        if any(r.startswith(EVENT_PREFIX) for r in roles):
            continue
        n += 1
        for sc in ("T0", "TS"):
            g_exp, n_exp, _ = _records(recs, f"B-{sc}-K0")
            res = out[sc]
            for name, got, exp in (("gross", res.gross, g_exp), ("net", res.net, n_exp)):
                if not np.array_equal(np.isnan(got), np.isnan(exp)):
                    failures.append((spec["id"], sc, name, "nan-pattern"))
                    continue
                rel = _max_rel(got, exp)
                worst = max(worst, rel)
                if rel > 1e-9:
                    failures.append((spec["id"], sc, name, f"rel={rel:.2e}"))
    assert n == 58, n
    assert not failures, f"{len(failures)} mismatches, worst rel {worst:.2e}: {failures[:8]}"


def test_weekly_grid_runs(panel, is_fold, cases):
    """The weekly formation grid evaluates end to end with a plausible coverage."""
    spec, _ = next(c for c in cases if c[0]["id"] == "dv_impulse_5_21")
    expr = parse(spec["expression"])
    fac = evaluate(expr, inputs_for(panel, expr.roles()))
    res = long_short(fac, panel, scenario="TD", h=21, freq="w", fold=is_fold)
    assert 200 <= len(res.formations) <= 260          # ~4.3 weekly formations per IS month
    assert np.isfinite(res.gross).mean() > 0.95
    assert (res.n_sortable > 900).all()
    assert np.all(np.diff(res.formations) > 0)


def test_c3_event_specs_equivalent(panel, is_fold, cases):
    """41 EVENT_SIMPLE specs: K0 and K1 scenarios, T0 and TS, gross and net."""
    failures = []
    n = 0
    worst = 0.0
    for spec, recs in cases:
        expr = parse(spec["expression"])
        if not any(r.startswith(EVENT_PREFIX) for r in expr.roles()):
            continue
        n += 1
        for ks in ("K0", "K1"):
            _, out = _run(spec, panel, is_fold, "exact", event_scenario=ks)
            for sc in ("T0", "TS"):
                g_exp, n_exp, _ = _records(recs, f"B-{sc}-{ks}")
                res = out[sc]
                for name, got, exp in (("gross", res.gross, g_exp), ("net", res.net, n_exp)):
                    if not np.array_equal(np.isnan(got), np.isnan(exp)):
                        failures.append((spec["id"], ks, sc, name, "nan-pattern", int(np.isnan(got).sum()), int(np.isnan(exp).sum())))
                        continue
                    rel = _max_rel(got, exp)
                    worst = max(worst, rel)
                    if rel > 1e-9:
                        failures.append((spec["id"], ks, sc, name, f"rel={rel:.2e}"))
    assert n == 41, n
    assert not failures, f"{len(failures)} mismatches, worst rel {worst:.2e}: {failures[:10]}"
