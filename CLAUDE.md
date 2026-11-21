# SmartBeta — 工作方式（v2，2026-10-26 重写）

**2026-11-20（D24）：因子是否进综合分由统一评价决定（`docs/planning/EVALUATION_2026-11-20.md`，`smart_beta/evaluate/unified.py`，账在 `evaluate/ledger.jsonl`）。任何来源的因子都是候选；每个因子只评价一次，计入尝试次数。校准结果：现有十一个因子全部不通过；纸面账暂停，等第一个因子通过评价再恢复（综合分只含通过的因子，现在为空）。规则 2、3、6 已于 11-20 按 D25 重写（用户："按这个办"）；规则 9 的"不做显著性主张"不适用于评价的通过 / 不通过。**
**2026-11-16（D23）：按规格 v3 每月记纸面账；组合层面的停止规则见 D23。其中"不再找因子"已于 11-19 撤回。11-14 到 11-16 读申报文件那条路已关（`smart_beta/crowding/` 留作记录）。**
**2026-11-14：因子的方法结构（逻辑卡、读收益之前的关卡、收益不参与取舍）由 DECISIONS D20 定稿，组合构造由 D21 定为规格 v2.1（`docs/campaigns/3.md`）；下面第 2、3、6 条是新写法。D22 把出单规格定为 v3（`campaigns/3.md` §8–§9；n = 200，按 1 美元起的碎股执行，结果记在 D22 末尾）；前向代码已按 v3 出单（2026-11-14）；还没有打 tag，没有正式 ledger。`docs/planning/REVIEW_V3_2026-11-12.md` 的其余部分（数据关卡、工作线、删除）仍是提案。**
目标、原则、架构、路线图在 `docs/planning/PLAN_V2_2026-10-26.md`；为什么这样改在 `docs/planning/REVIEW_AND_REDESIGN_2026-10-26.md`；
每周一条决定记在 `docs/planning/DECISIONS.md`（倒序，D19 起为 v2）。**master 只放 v2。** v1 在 git 里：2026-10-21 之前的代码在分支 `archive/legacy`
（tag `v1-legacy-final`）；v1 核心（panel / expr / backtest / search / atlas）及其测试和全部 v1 文档到 tag `v1-core-final` 为止（用户 2026-10-29 移出 master）。
复现 v1 结果请检出那个 tag；v1 专用数据在 `../data_store/v1/`。

## 1. 目的

**用户 2026-11-19 定的目标："找到能持续跑赢基准的因子"。** 单位是单个因子。"跑赢基准"按一个固定的检验：因子单独走规格 v3 的构造（相对市值加权 top-1000 基准、只做多、扣成本），我的理解是扣成本后收益高于基准。"持续"只能在因子写定之后的新数据上确认，要好几年；几个月内系统只能否决。每月的持仓单（规格 v3）是这个固定检验的载体，也是通过的因子进入的地方。项目不以学习或认证为目的；
凡不直接贡献收益或风险控制的仪式（密封数据、一次性读数、代码哈希清单）已退役。

## 2. 布局

```
smart_beta/
  data/        数据源（Tiingo、EDGAR）、身份表、eligibility、月度层、QC
  factors/     因子注册表（classic/、batch1/ 的 *.toml）与计算；logic/L-*.toml 是一条逻辑一张卡（列出它的计算方式）；precheck.py = 提交前不读收益的检查
  evaluate/    unified.py = 统一评价 v1（IC、半衰期、衰竭监测；ledger.jsonl 只追加）；因子卡片、统计（NW t）；gates.py = 读收益之前的检查（现在只作卡片上的一栏）
  portfolio/   基准、复合分、持仓、成本、回测、execute（碎股执行）
  crowding/    已关：测"市场是否已反应完"的工具，两次没通过校准（D23 之前的重启尝试）
  forward/     每月刷新、持仓单、ledger（只追加）、月报
  agents/      LLM 角色（field_mapper）
tests/data/    全部测试（约 30 秒；需要 ../data_store 的测试会自动跳过）
scripts/       一次性脚本（review_v3/ 的核对、campaign2_* 的关卡运行），从 main/ 运行；不属于包，包内代码不 import 它
docs/          planning/（PLAN_V2、REVIEW、DECISIONS）、campaigns/、cards/、forward/（月报）——只放这几类
../data_store/ 数据（仓库外，不进 git）：
  discovery_dataset_v1/{raw,derived,manifest}   冻结的价格与身份输入（v2 读）
  edgar_fundamentals/  monthly/（m_v1_3 = 现用）  campaign1/  forward/  papers/  reference_*/   v2
  v1/          v1 专用的产出与证据（atlas、campaign3/4、reserve_sealed 等；说明见 ../data_store/README.md）
```

## 3. 规则

1. **一个 agent 直接实现，小改动，每周一个里程碑提交到 master。** 不写冻结 spec，不开 worker。
2. **单位是一条投资逻辑，事先写定（D25）。** 一条逻辑一张卡（`factors/logic/`），卡下事先列出它的几种计算方式；几种就各自排名取平均，成为一个因子值（`compute.mean_rank`），评价一次，算一次尝试。
   任何来源的逻辑都是候选，出处只记录。定义在读任何收益之前提交，提交之后不改、不增减计算方式。
   **计算的约定全项目统一**：只用当时已公开的数（申报日）；同比按期末对期（350–380 天）、两期同一 XBRL 科目、当期期末不超过 456 天；流量用最近四个季度合计；除数用总资产或市值；指标没有意义的公司不算，缺失不补。
   有论文出处的照论文定义，偏离处记在因子文件里；约定只管论文没写到的地方和没有出处的候选。偏离约定要在碰数据之前写理由。
