"""Monthly forward report ``docs/forward/<asof>.md`` from one ledger month (campaigns/1.md §7).

Facts only (rule 9): holdings, active weights by SIC division, trades and cost, the realized rows
so far, and the standing disclosures.  No significance claims; the expectation shown is the
backtest's half-IR (-0.22 for spec v1.1).

Usage (from main/)::

    .venv/bin/python -m smart_beta.forward.report --ledger smart_beta/forward/ledger --asof 2026-10-30 \\
        --entities ../data_store/forward/derived/2026-10-30/fields/entities.parquet --out docs/forward
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

from smart_beta.portfolio.backtest import sic_division

EXPECTED_IR = -0.22          # campaigns/1.md §6, backtest net IR / 2


def render(ledger: Path, asof: str, ents: pd.DataFrame) -> str:
    d = ledger / asof
    man = json.loads((d / "manifest.json").read_text())
    w = pd.read_csv(d / "weights.csv")
    b = pd.read_csv(d / "bench_weights.csv")
    t = pd.read_csv(d / "trades.csv")
    div = sic_division(ents.set_index("cik")["sic"])
    act = (w.assign(div=w["cik"].map(div)).groupby("div")["w"].sum()
           .sub(b.assign(div=b["cik"].map(div)).groupby("div")["w"].sum(), fill_value=0.0).sort_values())
    top = w.head(10).merge(b[["key", "w"]], on="key", how="left", suffixes=("", "_b")).fillna({"w_b": 0.0})
    lines = [f"# 前向月报 {asof}（{man['spec']}）", "",
             f"git {str(man['git_head'])[:7]}，tag {man['git_tag']}；月度层 sha256 {man['monthly_sha256'][:12]}；上月 {man['previous']}。", "",
             f"**持仓。** {man['names']} 只（基准 {man['bench_names']} 只）；金融股权重 {w.loc[w['is_financial'], 'w'].sum():.1%}"
             f"（基准 {b.loc[b['is_financial'], 'w'].sum():.1%}）。",
             "前十：" + "、".join(f"{r.ticker} {r.w:.1%}（基准 {r.w_b:.1%}）" for r in top.itertuples()) + "。",
             "主动权重（SIC 大类）：" + "、".join(f"{k} {v:+.1%}" for k, v in act.items() if abs(v) >= 0.005) + "。", "",
             f"**交易。** 单边换手 {man['turnover_one_way']:.1%}，{len(t)} 笔，按分档估计成本 {man['cost'] * 1e4:.1f} bps（只用权重，不含股数与金额）。", ""]
    rf = ledger / "realized.csv"
    if rf.exists():
        r = pd.read_csv(rf)
        lines.append("**已实现（每行由下个月写入，之后不改）。**")
        lines.append("")
        lines.append("| 形成 | 持有月 | 毛 | 成本 | 净 | 基准 | 主动 | 无收益只数 |")
        lines.append("|---|---|---|---|---|---|---|---|")
        for x in r.itertuples():
            lines.append(f"| {x.formation} | {x.holding_month} | {x.gross:.2%} | {x.cost:.2%} | {x.net:.2%} | {x.bench:.2%} | {x.active:+.2%} | {x.n_missing} |")
        lines.append("")
        lines.append(f"累计 {len(r)} 个月，主动收益合计 {r['active'].sum():+.2%}；回测给出的前向预期 IR {EXPECTED_IR}。月数太少，不作推断。")
        lines.append("")
    lines += ["**披露。** 2026-08 以后新上市的公司不在 universe（身份表未刷新）；无收益的持仓按现金计；D-7 上线计时未开始；",
              "PLAN §6 的前向 KPI（方向正、IR 不低于回测对折值）在对折值为负时不能同时成立，待用户定。"]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for a in ("ledger", "asof", "entities", "out"):
        ap.add_argument(f"--{a}", required=True)
    a = ap.parse_args(argv)
    text = render(Path(a.ledger), a.asof, pd.read_parquet(a.entities))
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{a.asof}.md").write_text(text)
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
