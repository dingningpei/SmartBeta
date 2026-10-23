from smart_beta.atlas.templates import count_templates, enumerate_templates
from smart_beta.expr import parse


def test_enumeration_parses_and_counts():
    counts = count_templates()
    total = sum(counts.values())
    assert 800 <= total <= 6000, counts   # coarse grid ~1,000; a fine grid multiplies this
    assert counts["T1"] > 0 and counts["T6"] > 0 and counts["T13"] > counts["T1"]
    ids = set()
    for t in enumerate_templates():
        e = parse(t.expression)
        assert e.lookback() <= 504 + 21
        assert t.spec_id not in ids
        ids.add(t.spec_id)


def test_grid_without_ohlc_is_certifiable_only():
    assert all(t.certifiable for t in enumerate_templates(with_ohlc=False))
