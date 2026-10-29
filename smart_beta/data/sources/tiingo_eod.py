"""Tiingo EOD daily prices for the forward layer (PLAN_V2 §2): fetch into a new dated raw dir.

Every ticker is refetched over its full history (``--start`` .. ``--end``) rather than appended:
``adjClose`` is adjusted to the fetch date, so rows appended after a split or dividend would be
inconsistent with the stored history.  Each response body is stored as ``<out>/<TICKER>.json.gz``,
byte-for-byte the JSON array the frozen ``discovery_dataset_v1/raw/b-*`` dirs hold, so
``data/monthly.read_daily`` and ``data/eligibility`` read it unchanged.  One line per request goes
to ``<out>/manifest.jsonl``; a ticker with a 200 line and a file is skipped, so a run resumes.

The API key is read from ``TIINGO_API_KEY`` (``source ~/.secrets``), sent in the header only, and
never written to disk or printed.

Tickers: every key in the eligibility table at ``--alive`` (any row that month), mapped to its
ticker by the identity assignment, plus ``--extra`` (e.g. names the ledger holds).

Usage (from main/)::

    source ~/.secrets && .venv/bin/python -m smart_beta.data.sources.tiingo_eod fetch \\
        --eligibility ../data_store/edgar_fundamentals/derived/eligibility_v1_1/eligibility.parquet \\
        --assignment '../data_store/discovery_dataset_v1/derived/identity/i-*/identity_assignment.parquet' \\
        --alive 2026-08-31 --end 2026-10-30 --out ../data_store/forward/prices/2026-10-30
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from smart_beta.data.sources.edgar_fields import _latest

BASE = "https://api.tiingo.com/tiingo/daily"
START = "2015-01-01"
MIN_INTERVAL_S = 0.4          # Tiingo Power: 10,000 requests / hour


def _get(url: str, key: str, timeout: int = 120) -> tuple[int, bytes]:
    req = urllib.request.Request(url, headers={"Authorization": f"Token {key}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except urllib.error.URLError as e:
        return -1, str(e).encode()


def _url(ticker: str, start: str, end: str) -> str:
    q = urllib.parse.urlencode({"startDate": start, "endDate": end, "format": "json"})
    return f"{BASE}/{urllib.parse.quote(ticker.lower())}/prices?{q}"


def tickers(eligibility: str, assignment: str, alive: str, extra: list[str]) -> list[str]:
    import pandas as pd

    e = pd.read_parquet(eligibility, columns=["date", "key"])
    keys = set(e.loc[e["date"] == pd.Timestamp(alive), "key"])
    if not keys:
        raise ValueError(f"no eligibility rows at {alive}")
    asg = pd.read_parquet(_latest(assignment), columns=["security_key", "ticker"])
    t = set(asg.loc[asg["security_key"].isin(keys), "ticker"].dropna())
    return list(dict.fromkeys(extra)) + sorted(t - set(extra))      # extra first, so --limit keeps them


def load_done(out: Path) -> set[str]:
    done = set()
    mf = out / "manifest.jsonl"
    if mf.exists():
        for line in mf.open():
            r = json.loads(line)
            if r.get("http_status") == 200:
                done.add(r["ticker"])
    return {t for t in done if (out / f"{t}.json.gz").exists()}


def fetch(out: Path, names: list[str], key: str, start: str, end: str) -> int:
    out.mkdir(parents=True, exist_ok=True)
    done = load_done(out)
    todo = [t for t in names if t not in done]
    print(f"{len(names)} tickers, {len(todo)} to fetch", flush=True)
    bad, last = 0, 0.0
    with (out / "manifest.jsonl").open("a") as mf:
        for i, t in enumerate(todo, 1):
            wait = MIN_INTERVAL_S - (time.time() - last)
            if wait > 0:
                time.sleep(wait)
            status, body = _get(_url(t, start, end), key)
            last = time.time()
            if status == 200:
                with gzip.open(out / f"{t}.json.gz", "wb") as f:
                    f.write(body)
            else:
                bad += 1
            mf.write(json.dumps({"ticker": t, "http_status": status, "bytes": len(body), "start": start, "end": end,
                                 "sha256": hashlib.sha256(body).hexdigest(),
                                 "fetched_utc": datetime.now(timezone.utc).isoformat(timespec="seconds")}) + "\n")
            mf.flush()
            if i % 200 == 0 or status not in (200, 404):
                print(f"[{i}/{len(todo)}] {t} {status}", flush=True)
            if status in (429, 403):
                print("rate-limited / forbidden by Tiingo; sleeping 300 s", flush=True)
                time.sleep(300)
    print(f"done: {len(todo) - bad} ok, {bad} not 200", flush=True)
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch")
    for a in ("eligibility", "assignment", "alive", "end", "out"):
        f.add_argument(f"--{a}", required=True)
    f.add_argument("--start", default=START)
    f.add_argument("--extra", nargs="*", default=[])
    f.add_argument("--limit", type=int)
    a = ap.parse_args(argv)
    key = os.environ.get("TIINGO_API_KEY")
    if not key:
        raise SystemExit("TIINGO_API_KEY not set (source ~/.secrets)")
    names = tickers(a.eligibility, a.assignment, a.alive, a.extra)
    return fetch(Path(a.out), names[: a.limit] if a.limit else names, key, a.start, a.end)


if __name__ == "__main__":
    raise SystemExit(main())
