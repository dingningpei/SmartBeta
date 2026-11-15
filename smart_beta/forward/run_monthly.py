"""Forward layer, one formation month (PLAN_V2 §2, phase 3): target, orders, holdings, realized returns.

Spec: portfolio spec v3 (``docs/campaigns/3.md`` §8, DECISIONS D22, ``portfolio/specs.py``) through the
backtest's own functions: ``composite.spec_ranks`` -> ``composite.composite(fill=0.5)`` ->
``construct.stratified_targets`` (buffer seeded with last month's satellite names, read from the ledger's
``targets.csv``; none in the first month) -> ``execute.whole_shares`` from last month's drifted holdings.

The ledger is account-free.  Execution uses the fixed nominal account and one-dollar lot of
``specs.PORTFOLIO``; ``weights.csv`` is what is held after trading (it can sum to slightly less than 1,
the rest is cash), ``targets.csv`` the target, ``trades.csv`` the orders that pass the no-trade band.
``--account`` with ``--orders-out`` also writes a dollar order list for a real account; that file must
be outside the repository and the amount is never written to the ledger.  The list starts from the
ledger's drifted holdings, so it fits an account that has followed the ledger; ``--from-cash`` orders the
whole target instead (the first real month).  Tickers are the data vendor's (``BRK-B``); the broker's
symbol format is not checked.

Checks before anything is written: the formation month has at least ``MIN_UNIVERSE`` universe names
and at most ``MAX_RET_MISSING`` of them lack a return (a fetch before the close leaves holes); the
target is inside ``specs.MONTH_BANDS`` (ex-ante active beta, worst SIC-division and size-bucket active
weight, largest single-name active weight, names) unless ``--accept-checks``; last month's ledger entry
was written by the same spec; the commit is tagged and the tree clean (rule 7) unless ``--allow-dirty``.

Usage (from main/; the tree must be clean unless ``--allow-dirty``, which only a dry run uses)::

    .venv/bin/python -m smart_beta.forward.run_monthly --monthly ../data_store/forward/monthly/<asof>/monthly.parquet \\
        --assignment '../data_store/discovery_dataset_v1/derived/identity/i-*/identity_assignment.parquet' \\
        --entities ../data_store/forward/derived/<asof>/fields/entities.parquet \\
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
from smart_beta.portfolio import construct, costs, execute
from smart_beta.portfolio.backtest import sic_division

from smart_beta.portfolio.specs import MONTH_BANDS, PORTFOLIO

SPEC, CARDS, K, FILL, N = PORTFOLIO["name"], PORTFOLIO["cards"], PORTFOLIO["k"], PORTFOLIO["fill"], PORTFOLIO["n"]
BAND, LOT, NOMINAL = PORTFOLIO["band"], PORTFOLIO["lot_dollars"], PORTFOLIO["nominal_account"]
ORDER_TICKER = {"BRK-A": "BRK-B"}       # the benchmark key of some months is a share class nobody orders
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


def form(month: pd.DataFrame, sector_of_cik: pd.Series, division_of_cik: pd.Series, held: set) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    """(target weights, composite score, benchmark) for one formation month of the monthly layer; ``held``
    is last month's satellite names (the buffer)."""
    r = comp.spec_ranks(month, CARDS)
    score = comp.composite(r, fill=FILL)
    bench = construct.benchmark(month)
    w = construct.stratified_targets(month, score, sector_of_cik, division_of_cik, K, N, held)[month["date"].iloc[0]]
    return w, score.droplevel(0), bench


def month_checks(month: pd.DataFrame, w: pd.Series, bench: pd.DataFrame, division_of_cik: pd.Series) -> dict:
    """The per-month items of the target and whether each is inside ``MONTH_BANDS``."""
    x = bench.set_index("key").join(month.set_index("key")[["cik", "rank", "beta252"]])
    x["act"] = w.reindex(x.index).fillna(0.0) - x["w"]
    bucket = pd.cut(x["rank"], [0, 10, 50, 200, 500, 1000], labels=["top10", "11-50", "51-200", "201-500", "501-1000"])
    by_bucket = x.groupby(bucket, observed=True)["act"].sum()
    v = {"active_beta_abs": float(abs((x["act"] * x["beta252"].fillna(1.0)).sum())),
         "division_worst_abs_active": float(x.groupby(x["cik"].map(division_of_cik).fillna("unknown"))["act"].sum().abs().max()),
         "size_bucket_worst_abs_active": float(by_bucket.abs().max()), "names": int((w > 0).sum()),
         "single_name_max_abs_active": float(x["act"].abs().max()), "single_name_max_weight": float(w.max()),
         "active_share": float(x["act"].abs().sum() / 2),
         "size_bucket_active": {k: float(a) for k, a in by_bucket.items()}}
    v["ok"] = bool(v["active_beta_abs"] <= MONTH_BANDS["active_beta_abs"] and v["division_worst_abs_active"] <= MONTH_BANDS["division_worst_abs_active"]
                   and v["size_bucket_worst_abs_active"] <= MONTH_BANDS["size_bucket_worst_abs_active"] and v["names"] >= MONTH_BANDS["names_min"]
                   and v["single_name_max_abs_active"] <= MONTH_BANDS["single_name_max_abs_active"])
    return v


