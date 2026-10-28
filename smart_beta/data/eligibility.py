"""Monthly common-stock eligibility and primary share class (CLAUDE.md §5 step 5, user decisions
2026-10-27).

At each month-end session, a key is **common** when:

* its v2 identity status is ``MAPPED`` (the CIK files 10-K/10-Q over the key's interval);
* the CIK's current SIC is not 6770 (blank check / SPAC; current SIC only, not point-in-time);
* the key has a market cap that day in the fields table (EDGAR shares x close), inside its
  identity interval;
* the company's market cap is plausible: total dollar volume over its classes / company market
  cap >= ``MIN_TURNOVER`` (1e-5 a day, ~0.25% a year) whenever there is any volume.  Below it
  the share count is almost surely a filer scale error that started with the company's first
  filing, which the frozen fields scale check cannot see (``mcap_suspect``; user decision
  2026-10-28).  Zero-volume rows are left to the liquidity floor.

Among the common keys of one CIK, the one with the highest trailing 63-session median dollar
volume (unadjusted close x volume, Tiingo raw) is **primary**; the others are not in the
universe (one key per CIK).  ``company_mcap`` is the largest share-count x close over the CIK's
common keys that day: the share count is company-wide, and when it is expressed in one class's
units (BRK reports Class A equivalents) only that class's price gives the right value.  The top-3000 cut and the liquidity floor
(D-6 / D-8) are applied downstream on the primary keys.

Output ``eligibility.parquet``: date, key, cik, mcap, company_mcap, dv63, mcap_suspect, common, primary.

Usage (from main/):

    .venv/bin/python -m smart_beta.data.eligibility \\
        --identity ../data_store/edgar_fundamentals/derived/identity_v2/identity_map.parquet \\
        --fields ../data_store/edgar_fundamentals/derived/fields_v1_1 \\
        --assignment '../data_store/discovery_dataset_v1/derived/identity/i-*/identity_assignment.parquet' \\
        --prices ../data_store/discovery_dataset_v1/raw/b-c21b48190918f21f \\
        --out ../data_store/edgar_fundamentals/derived/eligibility_v1
"""

from __future__ import annotations

import argparse
import gzip
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from smart_beta.data.sources.edgar_fields import _git_head, _latest, _sha256, trading_calendar

DV_WINDOW = 63
MIN_TURNOVER = 1e-5


def month_ends(calendar: np.ndarray, start: str = "2015-01-01") -> pd.DatetimeIndex:
    d = pd.DatetimeIndex(calendar.astype("datetime64[ns]"))
    d = d[d >= pd.Timestamp(start)]
    return pd.DatetimeIndex(pd.Series(d).groupby(d.to_period("M")).max().to_numpy())


def dollar_volume(path: str | Path, dates: pd.DatetimeIndex, window: int = DV_WINDOW) -> pd.Series:
    """Trailing ``window``-session median of close x volume at each of ``dates`` (NaN if < window/2 obs)."""
    with gzip.open(path, "rt") as f:
        df = pd.DataFrame(json.load(f), columns=["date", "close", "volume"])
    df["date"] = pd.to_datetime(df["date"].str[:10])
    dv = (pd.to_numeric(df["close"], errors="coerce") * pd.to_numeric(df["volume"], errors="coerce")).to_numpy()
    s = pd.Series(dv, index=df["date"]).sort_index()
    med = s.rolling(window, min_periods=window // 2).median()
    return med.reindex(dates, method="ffill", tolerance=pd.Timedelta(days=7))


def eligibility(identity: pd.DataFrame, mcap: pd.DataFrame, key_ticker: dict[str, str], prices_dir: str | Path,
                dates: pd.DatetimeIndex) -> pd.DataFrame:
    idm = identity[identity["status"] == "MAPPED"]
    spac = dict(zip(idm["security_key"], idm["is_spac"].fillna(False).astype(bool)))
    cik = dict(zip(idm["security_key"], idm["cik"].astype("int64")))
    m = mcap[mcap["date"].isin(dates) & mcap["key"].isin(cik.keys())][["date", "key", "mcap"]].dropna()
    parts = []
    for key, g in m.groupby("key", sort=True):
        p = Path(prices_dir) / f"{key_ticker.get(key)}.json.gz"
        dv = dollar_volume(p, dates) if p.exists() else pd.Series(np.nan, index=dates)
        parts.append(g.assign(dv63=dv.reindex(g["date"]).to_numpy()))
    e = pd.concat(parts, ignore_index=True) if parts else m.assign(dv63=np.nan)
    e["cik"] = e["key"].map(cik)
    nonspac = ~e["key"].map(spac)
    grp = [e["date"], e["cik"]]
    e["company_mcap"] = e["mcap"].where(nonspac).groupby(grp).transform("max")
    dv_cik = e["dv63"].where(nonspac).groupby(grp).transform("sum")
    e["mcap_suspect"] = (dv_cik > 0) & (dv_cik / e["company_mcap"] < MIN_TURNOVER)
    e["common"] = nonspac & ~e["mcap_suspect"]
    rank = (e[e["common"]].assign(_dv=lambda x: x["dv63"].fillna(-1.0))
            .sort_values(["date", "cik", "_dv", "key"], ascending=[True, True, False, True]))
    primary = set(rank.drop_duplicates(["date", "cik"]).set_index(["date", "key"]).index)
    e["primary"] = [(d, k) in primary for d, k in zip(e["date"], e["key"])]
    return e[["date", "key", "cik", "mcap", "company_mcap", "dv63", "mcap_suspect", "common", "primary"]].sort_values(["date", "key"]).reset_index(drop=True)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for a in ("identity", "fields", "assignment", "prices", "out"):
        ap.add_argument(f"--{a}", required=True)
    a = ap.parse_args(argv)
    idm = pd.read_parquet(a.identity)
    mcap = pd.read_parquet(Path(a.fields) / "mcap.parquet", columns=["date", "key", "mcap"])
    asg_path = _latest(a.assignment)
    asg = pd.read_parquet(asg_path)
    dates = month_ends(trading_calendar(a.prices))
    e = eligibility(idm, mcap, dict(zip(asg["security_key"], asg["ticker"])), a.prices, dates)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    e.to_parquet(out / "eligibility.parquet", index=False)
    per = e[e["primary"]].groupby("date").size()
    man = {"built_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "git_head": _git_head(),
           "inputs": {"identity": a.identity, "identity_sha256": _sha256(a.identity),
                      "fields_mcap_sha256": _sha256(Path(a.fields) / "mcap.parquet"), "assignment": asg_path,
                      "prices": a.prices},
           "counts": {"months": len(dates), "rows": len(e), "primary_per_month_min": int(per.min()),
                      "primary_per_month_max": int(per.max()), "spac_rows": int((~e["common"] & ~e["mcap_suspect"]).sum()),
                      "mcap_suspect_rows": int(e["mcap_suspect"].sum()),
                      "mcap_suspect_keys": int(e.loc[e["mcap_suspect"], "key"].nunique()),
                      "non_primary_common_rows": int((e["common"] & ~e["primary"]).sum())},
           "sha256": {"eligibility": _sha256(out / "eligibility.parquet")}}
    (out / "manifest.json").write_text(json.dumps(man, indent=1, default=str))
    print(json.dumps(man["counts"], indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
