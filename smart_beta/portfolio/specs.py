"""Portfolio specs as explicit lists of logic cards (DECISIONS D20 item 6: the composite's unit is the card).

``v1.1`` is campaigns/1.md §6: the ten classic factors, one card each, in hypothesis order.  The forward
layer runs it and its targets must stay bit-identical.  ``v1.1+L-011`` adds the cards that reached the composite
by the evidence rule (rule 3) since: L-011 (campaigns/2.md §7).  It is not the "spec v1.2" of campaigns/1.md §8
(beta / sector neutral), which was never built."""

from __future__ import annotations

V1_1 = tuple(f"L-{i:03d}" for i in range(1, 11))
SPECS = {"v1.1": V1_1, "v1.1+L-011": V1_1 + ("L-011",)}

# The project's portfolio spec (campaigns/3.md, DECISIONS D21): benchmark-relative tilt on these cards.
PORTFOLIO = {"name": "portfolio spec v2.1 (campaigns/3.md)", "cards": "v1.1+L-011", "k": 0.6, "fill": 0.5}
# Per-month checks of a formed portfolio: about twice the worst month of the 2016-2026 backtest
# (0.0088, 0.0050, 0.0366, 925 names; largest single-name active weight 0.0229).  Outside a band the month is not written without --accept-checks.
MONTH_BANDS = {"active_beta_abs": 0.02, "sic2_worst_abs_active": 0.01, "size_bucket_worst_abs_active": 0.07, "names_min": 850,
               "single_name_max_abs_active": 0.045}
