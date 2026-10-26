# 退出类型分类：开发期验证（D-3 选项 C）

- **授权（用户 2026-10-26）：** "D-3 选 C：按 EDGAR 文件分类退出类型，无法分类的默认 −55%，v2.5 披露。先做开发期验证，不动 S6 冻结文件。"
- **性质：** 离线、只读。输入是缓存的 EDGAR submissions（2026-10-09 快照，`recent` 加 1,891 个分页文件）、v1.3 `identity_map` 和 Panel `5c68002534ad93df`。
  只用 `filingDate ≤ 2023-06-30` 的申报。没有联网，没有读 reserve。§1–§7 没有改 `smart_beta/` 下的任何文件，没有计算任何因子收益；
  §8 新增了不在 S6 清单内的 `smart_beta/backtest/keyed.py`，并只在 IS 折（2016-01-29 至 2020-07-31）上计算因子收益。
- **规则：** v1 = `RULES.md`（4afb045），v2 = `RULES_v2.md`（8b61c10），都在运行前写定并单独提交，运行后没有修改。§1–§6 是 v1，§7 是 v2。
- **文件：** `classify_exits.py <out_dir> v1|v2` → `out/`（v1）、`out_v2/`（v2），各含 `exits.csv`（368 个键，每键一行）和 `summary.json`。运行约 2 秒。
- **证据等级：** 分类本身可以复现。下面"人工核对"一节的公司事件来自记忆（REVIEWER JUDGMENT），只有标注"已查申报"的几条对照过缓存的申报原文。

## 1. 样本

| 样本 | 键 | 终止成员-formation | 其中 Campaign-5 子集（MAPPED） |
|---|---|---|---|
| **P-m21（主）：** 月度 top-1000，L ∈ [f, f+21] | 265 | 285 | 215 键 / 231 |
| P-w63：周度 top-1000，L ∈ [f, f+63]（S6 构造） | 298 | 3,306 | 244 键 / 2,699 |

## 2. 结果（按 RULES.md 原样）

**P-m21，Campaign-5 子集（主表）**

| 类别 | 键 | 成员-formation | 占比 | r20 中位数 | r20 10% 分位 | 类并购价格行为 | TDD 困境标记 |
|---|---|---|---|---|---|---|---|
| ACQUIRED | 201 | 214 | 92.6% | +0.6% | −1.9% | 81 | 2 |
| BANKRUPTCY | 1 | 1 | 0.4% | +1.5% | — | 0 | 0 |
| LISTING_FAILURE | 0 | 0 | 0 | — | — | — | — |
| UNCLASSIFIED | 13 | 16 | 6.9% | +0.7% | −11.9% | 4 | 0 |

**P-w63，Campaign-5 子集**

| 类别 | 键 | 成员-formation | 占比 | r20 中位数 |
|---|---|---|---|---|
| ACQUIRED | 217 | 2,414 | 89.4% | +0.5% |
| BANKRUPTCY | 2 | 13 | 0.5% | −12.8% |
| LISTING_FAILURE | 8 | 62 | 2.3% | 0.0% |
| UNCLASSIFIED | 17 | 210 | 7.8% | 0.0% |

把外国申报人和未映射的键也算上（全部 top-1000）：P-m21 中 FOREIGN_FILER 占 3.9%，UNMAPPED 占 15.1%；P-w63 中分别为 3.9% 和 14.5%。
这两类按规则一律 −55%，但 Campaign-5 草稿的 universe 本来就不含它们。

**三种情景下施加 τ 的成员-formation 比例**

| 样本 | v2.5（全部 −55%） | TDD | C |
|---|---|---|---|
| P-m21，Campaign-5 子集 | 100% | 0.9% | 7.4% |
| P-w63，Campaign-5 子集 | 100% | 1.0% | 10.6% |
| P-w63，全部 top-1000 | 100% | 1.5% | 27.0% |

**预先声明的标准（P-m21，Campaign-5 子集）**

