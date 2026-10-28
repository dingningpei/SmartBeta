"""``backtest.keyed.long_short_masked`` and the ``sort.long_short`` wrapper vs the frozen
pre-v2 ``sort.long_short`` (``reference_sort.py``; DECISIONS.md D18, CLAUDE.md §5 step 6).

Both entry points must reproduce T0 / TD / TDD (and TS = TD's mask with d = -1)
bit for bit on the IS fold, on both grids used by Campaign-5 (monthly h = 21,
weekly h = 63).
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from smart_beta.atlas.templates import enumerate_templates
from smart_beta.backtest import long_short
from smart_beta.backtest.keyed import edgar_mask, long_short_masked, standard_masks
from smart_beta.expr import evaluate, parse
from smart_beta.expr.inputs import inputs_for
from smart_beta.panel import load_panel
from tests.backtest.reference_sort import reference_long_short

pytestmark = pytest.mark.realdata

EXITS_V2 = Path(__file__).resolve().parents[2] / "docs" / "exit_classification_2026-10-26" / "out_v2" / "exits.csv"
FIELDS = ("formations", "gross", "net", "turnover", "group_means", "n_sortable", "n_returns", "groups")


@pytest.fixture(scope="module")
def panel(panel_root):
    return load_panel(panel_root)


@pytest.fixture(scope="module")
def fold(panel):
    return panel.row_of(date(2016, 1, 29)), panel.row_of(date(2020, 7, 31))


def _factor(panel, spec_id):
    e = parse(next(s for s in enumerate_templates() if s.spec_id == spec_id).expression)
    return evaluate(e, inputs_for(panel, e.roles()))


def _assert_same(got, exp, label):
    for name in FIELDS:
        np.testing.assert_array_equal(getattr(got, name), getattr(exp, name), err_msg=f"{label}: {name}")


@pytest.mark.parametrize("spec_id", ["dv_5_10", "ret_std_63", "tri_0_21"])
@pytest.mark.parametrize("freq,h", [("m", 21), ("w", 63)])
def test_standard_masks_reproduce_sort(panel, fold, spec_id, freq, h):
    fac = _factor(panel, spec_id)
    got = long_short_masked(fac, panel, standard_masks(panel), h=h, freq=freq, fold=fold)
    for sc in ("T0", "TD", "TDD"):
        ref = reference_long_short(fac, panel, scenario=sc, h=h, freq=freq, fold=fold)
        _assert_same(got[sc], ref, f"{spec_id}/{freq}{h}/{sc}/masked")
        _assert_same(long_short(fac, panel, scenario=sc, h=h, freq=freq, fold=fold), ref, f"{spec_id}/{freq}{h}/{sc}/wrapper")
    ref = reference_long_short(fac, panel, scenario="TS", h=h, freq=freq, fold=fold)
    ts = long_short_masked(fac, panel, {"TS": standard_masks(panel)["TD"]}, h=h, freq=freq, fold=fold, d=-1.0)["TS"]
    _assert_same(ts, ref, f"{spec_id}/{freq}{h}/TS/masked")
    _assert_same(long_short(fac, panel, scenario="TS", h=h, freq=freq, fold=fold), ref, f"{spec_id}/{freq}{h}/TS/wrapper")


@pytest.mark.parametrize("sc", ["T0", "TS", "TD", "TDD"])
def test_wrapper_full_sample_no_fold(panel, sc):
    """Whole panel (no fold purge), non-default knobs: the wrapper still matches the reference."""
    fac = _factor(panel, "ret_std_63")
    kw = dict(scenario=sc, h=10, n_groups=10, cost_bps=25.0, winsor_q=0.02, universe=500)
    _assert_same(long_short(fac, panel, **kw), reference_long_short(fac, panel, **kw), f"full/{sc}")


def test_negated_factor_reproduces_sort(panel, fold):
    """The S6 picks enter with sign -1; the masked engine must agree on negated factors too."""
    fac = -_factor(panel, "dv_5_10")
    got = long_short_masked(fac, panel, standard_masks(panel), h=63, freq="w", fold=fold)
    _assert_same(got["TDD"], reference_long_short(fac, panel, scenario="TDD", h=63, freq="w", fold=fold), "neg/TDD")


def test_edgar_mask_matches_exits_csv(panel):
    x = pd.read_csv(EXITS_V2)
    mask, covered = edgar_mask(panel, EXITS_V2)
    ends = panel.last_session < panel.T
    assert covered.sum() == len(x) == 368
    assert not (mask & ~ends).any()
    assert int((mask & covered).sum()) == int((x["tau_C"] != 0).sum())
    assert set(x.loc[x["tau_C"] != 0, "cls"]) <= {"BANKRUPTCY", "LISTING_FAILURE", "UNCLASSIFIED", "FOREIGN_FILER", "UNMAPPED"}


def test_members_restriction(panel, fold):
    fac = _factor(panel, "ret_std_63")
    masks = standard_masks(panel)
    base = long_short_masked(fac, panel, masks, h=21, freq="m", fold=fold)
    every = long_short_masked(fac, panel, masks, h=21, freq="m", fold=fold, members=np.ones(panel.K, dtype=bool))
    for sc in masks:
        _assert_same(every[sc], base[sc], f"all-members/{sc}")
    half = np.arange(panel.K) % 2 == 0
    sub = long_short_masked(fac, panel, masks, h=21, freq="m", fold=fold, members=half)["T0"]
    assert not sub.groups[:, ~half].any()
    assert (sub.n_sortable < base["T0"].n_sortable).all() and (sub.n_sortable > 0).all()
