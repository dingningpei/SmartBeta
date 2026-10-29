"""v2 identity map: every Tiingo security key -> SEC CIK over its listed interval.

Replaces the v1.3 map (``discovery_dataset_v1/derived/edgar-*/identity_map.parquet``, 1,921 keys)
for all 10,353 interval-assigned keys (user decision 2026-10-27, CLAUDE.md §5 step 5).  The
method is the v1.3 one (legacy ``dataset_v1/edgar_identity.py``), slimmed down:

* **Ticker route.**  The key's ticker in the current ``company_tickers.json``.
* **Name route.**  The key's issuer names (Tiingo fundamentals meta by ticker, plus the v1.3
  ``tiingo_names.json`` by key for ended keys) normalized and
  looked up in ``cik-lookup-data.txt`` (current and former names, at most 5 CIKs per name); a
  candidate survives only if its current or former name matches over the key's interval.
  Unlike v1.3, the name route is also tried when the ticker route verifies nothing (a ticker
  reused by another company).
* **Verification.**  A candidate is verified when it filed a periodic report inside the key's
  interval (submissions ``recent`` plus the ``filings.files`` history pages).  10-K/10-Q ->
  ``MAPPED``; only 20-F/40-F -> ``FOREIGN_FILER``; several verified CIKs -> ``AMBIGUOUS``;
  candidates without periodic filings in the interval -> ``NO_FILINGS_IN_INTERVAL``; none ->
  ``NO_CANDIDATE``.

Common-stock eligibility (``eligibility.py``) builds on ``MAPPED``: a key is common stock when its
CIK files 10-K/10-Q and it has a share count (market cap) in the fields table; SIC 6770 (blank
check / SPAC, current SIC only) is excluded.

Usage (from main/):

    # 1. candidate CIKs to fetch (submissions; then `edgar_companyfacts pages`)
    .venv/bin/python -m smart_beta.data.identity candidates \\
        --assignment '../data_store/discovery_dataset_v1/derived/identity/i-*/identity_assignment.parquet' \\
        --tickers ../data_store/edgar_fundamentals/raw/company_tickers.json \\
        --lookup ../data_store/discovery_dataset_v1/raw/edgar-f0d0ee1b*/cik-lookup-data.txt \\
        --names ../data_store/reference_tiingo_meta_2026-10-21/raw/meta_all.json \\
        --key-names '../data_store/discovery_dataset_v1/raw/edgar-f0d0ee1b*/tiingo_names.json' \\
        --out ../data_store/edgar_fundamentals/derived/identity_v2
    # 2. resolve
    .venv/bin/python -m smart_beta.data.identity resolve [same inputs] \\
        --submissions ../data_store/edgar_fundamentals/raw/submissions \\
        --out ../data_store/edgar_fundamentals/derived/identity_v2
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from smart_beta.data.sources.edgar_fields import _git_head, _latest, _sha256

DOMESTIC_FORMS = frozenset({"10-K", "10-K/A", "10-Q", "10-Q/A", "10-KT", "10-KT/A", "10-QT", "10-QT/A"})
FOREIGN_FORMS = frozenset({"20-F", "20-F/A", "40-F", "40-F/A"})
MAX_NAME_CANDIDATES = 5
SPAC_SIC = 6770
STATUSES = ("MAPPED", "FOREIGN_FILER", "AMBIGUOUS", "NO_FILINGS_IN_INTERVAL", "NO_CANDIDATE")
IDENTITY_COLUMNS = ["security_key", "ticker", "cik", "status", "route", "interval_start", "interval_end",
                    "n_verified", "entity_name", "sic", "is_spac"]

# --------------------------------------------------------------------------- names

_SUFFIX = frozenset({"inc", "incorporated", "corp", "corporation", "co", "company", "ltd", "limited", "llc",
                     "lp", "plc", "sa", "nv", "ag", "se", "the"})


def norm(name: str | None) -> str:
    """Issuer-name key: lower case, punctuation and trailing legal-form words dropped (the v1.3 rule)."""
    s = (name or "").lower().replace("&", " and ")
    s = re.sub(r"[/\\][a-z]{2,3}[/\\]?\s*$", "", s.strip())        # EDGAR state tags such as /DE/
    t = re.sub(r"[^a-z0-9 ]", " ", s).split()
    if t and t[0] == "the":
        t = t[1:]
    while t and t[-1] in _SUFFIX:
        t = t[:-1]
    if t[-2:] == ["l", "p"]:
        t = t[:-2]
    return " ".join(t)


def _sym(ticker: str | None) -> str:
    return str(ticker or "").upper().replace(".", "-").strip()


def load_keys(assignment: pd.DataFrame) -> pd.DataFrame:
    """Interval-assigned keys with ticker and listed interval."""
    a = assignment[assignment["state"] == "INTERVAL_ASSIGNED"]
    return pd.DataFrame({"security_key": a["security_key"].astype(str), "ticker": a["ticker"].map(_sym),
                         "interval_start": pd.to_datetime(a["listed_start"].astype(str)),
                         "interval_end": pd.to_datetime(a["listed_end"].astype(str))}).reset_index(drop=True)


def ticker_map(path: str | Path) -> dict[str, tuple[int, ...]]:
    out: dict[str, set[int]] = {}
    for r in json.loads(Path(path).read_text()).values():
        out.setdefault(_sym(r["ticker"]), set()).add(int(r["cik_str"]))
    return {k: tuple(sorted(v)) for k, v in out.items()}


def cik_lookup(path: str | Path) -> dict[str, tuple[int, ...]]:
    """``cik-lookup-data.txt`` (``NAME:CIK:`` per line, current and former names) -> norm name -> CIKs."""
    out: dict[str, set[int]] = {}
    with open(path, encoding="latin-1") as f:
        for line in f:
            parts = line.rstrip("\n").rsplit(":", 2)
            if len(parts) < 3 or not parts[1].strip().isdigit():
                continue
            k = norm(parts[0])
            if k:
                out.setdefault(k, set()).add(int(parts[1]))
    return {k: tuple(sorted(v)) for k, v in out.items()}


def tiingo_names(path: str | Path) -> dict[str, tuple[str, ...]]:
    """Tiingo fundamentals ``meta`` list -> ticker -> issuer names (several when a symbol was reused)."""
    out: dict[str, set[str]] = {}
    for r in json.loads(Path(path).read_text()):
        if r.get("ticker") and r.get("name"):
            out.setdefault(_sym(r["ticker"]), set()).add(str(r["name"]))
    return {k: tuple(sorted(v)) for k, v in out.items()}


def key_names(path: str | Path | None) -> dict[str, tuple[str, ...]]:
    """v1.3 ``tiingo_names.json``: security_key -> issuer names (ended keys)."""
    if not path:
        return {}
    return {k: tuple(v) if isinstance(v, list) else (str(v),) for k, v in json.loads(Path(path).read_text()).items()}


def merge_names(keys: pd.DataFrame, by_ticker: dict, by_key: dict) -> dict[str, tuple[str, ...]]:
    """security_key -> all issuer names from both sources."""
    return {k.security_key: tuple(sorted(set(by_ticker.get(k.ticker, ())) | set(by_key.get(k.security_key, ()))))
            for k in keys.itertuples(index=False)}


def name_candidates(names: tuple[str, ...], lookup: dict[str, tuple[int, ...]]) -> tuple[int, ...]:
    found: set[int] = set()
    for n in names:
        hits = lookup.get(norm(n), ())
        if len(hits) <= MAX_NAME_CANDIDATES:
            found.update(hits)
    return tuple(sorted(found))


def candidates(keys: pd.DataFrame, tickers: dict, lookup: dict, names: dict) -> pd.DataFrame:
    """(security_key, route, cik) for every candidate of every key; both routes listed.

    ``names``: security_key -> issuer names (``merge_names``).
    """
    rows = []
    for k in keys.itertuples(index=False):
        rows += [(k.security_key, "TICKER", c) for c in tickers.get(k.ticker, ())]
        rows += [(k.security_key, "NAME", c) for c in name_candidates(names.get(k.security_key, ()), lookup)]
    return pd.DataFrame(rows, columns=["security_key", "route", "cik"]).drop_duplicates()


# --------------------------------------------------------------------------- submissions


def _rows(block: dict) -> list[tuple[str, str]]:
    return list(zip(block.get("form", []), block.get("filingDate", [])))


def load_submission(sub_dir: str | Path, cik: int) -> dict | None:
    """name, former names, current SIC and (form, filingDate) rows incl. history pages."""
    p = Path(sub_dir) / f"CIK{cik:010d}.json.gz"
    if not p.exists():
        return None
    with gzip.open(p, "rt") as f:
        d = json.load(f)
    filings = _rows(d.get("filings", {}).get("recent", {}))
    for e in d.get("filings", {}).get("files", []):
        pp = Path(sub_dir) / "files" / f"{e.get('name')}.gz"
        if pp.exists():
            with gzip.open(pp, "rt") as f:
                filings += _rows(json.load(f))
    sic = pd.to_numeric(d.get("sic"), errors="coerce")
    return {"name": d.get("name"), "sic": None if pd.isna(sic) else int(sic),
            "former": [(x.get("name"), x.get("from"), x.get("to")) for x in d.get("formerNames", []) or []],
            "filings": pd.DataFrame(filings, columns=["form", "date"]).assign(date=lambda x: pd.to_datetime(x["date"]))}


def _overlap(a0, a1, b0, b1) -> bool:
    return (a0 is None or b1 is None or a0 <= b1) and (b0 is None or a1 is None or b0 <= a1)


def name_matches(names: tuple[str, ...], start: pd.Timestamp, end: pd.Timestamp, sub: dict) -> bool:
    """A key name equals the CIK's current name (valid from its latest former-name end) or a former
    name whose [from, to] overlaps the key's interval."""
    targets = {norm(n) for n in names} - {""}
    ends = [pd.Timestamp(t[:10]) for _, _, t in sub["former"] if t]
    if norm(sub["name"]) in targets and _overlap(max(ends) if ends else None, None, start, end):
        return True
    return any(norm(n) in targets and _overlap(pd.Timestamp(f[:10]) if f else None, pd.Timestamp(t[:10]) if t else None,
                                                start, end) for n, f, t in sub["former"])


