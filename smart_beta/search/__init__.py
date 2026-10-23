"""Explore-tier search layer: candidate pools, walk-forward evaluation and selection.

Week-3 scope: the method-level walk-forward harness (origins, training/test
split, per-candidate statistics, m=1 selection) on the new engine, plus an
offline replay of the Campaign-4 M1-e runs from their persisted executor
states.  The LLM generation executor is *not* ported: under the agreed
redesign the LLM is an analyst, not an expression generator.
"""

from smart_beta.search.pool import Proposal, load_executor_pool
from smart_beta.search.walkforward import CandidateResult, WalkforwardRun, evaluate_candidates, run_origin

__all__ = ["Proposal", "load_executor_pool", "CandidateResult", "WalkforwardRun", "evaluate_candidates", "run_origin"]
