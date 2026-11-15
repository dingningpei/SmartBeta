"""Portfolio specs as explicit lists of logic cards (DECISIONS D20 item 6: the composite's unit is the card).

``v1.1`` is campaigns/1.md §6: the ten classic factors, one card each, in hypothesis order.  The forward
layer runs it and its targets must stay bit-identical.  ``v1.1+L-011`` adds the cards that reached the composite
by the evidence rule (rule 3) since: L-011 (campaigns/2.md §7).  It is not the "spec v1.2" of campaigns/1.md §8
(beta / sector neutral), which was never built."""

from __future__ import annotations

V1_1 = tuple(f"L-{i:03d}" for i in range(1, 11))
SPECS = {"v1.1": V1_1, "v1.1+L-011": V1_1 + ("L-011",)}

# The project's portfolio spec (campaigns/3.md, DECISIONS D21): benchmark-relative tilt on these cards.
# Order spec since DECISIONS D22: the stratified selection of campaigns/3.md §8 (core = benchmark top 50 at the
# v2.1 tilt, n satellite names), executed in fractional shares.  The ledger is account-free: it executes at a
# fixed nominal account with the broker's one-dollar minimum (results were the same from 3e4 to 3e6 dollars).
PORTFOLIO = {"name": "portfolio spec v3 (campaigns/3.md §8)", "cards": "v1.1+L-011", "k": 0.6, "fill": 0.5, "n": 200,
             "band": 1e-3, "lot_dollars": 1.0, "nominal_account": 1e6}
# Per-month checks of the formed *target*: about twice the worst month of the 2016-2026 backtest of the n = 200
# target (0.0088, SIC division 0.0083, 0.0366, largest single-name active weight 0.0229); names at 85% of its
# minimum (247).  Outside a band the month is not written without --accept-checks.  What is held after trading
# (cash, distance from target, orders) is reported without a band.
MONTH_BANDS = {"active_beta_abs": 0.02, "division_worst_abs_active": 0.017, "size_bucket_worst_abs_active": 0.07, "names_min": 210,
               "single_name_max_abs_active": 0.045}
