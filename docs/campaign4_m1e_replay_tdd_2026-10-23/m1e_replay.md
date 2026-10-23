# M1-e offline replay on the explore engine

## treatment_W1 (cut 2018-07-31; train 30 / test 24 formations; rank/test scenario TDD)

- pool: {'EVALUATED': 55, 'NEAR_DUPLICATE': 36, 'NOT_ASSESSED': 3, 'NOT_CERTIFIED': 5}
- legacy counts: {'A2_DECLARATION_INVALID': 0, 'EVALUATED': 50, 'FAMILY_CAP': 3, 'NEAR_DUPLICATE': 36, 'NOT_ASSESSED': 5, 'NOT_CERTIFIED': 5, 'SCHEMA_REJECTED': 1}
- evaluated 55 specs (55 unique) in 52.3 s
- equivalence of training B-T0/B-TS mean and HAC t vs persisted metrics: 252 values, worst |Δmean| = 3.47e-18, worst |Δt| = 5.33e-15
- VALID candidates under the B-TD EWC rank statistic: 55

- legacy pick (L-TD rank stat 1.377): `rev_15d_loser` -> new B-TDD rank stat 2.023, new rank 2; test TD: mean -0.151%/period, EWC t -0.17, n 24

| rank | spec | training B-TDD EWC t | test TDD mean %/period | test TDD EWC t | test positive share | test T0 mean | test TD(legacy) mean |
|---|---|---|---|---|---|---|---|
| 1 | `rev_skip3_15` | 2.027 | -0.127 | -0.13 | 0.46 | -0.127 | -0.374 |
| 2 | `rev_15d_loser` | 2.023 | -0.151 | -0.17 | 0.46 | -0.151 | -0.433 |
| 3 | `rev_mean12_std120` | 1.926 | 0.445 | 0.62 | 0.50 | 0.445 | 0.143 |
| 4 | `rev_skip3_18` | 1.881 | 0.529 | 0.81 | 0.50 | 0.529 | 0.246 |
| 5 | `capitulation_reversal_volume_surge` | 1.834 | 0.167 | 0.26 | 0.62 | 0.167 | -0.180 |

## treatment_W2 (cut 2019-07-31; train 42 / test 12 formations; rank/test scenario TDD)

- pool: {'EVALUATED': 47, 'NEAR_DUPLICATE': 32, 'NOT_ASSESSED': 4, 'NOT_CERTIFIED': 13}
- legacy counts: {'A2_DECLARATION_INVALID': 0, 'EVALUATED': 41, 'FAMILY_CAP': 4, 'NEAR_DUPLICATE': 32, 'NOT_ASSESSED': 6, 'NOT_CERTIFIED': 13, 'SCHEMA_REJECTED': 4}
- evaluated 47 specs (47 unique) in 40.4 s
- equivalence of training B-T0/B-TS mean and HAC t vs persisted metrics: 236 values, worst |Δmean| = 8.67e-19, worst |Δt| = 1.78e-15
- VALID candidates under the B-TD EWC rank statistic: 47

- legacy pick (L-TD rank stat 2.152): `rev_18_dv120_scaled` -> new B-TDD rank stat 3.304, new rank 1; test TD: mean -0.980%/period, EWC t nan, n 12

| rank | spec | training B-TDD EWC t | test TDD mean %/period | test TDD EWC t | test positive share | test T0 mean | test TD(legacy) mean |
|---|---|---|---|---|---|---|---|
| 1 | `rev_18_dv120_scaled` | 3.304 | -0.980 | nan | 0.33 | -0.980 | -1.270 |
| 2 | `rev_14d_over_dv_120d` | 3.218 | -0.988 | nan | 0.50 | -0.988 | -1.278 |
| 3 | `rev_21d_dvscaled` | 3.057 | -1.107 | nan | 0.42 | -1.107 | -1.400 |
| 4 | `rev_25_dv120_scaled` | 3.037 | -0.452 | nan | 0.50 | -0.452 | -0.722 |
| 5 | `tri_short_term_reversal_1m` | 2.769 | -0.735 | nan | 0.42 | -0.735 | -1.024 |