def _periodic(sub: dict, start: pd.Timestamp, end: pd.Timestamp) -> tuple[bool, bool]:
    f = sub["filings"]
    f = f[(f["date"] >= start) & (f["date"] <= end)]
    return bool(f["form"].isin(DOMESTIC_FORMS).any()), bool(f["form"].isin(FOREIGN_FORMS).any())


def resolve(keys: pd.DataFrame, cands: pd.DataFrame, subs: dict[int, dict], names: dict) -> pd.DataFrame:
    by_key = {k: g for k, g in cands.groupby("security_key")}
    out = []
    for k in keys.itertuples(index=False):
        g = by_key.get(k.security_key)
        status, route, cik, nver, any_cand = "NO_CANDIDATE", None, None, 0, False
        for rt in ("TICKER", "NAME"):
            cs = [] if g is None else list(g.loc[g["route"] == rt, "cik"])
            if rt == "NAME":
                cs = [c for c in cs if subs.get(c) and name_matches(names.get(k.security_key, ()), k.interval_start,
                                                                     k.interval_end, subs[c])]
            cs = [c for c in cs if subs.get(c)]
            if not cs:
                continue
            any_cand = True
            flags = {c: _periodic(subs[c], k.interval_start, k.interval_end) for c in cs}
            ver = [c for c, (dom, frn) in flags.items() if dom or frn]
            if not ver:
                continue
            route, nver = rt, len(ver)
            if len(ver) > 1:
                status = "AMBIGUOUS"
            else:
                cik = ver[0]
                status = "MAPPED" if flags[cik][0] else "FOREIGN_FILER"
            break
        if status == "NO_CANDIDATE" and any_cand:
            status = "NO_FILINGS_IN_INTERVAL"
        s = subs.get(cik) if cik else None
        out.append((k.security_key, k.ticker, cik, status, route, k.interval_start.date(), k.interval_end.date(), nver,
                    s["name"] if s else None, s["sic"] if s else None, bool(s and s["sic"] == SPAC_SIC)))
    df = pd.DataFrame(out, columns=IDENTITY_COLUMNS)
    return df.astype({"cik": "Int64", "sic": "Int64", "n_verified": "int64"})


