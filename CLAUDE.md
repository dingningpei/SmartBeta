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
.venv/bin/pytest tests/expr tests/panel tests/atlas -q                       # 快测试
.venv/bin/pytest tests/backtest tests/search -q                              # realdata，约 15 分钟
.venv/bin/python -m smart_beta.atlas.run --panel ../data_store/panel/<id> --out ../data_store/atlas/<name> --null 1000 --families
```

## 5. 当前状态（2026-10-26）

阶段 0 进行中：legacy 与 confirm 已从树中移除；下一步 `data/sources/edgar_companyfacts.py` + `agents/field_mapper.py`（PLAN_V2 §5）。
