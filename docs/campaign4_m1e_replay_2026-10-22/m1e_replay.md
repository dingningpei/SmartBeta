# M1-e offline replay on the explore engine

## treatment_W1 (cut 2018-07-31; train 30 / test 24 formations)

- pool: {'EVALUATED': 55, 'NEAR_DUPLICATE': 36, 'NOT_ASSESSED': 3, 'NOT_CERTIFIED': 5}
- legacy counts: {'A2_DECLARATION_INVALID': 0, 'EVALUATED': 50, 'FAMILY_CAP': 3, 'NEAR_DUPLICATE': 36, 'NOT_ASSESSED': 5, 'NOT_CERTIFIED': 5, 'SCHEMA_REJECTED': 1}
- evaluated 55 specs (55 unique) in 57.7 s
- equivalence of training B-T0/B-TS mean and HAC t vs persisted metrics: 252 values, worst |Δmean| = 3.47e-18, worst |Δt| = 5.33e-15
- VALID candidates under the B-TD EWC rank statistic: 55

- legacy pick (L-TD rank stat 1.377): `rev_15d_loser` -> new B-TD rank stat 1.603, new rank 1; test TD: mean -0.433%/period, EWC t -0.46, n 24

| rank | spec | training B-TD EWC t | test TD mean %/period | test TD EWC t | test positive share |
|---|---|---|---|---|---|
| 1 | `rev_15d_loser` | 1.603 | -0.433 | -0.46 | 0.46 |
| 2 | `rev_skip3_15` | 1.511 | -0.374 | -0.38 | 0.46 |
| 3 | `rev_skip3_18` | 1.503 | 0.246 | 0.37 | 0.38 |
| 4 | `rev_mean12_std120` | 1.371 | 0.143 | 0.19 | 0.50 |
| 5 | `capitulation_reversal_volume_surge` | 0.798 | -0.180 | -0.28 | 0.54 |

## treatment_W2 (cut 2019-07-31; train 42 / test 12 formations)

- pool: {'EVALUATED': 47, 'NEAR_DUPLICATE': 32, 'NOT_ASSESSED': 4, 'NOT_CERTIFIED': 13}
- legacy counts: {'A2_DECLARATION_INVALID': 0, 'EVALUATED': 41, 'FAMILY_CAP': 4, 'NEAR_DUPLICATE': 32, 'NOT_ASSESSED': 6, 'NOT_CERTIFIED': 13, 'SCHEMA_REJECTED': 4}
- evaluated 47 specs (47 unique) in 40.9 s
- equivalence of training B-T0/B-TS mean and HAC t vs persisted metrics: 236 values, worst |Δmean| = 8.67e-19, worst |Δt| = 1.78e-15
- VALID candidates under the B-TD EWC rank statistic: 47

- legacy pick (L-TD rank stat 2.152): `rev_18_dv120_scaled` -> new B-TD rank stat 2.360, new rank 1; test TD: mean -1.270%/period, EWC t nan, n 12

| rank | spec | training B-TD EWC t | test TD mean %/period | test TD EWC t | test positive share |
|---|---|---|---|---|---|
| 1 | `rev_18_dv120_scaled` | 2.360 | -1.270 | nan | 0.33 |
| 2 | `rev_14d_over_dv_120d` | 2.280 | -1.278 | nan | 0.50 |
| 3 | `rev_21d_dvscaled` | 2.159 | -1.400 | nan | 0.42 |
| 4 | `tri_short_term_reversal_1m` | 2.104 | -1.024 | nan | 0.42 |
| 5 | `rev_25_dv120_scaled` | 2.015 | -0.722 | nan | 0.50 |

## control_W1 (cut 2018-07-31; train 30 / test 24 formations)

- pool: {'EVALUATED': 85, 'NOT_CERTIFIED': 13}
- legacy counts: {'A2_DECLARATION_INVALID': 0, 'EVALUATED': 62, 'FAMILY_CAP': 0, 'NEAR_DUPLICATE': 0, 'NOT_ASSESSED': 23, 'NOT_CERTIFIED': 13, 'SCHEMA_REJECTED': 2}
- evaluated 85 specs (85 unique) in 100.0 s
- equivalence of training B-T0/B-TS mean and HAC t vs persisted metrics: 468 values, worst |Δmean| = 3.47e-18, worst |Δt| = 5.33e-15
- VALID candidates under the B-TD EWC rank statistic: 85

- legacy pick (L-TD rank stat 0.726): `ret_vol_60` -> new B-TD rank stat 1.000, new rank 1; test TD: mean -0.585%/period, EWC t -0.58, n 24

| rank | spec | training B-TD EWC t | test TD mean %/period | test TD EWC t | test positive share |
|---|---|---|---|---|---|
| 1 | `ret_vol_60` | 1.000 | -0.585 | -0.58 | 0.42 |
| 2 | `tri_20d_reversal_inv` | 0.908 | 0.076 | 0.13 | 0.50 |
| 3 | `tri_10d_reversal_inv` | 0.681 | -0.479 | -0.49 | 0.50 |
| 4 | `tri_5d_reversal` | 0.679 | -1.282 | -1.23 | 0.46 |
| 5 | `tri_12m_reversal_inv` | 0.520 | -1.284 | -0.92 | 0.54 |

## control_W2 (cut 2019-07-31; train 42 / test 12 formations)

- pool: {'EVALUATED': 90, 'NOT_CERTIFIED': 7}
- legacy counts: {'A2_DECLARATION_INVALID': 0, 'EVALUATED': 73, 'FAMILY_CAP': 0, 'NEAR_DUPLICATE': 0, 'NOT_ASSESSED': 17, 'NOT_CERTIFIED': 7, 'SCHEMA_REJECTED': 3}
- evaluated 90 specs (90 unique) in 112.1 s
- equivalence of training B-T0/B-TS mean and HAC t vs persisted metrics: 488 values, worst |Δmean| = 3.47e-18, worst |Δt| = 1.78e-15
- VALID candidates under the B-TD EWC rank statistic: 90

- legacy pick (L-TD rank stat 1.737): `tri_reversal_1m_inverse` -> new B-TD rank stat 2.104, new rank 1; test TD: mean -1.024%/period, EWC t nan, n 12

| rank | spec | training B-TD EWC t | test TD mean %/period | test TD EWC t | test positive share |
|---|---|---|---|---|---|
| 1 | `tri_reversal_1m_inverse` | 2.104 | -1.024 | nan | 0.42 |
| 2 | `neg_one_month_momentum` | 2.104 | -1.024 | nan | 0.42 |
| 3 | `short_term_reversal_5d_inverse` | 0.717 | -2.747 | nan | 0.33 |
| 4 | `neg_ten_day_reversal_vol63` | 0.056 | -0.193 | nan | 0.50 |
| 5 | `inverse_momentum_12_1` | -0.086 | -1.993 | nan | 0.50 |
