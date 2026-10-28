"""EDGAR companyfacts + submissions: fetch (online, run on a machine that can reach SEC) and
archive.  Building the point-in-time field table from the archive is in ``edgar_fields.py``.

Fetch is resumable and append-only: every response body is stored gzipped under
``<out>/raw/{companyfacts,submissions}/CIK##########.json.gz`` (submissions history pages,
``filings.files``, under ``raw/submissions/files/<name>.gz``) and one line per request is
appended to ``<out>/manifest.jsonl`` (status, bytes, sha256, elapsed, fetched_utc).  A CIK whose
file exists with a 200 line in the manifest is skipped, so an interrupted run just continues.

SEC fair-access policy: a User-Agent with a contact is mandatory and the rate limit is 10
requests/second.  The contact is read from the environment variable ``SEC_CONTACT`` and never
written to disk or into the manifest.

Usage (from main/, on the Mac):

    SEC_CONTACT="name email" .venv/bin/python -m smart_beta.data.sources.edgar_companyfacts fetch \
        --identity ../data_store/discovery_dataset_v1/derived/edgar-*/identity_map.parquet \
        --out ../data_store/edgar_fundamentals [--limit 20] [--statuses MAPPED]

    # an explicit CIK list (JSON array), e.g. from smart_beta.data.identity candidates
    SEC_CONTACT=... .venv/bin/python -m smart_beta.data.sources.edgar_companyfacts fetch \
        --ciks ciks.json --kinds submissions --out ../data_store/edgar_fundamentals --no-tickers

    # older filing pages advertised by every stored submissions file
    SEC_CONTACT=... .venv/bin/python -m smart_beta.data.sources.edgar_companyfacts pages --out ../data_store/edgar_fundamentals

    .venv/bin/python -m smart_beta.data.sources.edgar_companyfacts status --out ../data_store/edgar_fundamentals
"""

from __future__ import annotations

import argparse
import glob
import gzip
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

UA_PREFIX = "SmartBeta-Fundamentals"
BASE = "https://data.sec.gov"
TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
MIN_INTERVAL_S = 0.11          # < 10 requests / second
KINDS = ("companyfacts", "submissions")


def _raw_path(out: Path, kind: str, cik: int) -> Path:
    return out / "raw" / kind / f"CIK{cik:010d}.json.gz"


def _url(kind: str, cik: int) -> str:
    return f"{BASE}/api/xbrl/companyfacts/CIK{cik:010d}.json" if kind == "companyfacts" else f"{BASE}/submissions/CIK{cik:010d}.json"


def _get(url: str, ua: str, timeout: int = 120) -> tuple[int, bytes]:
    req = urllib.request.Request(url, headers={"User-Agent": ua, "Accept-Encoding": "identity", "Host": url.split("/")[2]})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except urllib.error.URLError as e:
        return -1, str(e).encode()


def load_done(out: Path) -> dict[tuple[str, int], int]:
    """(kind, cik) -> last http status recorded in the manifest."""
    done: dict[tuple[str, int], int] = {}
    mf = out / "manifest.jsonl"
    if mf.exists():
        with mf.open() as f:
            for line in f:
                try:
                    r = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if "cik" in r:
                    done[(r["kind"], int(r["cik"]))] = int(r["http_status"])
    return done


def ciks_from_identity(identity_glob: str, statuses: tuple[str, ...]) -> list[int]:
    import pandas as pd

    files = sorted(glob.glob(identity_glob))
    if not files:
        raise FileNotFoundError(identity_glob)
    df = pd.read_parquet(files[-1])
    sel = df[df["status"].isin(statuses)]
    return sorted({int(c) for c in sel["cik"].dropna()})


