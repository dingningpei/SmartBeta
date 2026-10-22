"""Explore-tier data layer: one in-memory ``Panel`` built once from Dataset v1.2.

Design: ``docs/planning/PANEL_DESIGN.md``.  This package depends only on numpy,
pandas and pyarrow.  It never imports the legacy research/evaluation modules and
never opens ``reserve_sealed``.
"""

from smart_beta.panel.panel import Panel, load_panel

__all__ = ["Panel", "load_panel"]
