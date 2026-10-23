# S5 constructions (walk-forward, scenario TDD, top-1000, 10 bps)

- rule ls_t on the training-window tdd series; pool 340 unlagged specs; train 104 / test 52 weekly formations, step 6, embargo 4; 14 origins (overlapping: the t over origins is descriptive)

- `test_mean_per_h`: mean net long-short per holding period in the test window; `annualised` = x 252/h; `median_within_window_t`: NW t inside one test window.

| construction | k | h | neutralize | n_origins | test_mean_per_h | test_mean_t_over_origins | test_mean_annualised | median_within_window_t | pos_origins | turnover | n_sortable |
|---|---|---|---|---|---|---|---|---|---|---|---|
| single | 1 | 21 | False | 14 | 0.0013 | 0.9428 | 0.0154 | 0.0030 | 0.5000 | 0.5849 | 973.9038 |
| single_neut | 1 | 21 | True | 14 | 0.0005 | 0.3838 | 0.0057 | -0.1190 | 0.4286 | 0.5836 | 831.6827 |
| rankavg_k3 | 3 | 21 | False | 14 | 0.0026 | 2.3604 | 0.0316 | 0.4125 | 0.6429 | 0.5835 | 970.4835 |
| rankavg_k5 | 5 | 21 | False | 14 | 0.0031 | 2.8755 | 0.0371 | 0.4725 | 0.7143 | 0.5756 | 980.2349 |
| rankavg_k3_neut | 3 | 21 | True | 14 | 0.0022 | 2.1320 | 0.0260 | 0.6073 | 0.6429 | 0.5812 | 829.9725 |
| rankavg_k3_h42 | 3 | 42 | False | 14 | 0.0056 | 4.1346 | 0.0338 | 0.6183 | 0.7857 | 0.5835 | 970.4835 |
| rankavg_k3_h63 | 3 | 63 | False | 14 | 0.0086 | 3.3277 | 0.0344 | 0.6211 | 0.8571 | 0.5835 | 970.4835 |

## rankavg_k3 picks per origin

| origin | picks | signs | test_mean |
|---|---|---|---|
| 2018-01-26 | ["tri_0_10", "ret_mean_10", "tri_0_15"] | [-1.0, -1.0, -1.0] | 0.0040 |
| 2018-03-09 | ["tri_0_10", "tri_0_15", "ret_mean_10"] | [-1.0, -1.0, -1.0] | 0.0063 |
| 2018-04-20 | ["dv_10_21", "tri_0_10", "tri_0_21_x_dv_5_63"] | [-1.0, -1.0, -1.0] | 0.0033 |
| 2018-06-01 | ["dv_10_21", "tri_0_21_x_dv_5_63", "tri_0_10"] | [-1.0, -1.0, -1.0] | 0.0032 |
| 2018-07-13 | ["dv_10_21", "dv_5_42", "tri_0_21_x_dv_5_63"] | [-1.0, -1.0, -1.0] | -0.0026 |
| 2018-08-24 | ["dv_10_21", "tri_0_10", "overnight_sum_10"] | [-1.0, -1.0, -1.0] | 0.0083 |
| 2018-10-05 | ["ear", "ear_recent60", "tri_21_42"] | [1.0, 1.0, 1.0] | -0.0022 |
| 2018-11-16 | ["tri_5_15", "tri_21_42", "dv_10_21"] | [-1.0, 1.0, -1.0] | 0.0107 |
| 2018-12-28 | ["clv_63", "tri_21_42", "intraday_sum_126"] | [1.0, 1.0, 1.0] | -0.0019 |
| 2019-02-08 | ["tri_21_42", "ear", "tri_5_15"] | [1.0, 1.0, -1.0] | 0.0063 |
| 2019-03-22 | ["tri_5_15", "tri_0_15", "tri_0_10"] | [-1.0, -1.0, -1.0] | 0.0002 |
| 2019-05-03 | ["tri_5_15", "tri_0_15", "tri_0_10"] | [-1.0, -1.0, -1.0] | -0.0010 |
| 2019-06-14 | ["tri_5_15", "tri_0_15", "stdx_tri_0_21_rank_dv_21_252"] | [-1.0, -1.0, -1.0] | -0.0002 |
| 2019-07-26 | ["tri_5_15", "tri_0_15", "tri_5_10"] | [-1.0, -1.0, -1.0] | 0.0025 |
