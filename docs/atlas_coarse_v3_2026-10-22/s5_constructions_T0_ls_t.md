# S5 constructions (walk-forward, scenario T0, top-1000, 10 bps)

- rule ls_t on the training-window t0 series; pool 340 unlagged specs; train 104 / test 52 weekly formations, step 6, embargo 4; 14 origins (overlapping: the t over origins is descriptive)

- `test_mean_per_h`: mean net long-short per holding period in the test window; `annualised` = x 252/h; `median_within_window_t`: NW t inside one test window.

| construction | k | h | neutralize | n_origins | test_mean_per_h | test_mean_t_over_origins | test_mean_annualised | median_within_window_t | pos_origins | turnover | n_sortable |
|---|---|---|---|---|---|---|---|---|---|---|---|
| single | 1 | 21 | False | 14 | 0.0013 | 0.9503 | 0.0156 | 0.0030 | 0.5000 | 0.5849 | 973.9038 |
| single_neut | 1 | 21 | True | 14 | 0.0005 | 0.4335 | 0.0064 | -0.1075 | 0.4286 | 0.5836 | 831.6827 |
| rankavg_k3 | 3 | 21 | False | 14 | 0.0026 | 2.3640 | 0.0309 | 0.4145 | 0.6429 | 0.5826 | 968.9025 |
| rankavg_k5 | 5 | 21 | False | 14 | 0.0031 | 2.8954 | 0.0374 | 0.4773 | 0.7143 | 0.5756 | 980.2349 |
| rankavg_k3_neut | 3 | 21 | True | 14 | 0.0022 | 2.2094 | 0.0265 | 0.6163 | 0.6429 | 0.5803 | 829.0742 |
| rankavg_k3_h42 | 3 | 42 | False | 14 | 0.0053 | 4.2800 | 0.0319 | 0.6330 | 0.7857 | 0.5826 | 968.9025 |
| rankavg_k3_h63 | 3 | 63 | False | 14 | 0.0078 | 3.0135 | 0.0312 | 0.5725 | 0.8571 | 0.5826 | 968.9025 |

## rankavg_k3 picks per origin

| origin | picks | signs | test_mean |
|---|---|---|---|
| 2018-01-26 | ["tri_0_10", "ret_mean_10", "tri_0_15"] | [-1.0, -1.0, -1.0] | 0.0041 |
| 2018-03-09 | ["tri_0_10", "tri_0_15", "ret_mean_10"] | [-1.0, -1.0, -1.0] | 0.0064 |
| 2018-04-20 | ["dv_10_21", "tri_0_10", "tri_0_21_x_dv_5_63"] | [-1.0, -1.0, -1.0] | 0.0033 |
| 2018-06-01 | ["dv_10_21", "tri_0_21_x_dv_5_63", "tri_0_10"] | [-1.0, -1.0, -1.0] | 0.0032 |
| 2018-07-13 | ["dv_10_21", "dv_5_42", "tri_0_21_x_dv_5_63"] | [-1.0, -1.0, -1.0] | -0.0025 |
| 2018-08-24 | ["dv_10_21", "tri_0_10", "tri_21_42"] | [-1.0, -1.0, 1.0] | 0.0073 |
| 2018-10-05 | ["ear", "ear_recent60", "tri_21_42"] | [1.0, 1.0, 1.0] | -0.0022 |
| 2018-11-16 | ["tri_5_15", "tri_21_42", "dv_10_21"] | [-1.0, 1.0, -1.0] | 0.0107 |
| 2018-12-28 | ["clv_63", "tri_21_42", "intraday_sum_126"] | [1.0, 1.0, 1.0] | -0.0019 |
| 2019-02-08 | ["tri_21_42", "ear", "tri_5_15"] | [1.0, 1.0, -1.0] | 0.0063 |
| 2019-03-22 | ["tri_5_15", "tri_0_15", "tri_0_10"] | [-1.0, -1.0, -1.0] | 0.0002 |
| 2019-05-03 | ["tri_5_15", "tri_0_15", "tri_0_10"] | [-1.0, -1.0, -1.0] | -0.0010 |
| 2019-06-14 | ["tri_5_15", "tri_0_15", "stdx_tri_0_21_rank_dv_21_252"] | [-1.0, -1.0, -1.0] | -0.0002 |
| 2019-07-26 | ["tri_5_15", "tri_0_15", "tri_5_10"] | [-1.0, -1.0, -1.0] | 0.0025 |