3. **取舍只由统一评价决定（D24）；提交之前只做不读收益的检查（D25）。** `factors/precheck.py` 给两个数：基准内覆盖率（评价否决 60% 以下的）和排名被行业、β、市值解释的比例（随机因子约 0.19）。
   覆盖率不到 60% 的定义不花尝试，卡上记 `not_submitted`。评价的先后按这份样本之外的证据排：发表之后的表现、2016 年以前、别的市场；出处凭记忆的要标明"未核对"。一次一小批。
   合并已经读过结果的因子可以做候选，但卡上要写明"看过"，回测通过不算干净的证据。通过的因子进综合分（D24 的成员规则）。因子卡片仍须含最长回撤持续、换手与成本。
   **出单规格是 v3**（`docs/campaigns/3.md` §8–§9，D22）：基准前 50 大按 v2.1 的权重，其余分层按 z 选 200 只，按 1 美元起的碎股执行；验收看实现指标，回测 IR 只报告。**前向层已按它出单**：`run_monthly` 形成目标（缓冲取自上月 ledger 的 `targets.csv`），按名义账户和 1 美元最小单位执行；ledger 里 `weights.csv` 是交易后的持有、`targets.csv` 是目标、`trades.csv` 是过了不交易带的订单，不含任何真实账户金额。每月查目标的五项（事前 β、SIC 大类、市值档、单票、只数），出带不写入。真实账户的美元订单用 `--account` 与 `--orders-out` 另出，路径必须在仓库外。第一笔正式账之前要给提交打新 tag。
   组合代码按卡读取：`portfolio/specs.py` 列出每个规格的卡清单（v1.1 = 十张；v1.1+L-011 = 加 L-011，组合规格和前向层都用它），`composite.spec_ranks` 取秩；月度层用 `m_v1_1`（`m_v1` 加按期末匹配的滞后科目）。
4. **全样本 2016–2026。** OOS 与 T-B 已被历史 campaign 读过、reserve 已解封（D19）；不得再以"样本外"名义引用历史数据段。唯一的样本外证据是 `forward/ledger`，只追加。
5. **数据 QC 是有限清单**（PLAN_V2 §4），过了就冻结该数据源版本；之后发现的问题写披露，不改规则。
6. **LLM 做五件事：** 数据工程（科目映射、退出分类、文本提取——提取盲于收益、去标识化）、文献 → 定义、生成投资逻辑、批评、报告。
   写定义的一方在提交之前不读这个候选的任何收益；一个定义只评价一次，不在几个版本之间按结果挑。独立批评者（`smart_beta/agents/critic.md`）和机制检查的结果是卡片上的一栏，不是门槛。
7. **生产 = git tag + 数据 manifest。** 每月 `forward/run_monthly.py` 的输出记录当时的 tag 与 manifest 哈希。
8. **用户授权点只有两处：** 资金上线 / 变更，购买数据。其余直接做。
9. **描述性结果不做显著性主张**；事实与推断分开写；历史文档里的 PASS / FAIL 原样保留。
10. **`docs/` 每月新增 ≤ 1,500 行。** 中间过程写进 commit message，不另写 task / review / barrier 文档。

## 4. 常用命令

```bash
source ~/.secrets && .venv/bin/python -m smart_beta.forward.refresh --asof <月末最后交易日>     # 每月：抓数据并重建（约 2.5 小时，后台跑）
.venv/bin/python -m smart_beta.forward.run_monthly --monthly ../data_store/forward/derived/<asof>/monthly/monthly.parquet \
    --assignment '../data_store/discovery_dataset_v1/derived/identity/i-*/identity_assignment.parquet' --asof <asof> --ledger smart_beta/forward/ledger \
    --entities ../data_store/forward/derived/<asof>/fields/entities.parquet \
    --prices ../data_store/forward/prices/<asof>        # 可加 --account <美元> --orders-out <仓库外的 csv> 出真实账户的订单；收盘后次日再跑 refresh；run_monthly 自查 universe ≥ 1,500 且无收益 ≤ 0.5%，要求 HEAD 有 tag
.venv/bin/python -m smart_beta.forward.report --ledger smart_beta/forward/ledger --asof <asof> \
    --entities ../data_store/forward/derived/<asof>/fields/entities.parquet --out docs/forward
.venv/bin/python -m pytest tests -q                                          # 全部测试（用 python -m，裸 pytest 找不到 tests 包）
```

## 5. 当前状态与下一步

见 [`STATUS.md`](STATUS.md)（当前目标 / 上次做到哪 / 下一步 / 待用户决定，底部附阶段 0–3 的详细历史）。

**规则**：每次会话结束前更新 `STATUS.md` 的「上次做到哪」和「下一步」，和代码一起 commit；改「待用户决定」里的条目要先问用户。
