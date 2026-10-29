"""One-way trading cost by 63-session median dollar volume (``docs/campaigns/1.md`` §3)."""

from __future__ import annotations

import numpy as np

TIERS = ((1e8, 5e-4), (2e7, 10e-4), (0.0, 20e-4))      # (dv63 at least, one-way cost)


def one_way(dv63: np.ndarray) -> np.ndarray:
    """Cost per unit of traded weight; unknown dv63 pays the top tier."""
    dv = np.nan_to_num(np.asarray(dv63, dtype=float), nan=0.0)
    out = np.full(dv.shape, TIERS[-1][1])
    for floor, c in reversed(TIERS[:-1]):
        out = np.where(dv >= floor, c, out)
    return out
