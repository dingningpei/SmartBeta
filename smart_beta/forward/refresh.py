"""Monthly data refresh for the forward layer, one command per formation date (campaigns/1.md §7).

Steps, each into ``<root>/.../<asof>/`` (new dated dirs; frozen sources are never written):

1. Tiingo: full-history refetch of every key in the base eligibility table at ``ALIVE`` (2026-08-31)
   (``data/sources/tiingo_eod.py``) -> ``prices/<asof>``;
2. union price dir ``prices_union/<asof>``: symlinks to the refetched files, and to the frozen raw
   dir for tickers not refetched (keys gone before ``--alive``; their history no longer changes);
3. EDGAR: companyfacts + submissions refetch of the frozen CIK set -> ``edgar/<asof>`` (older
   filing pages copied from the frozen archive, then any newly advertised page fetched);
4. identity: the frozen map with its censoring end (the table's latest ``interval_end``, the day it
   was built) moved to ``asof``; every other interval unchanged -> ``derived/<asof>/identity_map.parquet``;
5. fields -> eligibility -> monthly layer with the frozen rules -> ``derived/<asof>/{fields,eligibility,monthly}``.

Then ``forward/run_monthly.py`` forms the month from ``derived/<asof>/monthly/monthly.parquet``.
Secrets (``TIINGO_API_KEY``, ``SEC_CONTACT``) come from the environment (``source ~/.secrets``).

Usage (from main/)::

    source ~/.secrets && .venv/bin/python -m smart_beta.forward.refresh --asof 2026-10-30
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pandas as pd

DS = Path("../data_store")
FROZEN = {
    "eligibility": DS / "edgar_fundamentals/derived/eligibility_v1_1/eligibility.parquet",
    "identity": DS / "edgar_fundamentals/derived/identity_v2/identity_map.parquet",
    "prices": DS / "discovery_dataset_v1/raw/b-c21b48190918f21f",
    "edgar": DS / "edgar_fundamentals",
    "assignment": "../data_store/discovery_dataset_v1/derived/identity/i-*/identity_assignment.parquet",
}
ALIVE = "2026-08-31"          # last month-end of the frozen eligibility table


def _run(*args: str) -> None:
    print("+", " ".join(args), flush=True)
    subprocess.run([sys.executable, "-m", *args], check=True)


def union_prices(new: Path, frozen: Path, out: Path) -> int:
    out.mkdir(parents=True, exist_ok=True)
    for f in frozen.glob("*.json.gz"):
        if not (new / f.name).exists():
            (out / f.name).unlink(missing_ok=True)
            (out / f.name).symlink_to(f.resolve())
    for f in new.glob("*.json.gz"):
        (out / f.name).unlink(missing_ok=True)
        (out / f.name).symlink_to(f.resolve())
    return sum(1 for _ in out.glob("*.json.gz"))


def extend_identity(frozen: Path, asof: str, out: Path) -> int:
    i = pd.read_parquet(frozen)
    end = i["interval_end"].astype(str)
    cens = end == end.max()
    i.loc[cens, "interval_end"] = dt.date.fromisoformat(asof)
    out.parent.mkdir(parents=True, exist_ok=True)
    i.to_parquet(out, index=False)
    return int(cens.sum())


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--asof", required=True, help="formation date = last session fetched")
    ap.add_argument("--root", default=str(DS / "forward"))
    ap.add_argument("--skip-fetch", action="store_true", help="rebuild from already fetched raw dirs")
    a = ap.parse_args(argv)
    root = Path(a.root)
    prices, union = root / "prices" / a.asof, root / "prices_union" / a.asof
    edgar, derived = root / "edgar" / a.asof, root / "derived" / a.asof
    if not a.skip_fetch:
        _run("smart_beta.data.sources.tiingo_eod", "fetch", "--eligibility", str(FROZEN["eligibility"]),
             "--assignment", FROZEN["assignment"], "--alive", ALIVE, "--end", a.asof, "--out", str(prices))
        ciks = sorted(int(p.name[3:13]) for p in (FROZEN["edgar"] / "raw/companyfacts").glob("CIK*.json.gz"))
        (edgar / "raw/submissions").mkdir(parents=True, exist_ok=True)
        (edgar / "ciks.json").write_text(json.dumps(ciks))
        if not (edgar / "raw/submissions/files").exists():
            shutil.copytree(FROZEN["edgar"] / "raw/submissions/files", edgar / "raw/submissions/files")
        _run("smart_beta.data.sources.edgar_companyfacts", "fetch", "--ciks", str(edgar / "ciks.json"), "--out", str(edgar))
        _run("smart_beta.data.sources.edgar_companyfacts", "pages", "--out", str(edgar))
    print("union prices:", union_prices(prices, FROZEN["prices"], union), flush=True)
    print("identity intervals extended:", extend_identity(FROZEN["identity"], a.asof, derived / "identity_map.parquet"), flush=True)
    idm = str(derived / "identity_map.parquet")
    _run("smart_beta.data.sources.edgar_fields", "build", "--facts", str(edgar / "raw/companyfacts/*.json.gz"),
         "--submissions", str(edgar / "raw/submissions"), "--identity", idm, "--prices", str(union),
         "--assignment", FROZEN["assignment"], "--out", str(derived / "fields"))
    _run("smart_beta.data.eligibility", "--identity", idm, "--fields", str(derived / "fields"),
         "--assignment", FROZEN["assignment"], "--prices", str(union), "--out", str(derived / "eligibility"))
    _run("smart_beta.data.monthly", "--eligibility", str(derived / "eligibility/eligibility.parquet"),
         "--fields", str(derived / "fields"), "--identity", idm, "--assignment", FROZEN["assignment"],
         "--prices", str(union), "--out", str(derived / "monthly"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
