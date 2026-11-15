# STATUS · smart_beta

> 每次会话结束前更新本文件的「上次做到哪」和「下一步」，随代码一起 commit。
> 状态：**活跃，方法线由 owner（LLM）推进** | 分支 `master`（本地领先 origin，未推送） | 更新于 2026-11-14

## 当前目标
目标不变（CLAUDE.md §1）：每月一张可执行的多头倾斜持仓单，验收是前向层的净收益。
当前在做的是**因子的方法**：先生成投资逻辑、再从逻辑生成因子（DECISIONS D20，2026-11-14 定稿并落地）。按用户 11-13 的要求，方法谈定之前不讨论做哪个市场。
阶段 3 的前向跟踪（规格 v1.1 进 paper）没有开始记正式账，处于搁置状态。

## 上次做到哪（2026-11-14）
- **2026-11-14 前向层切到 v3。** `run_monthly` / `report` / `specs.MONTH_BANDS` / 测试已改；与回测对照：目标权重六个月逐值一致；持有和订单数对照到第四个月（之后有一只持仓缺收益，两边的约定不同）。仓库外试跑 `data_store/forward/dryrun/v3`（2026-09-30、2026-10-28）：目标 249 / 248 只，订单 249 / 33 笔，检查都在带内。没有打 tag，没有正式 ledger。
- **2026-11-14 碎股执行（D22 末尾）。** 用户的美股券商支持 1 美元起的碎股、零佣金、订单手工录入。v2.1 和 v3 的目标组合都通过执行层的全部验收线；按事先写的规则取 v3（每月约 57 笔订单，首月 250 笔）。出单规格 = v3（n = 200，`execute.run(..., lot_dollars=1.0)`）。结果在 `data_store/campaign3/grid_fractional.json`。
- **2026-11-14 组合规格 v3（D22）。** 写定 → 提交 → 跑一次。目标组合 n = 200（约 250 只）通过；整股执行（`portfolio/execute.py`，未复权月末价 `data_store/campaign3/raw_close.parquet`）在 3 万到 300 万美元每个网格点都没过，实际账户也没过。读数 IR −0.03（se 0.31）。不出 v3.1。本月 `docs/` 新增约 1,750 行，已超过 1,500 行的上限，月内不再加文档。
- **可执行抽样版 v2.2 在 300 只上下这一段做不出（`docs/campaigns/3.md` §6–§7）。** 目标是 ≤ 300 只、最小头寸 ≥ 2 bp。做法是前 50 大原样、其余按市值档抽样并配平到 v2.1 的行业与市值档合计。四个格点都没通过：换手 114%–198%（上限 100%）、增量成本 12–22 bp（预算 7）、与 v2.1 的偏离 0.69%–1.12%（上限 0.5%）、逐月事前 β 最差 0.036–0.056（带 0.02）。按事先写定的规则不采用，没有读收益。v2.1 仍是组合规格；正式 ledger 不触发。
- **前向层已切到规格 v2.1（`docs/campaigns/3.md` §5）。** `run_monthly` 用回测的同一套函数形成基准相对倾斜的持仓，六个月逐位一致；每月查五项实现指标（含单票最大主动权重），出带不写入。月度层整库重建与 `m_v1_1` 相同。用 10-28 的数据试跑通过（934 只，四项都在带内），仓库外、不进 ledger。**正式 ledger 仍未开始。** 测试 67 个通过。 补查：10 月单子的单票最大主动权重 2.1 个点（MU），在回测分布高端；近三年的实现 TE 约 1.2%，高于全样本的 1.05%。
- **组合规格 v2.1 取代 v1.1（`docs/campaigns/3.md`，DECISIONS D21）。** 构造改为基准相对倾斜：权重 = 基准权重 × (1 + 0.6·z)，z 是十一张卡的复合分对两位 SIC、β、log 市值回归后的残差。验收看实现指标，全部通过：实现 β 0.990（v1.1 是 0.743），前十大主动权重 0.86 个点（8.7），换手 57%，TE 1.05%。回测 IR −0.05（标准误 0.31），只报告、不参与取代的决定。先写的 v2 按自己的规则没过（选出的 k = 1.0 带出小盘倾斜），v2.1 只改了选择次序。约 950 只持仓。（前向层随后已切换，见上一条。） 2020 年主动收益 −4.1%（十二个月连续小幅为负，中性性质成立，是复合分自身那年落后）。
- **L-011 走完了整条流水线（`docs/campaigns/2.md` §7–§8）。** 月度层 `m_v1_1`（加按期末匹配的滞后科目）、`margin_mix` 的月度计算、组合代码按卡读取（v1.1 逐值不变）。对十个已登记特征不冗余（R² 0.09）。收益各读一次：单因子 VW 多空 0.12%/月（t 0.44）；十一张卡的规格 v1.1+L-011 净 IR −0.454，对 v1.1（−0.447）的差异在噪声内。L-011 状态 `proceeded`；研究用复合分是 v1.1+L-011，前向层仍是 v1.1。测试 67 个通过。
  读数之后核对（只用输入）：月度实现与第一环测过的年度特征在 9,750 对上 100% 一致；`m_v1_1` 从含代码的提交重建完全相同。
