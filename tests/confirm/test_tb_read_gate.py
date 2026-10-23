"""The S6 read gate (DECISIONS.md D11/D12). No test here reads T-B data.

* The recorded freeze (documents, Panel id and contents, code manifest) matches this checkout:
  a regression guard -- editing any frozen-path source file fails this test.
* Any single wrong hash makes ``verify_frozen`` refuse.
* ``main --authorized`` with a wrong hash exits before the Panel is loaded
  (``load_panel`` / ``read_window`` are replaced by tripwires).
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

import smart_beta.confirm.tb_read as tb
from tests.panel.conftest import data_store, panel_root  # noqa: F401

FROZEN = Path(tb.ROOT) / "docs" / "planning" / "s6_frozen.json"


@pytest.fixture(scope="module")
def frozen():
    return json.loads(FROZEN.read_text())


@pytest.mark.realdata
def test_checkout_matches_the_freeze(frozen, panel_root):
    info = tb.verify_frozen(frozen, panel_root)
    assert info["verified_code_files"] == len(frozen["code_manifest"]) >= 20
    assert info["verified_panel_files"] == len(frozen["panel_manifest"]) >= 25
    for f in ("smart_beta/backtest/sort.py", "smart_beta/panel/build.py", "smart_beta/confirm/tb_read.py"):
        assert f in frozen["code_manifest"]
    assert "realized/ret.npy" in frozen["panel_manifest"]


@pytest.mark.realdata
@pytest.mark.parametrize("key", ["prereg", "pool", "selection", "panel", "code:smart_beta/backtest/sort.py", "code:smart_beta/panel/build.py",
                                 "code_manifest", "panel:realized/ret.npy", "panel:inputs/pq_mask_tri.npy", "panel_manifest"])
def test_any_mismatch_refuses(frozen, panel_root, key):
    bad = copy.deepcopy(frozen)
    if key.startswith("code:"):
        bad["code_manifest"][key[5:]] = "0" * 64
    elif key.startswith("panel:"):
        bad["panel_manifest"][key[6:]] = "0" * 64
    elif key in ("code_manifest", "panel_manifest"):
        bad.pop(key)
    else:
        bad[key] = "0" * 64
    with pytest.raises(tb.FrozenMismatch):
        tb.verify_frozen(bad, panel_root)


@pytest.mark.realdata
def test_authorized_cli_refuses_before_loading_data(frozen, panel_root, tmp_path, monkeypatch):
    def tripwire(*a, **k):
        raise AssertionError("data was loaded although the frozen check should have refused")

    monkeypatch.setattr(tb, "load_panel", tripwire)
    monkeypatch.setattr(tb, "read_window", tripwire)
    bad = copy.deepcopy(frozen)
    bad["code_manifest"]["smart_beta/search/construction.py"] = "0" * 64
    fj = tmp_path / "frozen_bad.json"
    fj.write_text(json.dumps(bad))
    with pytest.raises(tb.FrozenMismatch):
        tb.main(["--panel", str(panel_root), "--out", str(tmp_path / "out"), "--authorized", "--frozen", str(fj)])
    assert not (tmp_path / "out").exists()
