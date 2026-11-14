"""Forward layer, one formation month (PLAN_V2 §2, phase 3): target weights, trades, realized returns.

Spec: portfolio spec v1.1 (``docs/campaigns/1.md`` §6) on the current factor definitions, through the
backtest's own functions: ``composite.ranks`` -> ``composite.composite(fill=0.5)`` ->
``construct.holdings_month`` with last month's holdings read from the ledger, so the 30% buffer
carries over exactly as in the backtest.  The first entry has no prior holdings and buys everything.

Ledger (append-only; an existing month is never rewritten), one dir per formation date ``<asof>``:

* ``weights.csv`` / ``bench_weights.csv``: target and benchmark weights (key, ticker, cik, w, ...);
* ``trades.csv``: drifted weight -> target weight per key, in weight units only (no share counts or
  amounts: capital stays out of the repo, D-8), with the ``costs`` tier rate and cost;
* ``manifest.json``: git head and tag, spec id, ``fill_missing``, sha256 of the monthly layer and of
  its manifest (which records the eligibility / fields / identity hashes and the prices dir);
* ``realized.csv`` at the ledger root: one row appended per holding month, written by the *next*
  month's run: gross = previous target weights x this month's ``ret``; cost = the previous trades'
  cost; benchmark the same way.  A held key with no return this month counts as cash (0) and is
  counted in ``n_missing``; the keys are listed in that month's ``missing.csv`` (a key that left
  the primary table counts too, not only delistings).

Checks before anything is written: the formation month has at least ``MIN_UNIVERSE`` universe names
and at most ``MAX_RET_MISSING`` of them lack a return (a fetch before the close leaves holes); the
commit is tagged and the tree clean (rule 7) unless ``--allow-dirty``.

Usage (from main/; the tree must be clean unless ``--allow-dirty``, which only a dry run uses)::

    .venv/bin/python -m smart_beta.forward.run_monthly --monthly ../data_store/forward/monthly/<asof>/monthly.parquet \\
        --assignment '../data_store/discovery_dataset_v1/derived/identity/i-*/identity_assignment.parquet' \\
        --asof 2026-10-30 --ledger smart_beta/forward/ledger --prices ../data_store/forward/prices/2026-10-30
"""

from __future__ import annotations

import argparse
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from smart_beta.data.sources.edgar_fields import _git_head, _latest, _sha256
from smart_beta.portfolio import composite as comp
from smart_beta.portfolio import construct, costs

SPEC = "portfolio spec v1.1 (campaigns/1.md §6)"
CARDS = "v1.1"               # portfolio/specs.py: the ten classic factors as cards; the manifest records SPEC
FILL = 0.5
MIN_UNIVERSE = 1500          # 2016 had ~1,960, 2026 ~2,550
MAX_RET_MISSING = 0.005


def _git(*args: str) -> str:
    r = subprocess.run(["git", *args], capture_output=True, text=True, cwd=Path(__file__).resolve().parent)
    return r.stdout.strip() if r.returncode == 0 else ""


def previous(ledger: Path, asof: pd.Timestamp) -> tuple[pd.Timestamp | None, pd.DataFrame | None]:
    """Latest ledger month before ``asof`` and its target weights."""
    months = sorted(pd.Timestamp(p.name) for p in ledger.glob("????-??-??") if (p / "weights.csv").exists())
    prior = [d for d in months if d < asof]
    if not prior:
        return None, None
    d = prior[-1]
    return d, pd.read_csv(ledger / d.strftime("%Y-%m-%d") / "weights.csv")


def form(month: pd.DataFrame, held: set) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    """(target weights, composite score, benchmark) for one formation month of the monthly layer."""
    r = comp.spec_ranks(month, CARDS)
    score = comp.composite(r, fill=FILL).droplevel(0)
    bench = construct.benchmark(month)
    mcap = month.set_index("key")["company_mcap"]
    keys = bench["key"]
    w = construct.holdings_month(score.reindex(keys), mcap.reindex(keys), held)
    return w, score, bench


def month_return(w: pd.Series, ret: pd.Series) -> tuple[float, pd.Series, int]:
    """Weighted return of ``w`` with missing returns as cash (0); also the per-key returns used."""
    r = ret.reindex(w.index)
    n_missing = int(r.isna().sum())
    r = r.fillna(0.0)
    return float((w * r).sum() / w.sum()), r, n_missing


