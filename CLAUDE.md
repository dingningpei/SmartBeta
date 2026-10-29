# SmartBeta — 工作方式（v2，2026-10-26 重写）

目标、原则、架构、路线图在 `docs/planning/PLAN_V2_2026-10-26.md`；为什么这样改在 `docs/planning/REVIEW_AND_REDESIGN_2026-10-26.md`；
每周一条决定记在 `docs/planning/DECISIONS.md`（倒序，D19 起为 v2）。**master 只放 v2。** v1 在 git 里：2026-10-21 之前的代码在分支 `archive/legacy`
（tag `v1-legacy-final`）；v1 核心（panel / expr / backtest / search / atlas）及其测试和全部 v1 文档到 tag `v1-core-final` 为止（用户 2026-10-29 移出 master）。
复现 v1 结果请检出那个 tag；v1 专用数据在 `../data_store/v1/`。

## 1. 目的

**每月产出一张可执行的多头倾斜持仓单**（相对市值加权 top-1000 基准），验收是前向层 ledger 的净收益。项目不以学习或认证为目的；
凡不直接贡献收益或风险控制的仪式（密封数据、一次性读数、代码哈希清单）已退役。

## 2. 布局

```
smart_beta/
  data/        数据源（Tiingo、EDGAR）、身份表、eligibility、月度层、QC
  factors/     因子注册表（classic/*.toml）与计算
  evaluate/    因子卡片、逐个去掉、统计（NW t）
  portfolio/   基准、复合分、持仓、成本、回测
  forward/     每月刷新、持仓单、ledger（只追加）、月报
  agents/      LLM 角色（field_mapper）
tests/data/    全部测试（约 30 秒；需要 ../data_store 的测试会自动跳过）
docs/          planning/（PLAN_V2、REVIEW、DECISIONS）、campaigns/、cards/、forward/（月报）——只放这几类
../data_store/ 数据（仓库外，不进 git）：
  discovery_dataset_v1/{raw,derived,manifest}   冻结的价格与身份输入（v2 读）
  edgar_fundamentals/  monthly/  campaign1/  forward/  papers/  reference_*/   v2
  v1/          v1 专用的产出与证据（atlas、campaign3/4、reserve_sealed 等；说明见 ../data_store/README.md）
```

## 3. 规则

1. **一个 agent 直接实现，小改动，每周一个里程碑提交到 master。** 不写冻结 spec，不开 worker。
2. **候选数事先写定。** 每个 campaign ≤ 10 个带机制的假设，写在 `docs/campaigns/<n>.md` 第一节后才算收益；单假设 t ≥ 2，超过 10 个升到 3。
3. **因子的验收是对组合的边际贡献**（`evaluate/marginal.py`），不是单独的 PASS/FAIL。卡片必须含最长回撤持续、与现有因子相关、换手与成本。
4. **全样本 2016–2026。** OOS 与 T-B 已被历史 campaign 读过、reserve 已解封（D19）；不得再以"样本外"名义引用历史数据段。唯一的样本外证据是 `forward/ledger`，只追加。
5. **数据 QC 是有限清单**（PLAN_V2 §4），过了就冻结该数据源版本；之后发现的问题写披露，不改规则。
6. **LLM 只做四件事：** 数据工程（科目映射、退出分类、文本提取——提取盲于收益、去标识化）、文献 → spec、批评、报告。不按 IS 表现选因子。
7. **生产 = git tag + 数据 manifest。** 每月 `forward/run_monthly.py` 的输出记录当时的 tag 与 manifest 哈希。
8. **用户授权点只有两处：** 资金上线 / 变更，购买数据。其余直接做。
9. **描述性结果不做显著性主张**；事实与推断分开写；历史文档里的 PASS / FAIL 原样保留。
10. **`docs/` 每月新增 ≤ 1,500 行。** 中间过程写进 commit message，不另写 task / review / barrier 文档。

## 4. 常用命令

```bash
source ~/.secrets && .venv/bin/python -m smart_beta.forward.refresh --asof <月末最后交易日>     # 每月：抓数据并重建（约 2.5 小时，后台跑）
.venv/bin/python -m smart_beta.forward.run_monthly --monthly ../data_store/forward/derived/<asof>/monthly/monthly.parquet \
    --assignment '../data_store/discovery_dataset_v1/derived/identity/i-*/identity_assignment.parquet' --asof <asof> --ledger smart_beta/forward/ledger \
    --prices ../data_store/forward/prices/<asof>        # 收盘后次日再跑 refresh；run_monthly 自查 universe ≥ 1,500 且无收益 ≤ 0.5%，要求 HEAD 有 tag
.venv/bin/python -m smart_beta.forward.report --ledger smart_beta/forward/ledger --asof <asof> \
    --entities ../data_store/forward/derived/<asof>/fields/entities.parquet --out docs/forward
.venv/bin/python -m pytest tests -q                                          # 全部测试（用 python -m，裸 pytest 找不到 tests 包）
```

## 5. 当前状态与下一步（2026-10-26 深夜）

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

下一步（待用户定）：组合规格 v1.1 前向预期为负，31 号是只试跑（`--ledger ../data_store/forward/dryrun/...` 加 `--allow-dirty`，主线转阶段 4），还是写正式 ledger（`smart_beta/forward/ledger/2026-10-30/`）。写正式 ledger 前要把 tag `fwd-2026-10-30`（现在指向 36e2bd2）移到实际运行的提交上。

