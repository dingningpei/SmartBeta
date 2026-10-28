# SmartBeta — 工作方式（v2，2026-10-26 重写）

目标、原则、架构、路线图在 `docs/planning/PLAN_V2_2026-10-26.md`；为什么这样改在 `docs/planning/REVIEW_AND_REDESIGN_2026-10-26.md`；
每周一条决定记在 `docs/planning/DECISIONS.md`（倒序，D19 起为 v2）。2026-10-21 之前的代码在 `archive/legacy` 分支（tag `v1-legacy-final`），
不在本树中、不可 import；复现 C1–C4 的历史结果请切到那个分支。

## 1. 目的

**每月产出一张可执行的多头倾斜持仓单**（相对市值加权 top-1000 基准），验收是前向层 ledger 的净收益。项目不以学习或认证为目的；
凡不直接贡献收益或风险控制的仪式（密封数据、一次性读数、代码哈希清单）已退役。

## 2. 布局

```
smart_beta/
  panel/ expr/ backtest/ search/ atlas/   现有核心（见 README）
  data/ factors/ evaluate/ portfolio/ forward/ agents/   v2 新增，按 PLAN_V2 §2 逐步建
tests/          unit（< 1 min，每次改动跑）；realdata（标记，需 ../data_store 与已建 Panel）
docs/planning/  计划与决定；docs/campaigns/ 每个 campaign 一份；docs/cards/ 因子卡片与 data card；docs/forward/ 月报
../data_store/  数据（仓库外）：discovery_dataset_v1/、panel/<id>/、atlas/、edgar_fundamentals/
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
.venv/bin/python -m smart_beta.panel.build --jobs 6                         # 建 Panel（约 1 分钟）
.venv/bin/python -m pytest tests/data tests/expr tests/panel tests/atlas -q   # 快测试（裸 .venv/bin/pytest 收集 tests/atlas 会报 No module named 'tests'）
.venv/bin/pytest tests/backtest tests/search -q                              # realdata，约 15 分钟
.venv/bin/python -m smart_beta.atlas.run --panel ../data_store/panel/<id> --out ../data_store/atlas/<name> --null 1000 --families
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
两个入口对它逐位一致（`tests/backtest` + `tests/search` 25 个全过，含 C3 legacy 等价和 M1e 回放）。阶段 0 的 6 步全部完成。
ADS 比例（用户 2026-10-28 决定人工表）：`data/ads_ratios.csv` 14 个 key，`eligibility.py` 按股数截止日期把市值除以比例，
输出 `derived/eligibility_v1_1`（下游改读这个；v1 保留作记录），披露见 data card §6 第 2 条。

下一步按顺序：
1. **Mac 上抓取**（约 10 分钟）：
   `SEC_CONTACT="姓名 邮箱" .venv/bin/python -m smart_beta.data.sources.edgar_companyfacts fetch --identity '../data_store/discovery_dataset_v1/derived/edgar-*/identity_map.parquet' --out ../data_store/edgar_fundamentals`
2. `data/sources/edgar_fields.py`：十个科目（收入、销货成本、销售管理费用、利息费用、净利润、经营现金流、总资产、股东权益、dei 流通股数、长期债务可选）；
   时点规则一条：`filed` + 1 交易日可用、同期取最早申报、流量科目 TTM；市值 = dei 股数 × 收盘价；金融股按 submissions 的 SIC 6000–6999 标记。输出 `(date, key, field)` 长表。
3. `agents/field_mapper.py`：公司实际科目名 → 十个标准字段，规则覆盖高频名、LLM 处理长尾并给置信度；低置信度 30 个人工抽查 = 金标集。
4. 三个质量数（PLAN_V2 §4）→ `docs/cards/data_card_edgar_v1.md`；过了冻结。时间盒两周。
5. identity_map 扩到 top-3000（现在只有 1,921 个 key）：用 `raw/company_tickers.json` + 区间核对。
   **普通股判定在这一步按 CIK 重做**（用户 2026-10-27 决定）。
   - 规则：一个 key 是普通股，当且仅当它映射到的 CIK 申报 10-K/10-Q（不是 20-F/40-F），并且在 fields_v1 里有股数。
   - 缺的 submissions 可以向 SEC 抓取。
   - 不再用 v1 的 D-SC 股类解析：它在 legacy 里，已冻结，问题见 data card §5-1。分支 `fix/dsc-class-coverage` 只作记录。
   - 实现时要注意：大公司的 submissions `recent` 列表只覆盖最近几年，更早的要读 `filings.files` 分页；刚上市还没有 10-Q 的公司按 S-1/F-1 区分。
   - 已退市或改过名、在 `company_tickers.json` 里查不到的公司（每期约 22 只），需要另找代码历史来源；那时有需要新定的问题再问用户。
   - 抽查结果见 data card §5-1：每期 151 只被排除的股票中，68 只直接认定为普通股，26 只需要上面的分页或 S-1 处理，34 只是外国申报人。
6. `backtest/keyed.py` 成为唯一多空实现、`sort.long_short` 变薄包装（跑 `tests/backtest` 15 分钟确认逐位一致）。

已知：`tests/expr::test_rolling_matches_pandas[2-std]` 在 pandas 2.3.3 下差 8e-12（4/10752 格），与改动无关。
