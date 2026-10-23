# DECISIONS — 重构决策日志

一条一段，倒序。每条写：日期、决定、依据、验收数字、未做的事。
框架：`REFACTOR_FRAMEWORK_2026-10-21.md`；数据层设计：`PANEL_DESIGN.md`。

---

## D12 · 2026-10-23 · S6 冻结补遗：读数代码也纳入哈希核对（读数仍未授权）

**问题。** D11 的闸门只核对三个文档和 Panel id，而读数的实际语义写在代码里：TDD 阈值（`backtest/sort.py` 的
`DISTRESS_RETURN = −0.30`、`DISTRESS_WINDOW = 20`）、缩尾与分组规则、`rank_average` 的"至少 ⌈k/2⌉ 个有值"、NW t 的实现。
改动其中任何一个都会悄悄改变冻结的读数。冻结文本 §6 还写了"核对代码提交号"，而脚本在 1fc184a 里改成了"只记录不强制"，
两者不一致。

**补救（不改冻结文档本身）。**
- `docs/planning/s6_frozen.json` 新增 `code_manifest`：读数路径实际导入的 21 个新核心源文件的 SHA-256（运行时从 `sys.modules`
  取得，无 legacy 模块）。记录时 HEAD 为 34d5242；自冻结提交 1fc184a 以来 `smart_beta/` 下唯一的改动是 `tb_read.py`
  本身增加这项核对和报告渲染，`tb_read.py` 改后的哈希也在清单里。
- `tb_read.verify_frozen()`：文档、Panel id（只读 manifest.json）和代码清单逐字节核对，**在加载任何数据之前**；任一不符即拒绝。
  这取代 §6 的"核对代码提交号"，比提交号更严格，又不会被无关的后续提交阻断。
- `tb_read` 现在同时写出完整的 Markdown 报告（判定、四个情景的全部披露项、安慰剂分位数），一次读数即得完整披露文档。
- `tests/confirm/test_tb_read_gate.py`（8 个）：当前工作区与冻结记录一致；文档、Panel、单个代码文件、缺失清单任一不符都拒绝；
  `--authorized` 配错误哈希时在加载 Panel 之前退出（`load_panel`/`read_window` 换成绊线）。**没有任何测试读 T-B。**

**补遗（同日）：Panel 内容也纳入。** 只核对 Panel id 不够：id 由来源指纹和 `BUILDER_VERSION` 字符串决定，改了 `build.py`
而不改版本号重建，或手改一个 `.npy`，id 不变而读数改变。`s6_frozen.json` 新增 `panel_manifest`（Panel 目录下 31 个文件的 SHA-256，
不含 manifest.json），`code_manifest` 加入 `panel/build.py`、`ohlc.py`、`sources.py`（共 24 个文件）；`verify_frozen` 在加载数据前一并核对，
门禁测试共 12 个。冻结文档 §6 的"核对代码提交号"由这两份清单取代，属于已披露的偏离，冻结文档本身不改。

**后果。** 两份清单内的 24 个源文件和 31 个 Panel 文件从现在起视为冻结；要改，先作废 S6 预注册。EDGAR 识别困境退市等改进只能以新情景名作为披露加入，
不能改 `TDD`。

**状态：** 读数**未授权**。

---

## D11 · 2026-10-23 · S6 预注册冻结（读数未授权）

**决定（用户 2026-10-23）：** "预注册文档冻结，记录哈希。读数待我另行授权。"

| 对象 | SHA-256 |
|---|---|
| `docs/planning/S6_PREREGISTRATION_2026-10-23.md` | `7e0771d3519400dd770d56b670f31ebba8c52a3f009299987ea5410b826b1c9b` |
| `docs/planning/s6_pool_specs.json` | `2112e7c6cb7385da2285e727caa38c74991bee9850966f42e7afaaba0c3c7685` |
| `docs/planning/s6_selection_is.json` | `7e5d7a65d70948f99b0c39881c455099a72132ad2306c9485eb59a7d7b219b8a` |
| 冻结提交 | `1fc184ac61eb2f26e1c0cd3085884c61bdea7d28` |
| Panel / atlas | `5c68002534ad93df` / `fine_2026-10-23` |