| ID | 标准 | 读数 | 结果 |
|---|---|---|---|
| G1 | 已分类 ≥ 75% | 93.1% | 通过 |
| G2 | UNCLASSIFIED 中类并购价格行为 ≤ 10% | 1.7% | 通过 |
| G3 | ACQUIRED 中 r20 < −30% 的键 ≤ 2，逐一核对 | 2 个（RSPP、SEND） | 通过（核对见下） |
| G4 | TDD 困境键中被分为 ACQUIRED 的，逐一核对 | 同上 2 个 | 已核对 |

窗口截断（L + 45 天超过 2023-06-30）：P-m21 子集 2 个键。

## 3. 人工核对

**G3/G4：RSPP、SEND 是真的收购，TDD 判错了。** 两家都是换股收购：RSP Permian 被 Concho 收购（2018-07），SendGrid 被 Twilio 收购（2019-02）。
它们的"困境"标记来自 Tiingo 价格序列末尾的坏数据：RSPP 最后一天（2018-07-19）收益 −68%，前几天每天在 ±2% 以内；SEND 在收购完成之后还有零星报价，
其中一天是 −52%。EDGAR 把它们分为 ACQUIRED 是对的，TDD 的价格规则对这两只施加 −55% 是错的。

**被 C 施加 τ 的退出，几乎没有一个是真正的困境退出。**

| 类别（P-w63 子集） | 键 | 核对结论 |
|---|---|---|
| BANKRUPTCY | McDermott（MDR） | 真实破产（2020-01 第 11 章），r20 −27% |
| BANKRUPTCY | Ping Identity | **误判，已查申报。** 2022-10-18 的 8-K 带 2.01/3.01/5.01（Thoma Bravo 收购完成），但 2022-07-19 有一份 8-K 标了 1.03 和 5.02。从时间和同期申报看像是申报人填错了条目号，规则里 1.03 优先，所以落到 BANKRUPTCY |
| LISTING_FAILURE | CMC Materials、CDK、CEB、Cerner、Concentrix CVG、Mimecast、Renewable Energy Group、WhiteWave | **8 个全是收购**（Entegris、Brookfield、Gartner、Oracle、SYNNEX、Permira、Chevron、Danone）。原因见下面"窗口锚点" |
| UNCLASSIFIED | ACXM→RAMP、CBG→CBRE、COH→TPR、DDR→SITC、HBHC→HWC、HCN→WELL、HLS→EHC、LUK→JEF、OZRK→OZK、SWHC→AOBC、VNTV→WP、WYN→WYND、YHOO→AABA | **13 个是改名或改代码**，公司和股票都在继续。其中 9 个在 `identity_map` 里能找到同一 CIK 的后继键 |
| UNCLASSIFIED | Baker Hughes（并入 BHGE）、HRG（并入 Spectrum）、Envision（KKR 私有化）、SINA（私有化） | 4 个是并购或私有化 |

按成员-formation 数：P-m21 子集里 C 施加 τ 的 17 个成员-formation 中，**真实困境 0 个**（13 个 UNCLASSIFIED 键里 12 个是改名，1 个是 Baker Hughes 的合并；
BANKRUPTCY 那个是 Ping）。P-w63 子集的 285 个中只有 McDermott 的 10 个（3.5%）是真实困境。

**整个 top-1000 退出样本（299 个键）里，能确认的真实困境退出只有 McDermott 一家。** 这与 D7 的读法一致：在这个 universe 里，退市几乎全是并购、私有化和改名。

## 4. 规则没有预料到的三个问题

1. **窗口锚点。** L 是 Panel 里的最后可用交易日，但有些股票在收购完成后，Tiingo 还有零星报价，把 L 推后两到四个月
   （已查申报：Cerner 的收购完成 8-K 和 Form 25-NSE 都是 2022-06-08，而 L 是 2022-09-08）。已映射的退出中，L 晚于 Form 25 超过 30 天的有 13 个，
   全部只出现在 P-w63 中（103 个成员-formation），因为停滞报价期间成交额塌缩，它们在下一个月度 formation 已经掉出 top-1000。收购的 8-K 因此落在 [L−60, L+45] 之外，
   而更早的 3.01 还在 [L−365, L+45] 里，于是被分为 LISTING_FAILURE。
