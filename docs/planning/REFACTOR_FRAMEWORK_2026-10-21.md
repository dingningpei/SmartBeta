# SmartBeta 全项目重构框架（2026-10-21）

- **性质：** 独立 review + 重构提案。未改任何代码、测试或文档，未提交。
- **数据范围（用户 2026-10-21 决定）：** Dataset v1.2 的量价字段加上原始文件里已有但契约限定为"仅 QC"的 open/high/low；v1.3 的 EDGAR 事件原语保留。基本面附加包暂不购买（Tiingo 另售，$99–299/年），不排除以后加。不请求更长历史。
- **对象：** `main/` 仓库（master `98bd8d9`）、`data_store/`、`c4m1e_runs/`、`planner_tools/`，以及 2026-09-15 以来的全部 881 次提交。
- **一句话结论：** 项目把"最终确认（confirmation）"级别的审计仪式套在了每一次探索上，
  导致一个方法迭代周期约 1 周、一次因子评估 143 秒。重构的核心不是换架构图，而是
  **把探索层和确认层分开**，让探索层快 100 倍、流程轻 10 倍，确认层保留现有严格性。

---

## 1. 现状数字

| 维度 | 数值 | 含义 |
|---|---|---|
| 包代码 | 148k 行 / 200 文件 | 其中"仪式类"（hash/firewall/audit/admission/ledger…）约 40k 行，计算核心（panel/表达式/排序/收益/统计）约 16k 行 |
| 测试 | 170k 行 / 5,765 个 | 比生产代码还多；全套 838–949 s；`test_item12_full_regression` 在子进程里再跑一遍全套（421 s） |
| 哈希钉死 | 36 个测试文件、145 个不同 SHA-256 字面量 | 任何输出字节变化都会"打破认证"，重构代价极高 |
| 流程文档 | docs 24k 行 + worker_tasks 37.6k 行（178 份任务文档） | 文档行数 ≈ 生产代码的 42% |
| 提交 | 5 周 881 次：266 merge、202 docs、126 feat、96 fix | 约 70% 的提交是流程产物（merge/docs/barrier 记录），不是功能 |
| 重复实现 | `_sha`×33、`canonical_json`×28、`_as_date`×22、`_require_sha`×16 | 没有公共 util 层；每个任务在自己"拥有的文件"里重写 |
| 研究循环代数 | 5 代：`research/loop`、`experiment/orchestrator`、`pilot/runner`、`campaign/runner`+`runner2`+`campaign3_*`、`campaign4/` | 每代都包一层上一代，从未合并 |
| 评估栈代数 | 4 代：`pq_evaluation`、`pqv2_evaluation`、`pqv25/`、`evaluation/engine` | 同上 |
| 单因子评估 | **143 s / 3.34 GB RSS**（C4M1-3 barrier 记录） | 数据只有 10,903 只股票 × ~2,700 交易日 × 3 个字段 |
| 一次 walk-forward | 100 proposals：treatment 10.0 h，control 25.6 h | 其中 LLM 成本仅 USD 1.06；时间全花在评估 |
| M1-s 选择规则研究 | 28 个 spec，15,123 s（约 9 min/spec） | 一个纯 IS 的描述性研究跑了 4.2 小时 |
| 科研产出 | 6 周：C3 null → M1-e fail → M1-s 无规则有效 | 迭代频率约 1 个方法/周，不可能收敛 |

---

## 2. 效率低下的根因（按影响排序）

### R1. 探索被按确认标准执行（最根本）

`CLAUDE.md` §4–§8 定义的流程（冻结 spec → 授权 → Pi worker → 精确 SHA 独立 review → R1…Rn
退回 → 全套 barrier → barrier 记录 → 结果文档 → 用户下一次授权）是为"最终确认不可自欺"
设计的。它被应用在了 **每一个** 任务上，包括纯描述性的 IS 诊断（M0-1…M0-4）、选择规则
研究（M1-s）和工程改动（E1–E5）。

证据：
- C4M1-3 一个任务：3 次退回、2 次 barrier（854 s + 949 s）、6 份文档；R3 在合并后、
  跑了几小时真实数据后才发现。
- 每个 barrier 都要用户用"同意/授权"解锁，用户成了串行瓶颈。
- 真正的科学信号（"候选池 76–89% 样本外为负"）在 M1-e 跑完后一句话就说清了，
  但得到它花了 36 小时机器时间 + 约 5 天流程时间。

### R2. 评估路径慢 100 倍以上

