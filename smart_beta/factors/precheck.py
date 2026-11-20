"""Checks on a candidate before it is evaluated (DECISIONS D25).  Inputs only: the return columns are dropped
before anything is computed.  Two numbers, both from the evaluation's own neutralising step
(``evaluate.unified.neutral_rank``, not modified): the median monthly share of benchmark names with a value
(the evaluation vetoes under 0.60) and the share of the rank explained by two-digit SIC, beta and log market
cap (a random factor gives about 0.19).  Neither excludes a candidate; they say whether an attempt is worth
spending and in which order."""

from __future__ import annotations

import numpy as np
import pandas as pd

from smart_beta.evaluate import unified as un
from smart_beta.evaluate.classic import FIRST_FORMATION, LAST_FORMATION
from smart_beta.factors.compute import FUNCTIONS
from smart_beta.portfolio import construct


def bench_frame(m: pd.DataFrame, ents: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(universe rows of the sample without return columns, benchmark rows with the controls)."""
    ms = m[(m["date"] >= FIRST_FORMATION) & (m["date"] <= LAST_FORMATION)].drop(columns=["ret", "ret_fwd"], errors="ignore")
    b = construct.benchmark(ms).merge(ms[["date", "key", "cik", "company_mcap", "beta252"]], on=["date", "key"])
    b["sector"] = b["cik"].map(construct.sic2(ents.set_index("cik")["sic"])).fillna("unknown")
    return ms[ms["universe"]], b


def precheck(spec: dict, u: pd.DataFrame, bench: pd.DataFrame) -> dict:
    v = (FUNCTIONS[spec["fn"]](u) * spec["direction"]).replace([np.inf, -np.inf], np.nan)
    v.index = pd.MultiIndex.from_arrays([u["date"], u["key"]])
    _, coverage, collinear = un.neutral_rank(v, bench)
    return {"name": spec["name"], "coverage_median": round(coverage, 3), "collinear_r2": round(collinear, 3),
            "coverage_veto": bool(coverage < un.COVERAGE_MIN)}