2. **改名被当成退出。** v1.2 的 security_key 带代码，代码一变就产生一个新键，旧键"终止"。按用户定的默认值，这些改名拿到 −55%。
   这也是 v2.5 偏置的一部分：在 v2.5 下，WELL、CBRE、TPR 这类改名同样被当作 −55% 的退出。
3. **8-K 条目号有填错的。** 一份标了 1.03 的 8-K 很可能是填错了条目号，而 1.03 优先的规则把它放大了。

另外两个价格层的问题，不属于 D-3，但影响所有情景下的观测收益：末尾坏报价（RSPP −68%、SEND −52%），以及上面的停滞报价
（299 个相关键中有 56 个以至少 5 个交易日的零收益结尾）。

## 5. 读法

- **事实：** 按预先声明的标准，C 通过了全部四项。它把 τ 从 v2.5 的 100% 降到 7–11%，留下的 τ 几乎全落在改名、并购和一个误判上，
  真实困境退出只有 McDermott 一家。TDD 的 1% 里有两个是坏报价造成的误判。
- **推断：** 在这个 universe 里，C 与 TDD 的差别主要不在"谁是困境"，而在**改名和停滞报价**怎么处理。
  C 的残余 τ 对多空收益的影响**方向不确定**：和 D7 驳回 v2.5 的理由一样，τ 落在多头一侧会压低结果，落在空头一侧会抬高结果，要看改名的股票在基本面排序里落在哪一组，
  这里没有测，也不应在冻结前测。能说的是量级：P-m21 中 17 个成员-formation，对比 top-1000 的 90,000 个；P-w63 中 285 个，对比 388,000 个。
  两种方向的影响都可以忽略。v2.5 则把 τ 施加在全部终止成员-formation 上（P-w63 为 3,306 个），这正是 D7 发现偏置的地方。
- **改名的后继键没有造成重复。** 对 10 对"旧键 → 同一 CIK 的后继键"，在旧键结束之前，后继键在 Panel 里都没有有效收益，也没有共同的 top-1000 formation
  （HRG/SPB 合并前是两家公司，例外合理）。
- **没有做：** 任何回测；按 C 情景重算 S6 或 atlas（`backtest/sort.py` 在 S6 代码清单里，未改）；规则的修订版。

## 6. 需要用户决定的修订（v2 候选，未实现）

| ID | 修订 | 影响 | 与用户已定的规则的关系 |
|---|---|---|---|
| R1 | 窗口锚点改为 min(L, 窗口内 Form 25 / 25-NSE 的日期) | 8 个 LISTING_FAILURE、Envision 应归为 ACQUIRED | 不冲突，属于实现细节 |
| R2 | 新增 CONTINUES：以上都不满足，且同一 CIK 在 (L+45, L+365] 内仍申报 10-K/10-Q → τ = 0（不是退出） | 按 `exits.csv` 的 `still_reporting`：13 个改名中的 11 个，加上 Baker Hughes、HRG；OZRK（控股公司重组换了 CIK）和 YHOO（改为投资公司，不再申报 10-K）仍留在 −55% | **与"无法分类默认 −55%"冲突**：改名能被识别，所以不算"无法分类"，但这要你来定 |
| R3 | 1.03 只有在没有同时带 2.01、3.01、5.01 的完成 8-K 时才优先 | Ping 归为 ACQUIRED | 修改 RULES.md 的优先级 |

修订会在同一批开发期退出上重跑。它们改变的是分类，不涉及任何因子收益，所以不违反"开发期结果不能改变假设"的约束；
但每一处改动仍要在 Campaign-5 预注册之前写定，reserve 的退出只在确认读数里分类。

## 7. 规则 v2 的重跑（用户 2026-10-26 采用 R1–R3）