哈希同时存在 `docs/planning/s6_frozen.json`；`smart_beta/confirm/tb_read.py --authorized --frozen docs/planning/s6_frozen.json`
读数前逐字节核对前三个文件与 Panel id，不一致即拒绝。提交号只记录、不强制，以免后续无关提交使读数不可能。

**冻结后的规则。** 过程参数、候选池、IS 选择、判定规则、披露项都不再改动。T-B 只读一次，结果无论如何记录封存。
若发现必须改动，作废本预注册并以新编号另写一份，旧的保留。

**状态：** 读数**未授权**。

---

## D10 · 2026-10-23 · S6 预注册草稿与读数脚本（未冻结，未读 T-B）

**决定（用户 2026-10-23）。** 为"`ls_t` 规则 + 秩平均 k=3 + 持有 63 日"写 S6 预注册文档，不读任何干净数据。

**产出。**
- `docs/planning/S6_PREREGISTRATION_2026-10-23.md`：假设、过程全部参数、读取的数据（T-B = OOS + SEALED，2020-07-31 起、
  63 日窗口在 2023-06-30 前闭合的周度 formation，约 140 个）、主统计量（TDD 情景 63 日净多空均值与单边 NW t，13 阶）、
  判定规则（PASS：均值 > 0 且 t ≥ 1.65；DIRECTION_ONLY；FAIL）、披露项（T0/TD/TS、换手、盈亏平衡、分组收益、200 组随机 3-spec 安慰剂）、
  统计力声明（期望 t ≈ 1.2，PASS 概率约三分之一）、探索历史。
- `docs/planning/s6_pool_specs.json`：候选池 818 个 spec 及表达式 JSON（SHA-256 前缀 `2112e7c6cb7385da`）。
- `docs/planning/s6_selection_is.json`：IS 上的固定输出。训练窗 = 63 日窗口在 IS 内闭合的 222 个周度 formation（最后一个 2020-04-24）。
  前 3 名全是 T5 交互项、符号为负：`tri_0_10_x_dv_5_63`（t −2.73）、`tri_0_10_x_dv_10_63`（−2.62）、`tri_0_5_x_dv_5_21`（−2.60）。
  取反后 = 做多近 1–2 周下跌且近期成交额偏低的股票。三个是同族近似重复，照用并披露。
- `smart_beta/confirm/tb_read.py`：核对三个文件的 SHA-256 与提交号后才读；`--dry-run-is` 在 IS 内伪窗口自测机制
  （已跑通；该窗口在选择的训练窗内，结果无推断意义）；`--authorized --frozen <json>` 才读 T-B。

**未做。** 冻结（等用户）；读数（等授权）。冻结后不得再改过程参数；若要改，作废本预注册并写新的。

---

## D9 · 2026-10-23 · 细网格全景图、S0 度量验证、家族阈值细化

**S0 度量验证（`smart_beta/atlas/s0.py`，`docs/s0_2026-10-23/`）。** 问题是"OHLC 派生的尺子准不准"，不涉及任何因子收益。
以居中的 63 日实现方差为真值，比较四个 21 日方差估计量在 top-1000 成员上的表现：

| 估计量 | 与真值的秩相关 | log(估计/真值) 中位 | IQR（噪声） | 对下月实现方差的秩相关 |
|---|---|---|---|---|
| 收盘价对收盘价 | 0.842 | −0.10 | 0.713 | 0.640 |
| Parkinson（高低价） | 0.848 | −0.33 | 0.607 | 0.708 |
| Garman-Klass | 0.839 | −0.28 | 0.624 | 0.707 |
| GK + 隔夜方差 | 0.848 | +0.01 | 0.621 | 0.676 |