def fetch(out: Path, ciks: list[int], contact: str, *, kinds=KINDS, limit: int | None = None, tickers: bool = True) -> int:
    ua = f"{UA_PREFIX} {contact}"
    out.mkdir(parents=True, exist_ok=True)
    for k in kinds:
        (out / "raw" / k).mkdir(parents=True, exist_ok=True)
    done = load_done(out)
    todo = [(k, c) for c in ciks for k in kinds if not (done.get((k, c)) == 200 and _raw_path(out, k, c).exists())]
    if limit is not None:
        todo = todo[:limit]
    print(f"{len(ciks)} CIKs, {len(todo)} requests to do ({len(done)} already recorded)", flush=True)
    mf = (out / "manifest.jsonl").open("a")
    bad = 0
    last = 0.0
    for i, (kind, cik) in enumerate(todo, 1):
        wait = MIN_INTERVAL_S - (time.time() - last)
        if wait > 0:
            time.sleep(wait)
        t0 = time.time()
        status, body = _get(_url(kind, cik), ua)
        last = time.time()
        if status == 200:
            with gzip.open(_raw_path(out, kind, cik), "wb") as f:
                f.write(body)
        else:
            bad += 1
        rec = {"kind": kind, "cik": cik, "http_status": status, "bytes": len(body),
               "sha256": hashlib.sha256(body).hexdigest(), "elapsed_s": round(last - t0, 2),
               "fetched_utc": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        mf.write(json.dumps(rec) + "\n")
        mf.flush()
        if i % 50 == 0 or status != 200:
            print(f"[{i}/{len(todo)}] {kind} CIK{cik:010d} {status} {len(body)} B", flush=True)
        if status == 429 or status == 403:
            print("rate-limited / forbidden by SEC; sleeping 60 s", flush=True)
            time.sleep(60)
    if tickers:
        status, body = _get(TICKERS_URL, ua)
        if status == 200:
            (out / "raw" / "company_tickers.json").write_bytes(body)
        mf.write(json.dumps({"kind": "company_tickers", "http_status": status, "bytes": len(body),
                             "sha256": hashlib.sha256(body).hexdigest(),
                             "fetched_utc": datetime.now(timezone.utc).isoformat(timespec="seconds")}) + "\n")
    mf.close()
    print(f"done: {len(todo)} requests, {bad} not 200")
    return 0 if bad == 0 else 1


def fetch_pages(out: Path, contact: str) -> int:
    """Fetch the ``filings.files`` history pages of every stored submissions file (skip existing)."""
    ua = f"{UA_PREFIX} {contact}"
    pdir = out / "raw" / "submissions" / "files"
    pdir.mkdir(parents=True, exist_ok=True)
    names = []
    for p in sorted((out / "raw" / "submissions").glob("CIK*.json.gz")):
        with gzip.open(p, "rt") as f:
            names += [e["name"] for e in json.load(f).get("filings", {}).get("files", []) if e.get("name")]
    todo = [n for n in sorted(set(names)) if not (pdir / f"{n}.gz").exists()]
    print(f"{len(set(names))} pages advertised, {len(todo)} to fetch", flush=True)
    bad, last = 0, 0.0
    with (out / "manifest.jsonl").open("a") as mf:
        for i, name in enumerate(todo, 1):
            wait = MIN_INTERVAL_S - (time.time() - last)
            if wait > 0:
                time.sleep(wait)
            t0 = time.time()
            status, body = _get(f"{BASE}/submissions/{name}", ua)
            last = time.time()
            if status == 200:
                with gzip.open(pdir / f"{name}.gz", "wb") as f:
                    f.write(body)
            else:
                bad += 1
            mf.write(json.dumps({"kind": "submissions_page", "name": name, "http_status": status, "bytes": len(body),
                                 "sha256": hashlib.sha256(body).hexdigest(), "elapsed_s": round(last - t0, 2),
                                 "fetched_utc": datetime.now(timezone.utc).isoformat(timespec="seconds")}) + "\n")
            mf.flush()
            if i % 100 == 0 or status != 200:
                print(f"[{i}/{len(todo)}] {name} {status}", flush=True)
            if status in (403, 429):
                print("rate-limited / forbidden by SEC; sleeping 60 s", flush=True)
                time.sleep(60)
    print(f"done: {len(todo)} pages, {bad} not 200")
    return 0 if bad == 0 else 1


def status(out: Path) -> None:
    done = load_done(out)
    for k in KINDS:
        ok = sum(1 for (kind, _), s in done.items() if kind == k and s == 200)
        nok = sum(1 for (kind, _), s in done.items() if kind == k and s != 200)
        size = sum(p.stat().st_size for p in (out / "raw" / k).glob("*.json.gz")) / 1e6 if (out / "raw" / k).exists() else 0
        print(f"{k:13s} ok {ok:5d}  not-200 {nok:4d}  {size:8.1f} MB on disk")
    print("company_tickers.json:", "present" if (out / "raw" / "company_tickers.json").exists() else "absent")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch")
    src = f.add_mutually_exclusive_group(required=True)
    src.add_argument("--identity", help="glob of identity_map.parquet")
    src.add_argument("--ciks", help="JSON file with a list of CIKs")
    f.add_argument("--kinds", default=",".join(KINDS), help="comma-separated subset of companyfacts,submissions")
    f.add_argument("--out", required=True)
    f.add_argument("--statuses", default="MAPPED", help="comma-separated identity statuses to include")
    f.add_argument("--limit", type=int, default=None, help="max requests this run (smoke test)")
    f.add_argument("--no-tickers", action="store_true")
    s = sub.add_parser("status")
    s.add_argument("--out", required=True)
    pg = sub.add_parser("pages")
    pg.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    out = Path(a.out)
    if a.cmd == "status":
        status(out)
        return 0
    contact = os.environ.get("SEC_CONTACT", "").strip()
    if not contact:
        print("SEC_CONTACT is not set; refusing (SEC fair-access policy needs a contact in the User-Agent).", file=sys.stderr)
        return 2
    if a.cmd == "pages":
        return fetch_pages(out, contact)
    ciks = (sorted({int(c) for c in json.loads(Path(a.ciks).read_text())}) if a.ciks
            else ciks_from_identity(a.identity, tuple(x.strip() for x in a.statuses.split(","))))
    kinds = tuple(k.strip() for k in a.kinds.split(",") if k.strip())
    if not set(kinds) <= set(KINDS):
        print(f"unknown kinds {kinds}", file=sys.stderr)
        return 2
    return fetch(out, ciks, contact, kinds=kinds, limit=a.limit, tickers=not a.no_tickers)


if __name__ == "__main__":
    raise SystemExit(main())