- **规则：** `RULES_v2.md`，运行前单独提交（8b61c10）。v1 的规则、`out/` 和上面 §1–§6 原样保留。
- **运行：** `classify_exits.py <out_dir> v2` → `out_v2/`。改过的脚本以 `v1` 重跑时，`exits.csv` 与已提交的 `out/exits.csv` 逐行一致。

**P-m21，Campaign-5 子集（215 个键，231 个成员-formation）**

| 类别 | v1 成员-formation | v2 成员-formation | v2 占比 |
|---|---|---|---|
| ACQUIRED | 214 | 215 | 93.1% |
| BANKRUPTCY | 1 | 0 | 0 |
| CONTINUES | — | 14 | 6.1% |
| UNCLASSIFIED | 16 | 2 | 0.9% |

**P-w63，Campaign-5 子集（244 个键，2,699 个成员-formation）：** ACQUIRED 2,479（91.8%），CONTINUES 162（6.0%），UNCLASSIFIED 48（1.8%），BANKRUPTCY 10（0.4%），LISTING_FAILURE 0。

| 施加 τ 的成员-formation 比例 | v2.5 | TDD | C v1 | C v2 |
|---|---|---|---|---|
| P-m21，Campaign-5 子集 | 100% | 0.9% | 7.4% | **0.9%** |
| P-w63，Campaign-5 子集 | 100% | 1.0% | 10.6% | **2.1%** |

**预先声明的标准（不变）：** G1 已分类 93.1%（把 CONTINUES 算作已分类为 99.1%），G2 0.0%，G3/G4 仍是 RSPP、SEND（v2 不改变它们）。R2 观察期被截断的 UNCLASSIFIED 键：0 个。

**v1 → v2 改变类别的 22 个键，与 §3 人工核对的预期一一对应：**
- R1：CMC Materials、CDK、CEB、Cerner、Concentrix CVG、Mimecast、Renewable Energy Group、WhiteWave 由 LISTING_FAILURE 改为 ACQUIRED，锚点前移 64–120 天。
- R2：ACXM、CBG、COH、DDR、HBHC、HCN、HLS、LUK、SWHC、VNTV、WYN 这 11 个改名，加上 Baker Hughes、HRG，由 UNCLASSIFIED 改为 CONTINUES。
- R3：Ping Identity 由 BANKRUPTCY 改为 ACQUIRED。
- 由 R2 得到 τ = 0、但价格像困境（r20 < −30% 或 TDD 困境标记）的键：0 个。

**v2 中仍施加 τ 的 5 个键（P-w63 子集，58 个成员-formation）：**

| 键 | v2 类别 | 核对结论 |
|---|---|---|
| McDermott | BANKRUPTCY | 真实破产，唯一的真实困境（10 个成员-formation） |
| Envision（EVHC） | UNCLASSIFIED | **身份映射的局限，已查申报。** `identity_map` 把这个键映射到 CIK 1578318，那个注册人 2016-12 与 AmSurg 合并后就停止申报（最后一份 8-K 在 2016-12-07）；2017–2018 年交易 EVHC 的是另一个注册人，2018 年被 KKR 私有化。缓存里这个 CIK 只剩 2018-10-11 的一份 25-NSE |
| Bank of the Ozarks（OZRK） | UNCLASSIFIED | 改名为 Bank OZK，控股公司并入银行后改向 FDIC 申报，EDGAR 看不到后续的 10-K |
| Altaba（YHOO） | UNCLASSIFIED | 雅虎出售业务后改为注册投资公司，申报 N-CSR 而不是 10-K |
| SINA | UNCLASSIFIED | 私有化（SC 13E3、Form 25、15-12B）。它申报 6-K，不申报 8-K，但 `identity_map` 的状态是 MAPPED 而不是 FOREIGN_FILER |

P-m21 子集中施加 τ 的只剩 OZRK、YHOO（各 1 个成员-formation），两者都不是困境。