区间估计量噪声低 13–15%，对下月波动的排序能力高 0.07；GK 单独系统性低估约 25%（没算隔夜），加隔夜项后无偏。
β₂₅₂ 的一年后秩相关 0.71，与 β₁₂₆ 同日秩相关 0.94。**结论：OHLC 家族作为"尺子"通过验证，留在语法里；GK 用作波动率因子时应加隔夜项。**

**家族阈值（`families.py`）。** 在 TDD 周度序列的 |corr| 距离上扫描（coarse v3，340 个去滞后 spec）：平均连接在任何阈值下最大一族都占 63–85%；
完全连接 0.85 得到 52 族、最大一族 40%、16 族 ≥ 3 个成员。定为默认（完全连接，|corr| ≥ 0.85，只聚去滞后 spec）。
最大一族仍占三四成：T1、T4、T13 的 TRI 比率变体本来就是同一个动量 bet，这是事实而不是阈值问题。

**细网格（`docs/atlas_fine_2026-10-23/`）。** 2,454 个 spec（818 个去滞后），约 20 分钟。

| 读数 | 粗网格 v3 | 细网格 |
|---|---|---|
| S2 IC 层：观测最大 \|t\| vs 空分布 95 分位 | 2.91 vs 3.96，0 个超过 | 3.22 vs 4.05，0 个超过 |
| S2 多空层（TDD） | 2.66 vs 4.27，0 个 | 3.03 vs 4.42，0 个 |
| 家族 | 52 | 78（最大一族 30%） |
| S4 `ls_t` k=5，去滞后池：前 k 组合测试均值 / 正原点 | +0.2%/21 日，11/14 | +0.1%/21 日，8/14 |
| S4 家族池 `ls_mean` k=5/10 | — | +0.2%/21 日，10/14 |
| S5 单因子 | 年化 1.5%，7/14 | 年化 0.7%，7/14 |
| S5 秩平均 k=5 | 年化 3.7%，10/14 | 年化 2.3%，9/14 |
| S5 秩平均 k=3，持有 63 日 | 年化 3.4%，12/14 | 年化 3.5%，13/14 |

**读法。** 把搜索空间扩大 2.4 倍没有带来新东西：空分布门槛随之上移，头部仍然在门槛之下；单个 pick 的 walk-forward 更弱（池子越大噪声越多）；
唯一稳定的是"前几名秩平均 + 拉长持有期"这个构造，年化约 3% 净，13/14 个重叠原点为正，与粗网格一致。IS 内的探索到此基本穷尽：
更细的网格、更多的模板只会抬高门槛。

**未做 / 下一步候选。** S6 预注册（把 `ls_t` 规则 + 秩平均 k=3 + 持有 63 日写成过程，一次读 OOS+SEALED）；用 EDGAR 退市表格识别困境型；
确认层情景（v2.5 d=−0.55）的重新审视。

---

## D8 · 2026-10-23 · TDD 定为探索层主情景；C3 与 M1-e 在 TDD 下重算，量化 TD/TS 的偏置

**决定（用户 2026-10-23："按照你的建议继续执行"）。** 探索层的终止情景以 **TDD** 为主（τ = −55%/+55% 只对困境型退市施加，
困境型 = 最后 20 个交易日累计收益 < −30%），TD 与 TS 作为敏感性披露。`search/walkforward`、`procedures`、`construction`、
`replay_m1e` 的默认情景改为 TDD；框架文档 §9.1 与 CLAUDE.md 同步。确认层（legacy v2.5 的 d = −0.55）未动，
任何确认层读数前要重新审视它。

**C3 的 99 个候选在 IS 上重算（月度，54 期，净多空 B 序列；`data_store/atlas/c3_99_scenarios_2026-10-23.parquet`）。**

| 情景 | 中位均值 /月 | 中位 NW t | t > 0 的比例 | EWC t > 1 的比例 | 最大 EWC t |
|---|---|---|---|---|---|
| T0 | −0.068% | −0.28 | 41% | 4% | +1.67 |
| **TDD** | −0.068% | −0.28 | 41% | 4% | +1.67 |
| TD | −0.405% | −1.17 | 4% | 0% | +0.97 |
| TS | −0.717% | −1.93 | 1% | 0% | +0.41 |