`pqv2_evaluation.py`（2,413 行，49 个 Python `for`）+ `returns.py`（41 个）逐 formation、逐
cell、逐 ticker 用 dict/Series 查表；每次评估重建 panel、重读 parquet + 几十个 json、
重算 hash。结果：143 s / 3.3 GB 评估一个表达式。

量级参考：IS 期间约 1,150 个交易日 × 约 4,000 只合格股票 = 460 万个格子；一个含 rolling
的表达式用 numpy 2D 数组计算在 0.1–0.5 s 内；54 次月度分组 + 多空收益 + EWC t 毫秒级。
**合理目标是每个因子 < 2 s（IS），比现状快 70–100 倍。** 这一项直接决定 walk-forward
从 10–26 小时变成 5–15 分钟。

### R3. "密封阶段不可改"让架构只能累加、不能收敛

`CLAUDE.md` §5 把"任务需要修改已密封阶段"列为硬停止；§8 把哈希钉死的输出当认证。
后果：每个新 campaign 都 import 上一代再包一层（campaign4 import campaign3_generation
import research/policy import pilot…），145 个 SHA 字面量让任何底层优化都"打破认证"。
5 代研究循环、4 代评估栈由此产生。密封本身没错，错在密封了 **实现** 而不是 **结果**。

### R4. 测试体系优化的是"证据可审计"，不是"开发速度"

- 测试行数 > 生产代码；5,765 个测试中大量是字节级 golden（hash、canonical JSON）。
- 一个密封测试把整套再跑一遍，barrier 翻倍到 14–16 分钟。
- 每次合并都跑全套：5 周 266 次 merge ≈ 60+ 小时纯等待测试。
- `tests/pqv2_oracle/`（4k 行）是第二份实现用来证明等价，每个 P-Q 小版本（v2.1→v2.5）
  都要一份"software barrier + equivalence"。

### R5. 多 agent 分工的成本大于收益

当前模式：Planning Claude 写冻结 spec（平均 5–7k 字节/任务）→ Pi worker（deepseek-v4-flash，
经 Herdr）实现 → Claude 精确 SHA review → 退回 2–4 次。仓库里没有 Codex 的痕迹（884 次
提交全部由本人账号 + Claude co-author，Pi 署名 3 次），所以"Claude 规划 + 便宜模型实现 +
Claude 审核"是实际运行的模式。它的问题：

- 便宜 worker 的产出需要 2–4 轮 review 才能合，review 本身又漏（R3 合并后才发现）；
- spec 要写到"不留解释空间"，所以 worker_tasks 累计 37.6k 行；
- 文件所有权规则（"只能动自己拥有的文件"）直接导致 `_sha`×33 这种复制。

对一个单人研究项目，**一个强模型直接实现 + 小 PR + 快测试** 比 **三层分工** 便宜得多。

### R6. 核心科学回路太窄、太慢，审计反而成了主业

- 表达式语法横截面只有 `rank`/`standardize`，不能做市场/β 中性、残差化、信号组合；
  `dv` 的 level 都不可表达（F4）。
- 生成器每次只提一个表达式，每个表达式都走完整的 T0/TS/TD + 事件 + 诊断路径；
  没有"快筛 → 精评"分层，所以 100 个 proposal 只有 102 个唯一评估也要 10 小时。
- 工程精力（E1–E5、v2.1–v2.5、desktop 位级一致性 gate）都在加固审计链，
  没有一项是在加快"提出假设 → 看到结果"。

### R7. 环境与副本蔓延

`ning_pei_ding@192.168.1.20/`（10-12 的桌面机旧副本）、`main/worktrees/` + 根 `worktrees/`
（104 MB 陈旧分支）、`planner_tools/attempt2–4`、三套 guard、`pyspy/` 只有 venv 没有 profile。
桌面机 8 核因"最后一位浮点不一致"被判为仅探索用，但探索层又没有被允许更宽松的标准，
等于把 8 核扔掉了。

---

## 3. 重构原则

1. **双层制。** `explore/`（快、可改、容差比较、无仪式）与 `confirm/`（慢、密封、哈希、
   预注册）物理分开。生成器、walk-forward、诊断、选择规则研究全部在 explore 层。
2. **密封结果，不密封实现。** 旧代码整体冻结为 `legacy/`（只读、可 import、用来复现历史
   结果）；新核心用一次性等价测试（容差 1e-9 相对误差，而不是字节相等）对 C3 的
   18 + 99 个 spec 证明等价，之后自由演进。