- **Campaign 2 第一批逻辑卡（`docs/campaigns/2.md`；时间盒到 11-28）。** 提交 6 张，都是文献里有影子的逻辑，没有读任何收益。1 张被独立批评者判前提机械成立；2 张加上批评者的控制项后被共线预查拦下；测过第一环 3 张：L-011、L-014 达到线，L-015 没达到。L-014 事后补查发现是已登记的净发行换了量法（R² 0.73，秩相关 −0.79），改记冗余关闭。**作为新逻辑通过的只有 L-011，而且通过的内容比主张窄。** 测过的不到 5 张，D20 的判定到期记"未能判定"。
- **方法结构定稿（D20）。** 逻辑卡 `smart_beta/factors/logic/`（模板 + 十个现有因子补写的 L-001 … L-010，复合分不变）；读收益之前的关卡 `smart_beta/evaluate/gates.py`（冗余 R²、样本前年度面板、第一环）；进不进复合分在读收益之前定，收益不参与取舍；CLAUDE.md 规则 2、3、6 已改。测试 54 个通过、0 跳过。
- **规则写了，组合代码还没按卡读取**（`composite.py`、`backtest.py`、`run_monthly.py` 仍直接读十个因子的注册表）。
- 第一环检验在十个因子上跑了两版（`docs/planning/FIRST_LINK_TEST_2026-11-13.md`，都是先预注册后运行）：第二版十个对照 0 个过、三条逻辑过两条；关卡保留为试用，只有应计是清楚的。
- 全项目审查 `docs/planning/REVIEW_V3_2026-11-12.md`：负 IR 不是 bug，构造修好后 IR −0.15 … +0.08，127 个月判不出正负；§1.5 查出 universe 缺大公司（XOM 全样本）、因子层没设陈旧截断（修法已测，结论不变）。除方法部分外，其余仍是提案。
- 一次性脚本移到 `scripts/review_v3/`；`evaluate/marginal.py` 删除（D20 第 3 条取代）。

## 下一步
1. **月底出第一张 v3 的单**（见下一条）。出单时留意：不是每只股票都能买碎股；补仓和减仓的收尾会产生个别一两美元的小单，可以并掉。
2. **月底的默认动作（owner 定）**：2026-11-30 前的最后一个交易日：跑 refresh，给当时的提交打新 tag，写第一笔正式的纸面账（v3）。本月 `docs/` 已超上限，11 月的月报先放 `data_store/forward/reports/`，12 月再进 `docs/forward/`。真实账户第一次下单用 `--from-cash`。`fwd-2026-10-30` 指向 v1.1 的代码，不复用。资金上线与 D-7 何时起算仍是用户的决定。
3. 逻辑卡：到 2026-11-28 若有新的不重复候选再写；没有就按 `campaigns/2.md` §5 记"未能判定"。

## 待我决定
**v3 提案的三条（REVIEW_V3 §3；括号里是到 2026-11-19 不回复时的默认值）。前两条定了，下面三条旧条目随之收口。**
- 能否、是否愿意实盘交易 A 股 → 决定开不开两周探测。（默认：不开。）
- 美股线冻结还是维护。（默认：冻结。）
- `../data_store` 里约 8.9 GB 的 v1 数据是否删除（清单见 REVIEW_V3 §2.6，删了不可恢复）；本地独有的 tag / 分支（`v1-core-final`、`archive/legacy` 等，origin 上没有）要不要推。（默认：不删、不推。）
- 默认值加日期这个机制本身是提案，不接受就当它不存在。

**旧条目（10-29 起）：**
- 是否出组合规格 v1.2（β、行业中性）；以及目标是"原始收益跑赢基准"还是"风险调整后更好"。
  （2026-11-14 收口前半句：β、行业中性的规格已由 owner 定为 v2.1，见 campaigns/3.md。后半句的目标问题仍是用户的。）
- 前向预期为负的规格 v1.1，到底正式记账还是继续 dryrun。
  （2026-11-14：规格已换成 v2.1，前向代码已切换并试跑。问题变成：v2.1 的纸面单是否从 11 月底开始正式记账。仍是用户的决定。）
- v1 universe 把 WMT、V、GOOG 判为非普通股的问题，单独会话是否已收口。
  （2026-11-13 核对：WMT、V 已在 v2 基准里；GOOGL / GOOG 自 2024-07 起有市值，之前缺失，见 REVIEW_V3 §1.5。可收口，等用户确认。）


