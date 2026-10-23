"""Candidate pools from persisted Campaign-4 executor states (write-ahead v1)."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

EVALUATED = "EVALUATED"
_A2_REASONS = ("no-A2-sidecar", "predicted_relation", "direction_check", "family-")


@dataclass(frozen=True)
class Proposal:
    order: int
    proposal_id: str
    factor_spec: Mapping[str, Any]     # legacy FactorSpec dict (expression, inputs, id, ...)
    status: str                        # EVALUATED | NOT_CERTIFIED | NOT_EVALUATED | NEAR_DUPLICATE | FAMILY_CAP | SCHEMA_REJECTED | A2_DECLARATION_INVALID | NOT_ASSESSED
    reason: str | None
    metrics: dict[str, tuple[float, int]] = field(default_factory=dict)   # name -> (value, n_obs) as persisted

    @property
    def spec_id(self) -> str:
        return str(self.factor_spec.get("id", self.proposal_id[:12]))


def _refusal_status(reason: str) -> str:
    code = reason.split(":", 1)[0]
    if code == "NEAR_DUPLICATE":
        return "NEAR_DUPLICATE"
    if code == "FAMILY_CAP":
        return "FAMILY_CAP"
    if code in ("SCHEMA_REJECTED", "MALFORMED_RESPONSE"):
        return "SCHEMA_REJECTED"
    if any(code.startswith(p) for p in _A2_REASONS):
        return "A2_DECLARATION_INVALID"
    return "NOT_ASSESSED"


def _status(pid: str, state: Mapping[str, Any]) -> tuple[str, str | None]:
    """The legacy ``selection_study._state_status`` rule."""
    if (state.get("certified") or {}).get(pid) is not True:
        return "NOT_CERTIFIED", None
    entry = (state.get("evaluated") or {}).get(pid)
    if entry is None:
        return "NOT_EVALUATED", None
    reason = entry.get("not_assessed_reason")
    if reason is not None:
        return _refusal_status(str(reason)), str(reason)
    if not entry.get("assessed"):
        return "NOT_ASSESSED", None
    return EVALUATED, None


def load_executor_pool(state_path: Path | str) -> list[Proposal]:
    """Every proposal of one run, in generation order, with its recorded status and metrics."""
    state = json.loads(Path(state_path).read_text())
    if state.get("schema") != "campaign4-executor-write-ahead-v1":
        raise ValueError(f"{state_path}: unexpected schema {state.get('schema')!r}")
    out: list[Proposal] = []
    evaluated = state.get("evaluated") or {}
    for order, p in enumerate(state["proposals"]):
        pid = str(p["proposal_id"])
        spec = p.get("proposed_factor_spec") or {}
        if spec.get("kind") == "factor_spec":
            spec = spec["spec"]
        status, reason = _status(pid, state)
        metrics = {}
        for m in (evaluated.get(pid) or {}).get("metrics") or []:
            v = m.get("value")
            metrics[str(m["name"])] = (float(v) if v is not None else float("nan"), int(m.get("n_obs") or 0))
        out.append(Proposal(order, pid, spec, status, reason, metrics))
    return out


def status_counts(pool: list[Proposal]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for p in pool:
        counts[p.status] = counts.get(p.status, 0) + 1
    return dict(sorted(counts.items()))