3. **数据一次进内存。** 一个 `Panel` 对象（dates × tickers 的 numpy 数组：TRI、ret、dv、open/high/low 的调整后序列、
   universe mask、三种终止情景的收益矩阵）从 parquet 一次加载、mmap 缓存，进程内共享。
4. **向量化为默认。** 评估路径里不允许逐 ticker / 逐 formation 的 Python 循环；
   逐 formation 只允许在分组统计这一层（54 次）。
5. **测试 < 2 分钟，无字节 golden。** explore 层用性质测试 + 容差等价；哈希钉死只保留在
   `confirm/`。
6. **一个 agent、小 PR、直接实现。** 规划/实现/审核三层分工只保留给 `confirm/` 的改动。
7. **度量"每天实验数"。** 这是唯一的效率 KPI。现状约 1/周；目标 ≥ 20/天。

---

## 4. 目标架构

```
smart_beta/
  panel/        # 数据层：从 data_store 的 parquet 构建 Panel（一次），缓存为 npz/mmap
                #   fields: tri, ret, dv, OHLC 派生, pq_mask, ea_*_K0/K1, eligible(mask), realized ret, last_session
                #   PIT 规则在这里一次性落成 mask，之后所有人只读数组
  expr/         # 表达式：AST + 向量化求值（numpy 2D）；横截面算子扩到
                #   rank/zscore/demean/neutralize(beta,dv)/residual/combine
  backtest/     # 分组排序、多空、成本、换手；情景(T0/TS/TD)是参数不是分支
                #   统计：EWC t、HAC、非重叠 t（从 science/procedures 平移）
  search/       # 生成器接口（LLM / 枚举 / 变异）、反馈渲染、去重与多样性(A4)、
                #   walk-forward、选择规则、trial 记账（从 campaign4 平移）
  confirm/      # 唯一有仪式的地方：fold 分区、reserve firewall、预注册、hash、
                #   K-PIT 写入、评估记录；只调用 panel/expr/backtest，不自带实现
  legacy/       # 现 smart_beta/ 原样冻结（只读），供复现 C1–C4 历史结果
  cli/          # run_walkforward / run_screen / build_panel / confirm_run
tests/
  unit/         # < 60 s
  equivalence/  # legacy vs new，C3 18+99 specs，容差比较；标记 slow，按需跑
  confirm/      # 哈希钉死、firewall、密封 fold；标记 confirm，只在确认前跑
```

数据流：

```
data_store parquet ──build_panel(一次, ~1 min)──> Panel(npz, ~1 GB)
Panel + Expr ──evaluate(<2 s)──> factor matrix ──sort(ms)──> L/S series ×3 情景
                                                      └──stats(ms)──> t, mean, turnover
search: generator → N 个 Expr → 快筛(T0, 仅 IS 训练窗) → top-k 精评(三情景) → 反馈/选择
confirm: 预注册的 Expr + 密封 fold → 同一套 backtest → 哈希 + 记录
```

性能目标（IS，笔记本）：

| 操作 | 现状 | 目标 |
|---|---|---|
| 单因子三情景评估 | 143 s / 3.3 GB | < 2 s / < 1.5 GB（Panel 常驻） |
| 100 proposal walk-forward（双臂） | 36 h | < 15 min |
| M1-s 类选择规则研究 | 4.2 h | < 5 min |
| 单元测试全套 | 14–16 min | < 2 min |
| 一个方法迭代（想法 → 结果） | ~1 周 | < 1 天 |

---

## 5. 流程重构

| 现在 | 改为 |
|---|---|
| Planning Claude 写 5–7k 字节冻结 spec → Pi/deepseek 实现 → R1…Rn 退回 → barrier | 一个强模型直接实现小 PR（< 500 行），自测，用户只看结果 |
| 每个任务一份 task/review/barrier/result 文档 | 一份 `DESIGN.md`（现状架构）+ `DECISIONS.md`（ADR 式决策日志，一条一段）+ 每个 campaign 一份结果文档 |
| 每次合并跑全套 15 分钟 | PR 跑 unit（< 2 min）；equivalence 在 panel/expr/backtest 改动时跑；confirm 只在确认前跑 |
| 用户在每个 barrier 授权 | 用户只在三处授权：开新 campaign、读干净数据（OOS/sealed/reserve）、写 K-PIT |
| 位级一致性 gate 决定桌面机能否用 | explore 层容差比较，桌面机 8 核全开跑搜索；confirm 层在笔记本复算 |
| 文件所有权 + 禁改密封模块 | `legacy/` 只读；其余自由重构，公共 util 单一来源 |
| `CLAUDE.md` 9 节流程规则 | 保留 §8 证据分类（搬到 `confirm/README`），其余替换为上面的双层规则 |