TD 把每个候选平均压低 0.36%/月（范围 −0.04 到 −0.57），TS 压低 0.65%/月。TD 与 TDD 下候选 t 的秩相关 0.93：
TD 主要是整体下移，排序大体不变。**C3 的候选本身是围绕零的噪声（41% 为正），不是系统性为负**；legacy 文档里"T0 下中位数 −0.81"
是 32 个转发候选的 L 下界统计量，不是点估计。

**M1-e 在 TDD 下重放（`docs/campaign4_m1e_replay_tdd_2026-10-23/`）。** 四个 run 的第 1 名与 TD 下基本相同（treatment W1 的
第 1、2 名互换，都是 15 日反转）。测试窗仍然为负，但幅度减半：treatment W1 −0.15%/期（TD −0.43%），control W1 −0.07%（−0.59%），
W2 两臂 −0.98% / −0.74%（−1.27% / −1.02%）。**M1-e 的结论不变：LLM 提出的短期反转因子在 2018–2020 的测试窗里真的反转了；
TD 夸大了幅度，但不是失败的原因。**

**综合读法。**
1. TS/TD 解释的是**水平偏移**：C3 候选从"41% 为正"变成"4% 为正"，M0-4 看到的"因子无关的拖累"就是它。
2. 它不解释 M1-e 的 walk-forward 失败，也不改变 S2 的结论：去掉偏置后，粗网格里仍然没有单个表达式超过自举空分布。
3. 这份 IS 上真正存在的东西，目前看只有 S5 那个弱的秩平均复合（年化约 3% 净，重叠原点 9–12/14 为正）。

**未做。** 用 EDGAR 退市表格而非价格行为识别困境型；细网格；S0；确认层情景的重新审视（需用户决定）。

---

## D7 · 2026-10-22 · S5 真实复合构造；发现 TD 终止情景对因子的系统性偏置，S4/D6 结论修正

**S5 是什么。** `smart_beta/search/construction.py`：每个周度原点用训练窗序列（规则 `ls_t`）选出前 k 个 spec，
重新求值成因子矩阵，构造**真实复合因子**并在测试窗做真实回测：单因子；按训练符号对齐后的横截面秩平均（k=3、5）；
对 [1, β₂₅₂, log dv₆₃] 逐日残差化的中性版本；持有期 42、63 日。

**第一次运行就暴露了一个方法问题。** 在 TD 情景下，S5 的"单因子"（取反后的 `dv_5_10`）测试窗 14/14 为负（−0.58%/21 日），
而 D6 的 S4 用"把存储序列乘以符号"得到的是 +0.5%。直接验证：对同一因子 f，`long_short(f)` 与 `long_short(−f)` 在 T0 下毛收益之和为 0
（引擎对称），在 TD 下两者**都为负**（`dv_5_10`：−0.67% 与 −0.47%；`ret_std_63`：+0.34% 与 −1.47%）。原因是 τ 只在终止名字上施加，
而终止名字集中在极端分位：`dv_5_10` 的第 1 组和第 5 组各有 200 和 238 个终止成员，中间组约 100。**S4 的"按符号翻转序列"在 TD 下不成立，
D6 的 14/14 正结果是这个假设的产物。** 已改为在 atlas 里存两个方向的真实回测序列，S4 用真实取反序列。

**终止名字是什么。** 开发期内终止、曾进入 top-1000 的 368 只：最后 20 个交易日收益中位数 +0.3%，10% 分位 −2.6%；
最后 20 日波动率与之前相比的中位数比值 0.61；并购型（波动率坍缩到一半以下或最后一月 +10% 以上）38%，**困境型（最后一月 < −30%）1%**，
其余 61% 也是接近零收益、低波动的平稳终止。这是一个按成交额排名的大中盘 universe，退市几乎全是并购、私有化、换所，
其真实终止收益 ≈ 0。对**每一个**终止施加 Shumway 的 −55%（为业绩退市校准）不是"保守"，而是一个因子相关的偏置：
它惩罚的是成交量冲击类和低波动类因子，因为并购标的恰好集中在那里（公告日成交量放大、价格被钉在收购价上波动率坍缩）。
legacy 的 M1-d 设计稿已经写到"并购退市通常约 0 或为正"并称全体施加"对并购是保守的"，但没有量化。