# --------------------------------------------------------------------------- run


def _inputs(a) -> tuple[pd.DataFrame, dict, dict, dict, dict]:
    asg_path = _latest(a.assignment)
    keys = load_keys(pd.read_parquet(asg_path))
    paths = {"assignment": asg_path, "tickers": a.tickers, "lookup": _latest(a.lookup), "names": a.names}
    if a.key_names:
        paths["key_names"] = _latest(a.key_names)
    names = merge_names(keys, tiingo_names(a.names), key_names(paths.get("key_names")))
    return keys, ticker_map(a.tickers), cik_lookup(paths["lookup"]), names, paths


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("candidates", "resolve"):
        p = sub.add_parser(name)
        p.add_argument("--assignment", required=True, help="glob of identity_assignment.parquet")
        p.add_argument("--tickers", required=True, help="company_tickers.json")
        p.add_argument("--lookup", required=True, help="glob of cik-lookup-data.txt")
        p.add_argument("--names", required=True, help="Tiingo fundamentals meta_all.json")
        p.add_argument("--key-names", default=None, help="glob of v1.3 tiingo_names.json (key -> names)")
        p.add_argument("--out", required=True)
        if name == "resolve":
            p.add_argument("--submissions", required=True, help="raw submissions dir (with files/ pages)")
    a = ap.parse_args(argv)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    keys, tick, lookup, names, paths = _inputs(a)
    cands = candidates(keys, tick, lookup, names)
    if a.cmd == "candidates":
        cands.to_parquet(out / "candidates.parquet", index=False)
        ciks = sorted(int(c) for c in cands["cik"].unique())
        (out / "candidate_ciks.json").write_text(json.dumps(ciks))
        print(f"{len(keys)} keys, {cands['security_key'].nunique()} with candidates, {len(ciks)} CIKs")
        return 0
    subs = {int(c): load_submission(a.submissions, int(c)) for c in cands["cik"].unique()}
    idm = resolve(keys, cands, subs, names)
    idm.to_parquet(out / "identity_map.parquet", index=False)
    man = {"built_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "git_head": _git_head(),
           "inputs": {k: str(v) for k, v in paths.items()} | {"submissions": a.submissions},
           "inputs_sha256": {k: _sha256(v) for k, v in paths.items()},
           "missing_submissions": sum(v is None for v in subs.values()),
           "counts": {"keys": len(idm), **idm["status"].value_counts().to_dict(),
                      "routes": idm["route"].value_counts().to_dict(), "spac_mapped": int((idm["status"].eq("MAPPED") & idm["is_spac"]).sum())},
           "sha256": {"identity_map": _sha256(out / "identity_map.parquet")}}
    (out / "manifest.json").write_text(json.dumps(man, indent=1, default=str))
    print(json.dumps(man["counts"], indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