保留不变的科学纪律（这些是项目的真正资产）：PIT 口径、reserve 零开封、trial 记账、
预注册、IS/OOS/sealed/reserve 分层、"不为通过而放宽规则"。它们只是搬到 `confirm/`，
不再约束探索。

---

## 6. 迁移路线（4 周，每周一个可验收里程碑）

**第 1 周：Panel + 等价基线**
- `git mv smart_beta smart_beta/legacy`（保留 import 路径的 shim），全部旧测试标记 `legacy`，默认不跑。
- 写 `panel/build.py`：从 `data_store/discovery_dataset_v1/derived/{returns,universe,trusted_inputs}` 构建 Panel，输出 npz；记录构建时间与内存。
- 写 `tests/equivalence/test_panel_vs_legacy.py`：Panel 的 tri/ret/dv/mask 与 legacy 的 panel 在 C3 18 个 spec 的 formation 上容差一致。
- 验收：Panel 构建 < 2 min，加载 < 5 s，等价测试通过。

**第 2 周：expr + backtest**
- 向量化求值器（rolling 用 `sliding_window_view`/cumsum，横截面用 `argsort`/masked 统计）。
- 排序/多空/成本/三情景收益矩阵/EWC t。
- `tests/equivalence/test_c3_is_stats.py`：C3 99 个候选的 IS L-T0/L-TS/L-TD t 值与 `c4m1e_runs`/C3 历史记录容差一致。
- 验收：单因子 < 2 s；99 个 spec 全部通过等价。

**第 3 周：search（把 C4 搬过来并提速）**
- 平移 `campaign4/{contract,diversity,ranking,feedback,walkforward}` 到 `search/`，评估换新引擎；快筛/精评两级。
- 用 `c4m1e_runs` 的已记录 LLM 响应（kpit_copy、run_root）离线重放 M1-e，结果与 `docs/campaign4_m1e_result.md` 表 1–3 容差一致。
- 验收：M1-e 重放 < 15 min；M1-s 重放 < 5 min。

**第 4 周：confirm + 清理**
- 把 fold/firewall/预注册/hash/K-PIT 写入从 `evaluation/partition`、`dataset_v1/reserve_*`、`science/preregistration` 平移到 `confirm/`，只依赖新引擎。
- 删除 `ning_pei_ding@192.168.1.20/`、陈旧 worktrees、`planner_tools/attempt*`；guard 合并为一个。
- 重写 `CLAUDE.md`、`README.md`、`DESIGN.md`、`DECISIONS.md`。
- 验收：unit < 2 min；一个完整"想法 → walk-forward 结果"演练 < 1 天。

第 5 周起：回到研究本身。首批方法实验（每个 < 1 天）：扩展语法（β/dv 中性、残差动量、
信号组合）、holding period > 1 月、生成器枚举 vs LLM 对照。

---

### 6.1 进度（2026-10-22 更新）

| 周 | 状态 | 证据 |
|---|---|---|
| 第 1 周 Panel + 等价基线 | **完成**，提交 f11101c | 10 个等价测试；构建 56 s，加载 7 ms |
| 第 2 周 expr + backtest | **完成**，提交 3a7d8a0 | 58 个非事件 C3 候选逐期序列等价到 5e-13 |
| 第 3 周 事件层 / 统计量 / search / M1-e 重放 | **完成**（提交见 D3） | 99/99 C3 候选等价；M1-e 4 个 run 285 s 重放，训练窗 B 指标一致到 1e-15 |
| 第 4 周 S1 全景图 / S2 空分布 / S3 家族 | **完成**，提交 9e1dc7c | 1,020 个 spec 311 s；IC 层无 spec 超过自举空分布门槛；多空层 18 个成交额比率类为负 |
| 第 4 周 legacy 搬迁 / CLAUDE.md / README | **完成**（提交见 D5） | `legacy/{smart_beta,tests,scripts,worker_tasks,pilot_*}`，`legacy/docs -> ../docs`；新包 `__path__` 桥接；legacy 在自己目录下 6,981 个测试可收集 |

