"""Map legacy FactorSpec input roles onto Panel input matrices."""

from __future__ import annotations

import re

import numpy as np

from smart_beta.panel.panel import Panel

_RECENT = re.compile(r"^event_recent_ea_w(\d+)$")



def role_matrix(panel: Panel, role: str, *, overlay: bool = True, event_scenario: str = "K0") -> np.ndarray:
    """(T, K) float64 for a legacy role.

    ``overlay=True`` applies the P-Q quarantine overlay (masked cells -> NaN) to
    tri/ret/dv, which is what the legacy B series were evaluated on.  Event roles
    are served from the Panel's K0 / K1 primitives (``event_scenario``).
    """
    if event_scenario not in ("K0", "K1"):
        raise KeyError("event_scenario must be 'K0' or 'K1'")
    if role in ("tri", "ret", "dv"):
        a = np.array(panel.input(role), dtype=np.float64)
        if overlay:
            a[np.asarray(panel.pq_mask(role))] = np.nan
        return a
    if role in ("open", "high", "low", "close", "intraday", "overnight", "range", "clv", "gk_var"):
        return np.asarray(panel.input(role), dtype=np.float64)
    if role == "event_days_since_ea":
        return np.asarray(panel.input(f"ea_days_since_{event_scenario}"), dtype=np.float64)
    if role == "event_ear_k_kp1":
        return np.asarray(panel.input(f"ea_ear_{event_scenario}"), dtype=np.float64)
    m = _RECENT.match(role)
    if m:
        w = int(m.group(1))
        d = np.asarray(panel.input(f"ea_days_since_{event_scenario}"), dtype=np.float64)
        return np.where(np.isnan(d), np.nan, (d <= w).astype(np.float64))
    raise KeyError(f"unknown input role {role!r}")


def inputs_for(panel: Panel, roles, *, overlay: bool = True, event_scenario: str = "K0") -> dict[str, np.ndarray]:
    return {r: role_matrix(panel, r, overlay=overlay, event_scenario=event_scenario) for r in roles}
