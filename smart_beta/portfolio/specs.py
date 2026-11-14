"""Portfolio specs as explicit lists of logic cards (DECISIONS D20 item 6: the composite's unit is the card).

``v1.1`` is campaigns/1.md §6: the ten classic factors, one card each, in hypothesis order.  The forward
layer runs it and its targets must stay bit-identical.  ``v1.1+L-011`` adds the cards that reached the composite
by the evidence rule (rule 3) since: L-011 (campaigns/2.md §7).  It is not the "spec v1.2" of campaigns/1.md §8
(beta / sector neutral), which was never built."""

from __future__ import annotations

V1_1 = tuple(f"L-{i:03d}" for i in range(1, 11))
SPECS = {"v1.1": V1_1, "v1.1+L-011": V1_1 + ("L-011",)}