| S4–S6 | **完成**：S4/S5（D6–D9），TDD 主情景（D8），S6 预注册冻结（D11/D12），**T-B 读数 FAIL**（D13，t = −0.70，安慰剂第 32 百分位） | Reserve 仍 0 次打开 |
与原路线的两处偏离：legacy 未在第 1 周物理搬迁（收益为零、风险不小，推到第 4 周）；LLM 生成执行器不再移植（定稿设计里 LLM 不生成表达式）。

## 7. 保留 / 丢弃清单

**保留（搬家）：** Dataset v1.2 及其 contract；`derived/` 的 parquet；reserve 密封与 0 开封记录；
C3/C4 的历史结果文档与 trial 记账；`science/procedures` 的 EWC/非重叠 t；`campaign4/` 的
contract/A4/walk-forward 逻辑；`tests/pqv2_oracle` 作为等价测试的参照实现。

**冻结为 legacy（只读）：** 现 `smart_beta/` 全部、现 `tests/` 全部。

**删除：** 桌面机旧副本目录、两处 worktrees、`planner_tools/attempt2–4`、`pyspy/`、
`worker_tasks/`（移到 `docs/history/`，不再新增）。

---

## 8. 风险与取舍

| 风险 | 处理 |
|---|---|
| 新引擎与旧结果不等价，历史认证"失效" | 等价测试用容差而非字节；历史结果由 `legacy/` 永久可复现；`DECISIONS.md` 记一条"实现换代，结果不变" |
| 丢掉仪式后自欺风险上升 | 仪式全部保留在 `confirm/`，并且干净数据只能经 `confirm/` 读取（explore 层的 Panel 构建时物理不含 OOS/sealed/reserve 的行） |
| 4 周没有新科研产出 | 第 3 周起 M1-e/M1-s 重放就是第一次"同样问题 15 分钟出答案"；第 5 周开始实验吞吐是现在的 20 倍以上 |
| 桌面机浮点差异 | 探索层接受 1e-9 相对误差；只有 confirm 层要求笔记本复算 |

---

## 9. 挖掘流程（2026-10-21 讨论后定稿，量价 + OHLC 范围）

```
Panel（一次构建）
  ├─ S0 尺子提案：LLM 提出度量公式（公式、假设、推导、度量层验证方案），IS 上按度量误差验证；
  │     通过的进 Panel 派生字段或语法，S1/S2 重跑。不看任何因子收益。
  ├─ S1 全景图：穷举语法，IS 上算全部 spec 的 IC / 多空 B-TD / 换手          一次，几小时
  ├─ S2 空分布：3 个月时间块置换 ×200，得到"全表最好的 spec"在无信号时的分布
  ├─ S3 家族化：按 IS 多空序列相关（>0.7）聚类，几万 spec → 几十个家族；LLM 写机制
  ├─ S4 方法层 walk-forward：周度原点 ≥12 个，评价"排名规则 + k + 组合方式"
  ├─ S5 构造：秩平均、IS 内线性组合、β/dv 中性化、持有期 21–63 日，走 S4 框架
  ├─ S6 预注册 + T-B：一个过程，一份冻结文档，OOS+SEALED 合并（R1 重分区）跑一次
  └─ S7 Reserve：m=1，一次机会；之后 forward tier 按月累积
```

### 9.0 S0 尺子提案（2026-10-22 补充）

"公式"分两种：**度量公式**（如 Garman-Klass 波动率、Amihud 非流动性、β/残差波动率）把一个量测得更准，
靠理论推导加度量层验证；**因子公式**预测横截面收益，靠 S1–S5 的搜索、构造和 walk-forward。两者入口分开。

- **输入：** Panel 字段清单、现有语法、文献估计量；后续轮次加 S3 的家族表。不输入因子收益、不输入 S4 结果。
- **LLM 输出：** 每把尺子的公式、假设、推导、度量的对象，以及一个**不涉及因子收益**的验证方案
  （例：GK 与日收益实现方差相比，谁更接近长窗口真值；β 滚动估计的稳定性）。
- **过关：** 验证在 IS 上跑，通过的进 Panel 派生字段或表达式语法，然后 S1 全景图与 S2 置换空分布重跑；
  未通过的记录在案，不进搜索空间。
- **时点：** 项目开始一轮（文献标准估计量）；S3 之后可针对"有信息的家族"再提（只用"家族存在"这一信息，
  不用具体参数的收益）。
- **与 S5 的区别：** S0 评价"尺子准不准"（度量误差），S5 评价"组合成因子后 walk-forward 成不成"。

