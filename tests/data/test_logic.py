"""Logic registry (DECISIONS D20): every card validates, links to registered factors, and the evidence rule."""

from __future__ import annotations

import pytest

from smart_beta import factors


def test_cards_validate_and_cover_the_ten_classic_factors_once():
    cards = [c for c in factors.load_logic() if c["id"] <= "L-010"]
    assert [c["id"] for c in cards] == [f"L-{i:03d}" for i in range(1, 11)]
    impl = [n for c in cards for n in c["implementations"]]
    assert sorted(impl) == sorted(s["name"] for s in factors.load("classic"))
    assert all(c["status"] == "grandfathered" for c in cards)
    assert all(c["status"] != "grandfathered" for c in factors.load_logic() if c["id"] > "L-010")


def test_classic_registry_is_untouched_by_the_logic_layer():
    assert len(factors.load("classic")) == 10


def test_evidence_rule():
    ext = {"series": "X", "construction": "c", "period": "p", "post_publication": "q"}
    mk = lambda typ, link, external: {"mechanism": [{"text": "m", "type": typ, "first_link": link}], "external": external}
    assert factors.supported(mk("mispricing", "passed", {"series": "none"})) == ["m"]
    assert factors.supported(mk("risk", "none", ext)) == ["m"]
    assert factors.supported(mk("risk", "none", {"series": "none"})) == []          # no evidence of either kind
    assert factors.supported(mk("mispricing", "failed", ext)) == []                 # a failed premise is not rescued by a series
    assert factors.supported(mk("information", "none", ext)) == []                  # information claims need the first link
    assert factors.supported(mk("mispricing", "untested", ext)) == []
    two = {"mechanism": [{"text": "a", "type": "risk", "first_link": "none"}, {"text": "b", "type": "mispricing", "first_link": "failed"}],
           "external": ext}
    assert factors.supported(two) == ["a"]                                          # L-005: only the untestable mechanism carries it
    assert factors.supported(two | {"external": {"series": "none"}}) == []


def test_supported_cards_among_the_ten():
    got = {c["id"] for c in factors.load_logic() if factors.supported(c) and c["id"] <= "L-010"}
    assert got == {"L-001", "L-003", "L-004", "L-005", "L-006", "L-009"}


def test_validation_rejects_a_card_without_a_reason(tmp_path, monkeypatch):
    monkeypatch.setattr(factors, "REGISTRY", tmp_path)
    (tmp_path / "classic").mkdir(); (tmp_path / "logic").mkdir()
    (tmp_path / "classic" / "01_x.toml").write_text('name = "x"\nhypothesis = 1\n')
    (tmp_path / "logic" / "L-001_x.toml").write_text(
        'id = "L-001"\nstatus = "frozen"\nfrozen = 2026-11-14\nclaim = "c"\nimplementations = ["x"]\nexpected = "unknown"\n'
        'provenance = "p"\n[[mechanism]]\ntext = "m"\ntype = "risk"\nfirst_link = "none"\n[external]\nseries = "none"\n'
        '[redundancy]\nnearest = "x"\nr2 = "untested"\n')
    with pytest.raises(ValueError, match="reason"):
        factors.load_logic()
