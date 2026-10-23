"""Read side: a memory-mapped ``Panel`` and its axes."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import numpy as np

EPOCH = date(1970, 1, 1)

INPUT_FIELDS = (
    "tri", "ret", "dv",
    "open", "high", "low", "close",
    "intraday", "overnight", "range", "clv", "gk_var",
    "ea_days_since_K0", "ea_ear_K0", "ea_days_since_K1", "ea_ear_K1",
)
REALIZED_FIELDS = ("ret", "valid")


def _d2i(d: date) -> int:
    return (d - EPOCH).days


def _i2d(i: int) -> date:
    return EPOCH + timedelta(days=int(i))


@dataclass
class Panel:
    root: Path
    manifest: dict[str, Any]
    dates: np.ndarray          # int32 days since epoch, shape (T,)
    keys: list[str]            # security_key per column, len K
    formations_m: np.ndarray   # int32 row indices into dates, (90,)
    formations_w: np.ndarray   # int32 row indices into dates
    universe_of_w: np.ndarray  # int16 index into formations_m per weekly formation
    last_session: np.ndarray   # int32 per key; == T means "continues beyond the panel"

    _cache: dict[str, np.ndarray] | None = None
    _distress_terminal: np.ndarray | None = None

    # ---- axes -------------------------------------------------------------
    @property
    def T(self) -> int:
        return int(self.dates.shape[0])

    @property
    def K(self) -> int:
        return len(self.keys)

    def date(self, row: int) -> date:
        return _i2d(self.dates[row])

    def row_of(self, d: date) -> int:
        i = int(np.searchsorted(self.dates, _d2i(d)))
        if i >= self.T or self.dates[i] != _d2i(d):
            raise KeyError(f"{d} is not a panel session")
        return i

    def key_index(self) -> dict[str, int]:
        return {k: i for i, k in enumerate(self.keys)}

    def formation_dates(self, freq: str = "m") -> list[date]:
        idx = self.formations_m if freq == "m" else self.formations_w
        return [self.date(int(i)) for i in idx]

    # ---- fields -----------------------------------------------------------
    def _load(self, rel: str, mmap: bool = True) -> np.ndarray:
        if self._cache is None:
            self._cache = {}
        if rel not in self._cache:
            self._cache[rel] = np.load(self.root / f"{rel}.npy", mmap_mode="r" if mmap else None)
        return self._cache[rel]

    def input(self, name: str) -> np.ndarray:
        """Factor-input matrix (T, K), already lagged one session (row d = known at close d-1)."""
        if name not in INPUT_FIELDS:
            raise KeyError(f"unknown input field {name!r}; known: {INPUT_FIELDS}")
        return self._load(f"inputs/{name}")

    def pq_mask(self, name: str) -> np.ndarray:
        """(T, K) bool: P-Q quarantine overlay for 'tri' | 'ret' | 'dv' (True = masked)."""
        if name not in ("tri", "ret", "dv"):
            raise KeyError("pq_mask exists for tri, ret, dv only")
        return self._load(f"inputs/pq_mask_{name}")

    def realized(self, name: str = "ret") -> np.ndarray:
        """Realized matrix (T, K), unlagged (row d = session d)."""
        if name not in REALIZED_FIELDS:
            raise KeyError(f"unknown realized field {name!r}")
        return self._load(f"realized/{name}")

    def universe(self, size: int = 500, freq: str = "m") -> np.ndarray:
        """Eligibility mask (F, K) for the given top-N and formation grid."""
        if size not in (200, 500, 1000):
            raise KeyError("size must be 200, 500 or 1000")
        m = self._load(f"universe/top{size}_m")
        if freq == "m":
            return m
        return m[self.universe_of_w]

    def rank(self) -> np.ndarray:
        return self._load("universe/rank_m")

    def formations(self, freq: str = "m") -> np.ndarray:
        return self.formations_m if freq == "m" else self.formations_w

    def terminal_affected(self, f_rows: np.ndarray, h: int) -> np.ndarray:
        """(F, K) bool: the security's last usable session lies in [f, f+h].

        ``f`` itself is included: a member whose series ends on the formation
        session has an empty observed path and is terminal-affected (legacy
        label state ``EMPTY_OBSERVED_PATH_IDENTITY``), so R_obs = 0 and only the
        scenario tau applies.  This matches ``returns/labels.parquet`` exactly.
        """
        f = np.asarray(f_rows, dtype=np.int64)[:, None]
        ls = self.last_session[None, :].astype(np.int64)
        return (ls >= f) & (ls <= f + h)


def load_panel(root: Path | str) -> Panel:
    root = Path(root)
    manifest = json.loads((root / "manifest.json").read_text())
    keys = json.loads((root / "axes" / "keys.json").read_text())
    return Panel(
        root=root,
        manifest=manifest,
        dates=np.load(root / "axes" / "dates.npy"),
        keys=keys,
        formations_m=np.load(root / "axes" / "formations_m.npy"),
        formations_w=np.load(root / "axes" / "formations_w.npy"),
        universe_of_w=np.load(root / "axes" / "universe_of_w.npy"),
        last_session=np.load(root / "realized" / "last_session.npy"),
    )
