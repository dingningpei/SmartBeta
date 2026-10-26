# SmartBeta — 项目工作方式（2026-10-22 重写）

这份文件只讲**怎么在这个仓库里工作**。研究方法在 `docs/planning/REFACTOR_FRAMEWORK_2026-10-21.md`，
数据层在 `docs/planning/PANEL_DESIGN.md`，每一次重要决定在 `docs/planning/DECISIONS.md`（倒序，一条一段）。
旧的九节流程规则（Planning Claude / Pi worker / 冻结 spec / barrier）已经废止；它们的历史记录在
`legacy/worker_tasks/` 和 `docs/`，不要再按它们执行。

## 1. 仓库布局

```
smart_beta/            新核心（探索层）：panel / expr / backtest / search / atlas
tests/                 新核心的测试（panel, expr, backtest, search, atlas）
legacy/                冻结的旧代码：smart_beta/ tests/ scripts/ worker_tasks/ pilot_* 与原始 notebook
legacy/docs -> ../docs 符号链接：旧代码按 <repo_root>/docs 解析哈希绑定的方法文档
docs/                  全部文档：历史认证、campaign 结果、planning/、全景图与重放报告
../data_store/         数据（仓库外）：discovery_dataset_v1/、panel/<id>/、atlas/<name>/
```

- `smart_beta/__init__.py` 把 `legacy/smart_beta` 加进包搜索路径，所以 `smart_beta.evaluation` 这类旧名字
  仍可导入。**只有 tests/ 里的等价测试可以这样用**；新代码不 import legacy。
- 跑 legacy 自己的测试：`cd legacy && PYTHONPATH=. ../.venv/bin/pytest tests`。

## 2. 两层制：探索层与确认层

| | 探索层（explore） | 确认层（confirm） |
|---|---|---|
| 目的 | 快、可改、看全景 | 一次预注册的读数，不可自欺 |
| 数据 | Panel，物理上只含开发期（≤ 2023-06-30 的 IS 行用于搜索；OOS/SEALED 行只在 S6 读） | reserve（2023-07-03 起）由 legacy 的密封 reserve_sealed/ 持有 |
| 统计量 | B（点估计）、IC、EWC t、自举空分布；终止情景 **TDD** 为主，TD/TS 作敏感性（D7） | legacy 的 L 下界作为附加披露 |
| 代码 | 自由重构，容差等价测试 | 预注册文档哈希 + 一次运行 |
| 用户授权点 | 不需要 | 读干净数据（OOS/SEALED/reserve）、写 K-PIT、开新 campaign |

**现状（2026-10-25）：** Campaign-4 已关闭（`docs/campaign4_closeout_report.md`）。探索层 S0–S5 完成；S6 的 T-B 读数 FAIL 并封存（D13），T-B 已用过一次；
reserve 0 次打开；S7 未做。确认层终止情景（v2.5 d = −0.55）是否修改尚未决定。

## 3. 开发规则

1. **一个 agent 直接实现，小改动，每周一个里程碑提交到 master。** 不写冻结 spec，不开 worker，不做 R1–Rn 退回。
2. **等价优先于重写。** 任何替代 legacy 行为的代码，先用容差等价测试对上历史结果（现有基线：C3 的 99 个候选逐期序列、
   M1-e 的训练窗 B 指标），再演进。字节级哈希只保留给确认层。
3. **测试分三档。** `pytest tests/expr tests/panel tests/atlas` 不到 1 分钟，每次改动跑；
   `tests/backtest tests/search`（标记 `realdata`，约 15 分钟）在动 panel/expr/backtest 后跑；legacy 全套只在动 legacy 时跑。
4. **每个有结论的改动写进 `docs/planning/DECISIONS.md`**：决定、依据、验收数字、未做的事。不另写 task/review/barrier 文档。
5. **描述性结果不做显著性主张。** 报告里写"观测 vs 空分布"，不写"显著"。
6. **legacy/ 只读。** 要改旧行为，在新核心里实现并写等价测试；legacy 的哈希绑定文档（`docs/discovery_dataset_v1_*`、
   `docs/campaign*_precommitment.md` 等）不改。
7. **不请求新数据。** 数据范围：Dataset v1.2 量价 + OHLC + EDGAR 公告事件。基本面附加包未购买（见 DECISIONS/记忆）。
8. **桌面机**（WSL2，见记忆）只跑探索层；被引用的数字在笔记本上重算。
9. **S6 冻结（D11/D12）。** `docs/planning/s6_frozen.json` 的 `code_manifest`（24 个源文件，含 `backtest/sort.py`、`search/construction.py`、
   `expr/*`、`panel/*`）、`panel_manifest`（`data_store/panel/5c68002534ad93df/` 的 31 个文件，不要重建或删除这个 Panel）和三个 S6 文档不得修改；
   `tests/confirm` 会因任何改动失败。
   需要改，先作废 S6 预注册。`smart_beta.confirm.tb_read --authorized` 只在用户在对话中明确授权读数后运行，不作为"检查"运行。

## 4. 常用命令

```bash
# 构建 Panel（约 1 分钟）
.venv/bin/python -m smart_beta.panel.build --jobs 6
# 全景图 + 空分布 + 家族（粗网格约 5 分钟）
.venv/bin/python -m smart_beta.atlas.run --panel ../data_store/panel/<id> --out ../data_store/atlas/<name> --null 1000 --families
# M1-e 离线重放（约 5 分钟）
.venv/bin/python -m smart_beta.search.replay_m1e --run-root ../c4m1e_runs/run_root --legacy-out ../c4m1e_runs --panel ../data_store/panel/<id> --out <dir>
# 快测试 / 真实数据测试 / legacy 测试
.venv/bin/pytest tests/expr tests/panel tests/atlas -q
.venv/bin/pytest tests/backtest tests/search -q
(cd legacy && PYTHONPATH=. ../.venv/bin/pytest tests -q)
```

## 5. 证据用语（沿用）

IMPLEMENTED ≠ CERTIFIED；FIXTURE-REPLAYED ≠ LIVE-RECORDED；NO COUNTEREXAMPLE FOUND ≠ POSITIVE CERTIFICATION。
历史文档里的 PASS / FAIL / NOT CERTIFIED 原样保留，不因时间流逝或无关测试通过而改变。
