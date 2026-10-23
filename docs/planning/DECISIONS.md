# DECISIONS — 重构决策日志

一条一段，倒序。每条写：日期、决定、依据、验收数字、未做的事。
框架：`REFACTOR_FRAMEWORK_2026-10-21.md`；数据层设计：`PANEL_DESIGN.md`。

---

## D4 · 2026-10-22 · S1 全景图（粗网格）、S2 自举空分布、S3 家族化首次跑通

**决定。** `smart_beta/atlas/`：`templates.py`（T1–T13 模板枚举，粗网格 1,020 个 spec，含 OHLC 家族与滞后版本，
每个 spec 标记是否在 P-Q v2.3 可认证语法内）、`run.py`（按子表达式文本缓存 rolling/lag/横截面结果，float32；
每 spec 算周度 rank-IC、月度与周度 TD 多空净序列、T0/TS 敏感性、换手、盈亏平衡成本、覆盖率；CLI）、
`null.py`（S2）、`families.py`（S3）、`report.py`。

**结果（IS，top-1000，2016-01-29 … 2020-07-31）。**

| 项 | 值 |
|---|---|
| 粗网格 | 1,020 个 spec，311 s（0.3 s/spec，缓存命中约 85%） |
| S2 空分布：IC 层 | 观测最大 \|IC t\| 2.91；自举空分布的最大 \|t\| 95 分位 3.96，p = 0.29；**没有任何 spec 超过门槛** |
| S2 空分布：多空层（周度 TD 净序列 NW t） | 观测最大 \|t\| 7.21；空分布 95 分位 4.24，p = 0.001；18 个 spec（去掉滞后版本后 9 个）超过门槛，**全部是短窗成交额比率（dv_5_10 … dv_5_126）和 1 月反转 × 成交量交互，且全部为负号** |
| S3 家族 | 51 个家族，14 个单例，最大一族 647 个 spec（\|corr\| ≥ 0.7 把 T1/T4/T13 的大部分变体并成一族，阈值要细化） |

**读法（描述性，不做显著性主张）。** 在这份数据的 IS 上，整张语法表在横截面 IC 层面没有超出"全表最好的那个在无信号时的样子"。
多空层面唯一超出空分布的结构是"近期成交额相对长期成交额偏高的股票随后表现差"（负号的 dv 比率），
与 C3 的 IS 负偏一致，也是 M1-e 所有 run 第一名（反转类）背后的那个 bet。它在 IC 上弱而在分位组合上强，说明效应集中在极端分位。
这是 S4 要用整个候选池、而不是单个 pick 去 walk-forward 的第一个对象。

**被否决的方案。** 时间块置换前向收益作为空分布：持久的横截面溢价在置换后仍然存在（因子在 f 的排序与无关日期的收益通过持久的
股票特征相关），"空分布"的最大 \|t\| 反而大于观测值（5.4 对 2.9）。改为去均值的循环块自举（块长 13 周，对所有 spec 用同一组
时间索引，保留跨 spec 相关与块内自相关），这是对"多策略最大统计量"的标准处理。自举用的向量化 NW t 与 statsmodels 逐值一致。

**未做。** 细网格；S0 度量层验证（OHLC 估计量准不准）；家族阈值细化（两级聚类或按模板先分）；S4 方法层 walk-forward
（候选池秩相关、前后 k 名家族组合）；legacy 搬迁与 CLAUDE.md 重写。

**下一步。** S4：以家族代表为候选池，周度原点滚动，评价"排名规则 + k + 组合"；S0：OHLC 估计量的度量层验证；
然后 legacy → `legacy/`、CLAUDE.md/README 重写、清理副本。

---

## D3 · 2026-10-22 · 事件层对齐、统计量、search/ 与 M1-e 离线重放

