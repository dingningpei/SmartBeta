"""Locate and fingerprint the Dataset v1.2 ``derived``/``raw`` sources."""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

DEFAULT_DATA_STORE = Path(__file__).resolve().parents[3] / "data_store"
DATASET_DIR = "discovery_dataset_v1"
RESERVE_DIR = "reserve_sealed"
CONTRACT_RELPATH = Path("docs") / "discovery_dataset_v1_contract.md"


class PanelSourceError(RuntimeError):
    """A source directory is missing, ambiguous, or forbidden."""


def sha256_file(path: Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def _single(parent: Path, prefix: str) -> Path:
    if not parent.is_dir():
        raise PanelSourceError(f"missing derived directory: {parent}")
    cands = sorted(p for p in parent.iterdir() if p.is_dir() and p.name.startswith(prefix))
    if len(cands) != 1:
        raise PanelSourceError(f"expected exactly one {prefix}* under {parent}, found {[c.name for c in cands]}")
    return cands[0]


@dataclass(frozen=True)
class Sources:
    data_store: Path
    trusted_inputs: Path
    returns: Path
    universe: Path
    identity: Path
    qc: Path
    quarantine: Path
    edgar: Path
    raw_prices: Path
    contract: Path | None

    @property
    def dataset(self) -> Path:
        return self.data_store / DATASET_DIR

    def parquet_files(self) -> dict[str, Path]:
        out: dict[str, Path] = {}
        for name, d in (
            ("trusted_inputs", self.trusted_inputs),
            ("returns", self.returns),
            ("universe", self.universe),
            ("identity", self.identity),
            ("qc", self.qc),
            ("quarantine", self.quarantine),
            ("edgar", self.edgar),
        ):
            for p in sorted(d.glob("*.parquet")):
                out[f"{name}/{p.name}"] = p
        return out

    def assert_no_reserve(self) -> None:
        for p in (self.trusted_inputs, self.returns, self.universe, self.identity, self.qc, self.quarantine, self.edgar, self.raw_prices):
            if RESERVE_DIR in p.parts:
                raise PanelSourceError(f"reserve path is forbidden for the explore panel: {p}")


def resolve_sources(data_store: Path | str | None = None, repo_root: Path | str | None = None) -> Sources:
    ds = Path(data_store) if data_store else Path(os.environ.get("SMART_BETA_DATA_STORE", DEFAULT_DATA_STORE))
    base = ds / DATASET_DIR
    derived = base / "derived"
    raw = base / "raw"
    raw_batches = sorted(p for p in raw.iterdir() if p.is_dir() and p.name.startswith("b-")) if raw.is_dir() else []
    if not raw_batches:
        raise PanelSourceError(f"no raw price batch (b-*) under {raw}")
    # The production batch is the one with the most ticker files.
    raw_prices = max(raw_batches, key=lambda p: sum(1 for _ in p.glob("*.json.gz")))
    edgar = sorted(p for p in derived.iterdir() if p.is_dir() and p.name.startswith("edgar-"))
    if len(edgar) != 1:
        raise PanelSourceError(f"expected one edgar-* under {derived}, found {[e.name for e in edgar]}")
    root = Path(repo_root) if repo_root else Path(__file__).resolve().parents[2]
    contract = root / CONTRACT_RELPATH
    src = Sources(
        data_store=ds,
        trusted_inputs=_single(derived / "trusted_inputs", "ti-"),
        returns=_single(derived / "returns", "r-"),
        universe=_single(derived / "universe", "u-"),
        identity=_single(derived / "identity", "i-"),
        qc=_single(derived / "qc", "q-"),
        quarantine=_single(derived / "quarantine", "pq-"),
        edgar=edgar[0],
        raw_prices=raw_prices,
        contract=contract if contract.is_file() else None,
    )
    src.assert_no_reserve()
    return src


def fingerprint(src: Sources, raw_files: list[Path]) -> dict[str, Any]:
    """SHA-256 of every parquet source; the raw batch is fingerprinted by (name, size, mtime)."""
    files = {k: sha256_file(p) for k, p in src.parquet_files().items()}
    raw_listing = [(p.name, p.stat().st_size) for p in sorted(raw_files)]
    raw_hash = hashlib.sha256(json.dumps(raw_listing).encode()).hexdigest()
    out: dict[str, Any] = {
        "parquet_sha256": files,
        "raw_batch": {"path": str(src.raw_prices), "n_files": len(raw_files), "listing_sha256": raw_hash},
    }
    if src.contract is not None:
        out["contract_sha256"] = sha256_file(src.contract)
    return out


def panel_id_from(fp: dict[str, Any], builder_version: str) -> str:
    blob = json.dumps({"fp": fp, "v": builder_version}, sort_keys=True).encode()
    return hashlib.sha256(blob).hexdigest()[:16]
