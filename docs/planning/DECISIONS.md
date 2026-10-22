# DECISIONS — 重构决策日志

一条一段，倒序。每条写：日期、决定、依据、验收数字、未做的事。
框架：`REFACTOR_FRAMEWORK_2026-10-21.md`；数据层设计：`PANEL_DESIGN.md`。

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