**决定。** 第 3 周三项全部落地：
1. **事件原语按 legacy 的 K0/K1 语义重做**（`panel/build.py::_build_events`，复刻 `pqv2_events.build_event_inputs`）：
   仅 `EA_8K202`、k_session 在网格上；`days_since[row] = (row−1) − K`（K+1 ≤ row−1，≤ 504）；
   `ear = TRI_dated(K+1)/TRI_dated(K−1) − 1`，TRI_dated(d) 取未掩码 tri 在第一个 row_date > d 的行；
   K1 只对 B_e 事件（纽约时间 15:45–16:00 接收且在交易日）后移一个交易日（74 个事件）。
   Panel 字段 `ea_days_since_{K0,K1}`、`ea_ear_{K0,K1}`；`event_recent_ea_w<W>` 由 days 派生。
2. **统计量**（`backtest/stats.py`）：EWC_T23 单边 t 逐字移植，与 legacy 过程在 20 组随机序列上误差 4e-16；
   rank-IC / IC 向量化；NW t 的滞后阶数参数化。
3. **search/**：`pool.py`（读 C4 执行器 write-ahead 状态，状态规则同 `selection_study._state_status`）、
   `walkforward.py`（每候选求值一次并缓存，三情景，训练/测试窗按 `< cut` / `≥ cut`，m=1 选择，
   排名统计量 = 训练窗 **B-TD** 净序列的 EWC t，事件 spec 取 K0/K1 最小值）、`replay_m1e.py`（CLI）。
   **没有移植 LLM 生成执行器**：按定稿设计，LLM 不再生成表达式。

**结果。**

| 项 | 值 |
|---|---|
| C3 事件 spec（41，K0 与 K1 各一套，T0/TS，gross/net） | **41/41 等价**（相对误差 ≤ 1e-9），一次通过 |
| C3 合计 | **99/99** 候选的逐期 B 序列与 legacy 等价 |
| M1-e 重放：4 个 run、277 个唯一 spec | **285 s**（legacy 36 h） |
| 训练窗 B-T0/B-TS 净均值与 HAC t vs 执行器持久化指标（含事件 spec 的 K0/K1） | 全部一致，\|Δmean\| ≤ 3.5e-18，\|Δt\| ≤ 5.3e-15 |
| 候选池状态计数 | NEAR_DUPLICATE 36/32、NOT_CERTIFIED 5/13/13/7 与 `campaign4_m1e_result.md` 表 1 一致；legacy 的 EVALUATED 50/41/62/73 是再加"L-TD 下界统计量 VALID"后的数，B-TD 下 VALID 为 55/47/85/90 |
| m=1 选择（B-TD EWC t） | 四个 run 的第 1 名与 legacy 的 L-TD 第 1 名**完全相同**（rev_15d_loser、rev_18_dv120_scaled、ret_vol_60、tri_reversal_1m_inverse） |
| 测试 | `tests/search` 2 个 55 s；`tests/backtest` 事件等价 1 个 4.4 min |

**读法。** 换成 B-TD 点估计排名后，M1-e 的结论不变：四个 run 的第一名和 legacy 一致，测试窗全部为负
（W1 的 EWC t −0.46 / −0.58）。差别在于候选池：L 下界把 5/6/23/17 个候选判为 NOT_ASSESSED，B 把它们
全部纳入；前 5 名里出现了 legacy 没有的候选（如 treatment W1 的 `rev_skip3_18`，测试窗 +0.25%/期）。
这正是 REFACTOR_FRAMEWORK §9.1 "方法层读数看整个候选池而非单个 pick"要做的事，留给 S4。

**未做。** 周度 formation 的 walk-forward（框架已支持 `freq='w'`，M1-e 重放按月以对齐 legacy）；
S1 全景图与 S2 置换空分布（第 4 周起）；legacy 搬迁与 CLAUDE.md 重写（第 4 周）。

**下一步。** 第 4 周：S1 全景图（模板枚举 + rolling 结果缓存）、S2 置换空分布、S3 家族化；
legacy → `legacy/`；CLAUDE.md/README 重写；清理桌面机副本和陈旧 worktrees。

---

## D2 · 2026-10-22 · 向量化求值器 + 回测建成，58 个非事件 C3 候选与 legacy 逐期序列等价

**决定。** 新增 `smart_beta/expr/`（legacy JSON 表达式 → AST → numpy 求值，rolling/lag/rank/standardize 语义
按 `spec/transforms.py`）和 `smart_beta/backtest/`（分组排序、多空、换手成本、T0/TS/TD 情景、NW t）。
等价目标是 Campaign-3 的 99 个候选在 IS 上的 B-T0 / B-TS 逐期 gross 与 net 序列（`screen_cache/*.export.json`）。

**结果。**

| 项 | 值 |
|---|---|
| 非事件 spec（SIMPLE 35 + STD_X_RANK 23） | **58/58 等价**，T0 与 TS、gross 与 net，最大相对误差 4.8e-13（`exact` 与 `legacy` 两种 rolling 模式都通过） |
| 事件 spec（EVENT_SIMPLE 41） | 0/41，事件原语（K0/K1 时点、days_since、EAR）尚未按 legacy 语义移植；第 3 周目标 |
| 单因子：求值 | 0.2–1.3 s（含 252 日窗口和横截面算子） |
| 单因子：三情景月度回测 | 0.04 s |
| 单因子：周度 TD 回测（231 个 formation） | 0.04 s |
| legacy 同一评估 | 143 s / 3.3 GB |
| 测试 | `tests/expr` 24 个单元测试 0.7 s；`tests/backtest` 5 个真实数据测试 5 分钟（99 个 spec × 2 模式） |

**为对齐 legacy 而确认的三条语义（都已写进代码注释和 PANEL_DESIGN）。**
1. **P-Q 隔离 overlay 在求值前把被隔离的输入格子置 NaN。** `pqv2_evaluation._alias_frames` 对 tri/ret/dv
   施加 `Overlay.mask`（状态 1 QUARANTINED、2 PROPAGATED）。Panel 新增 `inputs/pq_mask_{tri,ret,dv}`
   （tri 651,408 格、ret 7,560、dv 5,193），`expr.inputs.inputs_for(..., overlay=True)` 默认施加。
   用同样掩码重跑 legacy 流水线，declaration 哈希与导出文件逐字节一致，是这次定位的决定性证据。
2. **最后交易日恰为 f+h 的成员也是 terminal-affected。** T0 值不变，但 TS/TD 的 τ 要施加。原实现用
   `(f, f+h)` 开区间，导致 TS 全部不一致；改为 `[f, f+h]`。
3. **实现收益的权威是 `returns/daily_returns.parquet`。** trusted 帧会把退市前尾部的零收益 VALID 行排除在许可段外
   （实测只有 YHOO 2017-06 的 7 行），legacy 的 D7b 用 daily_returns 的 VALID 行复合到最后一个有效日。Panel 对
   daily_returns 覆盖的 1,920 只用其 VALID 行作为实现收益，其余 key 用 trusted 回移。

**排除的方案。** 累积和（cumsum）rolling：在 dv 这种动态范围 1e-4 到 1e12 的数据上，舍入误差会翻转
rank-first 的分组边界，8 个 STD_X_RANK spec 的序列偏差达 33%。已删除；atlas 阶段改为按 (字段, 算子, 窗口)
缓存 rolling 结果。pandas 自己的在线算法在零成交量名字上也有 4.7e-6 的相对误差，但那些名字不在 top-1000 内。

**未做。** 事件层；EWC t（`science/procedures`）尚未平移到 `backtest/stats.py`；IC 统计量未写；周度 formation
的 HAC 滞后阶数沿用 6（21 日持有 / 5 日步长约 4 阶，够用，但应参数化）。没有提交。

**下一步（第 3 周）。** 事件原语移植并对齐 41 个事件 spec；IC / rank-IC 与 EWC t；`search/` 平移 C4 的
contract/A4/walk-forward 并用 `c4m1e_runs` 的记录离线重放 M1-e。

---

## D1 · 2026-10-22 · 探索层 Panel 建成，与 legacy 容差等价

**决定。** 新代码放在 `smart_beta/panel/`（builder、loader、OHLC worker、source 解析），只依赖
numpy/pandas/pyarrow，不 import 任何 legacy 研究或评估模块。legacy 代码本周**不物理移动**：
`git mv` 到 `legacy/` 会让 884 次提交的路径和 6,991 个测试同时失效，收益为零；改为在第 4 周清理时
一并搬。本周的"冻结"是约定：`smart_beta/panel/` 不 import legacy，legacy 不改。

**Panel 实际参数。**

| 项 | 值 |
|---|---|
| 轴 | 2,137 个交易日（2015-01-05 … 2023-06-30）× 5,661 个 security_key |
| formation | 90 个月末 + 388 个周末（每 ISO 周最后一个交易日，自 2016-01-29） |
| 输入层 | tri、ret、dv（float64，与 trusted_inputs 逐元素相等）；open/high/low/close、intraday、overnight、range、clv、gk_var（float32，OHLC 派生，再滞后一日）；ea_days_since（int16）、ea_ear_last（float32，仅 EA_8K202 事件，49,162 个，1,637 只） |
| 实现层 | ret（未滞后）、valid、last_session |
| 资格层 | rank_m、top200/500/1000_m |
| 磁盘 | 868 MB，`data_store/panel/91fe1b189b9e418d/` |
| 构建 | 55 s，峰值 RSS 2.0 GB，6 个 OHLC 进程（spawn） |
| 加载 | manifest+轴 7 ms；字段 mmap 按需读页，进程常驻 29 MB；一次 90 行 formation 的 tri 归约 22 ms |

**等价测试（`tests/panel/`，10 个，16 s，标记 `realdata`）。**

| 测试 | 结果 |
|---|---|
| E1 tri/ret/dv vs trusted_inputs | 逐元素相等，NaN 位置一致，无多余填充 |
| E2 top200/500/1000 vs universe_development | 集合相等，每月恰好 N 只 |
| E3 terminal_affected(h=21) vs labels.parquet | 89,000 对全部一致 |
| E4 21 日 T0 forward return vs legacy `align_forward_returns` | 150 只 × 60 个 formation，最大相对误差 ≤ 1e-9 |
| E5 overnight∘intraday = ret | p99.9 绝对误差 ≤ 1e-6，最大 ≤ 5e-6（float32） |
| E6 隔离 | manifest 来源不含 reserve_sealed；轴止于 2023-06-30；TRI 全部在许可段内 |

**与设计稿的四处出入（以数据为准，设计稿已同步改）。**
1. key 取三张 trusted 表的并集 5,661 只，而非 TRI 的 5,471 只；TRI 缺失处为 NaN。
2. 事件原语只用 `EA_8K202`（legacy 同样排除 EA_PERIODIC_FALLBACK/FPI_6K/FPI_20F）。
3. terminal_affected 的区间是 **[f, f+h]** 含 f：最后交易日恰为 formation 日的成员，legacy 记为
   EMPTY_OBSERVED_PATH_IDENTITY 且 terminal_affected=True，共 29 例；原设计的 (f, f+h] 漏掉它们。
4. tri/ret/dv 的第 0 行（2015-01-05）有值，因为 trusted 表自带滞后、源为 2015-01-02；只有 OHLC 派生
   字段由 builder 再滞后，第 0 行为 NaN。

**构建中发现并修掉的缺陷。** 许可段到滞后行的映射起初差一位（anchor 在轴之前时，anchor 的 TRI=1
落在第 0 行），导致 2,863 个 TRI 值"在段外"；改为"源会话 s 的值在第一个 > s 的 row_date 上"后为 0，
builder 现在对此断言。

**未做。** legacy 未搬；CLAUDE.md 未改；`tests/panel` 之外的新单元测试没有（builder 的纯函数测试放到
第 2 周随求值器一起写）；没有提交。

**下一步（第 2 周）。** `smart_beta/expr/` 向量化求值器 + `smart_beta/backtest/`，等价目标是 C3 的
99 个候选在 IS 上的 L-T0/L-TS/L-TD 统计量（容差）。
