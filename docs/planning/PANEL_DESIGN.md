# Panel 字段与文件设计（重构第 1 周，草案 2026-10-22）

- **性质：** 设计稿，2026-10-22 用户通过；已按实现同步修订（见 DECISIONS.md D1 的四处出入）。
- **依据：** `docs/discovery_dataset_v1_contract.md` §5–§11、`derived/` 各表的实际 schema、
  P-Q v2.5 的 TD 规则、`REFACTOR_FRAMEWORK_2026-10-21.md` §4 和 §9。
- **一句话：** Panel 是探索层唯一的数据入口，一次构建、常驻内存，只含开发期
  （2015-01-02 … 2023-06-30），物理上不含 reserve 的任何一行。

---

## 1. 坐标轴

| 轴 | 内容 | 规模 | 来源 |
|---|---|---|---|
| `dates` | NYSE 交易日，2015-01-02 … 2023-06-30 | 2,137 | `vendors/tiingo/calendar_source.py`（硬编码日历，与 `trusted_inputs` 的 `row_date` 集合一致） |
| `keys` | `security_key`，形如 `TIINGO:GMCR:2001-01-12` | 5,661 | 三张 `trusted_inputs` 表的 key 并集（TRI 只覆盖其中 5,471 只，其余处 TRI 为 NaN） |
| `formations_m` | 月末 formation，2016-01-29 … 2023-06-30 | 90 | `universe/*/formations.parquet`，`partition == DEVELOPMENT` |
| `formations_w` | 周度 formation：每 ISO 周最后一个交易日，自首个月末 formation 2016-01-29 起 | 388 | 由 `dates` 派生 |

- 所有矩阵的形状都是 `(len(dates), len(keys))`，行是交易日，列是证券；formation 级矩阵是 `(len(formations_*), len(keys))`。
- key 用 `security_key` 而不是 ticker：322 个 ticker 对应多个 key（符号复用）。ticker 只在读原始文件时用，映射来自 `identity/*/identity_assignment.parquet` 的 `(ticker, listed_start, listed_end)` 区间。
- **reserve 的 38 个 formation 和 2023-07-03 以后的任何数据都不进 Panel。** 构建器只读 `derived/` 和 `raw/`，不打开 `reserve_sealed/`；manifest 记录读过的每个文件路径和哈希，守卫脚本（`scrubrun.sh`）继续拦网络和密钥。

## 2. 三层字段

### 2.1 `inputs/`：因子输入层（已滞后一个交易日，"行 d 上的值是 d−1 收盘已知的"）

这一层直接对应契约 §11.1 的 D7 桥规则，和 legacy 的 `trusted_inputs` 完全同口径，是等价测试的目标。

| 字段 | dtype | 来源 | 说明 |
|---|---|---|---|
| `tri` | float64 | `trusted_inputs/total_return_index.parquet` 透视 | 分段 TRI（segment 内从 anchor=1 累乘），段外为 NaN；只取 `segments.admitted == true` 的段 |
| `ret` | float64 | `trusted_inputs/daily_total_return.parquet` | 认证路径的日总收益（raw close + divCash/splitFactor），无效日 NaN |
| `dv` | float64 | `trusted_inputs/dollar_volume.parquet` | raw close × raw volume；零成交量为 0，缺行为 NaN |
| `open`, `high`, `low`, `close` | float32 | `raw/b-*/<ticker>.json.gz`，按 key 区间切片，**再滞后一日** | **未调整**原始价。只用于日内比率，所以不需要复权；跨日比较一律通过 `ret` |
| `intraday` | float32 | `close/open − 1`（同一日，再滞后） | 日内收益 |
| `overnight` | float32 | `(1 + ret_unlagged)/(1 + intraday_unlagged) − 1`，再滞后 | 隔夜收益；用认证的 `ret` 反推，分红拆股自动落在隔夜段 |
| `range` | float32 | `(high − low)/close` | 日内振幅 |
| `clv` | float32 | `(close − low)/(high − low)`，`high == low` 时 NaN | 收盘位置 |
| `gk_var` | float32 | Garman-Klass 单日方差项 `0.5·ln(h/l)² − (2ln2−1)·ln(c/o)²` | 区间波动率估计量的日项，rolling 后开方 |
| `ea_days_since_K0`, `ea_days_since_K1` | float32 | `edgar-*/events.parquet`（开发期，仅 `EA_8K202`，k_session 在网格上） | 复刻 legacy `pqv2_events.build_event_inputs`：行 d 上 = (d−1) − K，要求 K+1 ≤ d−1 且 ≤ 504，否则 NaN；K1 把 B_e 事件（15:45–16:00 ET 接收）后移一个交易日 |
| `pq_mask_tri`, `pq_mask_ret`, `pq_mask_dv` | bool | `quarantine/pq-*/input_states.parquet`，状态 1、2 | P-Q 隔离 overlay。legacy 在求值前把这些格子置 NaN（`_alias_frames`）；`expr.inputs.inputs_for(overlay=True)` 默认施加 |
| `ea_ear_K0`, `ea_ear_K1` | float32 | 同上 + 未掩码 `inputs/tri` | 最近一次已知公告的 `TRI_dated(K+1)/TRI_dated(K−1) − 1`，与 days 同一行集；`event_recent_ea_w<W>` = (days ≤ W)，days 为 NaN 处 NaN |