## 记录：2026-11-12 … 11-14 的逐日条目
- 全文：[`docs/planning/REVIEW_V3_2026-11-12.md`](docs/planning/REVIEW_V3_2026-11-12.md)。
- 结论：负 IR 不是 bug；构造修成基准相对、β / 行业 / 市值中性后 IR −0.15 … +0.08；127 个月的 IR 标准误 0.31，"回测 IR 为正"不可判定，不再作为目标。
- 提案：美股线一周内收口（组合规格 v2，验收看 β、行业偏离、TE、换手），之后冻结或维护；阶段 4 取消；A 股开两周限时探测（G0 数据通路 → G1 核对 → G2 决定），不过就结案。
- 本次已做：`pyproject.toml` 去掉未用的 `scikit-learn`、`pilot-deepseek`；删空目录 `../worktrees/`。其余删除等下面三条决定。
- 2026-11-13 补查因子构建链（REVIEW_V3 §1.5、§2.5）：时点与抽查过。新发现：XOM 全样本缺失、DIS / AVGO / BLK 等在换 CIK 前缺失（状态是 MAPPED 但无市值）；因子层没按数据卡设陈旧截断（修法已测，IR −0.447 → −0.430，结论不变）；464 条事件期末晚于申报日。未修：修不修取决于美股线冻结还是维护；universe 的修复工作量没有估。
- 2026-11-13 方法讨论：用户提出"先生成投资逻辑、再从逻辑生成因子"，结构谈定之前不讨论做哪个市场。第一环检验在现有十个因子上跑了一次（`docs/planning/FIRST_LINK_TEST_2026-11-13.md`，预注册后运行）：能写出有分辨力第一环的只有四个；样本前应计、GP/A 过，资产增长卡线不过；5 个阴性对照过了 2 个，分不出筛子有没有分辨力。
- 2026-11-14 应用户要求做了更严的第二版（另一份预注册，不盲；这份数据上的最后一版）：每个回归加通用基线（当前盈利、周转率、资产增长、规模）和该逻辑的替代解释。按规则枚举的十个对照 0 个过，三条逻辑过两条（应计、GP/A；资产增长再次卡线不过）。按预注册对应的动作是保留为关卡，实际应读作试用：只有应计是清楚的。仍是提案，未写进 CLAUDE.md。
- 2026-11-14 用户把设计权交给 owner（LLM）。方法结构定稿并落地，见 `docs/planning/DECISIONS.md` D20：逻辑卡（`smart_beta/factors/logic/`，十个现有因子已补写成 L-001 … L-010，复合分不变）、读收益之前的关卡（`smart_beta/evaluate/gates.py`）、收益不参与取舍；CLAUDE.md 规则 2、3、6 已改。测试 54 个通过。

## 记录：阶段 3 收尾时的状态（2026-10-29）
- 阶段 0（数据基础 6 步）、阶段 1（十个假设的因子卡片）、阶段 2（组合 v1 / v1.1，IR ≈ −0.5，前向预期 −0.22）、阶段 3 代码（`forward/refresh.py`、`run_monthly.py`、`report.py`）全部完成。
- 试跑通过两次（9-30、10-28），仓库外 `data_store/forward/dryrun/{ledger,ledger2}`，报告 `dryrun/reports/2026-10-28.md`。
- `run_monthly` 已加保护：拒绝未打 tag 的 HEAD、检查 formation month、对价格抓取做 hash、列出缺失收益。
- master 已清成 v2 only（v1 核心移出，tag `v1-core-final`）。
- tag `fwd-2026-10-30` 现指向 01487a0，HEAD 领先它 4 个 commit。
- 10-31 的正式 ledger 没有写（`smart_beta/forward/ledger/` 不存在）；是否补写仍在「待我决定」的旧条目里。

---

## 历史：阶段 0–3 详细记录（原 CLAUDE.md §5，2026-10-26 至 10-29）