def run(m: pd.DataFrame, asof: pd.Timestamp, ledger: Path, tickers: dict[str, str], manifest_extra: dict) -> dict:
    out = ledger / asof.strftime("%Y-%m-%d")
    if out.exists():
        raise SystemExit(f"{out} exists: the ledger is append-only")
    month = m[m["date"] == asof]
    if month.empty:
        raise SystemExit(f"no monthly-layer rows at {asof.date()}")
    u = month[month["universe"]]
    if len(u) < MIN_UNIVERSE or u["ret"].isna().mean() > MAX_RET_MISSING:
        raise SystemExit(f"{asof.date()}: {len(u)} universe names, {u['ret'].isna().mean():.2%} without a return; refetch after the close")
    prev_d, prev_w = previous(ledger, asof)
    held = set(prev_w["key"]) if prev_w is not None else set()
    w, score, bench = form(month, held)
    idx = month.set_index("key")
    ret = idx["ret"]

    # drift last month's targets through this month's returns, then trade to the new targets
    realized, missing = None, []
    if prev_w is not None:
        pw = prev_w.set_index("key")["w"]
        gross, r, n_missing = month_return(pw, ret)
        drift = pw * (1 + r)
        drift = drift / drift.sum()
        pb = pd.read_csv(ledger / prev_d.strftime("%Y-%m-%d") / "bench_weights.csv").set_index("key")["w"]
        bench_ret, _, nb_missing = month_return(pb, ret)
        for role, s in (("held", pw), ("bench", pb)):
            gone = s.index[ret.reindex(s.index).isna()]
            missing += [{"key": k, "ticker": tickers.get(k), "role": role, "prev_w": float(s[k])} for k in gone]
        ptr = pd.read_csv(ledger / prev_d.strftime("%Y-%m-%d") / "trades.csv")
        cost = float(ptr["cost"].sum())
        realized = {"formation": prev_d.strftime("%Y-%m-%d"), "holding_month": str(asof.to_period("M")),
                    "gross": gross, "cost": cost, "net": gross - cost, "bench": bench_ret,
                    "active": gross - cost - bench_ret, "n_held": len(pw), "n_missing": n_missing,
                    "n_bench_missing": nb_missing, "written_by": asof.strftime("%Y-%m-%d")}
    else:
        drift = pd.Series(dtype=float)
    trade = w.sub(drift, fill_value=0.0)
    rate = costs.one_way(idx["dv63"].reindex(trade.index).to_numpy())
    trades = pd.DataFrame({"key": trade.index, "ticker": [tickers.get(k) for k in trade.index],
                           "from_w": drift.reindex(trade.index).fillna(0.0).to_numpy(),
                           "to_w": w.reindex(trade.index).fillna(0.0).to_numpy(), "trade": trade.to_numpy(),
                           "cost_rate": rate, "cost": np.abs(trade.to_numpy()) * rate})
    trades = trades[trades["trade"].abs() > 1e-12].sort_values("trade")

    def table(wts: pd.Series) -> pd.DataFrame:
        k = wts.index
        return pd.DataFrame({"key": k, "ticker": [tickers.get(x) for x in k], "cik": idx["cik"].reindex(k).to_numpy(),
                             "w": wts.to_numpy(), "score": score.reindex(k).to_numpy(),
                             "company_mcap": idx["company_mcap"].reindex(k).to_numpy(),
                             "dv63": idx["dv63"].reindex(k).to_numpy(),
                             "is_financial": idx["is_financial"].reindex(k).to_numpy()}).sort_values("w", ascending=False)

    out.mkdir(parents=True)
    table(w).to_csv(out / "weights.csv", index=False)
    table(bench.set_index("key")["w"]).to_csv(out / "bench_weights.csv", index=False)
    trades.to_csv(out / "trades.csv", index=False)
    if missing:
        pd.DataFrame(missing).to_csv(out / "missing.csv", index=False)
    man = {"asof": asof.strftime("%Y-%m-%d"), "spec": SPEC, "fill_missing": FILL,
           "built_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "git_head": _git_head(),
           "git_tag": _git("describe", "--tags", "--exact-match") or None, "previous": prev_d.strftime("%Y-%m-%d") if prev_d else None,
           "names": len(w), "bench_names": len(bench), "turnover_one_way": float(trade.abs().sum() / 2),
           "cost": float(trades["cost"].sum()), **manifest_extra}
    (out / "manifest.json").write_text(json.dumps(man, indent=1, default=str))
    if realized is not None:
        rf = ledger / "realized.csv"
        old = pd.read_csv(rf) if rf.exists() else pd.DataFrame()
        if not old.empty and (old["formation"] == realized["formation"]).any():
            raise SystemExit(f"realized row for {realized['formation']} already exists")
        pd.concat([old, pd.DataFrame([realized])]).to_csv(rf, index=False)
    return {"manifest": man, "realized": realized}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for a in ("monthly", "assignment", "asof", "ledger"):
        ap.add_argument(f"--{a}", required=True)
    ap.add_argument("--prices", required=True, help="the month's Tiingo fetch dir (its manifest.jsonl is hashed)")
    ap.add_argument("--allow-dirty", action="store_true", help="dry runs only")
    a = ap.parse_args(argv)
    if not a.allow_dirty:
        if _git("status", "--porcelain", "--untracked-files=no"):
            raise SystemExit("working tree has uncommitted changes; commit first (rule 7) or --allow-dirty for a dry run")
        if not _git("describe", "--tags", "--exact-match"):
            raise SystemExit("HEAD has no tag; tag the commit (rule 7) or --allow-dirty for a dry run")
    m = pd.read_parquet(a.monthly)
    asg = pd.read_parquet(_latest(a.assignment), columns=["security_key", "ticker"])
    mdir = Path(a.monthly).parent
    extra = {"monthly": a.monthly, "monthly_sha256": _sha256(a.monthly),
             "monthly_manifest_sha256": _sha256(mdir / "manifest.json") if (mdir / "manifest.json").exists() else None}
    pm = Path(a.prices) / "manifest.jsonl"
    recs = [json.loads(x) for x in pm.open()]
    extra |= {"prices": a.prices, "prices_manifest_sha256": _sha256(pm),
              "prices_not_200": sorted({r["ticker"] for r in recs if r["http_status"] != 200})}
    res = run(m, pd.Timestamp(a.asof), Path(a.ledger), dict(zip(asg["security_key"], asg["ticker"])), extra)
    print(json.dumps(res, indent=1, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
