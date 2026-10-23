"""Explore-tier expression layer: a small AST plus a vectorised numpy evaluator.

The JSON wire format is the legacy FactorSpec expression format
(``{"op": "field"|"const"|"add"|"sub"|"mul"|"div"|"lag"|"rolling"|"cross_section", ...}``)
so every historical spec parses unchanged.  Semantics follow
``smart_beta/spec/transforms.py`` (rolling ``min_periods == window``, std
``ddof=1``, rank ``average`` with NaN kept, standardize population std, division
by zero -> NaN) and are verified against pandas in ``tests/expr``.
"""

from smart_beta.expr.ast import Expr, parse, to_text
from smart_beta.expr.evaluate import evaluate

__all__ = ["Expr", "parse", "to_text", "evaluate"]
