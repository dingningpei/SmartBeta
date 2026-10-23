"""Terminal scenarios and sign symmetry (DECISIONS.md D7).

Negating a factor must mirror the long-short under T0 (gross(f) + gross(-f) = 0
up to rank ties).  TDD (tau only on distress-like terminations) must stay within
a few basis points of that; TD (tau on every termination) is documented to be
asymmetric because deal targets concentrate in the extreme quintiles.
"""

from __future__ import annotations

from datetime import date

import numpy as np
import pytest

from smart_beta.atlas.templates import enumerate_templates
from smart_beta.backtest import long_short
from smart_beta.backtest.sort import distress_terminal
from smart_beta.expr import evaluate, parse
from smart_beta.expr.inputs import inputs_for
from smart_beta.panel import load_panel

pytestmark = pytest.mark.realdata


@pytest.fixture(scope="module")
def panel(panel_root):
    return load_panel(panel_root)


@pytest.fixture(scope="module")
def fold(panel):
    return panel.row_of(date(2016, 1, 29)), panel.row_of(date(2020, 7, 31))


def _factor(panel, spec_id):
    e = parse(next(s for s in enumerate_templates() if s.spec_id == spec_id).expression)
    return evaluate(e, inputs_for(panel, e.roles()))


@pytest.mark.parametrize("spec_id", ["dv_5_10", "ret_std_63", "tri_0_21"])
def test_t0_and_tdd_are_sign_symmetric(panel, fold, spec_id):
    fac = _factor(panel, spec_id)
    for sc, tol in (("T0", 2e-5), ("TDD", 1e-4)):
        a = long_short(fac, panel, scenario=sc, freq="w", fold=fold)
        b = long_short(-fac, panel, scenario=sc, freq="w", fold=fold)
        s = np.nanmean(a.gross + b.gross)
        assert abs(s) < tol, (spec_id, sc, s)


def test_td_is_asymmetric_on_volume_spikes(panel, fold):
    fac = _factor(panel, "dv_5_10")
    a = long_short(fac, panel, scenario="TD", freq="w", fold=fold)
    b = long_short(-fac, panel, scenario="TD", freq="w", fold=fold)
    assert np.nanmean(a.gross + b.gross) < -0.005   # both orientations lose under TD


def test_distress_terminals_are_rare(panel):
    d = distress_terminal(panel)
    n_end = int((panel.last_session < panel.T).sum())
    assert 0 < d.sum() < 0.1 * n_end, (int(d.sum()), n_end)