OHLC 的质量规则：`open/high/low ≤ 0`、`high < low`、`high < max(open, close)`、`low > min(open, close)` 的行整行置 NaN 并计数；`qc/day_flags.parquet` 里标为非 VALID 的证券日同样置 NaN。OHLC 在契约里是 LIVE_RECORDED / NOT_CERTIFIED，Panel 原样继承这个标签，报告里披露。

### 2.2 `realized/`：实现收益层（未滞后，按本交易日）

| 字段 | dtype | 来源 | 说明 |
|---|---|---|---|
| `ret` | float64 | `returns/daily_returns.parquet` 的 VALID 行（覆盖 1,920 只成员 key，其余会话 NaN）；未覆盖的 key 用 `inputs/ret` 向前移一行 | 行 d 上是 d 当日的总收益；forward return 从 f+1 起累乘。以 daily_returns 为权威是因为 trusted 帧会漏掉退市前尾部的零收益 VALID 行（D2） |
| `valid` | bool | `returns/daily_returns.parquet` 的 `session_status == VALID`，扩展到全部 key | 无效日不参与累乘；窗口内有无效日则该标签 NaN（契约 §10：不前向填充） |
| `last_session` | int32，每 key 一个 | `qc/security_qc.parquet` 的 `last_usable_date` | 证券最后一个可用交易日的行号；`> len(dates)−1` 表示超出开发期 |

**终止情景不预存三张矩阵。** TS 和 TD 的 τ 取决于证券在该因子该 formation 落在哪条腿（契约 §9.4，v2.5 V25-2），只能在回测时按腿施加。回测对 (f, h) 判定 `affected = f ≤ last_session ≤ f+h`（两端都含：最后交易日恰为 f 的成员观测路径为空；恰为 f+h 的成员 T0 值是全窗口收益但 TS/TD 仍施加 τ），然后 `v = (1+R_obs)(1+τ_leg) − 1`，τ 按情景取：T0 为 0；TS 多头 −1、空头 +1；TD 多头 −0.55、空头 +0.55；中间分组为 0。这修正了框架文档 §4 里"三张收益矩阵"的说法。

### 2.3 `universe/`：资格层

| 字段 | 形状 | dtype | 来源 |
|---|---|---|---|
| `rank_m` | (90, keys) | int16 | `universe/universe_development.parquet` 的 `rank`；不在池内为 0 |
| `top200_m`, `top500_m`, `top1000_m` | (90, keys) | bool | 同表 |
| `formation_idx_m` | (90,) | int32 | 月末 formation 在 `dates` 里的行号 |
| `formation_idx_w` | (388,) | int32 | 周度 formation 行号 |
| `universe_of_w` | (388,) | int16 | 每个周度 formation 对应的月度 universe 下标：最近一个 ≤ f 的月末 |

周度 formation 的资格 mask 就是对应月份的 mask。这符合契约 §5 "U_f 适用于 close(f) 形成的组合"的精神，并且不改变 universe 的定义（契约禁止为了结果改流动性规则）。

## 3. 文件布局

