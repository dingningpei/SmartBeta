# SmartBeta — 工作方式（v2，2026-10-26 重写）

**2026-11-12：全项目审查与 v3 设计提案在 `docs/planning/REVIEW_V3_2026-11-12.md`，待用户定；定之前本文件的规则照旧。**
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

## 5. 当前状态与下一步

见 [`STATUS.md`](STATUS.md)（当前目标 / 上次做到哪 / 下一步 / 待用户决定，底部附阶段 0–3 的详细历史）。

**规则**：每次会话结束前更新 `STATUS.md` 的「上次做到哪」和「下一步」，和代码一起 commit；改「待用户决定」里的条目要先问用户。