**新增情景 TDD**（`backtest/sort.py`）：τ 只对困境型终止（最后 20 日收益 < −30%）施加；开发期内 1,564 个终止名字里 55 个。
TDD 下引擎对称（测试 `test_scenario_symmetry.py`），结果与 T0 几乎相同。

**在 T0 / TDD 下重做全部读数（粗网格 v3，`docs/atlas_coarse_v3_2026-10-22/`）。**

| 读数 | TD（legacy 情景） | T0 / TDD |
|---|---|---|
| S2 多空层：观测最大 \|t\| vs 自举 95 分位 | 7.21 vs 4.24，18 个 spec 超过，全是 dv 比率 | **2.65 vs 4.23，0 个超过** |
| S2 IC 层 | 2.91 vs 3.96，0 个 | 同 |
| S4 `ls_t` k=3：前 k 组合测试均值 / 正原点 | −0.5%/21 日，1/14（真实取反后） | +0.2%/21 日，10/14；池内秩相关 0.07 |
| S5 单因子 | — | +0.13%/21 日，7/14 |
| S5 秩平均 k=3 / k=5 | — | +0.26% / +0.31%/21 日（年化约 3–3.7% 净），9/14 与 10/14 正 |
| S5 秩平均 k=3，持有 42 / 63 日 | — | 年化 3.2% / 3.1–3.4%，11/14 与 12/14 正 |
| S5 中性化（β、log dv） | — | 略低于不中性化（+0.22%），可排序名字从 970 降到 830 |
| 测试窗内 NW t 中位数 | — | 0.4–0.6 |

T0 下 `ls_t` 选中的候选随原点轮换：2–3 周反转（取反的 `tri_0_10`/`tri_5_15`）、成交额比率、EAR、收盘位置，没有一个稳定家族。

**读法。** (1) 去掉 TD 的偏置后，这份 IS 上没有任何单个表达式超过多重检验门槛；(2) 把前几名秩平均并拉长持有期，
在滚动窗口里有一个弱的、方向一致的正收益（年化约 3% 净，14 个重叠原点里 9 到 12 个为正），这是目前唯一值得带去 S6 的构造，
但量级与 Campaign-3 当初估计的"可检测夏普"相去甚远；(3) **C3 的 IS 负偏、M0-4 的"TS 结构性失败"、M1-e 的全负测试窗，
很大一部分应归因于 TS/TD 把并购退市当作全损或 −55%**，而不是因子或数据本身。这需要用户决定是否把 TDD（或 T0）
作为探索层的主情景，并在任何确认层读数前重新审视 v2.5 的 d=−0.55 假设。

**未做。** 细网格；家族阈值细化；S0 度量验证；按退市类型（EDGAR Form 25 / 8-K 2.01）而不是价格行为识别困境退市。

---

## D6 · 2026-10-22 · S4 方法层 walk-forward 首次运行

**决定。** `smart_beta/search/procedures.py`：在全景图的存储序列上评价**过程**（排名规则 × k × 符号处理），
周度原点滚动（训练 104 周、测试 52 周、步长 6 周、原点前 4 周 embargo 以免 21 日持有窗跨进测试窗），
每个原点记录候选池内训练统计量与测试均值的秩相关、前 k 名等权组合的测试均值、前后 k 名之差、命中率。
只用 atlas 的序列，几秒钟跑完。

**结果（粗网格，IS 内 14 个原点，测试窗 2018-01 … 2020-07，窗口重叠，跨原点 t 只作描述）。**