**读法。**
- **事实：** 在开发期退出上，C v2 只把 τ 施加在 McDermott 和 4 个 EDGAR 结构上看不见的非困境退出上。
- **推断：** C v2 与 TDD 施加 τ 的比例相近（0.9% vs 0.9%，2.1% vs 1.0%），但施加的对象不同：TDD 打中了两个坏报价的收购，漏掉了 McDermott（r20 −27%，没过 −30% 门槛）；
  C v2 打中了 McDermott。
- **剩余的局限：** `identity_map` 每个键只有一个 CIK，不随时间切换（Envision）；申报 6-K、N-CSR 或改向 FDIC 申报的继续存在的公司，EDGAR 规则看不到；
  这些都按用户定的默认值得到 −55%。规则只在开发期退出上验证过，reserve 期间的退出只在确认读数里分类。

## 8. C v2 作为回测情景（用户 2026-10-26："把 C v2 实现成不在 S6 清单内的新模块……先写等价测试……再在开发期上算 C v2 情景"）

- **代码：** `smart_beta/backtest/keyed.py` 的 `long_short_masked`，按键传入"是否施加 τ"的布尔掩码，τ 的施加方式与 `sort.long_short` 相同
  （多头组 d = −0.55，空头组 −d）；其余部分逐行照搬 `long_short` 的循环。`members` 可以把 universe 限定为固定的键集合（先取前 1,000，再去掉非成员，不重新排名）。
  `backtest/sort.py` 与 `backtest/__init__.py` 都没改；S6 读数不导入这个文件，`tests/confirm` 12 个测试仍然通过。
- **等价测试（先于任何 C v2 数字）：** `tests/backtest/test_keyed_equivalence.py`，IS 折，3 个模板 × 月度 h21 / 周度 h63，
  T0、TD、TDD、TS 与 `sort.long_short` 的 gross、net、组均值、换手、分组、计数**逐位相同**；负号因子、`members` 全真也逐位相同；
  C v2 掩码与 `out_v2/exits.csv` 的 τ 行数一致。另外，在全部 top-1000 上重算的 C3 99 个候选的 T0/TDD/TD 均值、NW t、EWC t 与 D8 的 parquet 差 0。
- **运行：** `scenario_c_v2.py <out_dir>` → `out_scenario_c2/`（`summary.json`、每个 universe 一份 `c3_99_<universe>.parquet`），约 2.5 分钟。
  所有排序都用 IS 折；没有读 2020-07-31 以后的任何收益（T-B、reserve 都没碰）。
- **对象：** 与 D8 相同的 C3 99 个候选（月度 h21 净多空，另报周度 h63 均值），以及 S6 的 k = 3 秩平均复合（周度 h63，IS 内、选择自己的训练窗，只作描述）。
  因子值仍在全部键上计算，`members` 只限定排序成员。MAPPED 状态取自 2026-10-09 快照的 `identity_map`，每键一个、不随时间变化，
  所以 2016–2020 年的成员资格部分取决于公司后来的申报历史（不是时点数据；这是设计草稿对 universe 的定义）。
- **S6 复合的折终点：** 与 `tb_read` 正式读数相同，取 `row_of(2020-07-31) + 1`，让最后一个 formation（窗口正好结束在 2020-07-31）不被清除；
  第一次运行用的是 `row_of(2020-07-31)`，最后一个 formation 只剩 1–2 个终止成员，已改正并重跑（C3 的表不受影响）。

### 8.1 Campaign-5 universe（前 1,000 只 ∩ `identity_map` MAPPED，1,654 个键）——主表

**C3 的 99 个候选，月度 h21，净多空**

| 情景 | 中位均值 /月 | 中位 NW t | t > 0 的比例 | EWC t > 1 的比例 | 最大 EWC t | 周度 h63 中位均值 /63 日 |
|---|---|---|---|---|---|---|
| T0 | −0.081% | −0.30 | 36.4% | 3.0% | 1.67 | +0.194% |
| TDD | −0.083% | −0.30 | 36.4% | 3.0% | 1.67 | +0.193% |
| TD | −0.394% | −1.23 | 4.0% | 0% | 0.97 | −1.292% |
| **C v2** | **−0.087%** | **−0.32** | **36.4%** | **3.0%** | **1.66** | **+0.181%** |