## control_W1 (cut 2018-07-31; train 30 / test 24 formations; rank/test scenario TDD)

- pool: {'EVALUATED': 85, 'NOT_CERTIFIED': 13}
- legacy counts: {'A2_DECLARATION_INVALID': 0, 'EVALUATED': 62, 'FAMILY_CAP': 0, 'NEAR_DUPLICATE': 0, 'NOT_ASSESSED': 23, 'NOT_CERTIFIED': 13, 'SCHEMA_REJECTED': 2}
- evaluated 85 specs (85 unique) in 97.1 s
- equivalence of training B-T0/B-TS mean and HAC t vs persisted metrics: 468 values, worst |Δmean| = 3.47e-18, worst |Δt| = 5.33e-15
- VALID candidates under the B-TD EWC rank statistic: 85

- legacy pick (L-TD rank stat 0.726): `ret_vol_60` -> new B-TDD rank stat 2.121, new rank 1; test TD: mean -0.070%/period, EWC t -0.07, n 24

| rank | spec | training B-TDD EWC t | test TDD mean %/period | test TDD EWC t | test positive share | test T0 mean | test TD(legacy) mean |
|---|---|---|---|---|---|---|---|
| 1 | `ret_vol_60` | 2.121 | -0.070 | -0.07 | 0.42 | -0.070 | -0.585 |
| 2 | `non_recent_ea_reversal` | 1.299 | -0.839 | -1.09 | 0.33 | -0.839 | -1.053 |
| 3 | `tri_1d_reversal_inv` | 1.266 | 0.570 | 1.19 | 0.58 | 0.570 | 0.354 |
| 4 | `tri_20d_reversal_inv` | 1.134 | 0.395 | 0.68 | 0.58 | 0.395 | 0.076 |
| 5 | `tri_12m_reversal_inv` | 1.090 | -0.829 | -0.58 | 0.58 | -0.829 | -1.284 |

## control_W2 (cut 2019-07-31; train 42 / test 12 formations; rank/test scenario TDD)

- pool: {'EVALUATED': 90, 'NOT_CERTIFIED': 7}
- legacy counts: {'A2_DECLARATION_INVALID': 0, 'EVALUATED': 73, 'FAMILY_CAP': 0, 'NEAR_DUPLICATE': 0, 'NOT_ASSESSED': 17, 'NOT_CERTIFIED': 7, 'SCHEMA_REJECTED': 3}
- evaluated 90 specs (90 unique) in 103.3 s
- equivalence of training B-T0/B-TS mean and HAC t vs persisted metrics: 488 values, worst |Δmean| = 3.47e-18, worst |Δt| = 1.78e-15
- VALID candidates under the B-TD EWC rank statistic: 90

- legacy pick (L-TD rank stat 1.737): `tri_reversal_1m_inverse` -> new B-TDD rank stat 2.769, new rank 1; test TD: mean -0.735%/period, EWC t nan, n 12

| rank | spec | training B-TDD EWC t | test TDD mean %/period | test TDD EWC t | test positive share | test T0 mean | test TD(legacy) mean |
|---|---|---|---|---|---|---|---|
| 1 | `tri_reversal_1m_inverse` | 2.769 | -0.735 | nan | 0.42 | -0.735 | -1.024 |
| 2 | `neg_one_month_momentum` | 2.769 | -0.735 | nan | 0.42 | -0.735 | -1.024 |
| 3 | `short_term_reversal_5d_inverse` | 1.277 | -2.454 | nan | 0.33 | -2.454 | -2.747 |
| 4 | `days_since_ea_times_5d_reversal` | 1.240 | 0.651 | nan | 0.75 | 0.651 | 0.324 |
| 5 | `neg_ten_day_reversal_vol63` | 0.970 | 0.267 | nan | 0.50 | 0.267 | -0.193 |