阶段 0 已做：legacy/confirm 移出树（archive/legacy, v1-legacy-final）；仓库外副本与旧 atlas 已删；`c4m1e_runs` → `data_store/campaign4/`；
`data/sources/edgar_companyfacts.py` 写好（抓取只能在 Mac 上跑，VM/云容器连不到 sec.gov）。
2026-10-27：第 2 步 `data/sources/edgar_fields.py`（aa26b7f）与第 3 步 `agents/field_mapper.py`（868826d）已写好，在 6 家 probe 样本上测过；
第 1 步抓取已完成（1,636 家），全量 build（`derived/fields_v1`）与 scan（`mapper/`）已跑；classify 待 `ANTHROPIC_API_KEY`，用法见两个模块的 docstring。
清洗（用户 2026-10-27 批准）：股数 < 1 万丢弃；千倍/百万倍尺度跳变拒绝、连续两次在新水平才改认；**偏离第 2 步原文**：dei 股数缺失时回退到同一申报的 WA 基本股数（`method="WA"`）；
科目交替保留并披露；股数陈旧不屏蔽（`shares_asof` 给 universe 层）。
第 4 步 data card 已出（`docs/cards/data_card_edgar_v1.md`，`smart_beta/data/qc.py edgar`）。用户 2026-10-27 批准加第 11 个科目营业利润，
RMW 的 OP 改为 (营业利润 − 利息) ÷ 账面权益。结果：道指 30 必需科目一致率 92.4%，HML 0.94、RMW 0.85、CMA 0.84，**fields_v1 已冻结**
（manifest git_head a357c2b）。另发现 v1 universe 把 WMT、V、GOOG 等判为非普通股排除，已开单独会话处理。
2026-10-28：第 5 步完成。`data/identity.py` 把全部 10,353 个 key 映射到 CIK（`derived/identity_v2`，MAPPED 5,949）；
`data/eligibility.py` 生成每月普通股与主股类表（`derived/eligibility_v1`，每 CIK 一个 key，排除 SPAC 和市值可疑的公司，每月 3,021–3,897 个主股类）；
**fields_v1_1 已冻结**（规则同 v1，5,375 个 CIK；道指 30 一致率 92.1%，HML 0.96、RMW 0.87、CMA 0.81，FF 断点改为 6 月市值前 1000 名），见 data card §6。
下游 universe（top-3000 + 流动性下限，D-8）读 `eligibility_v1_1/eligibility.parquet` 的 `primary` 和 `company_mcap`。
第 6 步完成：`backtest/keyed.long_short_masked` 是唯一的多空实现，`sort.long_short` 是薄包装；旧循环冻结在 `tests/backtest/reference_sort.py`，
两个入口对它逐位一致（`tests/backtest` + `tests/search` 25 个全过，含 C3 legacy 等价和 M1e 回放）。阶段 0 的 6 步全部完成。（这部分 v1 核心 2026-10-29 移出 master，见 tag `v1-core-final`。）
ADS 比例（用户 2026-10-28 决定人工表）：`data/ads_ratios.csv` 14 个 key，`eligibility.py` 按股数截止日期把市值除以比例，
输出 `derived/eligibility_v1_1`（下游改读这个；v1 保留作记录），披露见 data card §6 第 2 条。
阶段 0 各步的细节见 git log（f58e4e9 之前）与 data card。

2026-10-28 阶段 1：`docs/campaigns/1.md`（十个假设先写定，再出结果）。月度层 `data/monthly.py` → `data_store/monthly/m_v1`
（用户定：top-3000 + dv63 ≥ $2M；月度层，日度 Panel 不动、放开全部 key 推到阶段 2）；因子 `factors/classic/*.toml` + `factors/compute.py`；
卡片 `evaluate/classic.py` → `data_store/campaign1/cards/`。结果：按事先方向没有一个 t ≥ 2（低 β −2.21 反向，应计 1.80），同期 French HML/CMA/Mom ≈ 0。
用户 2026-10-28 改为 LLM 核对原文（PLAN D-11，规则在 campaigns/1.md §1 末）：十个全部 `verified = true`；唯一 (c) 项是资产增长（CGS 剔除金融股），因子定义 v1.1 已跑（campaigns §5）：卡片 VW t 0.34 → 0.42，组合 IR −0.50 → −0.48，金融超配 +17.4% → +21.3%。组合规格 v1.1（用户定：缺失秩补 0.5，§6）：IR −0.45，前向预期 −0.22，金融超配 +11.4%。

2026-10-28 阶段 2：用户定 D-2 市值加权 top-1000、D-9 秩平均、十个因子全进、持仓 top-1000 内综合分前 20%（规格 `campaigns/1.md` §3，先于结果提交）。
`portfolio/`（construct、composite、costs、backtest）→ `data_store/campaign1/portfolio_v1`；`evaluate/marginal.py`（逐个去掉，只报告）→ `marginal_v1`。
结果（§4）：净主动 −4.0%/年，IR −0.50，前向预期 −0.25；去掉任一因子 IR 变化 ≤ 0.15。改规格（v1.1）由用户决定。

2026-10-29 阶段 3（用户定：组合规格 v1.1 进 paper，D-7 计时不开始）：`data/sources/tiingo_eod.py`、`forward/refresh.py`（每月新目录重抓 + 按冻结规则重建）、`forward/run_monthly.py`（调用回测同一套函数，六个历史月逐位一致）、`forward/report.py`；协议见 campaigns/1.md §7。试跑（9-30、10-28，仓库外 `data_store/forward/dryrun/`）通过。
