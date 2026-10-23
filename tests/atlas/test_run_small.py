"""Real-data smoke test of the atlas runner on a handful of specs."""

from __future__ import annotations

import pytest

from smart_beta.atlas import run_atlas
from smart_beta.atlas.report import load_atlas, template_summary
from smart_beta.atlas.templates import enumerate_templates
from smart_beta.panel import load_panel
from tests.panel.conftest import data_store, panel_root  # noqa: F401

pytestmark = pytest.mark.realdata


def test_atlas_runs_on_a_few_specs(panel_root, tmp_path):
    panel = load_panel(panel_root)
    specs = [t for t in enumerate_templates(with_lags=False) if t.template in ("T1", "T2", "T8")][:12]
    out = run_atlas(panel, tmp_path / "atlas", specs=specs, log=None)
    t = load_atlas(out)
    # a 504-session lookback leaves the first ~45 weekly formations without a value
    assert len(t) == 12 and t["ic_n"].min() >= 150 and t["ls_td_m_n"].min() >= 40
    assert t["coverage"].between(0.5, 1.0).all()
    assert set(template_summary(t).index) <= {"T1", "T2", "T8"}
