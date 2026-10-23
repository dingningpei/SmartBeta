# S5 constructions (walk-forward, scenario TDD, top-1000, 10 bps)

- rule ls_t on the training-window tdd series; pool 818 unlagged specs; train 104 / test 52 weekly formations, step 6, embargo 4; 14 origins (overlapping: the t over origins is descriptive)

- `test_mean_per_h`: mean net long-short per holding period in the test window; `annualised` = x 252/h; `median_within_window_t`: NW t inside one test window.

| construction | k | h | neutralize | n_origins | test_mean_per_h | test_mean_t_over_origins | test_mean_annualised | median_within_window_t | pos_origins | turnover | n_sortable |
|---|---|---|---|---|---|---|---|---|---|---|---|
| single | 1 | 21 | False | 14 | 0.0006 | 1.0444 | 0.0068 | 0.0030 | 0.5000 | 0.6607 | 974.8970 |
| single_neut | 1 | 21 | True | 14 | -0.0007 | -1.4460 | -0.0084 | -0.4278 | 0.2857 | 0.6616 | 834.8159 |
| rankavg_k3 | 3 | 21 | False | 14 | 0.0015 | 1.5372 | 0.0174 | 0.0056 | 0.5000 | 0.6395 | 973.1690 |
| rankavg_k5 | 5 | 21 | False | 14 | 0.0019 | 2.1459 | 0.0225 | 0.1376 | 0.6429 | 0.6263 | 973.9409 |
| rankavg_k3_neut | 3 | 21 | True | 14 | 0.0005 | 0.6054 | 0.0064 | -0.1367 | 0.4286 | 0.6388 | 833.8434 |
| rankavg_k3_h42 | 3 | 42 | False | 14 | 0.0042 | 2.6703 | 0.0251 | 0.2842 | 0.7143 | 0.6395 | 973.1690 |
| rankavg_k3_h63 | 3 | 63 | False | 14 | 0.0088 | 3.1683 | 0.0350 | 0.6825 | 0.9286 | 0.6395 | 973.1690 |

## rankavg_k3 picks per origin

| origin | picks | signs | test_mean |
|---|---|---|---|
| 2018-01-26 | ["tri_0_10_x_dv_5_21", "tri_0_10", "stdx_tri_0_10_rank_dv_5_63"] | [-1.0, -1.0, -1.0] | 0.0029 |
| 2018-03-09 | ["tri_0_10_x_dv_5_21", "tri_0_21_x_dv_5_21", "tri_0_5_x_dv_5_21"] | [-1.0, -1.0, -1.0] | -0.0006 |
| 2018-04-20 | ["tri_0_10_x_dv_5_21", "tri_0_5_x_dv_5_21", "tri_0_21_x_dv_5_21"] | [-1.0, -1.0, -1.0] | -0.0011 |
| 2018-06-01 | ["tri_0_10_x_dv_5_21", "tri_0_21_x_dv_5_21", "tri_0_5_x_dv_5_21"] | [-1.0, -1.0, -1.0] | -0.0010 |
| 2018-07-13 | ["tri_0_10_x_dv_5_21", "dv_10_21", "tri_0_5_x_dv_5_21"] | [-1.0, -1.0, -1.0] | -0.0020 |
| 2018-08-24 | ["tri_0_10_x_dv_5_21", "tri_0_21_x_dv_5_21", "dv_10_21"] | [-1.0, -1.0, -1.0] | 0.0000 |
| 2018-10-05 | ["tri_0_10_x_dv_5_21", "tri_0_21_x_dv_5_21", "ear"] | [-1.0, -1.0, 1.0] | 0.0019 |
| 2018-11-16 | ["tri_0_21_x_dv_5_21", "tri_5_15", "tri_0_10_x_dv_5_21"] | [-1.0, -1.0, -1.0] | 0.0110 |
| 2018-12-28 | ["clv_63", "tri_21_42", "tri_15_63"] | [1.0, 1.0, 1.0] | -0.0008 |
| 2019-02-08 | ["tri_21_42", "ear", "tri_5_15"] | [1.0, 1.0, -1.0] | 0.0063 |
| 2019-03-22 | ["tri_5_15", "tri_0_15", "tri_3_15"] | [-1.0, -1.0, -1.0] | 0.0013 |
| 2019-05-03 | ["tri_5_15", "tri_3_15", "tri_0_15"] | [-1.0, -1.0, -1.0] | -0.0000 |
| 2019-06-14 | ["tri_5_15", "stdx_tri_0_21_rank_dv_63_252", "tri_3_15"] | [-1.0, -1.0, -1.0] | -0.0008 |
| 2019-07-26 | ["tri_5_15", "stdx_tri_0_21_rank_dv_63_252", "tri_3_15"] | [-1.0, -1.0, -1.0] | 0.0033 |
