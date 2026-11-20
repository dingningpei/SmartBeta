"""Factor registry: one TOML per factor under ``classic/`` (PLAN_V2 §2; TOML instead of YAML because
the standard library reads it).  ``compute`` maps the file's ``fn`` to a function of the monthly layer.

Above the factors sits the logic registry, ``logic/L-*.toml`` (DECISIONS D20): one file per investment
logic, listing the factor files that implement it.  The factor files are not edited to point back."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

REGISTRY = Path(__file__).parent

LOGIC_STATUS = ("frozen", "closed_critic", "closed_redundant", "closed_first_link", "closed_no_evidence", "proceeded", "grandfathered",
                "queued", "not_submitted")     # D25: waiting for its one evaluation / inputs-only check says the coverage veto would fire
FAMILIES = ("classic", "batch1")
LOGIC_TYPES = ("risk", "mispricing", "information")
LINK_STATES = ("none", "untested", "failed", "passed")
_TOP = ("id", "status", "frozen", "claim", "implementations", "expected", "provenance", "mechanism", "external", "redundancy")


def load(family: str = "classic") -> list[dict]:
    """Every factor spec of ``family``, ordered by hypothesis number."""
    specs = [tomllib.loads(p.read_text()) | {"file": p.name} for p in sorted((REGISTRY / family).glob("*.toml"))]
    return sorted(specs, key=lambda s: s["hypothesis"])


def by_name() -> dict[str, dict]:
    """Every registered factor spec across the families, keyed by name."""
    return {s["name"]: s for f in FAMILIES if (REGISTRY / f).is_dir() for s in load(f)}


def _check(card: dict, factor_names: set[str]) -> None:
    name = card["file"]

    def need(cond: bool, msg: str) -> None:
        if not cond:
            raise ValueError(f"{name}: {msg}")

    need(not (missing := [k for k in _TOP if k not in card]), f"missing {missing}")
    need(bool(re.fullmatch(r"L-\d{3}", card["id"])) and name.startswith(card["id"]), "id must be L-nnn and prefix the file name")
    need(card["status"] in LOGIC_STATUS, f"status must be one of {LOGIC_STATUS}")
    need(bool(card["implementations"]) and set(card["implementations"]) <= factor_names, "implementations must name registered factors")
    need(bool(card["mechanism"]), "at least one [[mechanism]]")
    for m in card["mechanism"]:
        need(m.get("type") in LOGIC_TYPES and m.get("first_link") in LINK_STATES and bool(m.get("text")), "mechanism needs text, type, first_link")
        wanted = ("reason",) if m["first_link"] == "none" else ("premise", "alternative", "outcome")
        need(all(m.get(k) for k in wanted), f"first_link = {m['first_link']} needs {wanted}")
        need(m["first_link"] in ("none", "untested") or bool(m.get("result")), "a tested first link records its result")
    ext = card["external"]
    need("series" in ext and (ext["series"] == "none" or all(ext.get(k) for k in ("construction", "period", "post_publication"))),
         "external needs series, or construction / period / post_publication")
    red = card["redundancy"]
    need("nearest" in red and (red.get("r2") == "untested" or isinstance(red.get("r2"), (int, float))), "redundancy needs nearest and r2")


def load_logic() -> list[dict]:
    """Every logic card, validated, ordered by id."""
    names = {s["name"] for f in FAMILIES if (REGISTRY / f).is_dir() for s in load(f)}
    cards = [tomllib.loads(p.read_text()) | {"file": p.name} for p in sorted((REGISTRY / "logic").glob("L-*.toml"))]
    for c in cards:
        _check(c, names)
    ids = [c["id"] for c in cards]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate logic ids")
    return cards


def supported(card: dict) -> list[str]:
    """The mechanisms a card may go to the return stage on (D20 rule 2): its first link passed, or it is
    not an information claim, no first link can be written, and an external series is on record."""
    has_ext = card["external"]["series"] != "none"
    return [m["text"] for m in card["mechanism"]
            if m["first_link"] == "passed" or (m["type"] != "information" and m["first_link"] == "none" and has_ext)]
