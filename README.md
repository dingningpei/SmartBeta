# SmartBeta

A factor-research codebase for US equities (Tiingo EOD, 2015–2026; Dataset v1.2: price/volume,
OHLC, EDGAR earnings-announcement events) with strict point-in-time discipline and a sealed
confirmation reserve.

The repository was restructured on 2026-10-21/22 into an **explore / confirm** two-tier design.
Read, in this order: `docs/planning/REFACTOR_FRAMEWORK_2026-10-21.md` (why and what),
`docs/planning/PANEL_DESIGN.md` (data layer), `docs/planning/DECISIONS.md` (what was done, with numbers),
`CLAUDE.md` (how to work here).

## Layout

| Path | What |
|---|---|
| `smart_beta/panel` | one in-memory Panel built once from `data_store/`: lagged inputs (tri, ret, dv, OHLC-derived), P-Q quarantine masks, event primitives (K0/K1), realized returns, universes (monthly + weekly grids) |
| `smart_beta/expr` | legacy-compatible expression AST and a vectorised numpy evaluator |
| `smart_beta/backtest` | rank sorts, long-short with turnover cost, terminal scenarios T0/TS/TD, NW t, EWC t, rank-IC |
| `smart_beta/search` | candidate pools, walk-forward harness, M1-e offline replay |
| `smart_beta/atlas` | S1 template enumeration + memoised evaluation, S2 bootstrap null, S3 families, reports |
| `tests/` | tolerance equivalence against legacy (99/99 Campaign-3 candidates, M1-e training metrics) and unit tests |
| `legacy/` | the frozen previous codebase (`smart_beta/`, `tests/`, `scripts/`, `worker_tasks/`, pilots, notebooks); reproduces every historical result; `legacy/docs -> ../docs` |
| `docs/` | historical certifications and campaign results, planning documents, atlas and replay reports |

Data lives outside the repository in `../data_store/` (raw Tiingo files, derived parquet,
`panel/<id>/`, `atlas/<name>/`); the sealed reserve is under `discovery_dataset_v1/reserve_sealed/`
and is never read by the explore tier.

## Quick start

```bash
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/python -m smart_beta.panel.build --jobs 6          # ~1 min, writes ../data_store/panel/<id>
.venv/bin/pytest tests/expr tests/panel tests/atlas -q         # < 1 min
.venv/bin/python -m smart_beta.atlas.run --panel ../data_store/panel/<id> --out ../data_store/atlas/run1 --null 1000 --families
```

Legacy tests run from their own tree: `cd legacy && PYTHONPATH=. ../.venv/bin/pytest tests -q`.

## Headline numbers (2026-10-22)

- One factor: evaluation 0.2–1.3 s + 0.04 s per backtest (legacy: 143 s).
- Campaign-3's 99 candidates: per-period long-short series equal to legacy to 5e-13.
- Campaign-4 M1-e: 4 runs / 277 specs replayed in 285 s (legacy 36 h); training metrics equal to 1e-15.
- Coarse atlas: 1,020 specs in 311 s; the IC head does not beat the multiple-testing null.