- 逐候选 C v2 − TDD：月度中位 −0.003%/月（范围 −0.012% 至 +0.002%）；周度 h63 中位 −0.010%/63 日（−0.034% 至 +0.005%）。
- 候选 NW t 的秩相关：C v2 与 TDD 0.999，与 TD 0.93。
- IS 内施加 τ 的终止成员-formation（universe 全体成员，任何因子排序的都是它的子集）：

| 网格 | 终止成员-formation | TDD | C v2 | 未被 `exits.csv` 覆盖 |
|---|---|---|---|---|
| 月度 h21 | 149 | 2（1.3%）：RSPP、SEND | 2（1.3%）：OZRK、YHOO | 0 |
| 周度 h63 | 1,774 | 26（1.5%）：RSPP、SEND | 48（2.7%）：OZRK 14、YHOO 13、EVHC 11、MDR 10 | 0 |

**S6 复合，周度 h63，IS 内 223 个 formation（选择自己的训练窗）**

| 情景 | 净均值 /63 日 | NW t（13 阶） | 为正的比例 |
|---|---|---|---|
| T0 | 0.857% | 1.85 | 53.4% |
| TDD | 0.852% | 1.84 | 53.4% |
| TD | −0.273% | −0.56 | 39.9% |
| **C v2** | **0.838%** | **1.80** | 52.5% |

### 8.2 全部 top-1000（C3 / S6 的 universe）——披露

| | T0 | TDD | TD | C v2 |
|---|---|---|---|---|
| C3 月度中位均值 /月 | −0.068% | −0.068% | −0.405% | −0.114% |
| C3 周度 h63 中位均值 /63 日 | +0.224% | +0.223% | −1.317% | +0.036% |
| S6 复合净均值 /63 日（NW t） | 0.868%（1.94） | 0.861%（1.92） | −0.373%（−0.81） | 0.601%（1.35） |
| 施加 τ 的终止成员-formation，月度 / 周度 | 0 | 1.6% / 1.9% | 100% | **20.1% / 20.2%** |

周度 h63 上 C v2 施加 τ 的 39 个键里，35 个是 FOREIGN_FILER（7）或 UNMAPPED（28：AMBIGUOUS 8、NO_CANDIDATE 16、NO_FILINGS_IN_INTERVAL 4），
它们得到 −55% 只是因为"无法分类默认 −55%"。按记忆（REVIEWER JUDGMENT），其中大多是收购：Aetna、Time Warner、Allergan、Shire、C. R. Bard、Potash/Agrium、Goldcorp 等。

### 8.3 读法

- **事实：** 在 Campaign-5 的 universe 里，C v2 与 TDD 对 C3 候选的差别中位 −0.003%/月、最大 0.012%/月，排序几乎不变（秩相关 0.999）；S6 复合的 IS 均值从 0.852% 变为 0.838%。
  两者施加 τ 的对象不同（TDD：两个坏报价的收购；C v2：McDermott 加 3 个 EDGAR 看不见的非困境退出），但数量都很少。
- **推断：** 对开发期的量价因子，在 Campaign-5 的 universe 里选 TDD 还是 C v2 几乎不影响结果；C v2 的好处在于对象更准（打中真实破产、不被坏报价触发），而不在幅度。
- **C v2 只适用于已映射的 universe。** 在不加限制的 top-1000 上，"无法分类默认 −55%"等于对外国申报人和未映射键的每个退出施加 TD，覆盖 20% 的终止成员-formation，
  其中大多是收购；S6 复合的 IS 均值因此从 0.861% 降到 0.601%。若以后在不加限制的 universe 上用 C（例如量价因子的确认读数），未映射键需要另定规则，这要你来定。
- **未做：** 任何 T-B 或 reserve 上的读数；基本面因子；把 C v2 写进 Campaign-5 预注册（D-3 的最终措辞仍待定稿）。