def order_list(new: pd.Series, drift: pd.Series, account: float, tickers: dict[str, str]) -> pd.DataFrame:
    """Dollar orders for a real account of ``account`` dollars: from the drifted holdings to ``new``."""
    idx = new.index.union(drift.index)
    a, b = drift.reindex(idx).fillna(0.0) * account, new.reindex(idx).fillna(0.0) * account
    t = pd.DataFrame({"ticker": [ORDER_TICKER.get(tickers.get(k), tickers.get(k)) for k in idx], "side": np.where(b > a, "buy", "sell"),
                      "dollars": (b - a).abs().round(2), "from_dollars": a.round(2), "to_dollars": b.round(2)}, index=idx)
    return t[t["dollars"] >= LOT].sort_values("dollars", ascending=False).reset_index(drop=True)


def month_return(w: pd.Series, ret: pd.Series) -> tuple[float, pd.Series, int]:
    """Weighted return of ``w`` with missing returns as cash (0); also the per-key returns used."""
    r = ret.reindex(w.index)
    n_missing = int(r.isna().sum())
    r = r.fillna(0.0)
    return float((w * r).sum() / max(w.sum(), 1.0)), r, n_missing          # holdings can sum to under 1: the rest is cash


def run(m: pd.DataFrame, asof: pd.Timestamp, ledger: Path, tickers: dict[str, str], manifest_extra: dict,
        sector_of_cik: pd.Series, division_of_cik: pd.Series, accept_checks: bool = False,
        account: float | None = None, orders_out: Path | None = None, from_cash: bool = False) -> dict:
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
    held = set()
    if prev_d is not None:
        pdir = ledger / prev_d.strftime("%Y-%m-%d")
        if json.loads((pdir / "manifest.json").read_text()).get("spec") != SPEC:
            raise SystemExit(f"{pdir} was written by another spec; start a new ledger for {SPEC}")
        pt = pd.read_csv(pdir / "targets.csv")
        held = set(pt.loc[pt["satellite"], "key"])
    w, score, bench = form(month, sector_of_cik, division_of_cik, held)
    checks = month_checks(month, w, bench, division_of_cik)
    if not checks["ok"] and not accept_checks:
        raise SystemExit(f"{asof.date()}: formed portfolio outside the monthly bands {MONTH_BANDS}: {checks}")
    w = w[w > 0]
    idx = month.set_index("key")
    ret = idx["ret"]

    # drift last month's targets through this month's returns, then trade to the new targets
    realized, missing = None, []
    if prev_w is not None:
        pw = prev_w.set_index("key")["w"]
        gross, r, n_missing = month_return(pw, ret)
        drift = pw * (1 + r)
        drift = drift / (drift.sum() + max(1.0 - pw.sum(), 0.0))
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
    new, traded = execute.whole_shares(w, drift, None, NOMINAL, BAND, LOT)
    trade = new.reindex(traded.index).fillna(0.0) - drift.reindex(traded.index).fillna(0.0)
    rate = costs.one_way(idx["dv63"].reindex(trade.index).to_numpy())
    trades = pd.DataFrame({"key": trade.index, "ticker": [tickers.get(k) for k in trade.index],
                           "from_w": drift.reindex(trade.index).fillna(0.0).to_numpy(),
                           "to_w": new.reindex(trade.index).fillna(0.0).to_numpy(), "trade": trade.to_numpy(),
                           "cost_rate": rate, "cost": np.abs(trade.to_numpy()) * rate}).sort_values("trade")
    checks |= {"held_names": len(new), "held_cash": float(1.0 - new.sum()), "held_off_target": float(new.sub(w, fill_value=0.0).abs().sum() / 2),
               "orders": len(trades)}

    def table(wts: pd.Series) -> pd.DataFrame:
        k = wts.index
        return pd.DataFrame({"key": k, "ticker": [tickers.get(x) for x in k], "cik": idx["cik"].reindex(k).to_numpy(),
                             "w": wts.to_numpy(), "score": score.reindex(k).to_numpy(),
                             "company_mcap": idx["company_mcap"].reindex(k).to_numpy(),
                             "dv63": idx["dv63"].reindex(k).to_numpy(),
                             "is_financial": idx["is_financial"].reindex(k).to_numpy()}).sort_values("w", ascending=False)

    out.mkdir(parents=True)
    table(new).to_csv(out / "weights.csv", index=False)
    table(w).assign(satellite=lambda t: (idx["rank"].reindex(t["key"]) > construct.KEEP_TOP).to_numpy()).to_csv(out / "targets.csv", index=False)
    if account is not None and orders_out is not None:
        start = pd.Series(dtype=float) if from_cash else drift       # an account that did not follow the ledger starts from cash
        real, _ = execute.whole_shares(w, start, None, account, BAND, LOT)
        order_list(real, start, account, tickers).to_csv(orders_out, index=False)
    table(bench.set_index("key")["w"]).to_csv(out / "bench_weights.csv", index=False)
    trades.to_csv(out / "trades.csv", index=False)
    if missing:
        pd.DataFrame(missing).to_csv(out / "missing.csv", index=False)
    man = {"asof": asof.strftime("%Y-%m-%d"), "spec": SPEC, "cards": CARDS, "k": K, "fill_missing": FILL, "n": N, "band": BAND, "lot_dollars": LOT,
           "nominal_account": NOMINAL, "checks": checks,
           "built_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "git_head": _git_head(),
           "git_tag": _git("describe", "--tags", "--exact-match") or None, "previous": prev_d.strftime("%Y-%m-%d") if prev_d else None,
           "names": len(new), "bench_names": len(bench), "turnover_one_way": float(trade.abs().sum() / 2),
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
    ap.add_argument("--entities", required=True, help="entities.parquet of the month's fields build (cik -> sic)")
    ap.add_argument("--allow-dirty", action="store_true", help="dry runs only")
    ap.add_argument("--accept-checks", action="store_true", help="write the month although a monthly band is exceeded")
    ap.add_argument("--account", type=float, help="real account size in dollars, for --orders-out only; never written to the ledger")
    ap.add_argument("--orders-out", help="csv path outside the repository for the dollar order list")
    ap.add_argument("--from-cash", action="store_true", help="the real account holds nothing yet: order the whole target, not the changes from the ledger's holdings")
    a = ap.parse_args(argv)
    if not a.allow_dirty:
        if _git("status", "--porcelain", "--untracked-files=no"):
            raise SystemExit("working tree has uncommitted changes; commit first (rule 7) or --allow-dirty for a dry run")
        if not _git("describe", "--tags", "--exact-match"):
            raise SystemExit("HEAD has no tag; tag the commit (rule 7) or --allow-dirty for a dry run")
    if bool(a.account) != bool(a.orders_out):
        raise SystemExit("--account and --orders-out go together")
    if a.orders_out and Path(a.orders_out).resolve().is_relative_to(Path(__file__).resolve().parents[2]):
        raise SystemExit("--orders-out must be outside the repository")
    m = pd.read_parquet(a.monthly)
    asg = pd.read_parquet(_latest(a.assignment), columns=["security_key", "ticker"])
    mdir = Path(a.monthly).parent
    extra = {"monthly": a.monthly, "monthly_sha256": _sha256(a.monthly),
             "monthly_manifest_sha256": _sha256(mdir / "manifest.json") if (mdir / "manifest.json").exists() else None}
    pm = Path(a.prices) / "manifest.jsonl"
    recs = [json.loads(x) for x in pm.open()]
    extra |= {"prices": a.prices, "prices_manifest_sha256": _sha256(pm),
              "prices_not_200": sorted({r["ticker"] for r in recs if r["http_status"] != 200})}
    sic = pd.read_parquet(a.entities).set_index("cik")["sic"]
    sector, division = construct.sic2(sic), sic_division(sic)
    extra |= {"entities": a.entities, "entities_sha256": _sha256(a.entities)}
    res = run(m, pd.Timestamp(a.asof), Path(a.ledger), dict(zip(asg["security_key"], asg["ticker"])), extra, sector, division, a.accept_checks,
              a.account, Path(a.orders_out) if a.orders_out else None, a.from_cash)
    print(json.dumps(res, indent=1, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