| 规则 | 池 | 秩相关均值 | 前 3 名组合测试均值（每 21 日） | 测试为正的原点 |
|---|---|---|---|---|
| `ls_t`（训练窗多空 NW t，取绝对值并按训练符号翻转） | 340 个去滞后 spec | 0.29 | +0.6% | 14/14 |
| `ls_sharpe` | 同上 | 0.29 | +0.6% | 14/14 |
| `ls_mean` | 同上 | 0.18 | +0.2% | 8/14 |
| `ic_t` | 同上 | 0.13 | +0.3% | 10/14 |
| `ic_mean` | 同上 | 0.01 | −0.2% | 4/14 |
| `ic_mean_recent52` | 同上 | −0.19 | −0.6% | 3/14 |

`ls_t` 在每个原点选中的都是同一族：`dv_5_10`、`dv_5_21`、`dv_10_21`（短窗成交额相对长窗偏高 → 随后表现差；按符号翻转后做多低成交量冲击的股票）。
`ic_mean` 选中的是 2 年期动量（`tri_*_504`），测试窗为负。51 个家族代表作为池子时结论相同。

**读法。** (1) 在这份 IS 上，"按训练窗多空 t 选、按训练符号持有"这个过程在每个滚动窗口都把同一个 bet 选出来并在
测试窗赚钱，这是 M1-e 没看到的——M1-e 的候选池是 LLM 提的价格反转因子，没有成交额比率家族。(2) 14 个原点大约只相当于
2 到 3 个独立年份，所有 t 值都不能按名义解释。(3) IC 规则比多空规则差很多，和 S2 的发现一致：效应集中在极端分位。
(4) 这仍然全部在 IS 内；要相信它，必须走 S6 的 OOS+SEALED 一次性读数，而那需要用户授权。

**未做。** S5 构造（真实的复合因子而不是策略组合）；细网格；家族阈值细化；S0 度量验证。

---

## D5 · 2026-10-22 · legacy 搬到 `legacy/`，CLAUDE.md 与 README 重写

**决定（用户 2026-10-22 批准）。** `git mv`：`smart_beta/{19 个旧子包}` → `legacy/smart_beta/`，`tests/{旧测试、fixtures、pqv2_oracle、conftest}` →
`legacy/tests/`，`scripts/`、`worker_tasks/`、`pilot_configs/`、`pilot_evidence/`、`pilot_runs/`（未跟踪）、4 个原始 notebook → `legacy/`。
共 1,032 个文件改名，`docs/` 留在根目录，`legacy/docs -> ../docs` 符号链接。

**为什么是这个形状。** legacy 代码用 `Path(__file__).parents[2]` 当仓库根，再按 `docs/...`、`worker_tasks/...`、`tests/...`
的相对路径解析哈希绑定的方法文档和 fixture；P-Q 的代码清单哈希按 `smart_beta/dataset_v1/*.py` 路径计算。把整棵树原样放进
`legacy/` 并链接 docs，这些全部不用改，legacy 在自己的目录下照常运行。新 `smart_beta/__init__.py` 把 `legacy/smart_beta`
追加到 `__path__`，所以 `smart_beta.evaluation` 这类旧名字在新环境里仍可导入（只供 tests/ 的等价测试使用，不产生模块副本）。

**验证。** 新测试（panel/expr/atlas 37 个）通过，E4 经桥接调用 legacy 的 forward_returns 成功；legacy 在 `legacy/` 下
`PYTHONPATH=.`：6,981 个测试可收集，全套（item 12 除外）通过，v2.5 authority 验证通过，P-Q 代码哈希可算。

**CLAUDE.md。** 旧的九节 Planner/Pi/冻结 spec/barrier 流程废止；新文件只写仓库布局、两层制、8 条开发规则、常用命令和证据用语。
**README** 改为新布局、快速开始和头条数字。

**未做。** 删除 `../ning_pei_ding@192.168.1.20/` 桌面机旧副本、根目录 `worktrees/` 的两个陈旧 worktree、`planner_tools/attempt*`：
都在仓库外且不可逆，等用户确认。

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