```
data_store/panel/<panel_id>/          # panel_id = 构建输入哈希的前 16 位
  manifest.json                        # 来源文件及其 SHA-256、契约哈希、构建参数、维度、构建时间、内存、QC 计数
  axes/dates.npy                       # int32，自 1970-01-01 的天数
  axes/keys.json                       # security_key 列表（列序）
  axes/formations_m.npy, formations_w.npy, universe_of_w.npy
  inputs/<field>.npy                   # 每个字段一个 .npy，形状 (2137, 5661)
  realized/ret.npy, valid.npy, last_session.npy
  universe/rank_m.npy, top200_m.npy, top500_m.npy, top1000_m.npy
  qc/ohlc_rejects.parquet              # 被置 NaN 的 OHLC 行及原因
```

- 每个字段独立 `.npy`，`np.load(mmap_mode="r")` 按需加载。一次探索通常只碰 5 到 8 个字段。
- 大小：float64 矩阵 2,137 × 5,471 × 8 B ≈ 93 MB；float32 约 47 MB。全部字段约 900 MB，常驻 400 到 600 MB。
- `tri`、`ret`、`dv` 保持 float64，因为等价测试要和 legacy 的 float64 帧在 1e-12 以内一致；OHLC 派生字段用 float32，因为它们本来就是 NOT_CERTIFIED，精度不是瓶颈。
- panel_id 由来源哈希决定：derived 任何一张表变了，panel_id 就变，旧 Panel 不会被静默覆盖。

## 4. 构建流程

1. 读 `trusted_inputs` 三张长表，透视成矩阵，列对齐 `keys`，行对齐 `dates`。断言行集合等于日历、`row_date − source_session` 全部对应"上一个交易日"。
2. 读 `segments.parquet`，把未 admitted 的段在 `tri` 上置 NaN。
3. 读 `identity_assignment`，建 `(ticker, listed_start, listed_end) → key`；按 key 从 `raw/` 读 OHLC，切到区间，对齐日历，做 §2.1 的质量规则，再滞后一日。
4. 从 `inputs/ret` 反推 `realized/ret`；从 `daily_returns` 和 `security_qc` 建 `valid` 和 `last_session`。
5. 从 `universe_development` 建 `rank_m` 和三个 mask；派生周度 formation 网格。
6. 从 EDGAR `events.parquet`（开发期那份）建 `ea_days_since` 和 `ea_ear`。
7. 写 manifest，含每个来源文件的 SHA-256 和契约文件 `discovery_dataset_v1_contract.md` 的哈希。

实测：构建 55 s（6 个 OHLC 进程），峰值 2.0 GB；加载 7 ms，字段 mmap 按需读页。

## 5. 等价测试（容差，不是字节）

| 测试 | 对象 | 判据 |
|---|---|---|
| E1 输入帧 | `inputs/{tri,ret,dv}` vs `trusted_inputs` 长表 | 逐元素相等（含 NaN 位置），float64 |
| E2 universe | `top500_m` 等 vs `universe_development` | 集合相等，90 个 formation |
| E3 终止标签 | 回测的 `affected(f, h=21)` vs `returns/labels.parquet` 的 `terminal_affected` | 90 个 formation × 1,000 成员全部相等 |
| E4 forward return | Panel 累乘的 21 日 T0 收益 vs legacy `align_forward_returns` | 相对误差 ≤ 1e-9，C3 的 18 个 spec 对应的 formation |
| E5 OHLC 自洽 | `overnight` 与 `intraday` 复合 vs `ret` | 绝对误差 p99.9 ≤ 1e-6、最大 ≤ 5e-6（float32） |
| E6 隔离 | manifest 的来源路径 | 不含 `reserve_sealed`；dates 最大值 ≤ 2023-06-30 |

E1 到 E4 是 legacy 等价的全部内容；第 2 周的向量化求值器只要再对 C3 的 99 个候选做一次 IS 统计量对照即可。

## 6. 三个待定点（2026-10-22 用户按建议通过）

1. **key 的范围。** 现在取 `trusted_inputs` 的 5,471 个 key，即进入过 top-1000 池的证券。全量 10,903 只会把矩阵翻倍而 OHLC 家族并不需要池外证券。建议保持 5,471。
2. **OHLC 的 NOT_CERTIFIED 标签。** 探索层照用，S6 预注册前对最终用到的 OHLC 字段做一次样本级审计（契约 §7 的方式）。建议这样，而不是现在就做全量认证。
3. **周度 formation 的定义。** 每周最后一个交易日，与月末 formation 重合时合并为一个。另一种是固定星期五。建议前者，因为它和月末网格天然对齐。
