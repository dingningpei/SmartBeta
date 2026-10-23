"""S1 atlas: enumerate the expression grammar over parameter grids and evaluate every
spec once on the Panel (IS only), producing one table of per-spec statistics.

See REFACTOR_FRAMEWORK_2026-10-21.md §9.2 for the templates.
"""

from smart_beta.atlas.templates import TemplateSpec, enumerate_templates
from smart_beta.atlas.run import run_atlas

__all__ = ["TemplateSpec", "enumerate_templates", "run_atlas"]
