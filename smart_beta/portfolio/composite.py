"""Rank-average composite (D-9, ``docs/campaigns/1.md`` §3): the mean of the factors' direction-signed
percentile ranks inside the month's universe, NaN when fewer than ``min_count`` ranks exist.  Spec v1.1
(§6) passes ``fill=0.5``: missing ranks count as the median, the ``min_count`` floor on real ranks stays."""

from __future__ import annotations

import pandas as pd

from smart_beta.factors.compute import FUNCTIONS

MIN_COUNT = 6


def ranks(m: pd.DataFrame, specs: list[dict]) -> pd.DataFrame:
    """(date, key)-indexed percentile ranks, one column per spec, over the universe rows of ``m``."""
    u = m[m["universe"]]
    out = {}
    for s in specs:
        v = (FUNCTIONS[s["fn"]](u) * s["direction"]).replace([float("inf"), float("-inf")], float("nan"))
        out[s["name"]] = v.groupby(u["date"]).rank(pct=True)
    r = pd.DataFrame(out)
    r.index = pd.MultiIndex.from_arrays([u["date"], u["key"]])
    return r


def card_ranks(m: pd.DataFrame, card_ids: tuple[str, ...] | list[str]) -> pd.DataFrame:
    """One column per logic card, in the order given: the mean of the direction-signed percentile ranks of
    the card's implementations (a card with one implementation is that factor's rank, unchanged)."""
    from smart_beta import factors                       # late: factors does not import portfolio
    cards = {c["id"]: c for c in factors.load_logic()}
    spec = factors.by_name()
    out = {}
    for cid in card_ids:
        r = ranks(m, [spec[n] for n in cards[cid]["implementations"]])
        out[cid] = r.iloc[:, 0] if r.shape[1] == 1 else r.mean(axis=1)
    return pd.DataFrame(out)


def spec_ranks(m: pd.DataFrame, spec: str = "v1.1") -> pd.DataFrame:
    from smart_beta.portfolio.specs import SPECS
    return card_ranks(m, SPECS[spec])


def composite(r: pd.DataFrame, names: list[str] | None = None, min_count: int = MIN_COUNT,
              fill: float | None = None) -> pd.Series:
    r = r[names] if names else r
    score = r.mean(axis=1) if fill is None else r.fillna(fill).mean(axis=1)
    return score.where(r.notna().sum(axis=1) >= min_count)
