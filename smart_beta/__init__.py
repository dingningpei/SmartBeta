"""smart_beta — explore/confirm factor-research core (see docs/planning/REFACTOR_FRAMEWORK_2026-10-21.md).

New packages (this directory): ``panel``, ``expr``, ``backtest``, ``search``, ``atlas``.

Legacy packages live under ``legacy/smart_beta`` and are **frozen** (read-only;
they reproduce every historical result and resolve their own hash-bound
documents through ``legacy/docs -> ../docs``).  They stay importable under their
historical names (``smart_beta.dataset_v1``, ``smart_beta.evaluation``, ...)
because this package extends its search path with that directory, so the
equivalence tests can call legacy code without copies or shims.  New code must
not import legacy modules; the tests in ``tests/`` are the only consumers.
"""

from __future__ import annotations

from pathlib import Path as _Path

_LEGACY = _Path(__file__).resolve().parents[1] / "legacy" / "smart_beta"
if _LEGACY.is_dir():
    __path__.append(str(_LEGACY))  # type: ignore[name-defined]
