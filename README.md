# SmartBeta

Factor-tilt portfolio research and monthly production for US equities (Tiingo EOD + SEC EDGAR).
Goal: one executable long-only tilt list per month against a cap-weighted top-1000 benchmark, judged by
the forward ledger's net return.

- How the project works, layout and commands: `CLAUDE.md`
- Plan, principles, roadmap: `docs/planning/PLAN_V2_2026-10-26.md`; decisions log: `docs/planning/DECISIONS.md`
- Campaign 1 (ten classic factors, portfolio specs, forward protocol): `docs/campaigns/1.md`
- Method since 2026-11-14 (logic cards, pre-return gates, returns do not select): `docs/planning/DECISIONS.md` D20; first batch of cards: `docs/campaigns/2.md`
- Portfolio spec v2.1 (benchmark-relative tilt) and the forward layer on it: D21, `docs/campaigns/3.md`
- Current state and next steps: `STATUS.md`
- Data card (EDGAR fundamentals): `docs/cards/data_card_edgar_v1.md`

Data lives outside the repo in `../data_store/` and is never committed.

The earlier research program (v1: Panel, expression grid, atlas, campaigns 1–4 under the old protocol) is kept in
git only: branch `archive/legacy` and tag `v1-core-final`.

```bash
.venv/bin/python -m pytest tests -q
```