S0–S5 是探索层，全在 IS 上，Panel 构建时物理剔除 OOS/SEALED/reserve 的日期行。S6–S7 是确认层，保留全部密封、哈希、预注册。

### 9.1 统计量与规则的改变

| 项目 | 现在 | 改为 |
|---|---|---|
| 排名统计量 | 四情景取最小的 L-TD 下界 EWC t | B-TD 点估计的 IC t 和净多空 t；L 只作确认层附加条件 |
| 情景 | T0/TS × K0/K1 全过 | **TDD** 主结果（τ 只对困境型退市施加；用户 2026-10-23 定）；TD、TS 作敏感性披露；K 情景只对事件因子。理由见 DECISIONS D7 |
| 观测频率 | 月度，IS 54 点 | 周度 formation + 21 日持有（HAC 4 阶），IS 约 230 点；月度对照 |
| 多重检验 | 每个 proposal 记 1 次 trial | 置换空分布校准全景图；reserve 只接受一个预注册过程 |
| 候选去重 | 事后 A4 文本相似度 | 事前按收益相关聚类成家族 |
| 选择 | m=1 单因子 | 过程选出的前 k 家族组合 |
| 方法层读数 | 单个 pick 的测试窗 t | 候选池训练→测试秩相关；前 k 减后 k 家族组合的测试窗 t |
| LLM 角色 | 表达式生成器，看逐轮 IS 反馈 | 尺子提案者（S0）、家族分析员（S3）、构造假设提出者（S5）、预注册怀疑审稿人（S6） |

### 9.2 S1 模板（含 OHLC 家族）

| 模板 | 形式 | 经济含义 | 网格规模 |
|---|---|---|---|
| T1 TRI 比率 | lag(tri,a)/lag(tri,b) | 动量、反转，a 为跳过期 | 约 50 |
| T2 收益统计 | rolling_std/mean(ret,w) | 波动率、低波 | 约 14 |
| T3 成交额比率 | rolling_mean(dv,w1)/rolling_mean(dv,w2) | 异常成交量、关注度 | 约 20 |
| T4 风险调整 | T1 / rolling_std(ret,w) | 风险调整动量 | 约 350 |
| T5 交互 | T1 × T3、T1 × T2 | 量价交互 | 约 1,300 |
| T6 STD_X_RANK | standardize(T1) × rank(T3) | 现有认证语法 | 约 1,000 |
| T7 事件 | 事件原语 × T1/T2 | 盈余公告漂移及条件版本 | 几百 |
| **T8 日内振幅** | rolling_mean((high−low)/close, w) | 日内波动、流动性 | 约 10 |
| **T9 隔夜跳空** | rolling_sum(open/lag(close,1) − 1, w) 及其与日内收益 close/open − 1 的拆分 | 隔夜 vs 日内收益分解 | 约 30 |
| **T10 收盘位置** | rolling_mean((close−low)/(high−low), w) | 日内买卖压力 | 约 10 |
| **T11 区间波动率** | Parkinson、Garman-Klass 估计量，窗口 w | 更低噪声的波动率 | 约 20 |
| **T12 极值** | rolling_max(ret,w)、rolling_max(high/low,w) | 彩票效应（MAX） | 约 15 |
| T13 滞后 | lag(以上任一, k) | 信号衰减 | 每个 ×2–3 |

粗网格约 1 万个 spec，细网格约 5 万。每个 spec 同时标记是否落在 P-Q v2.3 可认证子集内（OHLC 家族都不在，S6 预注册前要先走一次语法扩展与认证）。

### 9.3 每个 spec 的产出

rank-IC 序列及其均值、HAC t、IR、胜率；等权五分组多空 21 日收益序列（T0、TD 各一条，TS 旁路）；换手、净收益、净 t、夏普、最大回撤；盈亏平衡成本；覆盖率。序列入库供 S2/S3 使用。报告以参数热力图为主：真实效应是连续的平滑区域，偶然高分是孤立格子。

### 9.4 数据范围说明

Tiingo Power（$30/月，2026-09-26 起）不含基本面 API；基本面是单独附加包（3/10/20+ 年，$99/$199/$299 每年），只有 20+ 年档能覆盖 2016 年起的开发窗。用户决定暂不购买（2026-10-21）。探测记录见 `docs/tiingo_fundamentals_probe_2026-10-21/`。若将来开通，数据层变为 v1.4：加字段不加市场，PIT 规则为首次报告版本加申报日固定滞后。
