"""Leave-one-out marginal contribution to portfolio spec v1 (``docs/campaigns/1.md`` §3, P1).

For each factor: rebuild the composite from the other nine (at least ``MIN_COUNT`` ranks), run the
same backtest, and report the change in net IR and longest active drawdown, and the correlation of
the active returns with v1's.  A report only: the spec changes only by user decision (v1.1).

Usage (from main/)::

    .venv/bin/python -m smart_beta.evaluate.marginal --monthly ../data_store/monthly/m_v1/monthly.parquet \\
        --out ../data_store/campaign1/marginal_v1
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from smart_beta import factors
from smart_beta.data.sources.edgar_fields import _git_head, _sha256
from smart_beta.portfolio import backtest as bt
from smart_beta.portfolio import composite as comp

MIN_COUNT = 5


def leave_one_out(m: pd.DataFrame, specs: list[dict], fill: float | None = None) -> tuple[dict, list[dict]]:
    r = comp.ranks(bt.sample(m), specs)
    base, _ = bt.run(m, comp.composite(r, fill=fill))
    b = bt.metrics(base)
    rows = []
    for s in specs:
        rest = [x["name"] for x in specs if x["name"] != s["name"]]
        ser, _ = bt.run(m, comp.composite(r, rest, MIN_COUNT, fill))
        x = bt.metrics(ser)
        rows.append({"dropped": s["name"], "ir_net": x["ir_net"], "delta_ir_net": x["ir_net"] - b["ir_net"],
                     "net_active_ann": x["net_active_ann"], "tracking_error_ann": x["tracking_error_ann"],
                     "longest_active_drawdown_months": x["longest_active_drawdown_months"],
                     "delta_longest_drawdown": x["longest_active_drawdown_months"] - b["longest_active_drawdown_months"],
                     "corr_active_with_v1": float(ser["active"].corr(base["active"]))})
    return b, rows


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for a in ("monthly", "out"):
        ap.add_argument(f"--{a}", required=True)
    ap.add_argument("--fill-missing", type=float, help="spec v1.1: value for missing ranks (0.5); default v1 (none)")
    a = ap.parse_args(argv)
    b, rows = leave_one_out(pd.read_parquet(a.monthly), factors.load("classic"), a.fill_missing)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    res = {"built_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "git_head": _git_head(),
           "monthly_sha256": _sha256(a.monthly), "fill_missing": a.fill_missing, "v1": b, "leave_one_out": rows}
    (out / "marginal.json").write_text(json.dumps(res, indent=1))
    print(f"v1: IR {b['ir_net']:.2f}  active {b['net_active_ann'] * 100:.2f}%/yr  TE {b['tracking_error_ann'] * 100:.2f}%")
    for x in rows:
        print(f"- {x['dropped']:<13} IR {x['ir_net']:5.2f} (d {x['delta_ir_net']:+.2f})  active {x['net_active_ann'] * 100:6.2f}%"
              f"  TE {x['tracking_error_ann'] * 100:5.2f}%  DD {x['longest_active_drawdown_months']:3d}m  corr {x['corr_active_with_v1']:.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
