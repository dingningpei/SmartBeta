"""Event table from the archived EDGAR submissions (``edgar_fundamentals/raw/submissions``, recent +
older pages): one row per filing with form, 8-K items, acceptance time (UTC in the archive) and the
first session a daily trader could act on.  No prices are read here."""

from __future__ import annotations

import glob
import gzip
import json
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

ET = ZoneInfo("America/New_York")
CLOSE_HOUR = 16


def load(root: str | Path) -> pd.DataFrame:
    """(cik, accession, form, items, accepted_utc, filed) for every archived filing."""
    rows = []
    root = Path(root)
    for p in sorted(glob.glob(str(root / "CIK*.json.gz"))):
        d = json.load(gzip.open(p))
        cik = int(d.get("cik", Path(p).name[3:13]))
        parts = [d["filings"]["recent"]] + [json.load(gzip.open(f)) for f in sorted(glob.glob(str(root / "files" / f"CIK{cik:010d}-submissions-*.json.gz")))]
        for r in parts:
            rows.append(pd.DataFrame({"cik": cik, "accession": r["accessionNumber"], "form": r["form"], "items": r["items"],
                                      "accepted_utc": r["acceptanceDateTime"], "filed": r["filingDate"]}))
    e = pd.concat(rows, ignore_index=True).drop_duplicates("accession")
    e["accepted_utc"] = pd.to_datetime(e["accepted_utc"], utc=True, errors="coerce")
    e["filed"] = pd.to_datetime(e["filed"], errors="coerce")
    return e


def first_session(accepted_utc: pd.Series, sessions: pd.DatetimeIndex) -> pd.Series:
    """Day 0 = the first session whose close (16:00 New York) is after acceptance."""
    et = accepted_utc.dt.tz_convert(ET)
    day = et.dt.tz_localize(None).dt.normalize()
    after_close = et.dt.hour >= CLOSE_HOUR
    target = day + pd.to_timedelta(after_close.astype(int), unit="D")
    idx = sessions.searchsorted(target.to_numpy())
    out = pd.Series(pd.NaT, index=accepted_utc.index, dtype="datetime64[ns]")
    ok = idx < len(sessions)
    out[ok] = sessions[idx[ok]]
    return out
