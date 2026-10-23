# S6 T-B read — TB_READ

- UTC 2026-10-23T10:06:05Z; report JSON content SHA-256 `a5fde978ea2a18637385ab02d1b1246c1b6ef3706b4d7efc0fa967a0bb6466f4`
- prereg `7e0771d3519400dd…`, pool `2112e7c6cb7385da…`, selection `7e5d7a65d70948f9…`, panel `5c68002534ad93df`, commit `c49f0914ac`
- verification: {'verified_docs': ['pool', 'prereg', 'selection'], 'verified_code_files': 24, 'verified_panel_files': 31, 'panel': '5c68002534ad93df'}
- formations: 139 weekly, 2020-07-31 … 2023-03-24 (63-session holding, overlapping)

## Verdict (TDD, prereg §4): **FAIL**

TDD mean net per 63 sessions -0.583%, one-sided NW t (13 lags) -0.70; PASS needs mean > 0 and t ≥ 1.65; DIRECTION_ONLY mean > 0; FAIL mean ≤ 0.

## Disclosures (not part of the verdict)

| scenario | mean net / 63d | NW t | positive share | n | mean gross | turnover | break-even bps | groups 1..5 mean |
|---|---|---|---|---|---|---|---|---|
| TDD | -0.583% | -0.70 | 0.47 | 139 | -0.516% | 0.676 | -76 | 3.03% / 3.17% / 3.11% / 3.10% / 2.52% |
| T0 | -0.583% | -0.70 | 0.47 | 139 | -0.516% | 0.676 | -76 | 3.03% / 3.17% / 3.11% / 3.10% / 2.52% |
| TD | -1.552% | -1.96 | 0.37 | 139 | -1.485% | 0.676 | -220 | 3.44% / 3.17% / 3.11% / 3.10% / 1.95% |
| TS | -2.345% | -3.05 | 0.35 | 139 | -2.278% | 0.676 | -337 | 3.76% / 3.17% / 3.11% / 3.10% / 1.49% |

## Placebo (random 3-spec draws from the frozen pool, random signs, same construction, TDD)

- draws 200; placebo mean median 0.011%, 95th pct 2.401%; real procedure at the 32th percentile

Read once; recorded and sealed whatever the outcome (prereg §1).
