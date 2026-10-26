# 退出类型分类：预先声明的规则（D-3 选项 C 的开发期验证）

- **状态：** 在运行任何分类之前写定并提交（2026-10-26）。运行后不改；若要改，另写 v2 并说明原因，v1 的结果保留。
- **授权：** 用户 2026-10-26："D-3 选 C：按 EDGAR 文件分类退出类型，无法分类的默认 −55%，v2.5 披露。先做开发期验证，不动 S6 冻结文件。"
- **只读、离线。** 输入是缓存的 EDGAR submissions（2026-10-09 快照，`recent` 加全部分页文件）、v1.3 `identity_map`、Panel `5c68002534ad93df`。
  不联网，不读 reserve，不改 `smart_beta/` 下任何文件。

## 1. 样本

退出 = Panel 内 `last_session < T` 的 security_key（最后一个可用交易日记为 L，L ≤ 2023-06-28）。

| 样本 | 定义 | 角色 |
|---|---|---|
| **P-m21（主）** | 某个月度 formation f 时属于 top-1000，且 L ∈ [f, f+21] | Campaign-5 草稿建议的构造（D-6 月度 + 21 日） |
| P-w63 | 某个周度 formation f 时属于 top-1000，且 L ∈ [f, f+63] | S6 的构造 |
| P-ever | 曾在任一月度 formation 属于 top-1000 | 背景 |

每个样本同时按**键**和**成员-formation**（终止影响的 (f, key) 对数）计数；判定按成员-formation 加权，因为回测看到的是它们。
Campaign-5 子集 = `identity_map.status == MAPPED`（草稿 §4：universe 只含已映射的美国本土申报公司）。

## 2. 申报的取法

- CIK 取 `identity_map`；合并 `filings.recent` 与 `filings.files` 指向的全部分页文件，按 accession 去重。
- **只用 `filingDate ≤ 2023-06-30` 的申报**（开发期上限）。L + 45 > 2023-06-30 的退出标记为"窗口截断"并单列。
- 8-K 与 8-K/A 都算；`items` 按逗号拆分。

## 3. 分类（按优先级，取第一个命中的）

| 优先级 | 类别 | 条件 | τ |
|---|---|---|---|
| 1 | BANKRUPTCY | 8-K 含 1.03，filingDate ∈ [L−365, L+45] | −0.55 |
| 2 | ACQUIRED | 8-K 含 5.01，或同一份 8-K 同时含 2.01 与 3.01，filingDate ∈ [L−60, L+45] | 0 |
| 3 | LISTING_FAILURE | 8-K 含 3.01，filingDate ∈ [L−365, L+45]，且不满足 2 | −0.55 |
| 4 | UNCLASSIFIED | 已映射（MAPPED），以上都不满足 | −0.55（用户决定的默认值） |
| 5 | FOREIGN_FILER | `status == FOREIGN_FILER`（申报 6-K，没有 8-K 条目） | −0.55 |
| 6 | UNMAPPED | 其他状态（NO_CANDIDATE、AMBIGUOUS、NO_FILINGS_IN_INTERVAL） | −0.55 |

- 1.03 优先于 5.01：破产后的资产出售（363 sale）常常同时带 5.01。
- 只有 2.01、没有 3.01 的 8-K 不算收购：2.01 也可能是公司自己买了别人。
- 描述性附带（不参与分类）：窗口 [L−60, L+45] 内是否有 Form 25 / 25-NSE、Form 15；L 之后 365 天内是否还有 10-K/10-Q（"仍在申报"，例如换代码、只发债）。

## 4. 与价格行为的对照（只作核对，不参与分类）

用 Panel `realized/ret` 计算，与 D7 的定义一致：
- `r20` = 最后 20 个交易日（含 L）的累计收益；`r20 < −30%` 即 TDD 的困境标记（`sort.distress_terminal`）。
- `vr` = 最后 20 日日收益标准差 / 之前 60 日（L−80 … L−21）的标准差。
- **类并购价格行为** = `vr < 0.5` 或 `r20 > +10%`（D7 的定义）。

## 5. 预先声明的判定标准（REVIEWER JUDGMENT，在看结果之前写定）

在主样本 P-m21 的 Campaign-5 子集上，按成员-formation：

| ID | 标准 | 不满足时的含义 |
|---|---|---|
| G1 | 已分类（BANKRUPTCY + ACQUIRED + LISTING_FAILURE）≥ 75% | C 大部分退回 −55% 默认，接近 v2.5 |
| G2 | UNCLASSIFIED 中表现为类并购价格行为的 ≤ 10%（占全部成员-formation） | C 在悄悄重新引入 D7 发现的偏置 |
| G3 | ACQUIRED 中 `r20 < −30%` 的键 ≤ 2 个，且每个逐一人工核对 | 收购规则把困境退出当成了 τ = 0 |
| G4 | TDD 困境键中被分为 ACQUIRED 的，逐一人工核对并列出 | 同上，从 TDD 一侧看 |

另外报告（不设门槛）：各类别的 `r20` 中位数与 10% 分位；三种情景（v2.5、TDD、C）下施加 τ 的成员-formation 比例；P-w63 与全部 top-1000（含外国、未映射）的同一张表；
UNCLASSIFIED 的人工抽样（随机 15 个，种子 20261026）。

**这些标准只决定 C 是否可以进入 Campaign-5 的预注册，不决定任何因子结论。**
