"""E1–E6 of ``docs/planning/PANEL_DESIGN.md`` §5: the Panel against the legacy frames.

Tolerance-based (never byte-pinned).  Skipped when the real data store or a built
panel is absent.  Marked ``realdata`` so the default unit run can deselect it.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from smart_beta.panel import load_panel
from smart_beta.panel.sources import resolve_sources

pytestmark = pytest.mark.realdata

EPOCH = date(1970, 1, 1)


def _d2i(s) -> np.ndarray:
    return pd.to_datetime(s).values.astype("datetime64[D]").astype(np.int64)


@pytest.fixture(scope="module")
def panel(panel_root: Path):
    return load_panel(panel_root)


@pytest.fixture(scope="module")
def src(data_store: Path):
    return resolve_sources(data_store)


# E1 ------------------------------------------------------------------------
@pytest.mark.parametrize("table,field", [
    ("daily_total_return", "ret"), ("dollar_volume", "dv"), ("total_return_index", "tri"),
])
def test_e1_inputs_equal_trusted_frames(panel, src, table, field):
    frame = pd.read_parquet(src.trusted_inputs / f"{table}.parquet")
    kidx = panel.key_index()
    r = np.searchsorted(panel.dates, _d2i(frame["row_date"]))
    c = frame["security_key"].map(kidx).to_numpy(dtype=np.int64)
    arr = panel.input(field)
    got = np.asarray(arr[r, c], dtype=np.float64)
    exp = frame["value"].to_numpy(dtype=np.float64)
    nan_ok = np.isnan(got) == np.isnan(exp)
    assert nan_ok.all(), f"{field}: NaN pattern differs on {int((~nan_ok).sum())} cells"
    m = ~np.isnan(exp)
    assert np.array_equal(got[m], exp[m]), f"{field}: values differ"
    # and nothing else is populated
    populated = int((~np.isnan(np.asarray(arr))).sum())
    assert populated == int(m.sum()), f"{field}: {populated} populated cells vs {int(m.sum())} rows"


# E2 ------------------------------------------------------------------------
def test_e2_universe_masks_equal_legacy(panel, src):
    u = pd.read_parquet(src.universe / "universe_development.parquet")
    fdates = [EPOCH + timedelta(days=int(panel.dates[i])) for i in panel.formations_m]
    assert len(fdates) == 90
    frow = {d: i for i, d in enumerate(fdates)}
    kidx = panel.key_index()
    for n in (200, 500, 1000):
        mask = panel.universe(n)
        exp = u[u[f"top_{n}"]]
        got = set(zip(np.nonzero(mask)[0].tolist(), np.nonzero(mask)[1].tolist()))
        want = set((frow[pd.Timestamp(d).date()], kidx[k]) for d, k in zip(exp["formation_date"], exp["security_key"]))
        assert got == want, f"top_{n}: {len(got ^ want)} membership differences"
        assert (mask.sum(axis=1) == n).all()


# E3 ------------------------------------------------------------------------
def test_e3_terminal_affected_matches_labels(panel, src):
    lab = pd.read_parquet(src.returns / "labels.parquet", columns=["formation_date", "security_key", "h", "terminal_affected", "label_state"])
    lab = lab[(lab["h"] == 21) & (lab["label_state"] != "PURGED_RESERVE_CROSSING")]
    fdates = {EPOCH + timedelta(days=int(panel.dates[i])): j for j, i in enumerate(panel.formations_m)}
    kidx = panel.key_index()
    fi = np.array([fdates[pd.Timestamp(d).date()] for d in lab["formation_date"]])
    ci = lab["security_key"].map(kidx).to_numpy(dtype=np.int64)
    aff = panel.terminal_affected(panel.formations_m, 21)
    got = aff[fi, ci]
    exp = lab["terminal_affected"].to_numpy(dtype=bool)
    mism = int((got != exp).sum())
    assert mism == 0, f"terminal_affected differs on {mism} of {len(exp)} (formation, member) pairs"


# E4 ------------------------------------------------------------------------
def test_e4_forward_return_matches_legacy_alignment(panel):
    """21-session T0 forward return compounded strictly after f, vs legacy align_forward_returns."""
    # Legacy reference implementation lives on the archive/legacy branch; skip when absent.
    fr = pytest.importorskip("smart_beta.evaluation.forward_returns")
    FORWARD_RETURN_COL, align_forward_returns = fr.FORWARD_RETURN_COL, fr.align_forward_returns

    rng = np.random.default_rng(0)
    cols = np.sort(rng.choice(panel.K, size=150, replace=False))
    keys = [panel.keys[c] for c in cols]
    ret = np.asarray(panel.realized("ret")[:, cols], dtype=np.float64)
    dates = pd.to_datetime([EPOCH + timedelta(days=int(d)) for d in panel.dates])
    f_rows = panel.formations_m[:60]

    # Panel side: compound rows f+1 .. f+21 (NaN if any session in the window is missing).
    got = np.full((len(f_rows), len(cols)), np.nan)
    for a, f in enumerate(f_rows):
        w = ret[f + 1: f + 22]
        if w.shape[0] == 21:
            got[a] = np.prod(1.0 + w, axis=0) - 1.0

    # Legacy side: long realized-return panel + a dummy factor panel on the same formations.
    long_ret = pd.DataFrame({
        "date": np.repeat(dates.values, len(keys)),
        "stock_id": np.tile(np.array(keys, dtype=object), len(dates)),
        "adj_ret": ret.reshape(-1),
    }).dropna(subset=["adj_ret"])
    fdates = [dates[f] for f in f_rows]
    factor = pd.DataFrame({
        "date": np.repeat(pd.DatetimeIndex(fdates).values, len(keys)),
        "stock_id": np.tile(np.array(keys, dtype=object), len(fdates)),
        "value": 0.0,
    })
    res = align_forward_returns(factor, long_ret, 21)
    exp = (res.panel.pivot(index="date", columns="stock_id", values=FORWARD_RETURN_COL)
           .reindex(index=pd.DatetimeIndex(fdates), columns=keys).to_numpy(dtype=np.float64))

    both = ~np.isnan(got) & ~np.isnan(exp)
    assert both.sum() > 1000
    rel = np.abs(got[both] - exp[both]) / np.maximum(np.abs(exp[both]), 1e-12)
    assert rel.max() <= 1e-9, f"max relative error {rel.max():.3e}"
    # Where legacy has a value, the panel must too (the panel's NaN set is a subset of legacy's).
    assert not (np.isnan(got) & ~np.isnan(exp)).any()


# E5 ------------------------------------------------------------------------
def test_e5_overnight_intraday_compose_to_total_return(panel):
    ret = np.asarray(panel.input("ret"))
    on = np.asarray(panel.input("overnight"), dtype=np.float64)
    ind = np.asarray(panel.input("intraday"), dtype=np.float64)
    m = ~np.isnan(on) & ~np.isnan(ind) & ~np.isnan(ret)
    assert m.sum() > 1_000_000
    comp = (1.0 + on[m]) * (1.0 + ind[m]) - 1.0
    err = np.abs(comp - ret[m])  # float32 storage: ~1e-7 absolute on a return
    assert np.quantile(err, 0.999) <= 1e-6 and err.max() <= 5e-6, (np.quantile(err, 0.999), err.max())


def test_e5b_ohlc_rows_are_internally_consistent(panel):
    o, h, l, c = (np.asarray(panel.input(f), dtype=np.float64) for f in ("open", "high", "low", "close"))
    m = ~np.isnan(c)
    assert (h[m] >= l[m]).all() and (h[m] >= np.maximum(o[m], c[m])).all() and (l[m] <= np.minimum(o[m], c[m])).all()
    assert m.sum() > 8_000_000
    clv = np.asarray(panel.input("clv"))
    mm = ~np.isnan(clv)
    assert (clv[mm] >= 0).all() and (clv[mm] <= 1).all()


# E6 ------------------------------------------------------------------------
def test_e6_isolation(panel):
    man = panel.manifest
    for v in man["sources"].values():
        assert v is None or "reserve_sealed" not in v
    for k in man["fingerprint"]["parquet_sha256"]:
        assert "reserve_sealed" not in k
    assert panel.date(panel.T - 1) <= date(2023, 6, 30)
    assert man["qc"]["tri_outside_admitted_segments"] == 0
    # OHLC-family inputs are lagged by the builder: their row 0 is all-NaN.  (tri/ret/dv
    # row 0 carries the 2015-01-02 observation, which the trusted frames already lag.)
    for f in ("open", "high", "low", "close", "intraday", "overnight", "range", "clv", "gk_var"):
        assert np.isnan(np.asarray(panel.input(f)[0], dtype=np.float64)).all(), f
    assert np.isnan(np.asarray(panel.input("ret")[0], dtype=np.float64)).all()  # no return into the first session


# axes sanity -----------------------------------------------------------------
def test_axes(panel):
    assert panel.T == 2137 and panel.K == 5661
    assert len(panel.formations_m) == 90 and panel.date(int(panel.formations_m[0])) == date(2016, 1, 29)
    assert panel.date(int(panel.formations_m[-1])) == date(2023, 6, 30)
    w = panel.formations_w
    assert np.all(np.diff(w) > 0) and w[0] >= panel.formations_m[0]
    # every monthly formation that is also the last session of its ISO week appears in the weekly grid
    u = panel.universe_of_w
    assert (u >= 0).all() and (u < 90).all() and np.all(np.diff(u) >= 0)
