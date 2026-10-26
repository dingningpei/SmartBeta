"""Probe A (final): Tiingo price coverage of large-company exits, 2009-2014 vs 2016-2017.

Inputs (all on disk; no network):
  * cached SEC master indexes  data_store/discovery_dataset_v1/dsc_evidence/sec-regindex-20260927/raw/master_<Y>Q<q>.gz
  * XBRL frames (sec_fetch.py)  data_store/edgar_probe_2026-10-25/raw/frames_*.json.gz + manifest.json
  * Tiingo company list         docs/tiingo_fundamentals_probe_2026-10-21/raw/meta_all.json
  * Tiingo price list           data_store/discovery_dataset_v1/smoke_starter_live/snapshot/supported_tickers.csv

Rules: Form 25 / 25-NSE issuers (exchange CIKs removed), earliest filing per CIK; public float >= $1B in a
frame year within [delisting year - 3, delisting year]; "stopped reporting" = no float record in the year
after (needs that year <= 2018); legal-entity shells removed by name; covered = a Tiingo US stock price span
for a name-matched ticker that ends within [delisting - 120 d, delisting + 90 d].

Usage (from main/): .venv/bin/python -I docs/edgar_probe_2026-10-25/large_exits_coverage.py <out.csv>
"""

import gzip
import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

MAIN = Path(__file__).resolve().parents[2]
DS = MAIN.parent / "data_store"
MASTER = DS / "discovery_dataset_v1" / "dsc_evidence" / "sec-regindex-20260927" / "raw"
PROBE = DS / "edgar_probe_2026-10-25"
META = MAIN / "docs" / "tiingo_fundamentals_probe_2026-10-21" / "raw" / "meta_all.json"
TICKERS = DS / "discovery_dataset_v1" / "smoke_starter_live" / "snapshot" / "supported_tickers.csv"
YEARS = list(range(2009, 2015)) + list(range(2016, 2020))
EXCH = re.compile(r"STOCK MARKET|STOCK EXCHANGE|\bNYSE\b|EXCHANGE LLC|CBOE|\bBATS\b|NASDAQ OMX|ARCA|AMERICAN STOCK EXCHANGE|IEX|INVESTORS EXCHANGE|MIAX|CHICAGO STOCK", re.I)
SHELL = re.compile(r"MERGER SUB|ACQUISITION (CORP|SUB)| US, (INC|LLC)|INFOSERV|, LLC$", re.I)


def norm(s: str) -> str:
    s = s.upper()
    s = re.sub(r"/[A-Z]{2,3}/?$", " ", s)
    s = re.sub(r"[^A-Z0-9 ]", " ", s)
    s = re.sub(r"\b(THE|INC|INCORPORATED|CORP|CORPORATION|CO|COMPANY|LTD|LIMITED|PLC|LLC|LP|L P|HOLDINGS?|GROUP|TRUST|SA|NV|AG|N V|S A|DEL|NEW)\b", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def form25() -> pd.DataFrame:
    rows = []
    for y in YEARS:
        for q in (1, 2, 3, 4):
            txt = gzip.open(MASTER / f"master_{y}Q{q}.gz", "rt", encoding="latin-1").read().splitlines()
            start = next(i for i, l in enumerate(txt) if l.startswith("-----")) + 1
            for l in txt[start:]:
                p = l.split("|")
                if len(p) == 5 and p[2] in ("25-NSE", "25"):
                    rows.append((int(p[0]), p[1].strip(), p[3], y))
    d = pd.DataFrame(rows, columns=["cik", "name", "date", "year"])
    d = d[~d["name"].str.contains(EXCH)]
    d["date"] = pd.to_datetime(d["date"])
    return d.sort_values("date").groupby("cik").agg(name=("name", "first"), first_25=("date", "min"), dyear=("year", "min")).reset_index()


def frames() -> pd.DataFrame:
    man = json.loads((PROBE / "manifest.json").read_text())
    rows = []
    for c in man["calls"]:
        if c["name"].startswith("frames_"):
            year = int(re.search(r"CY(\d{4})Q2I", c["url"]).group(1))
            for x in json.loads(gzip.open(PROBE / "raw" / f"{c['name']}.json.gz").read())["data"]:
                rows.append((year, int(x["cik"]), float(x["val"])))
    return pd.DataFrame(rows, columns=["year", "cik", "float"])


def main(out_csv: str) -> int:
    ev, fl = form25(), frames()
    meta = pd.DataFrame(json.loads(META.read_text()))
    meta["key"] = meta["name"].fillna("").map(norm)
    by_key = meta[meta["key"] != ""].groupby("key")
    st = pd.read_csv(TICKERS, parse_dates=["startDate", "endDate"])
    st = st[st["exchange"].isin(["NYSE", "NASDAQ", "NYSE MKT", "AMEX", "NYSE ARCA"]) & (st["assetType"] == "Stock") & (st["priceCurrency"] == "USD")]
    st["t"] = st["ticker"].str.lower()
    spans = st.groupby("t")
    has = set(zip(fl["cik"], fl["year"]))
    rows = []
    for r in ev.itertuples(index=False):
        f = fl[(fl["cik"] == r.cik) & (fl["year"] >= r.dyear - 3) & (fl["year"] <= r.dyear)]["float"]
        flt = float(f.max()) if len(f) else np.nan
        stopped = (r.dyear + 1 <= 2018) and ((r.cik, r.dyear + 1) not in has)
        if not (flt >= 1e9 and stopped and not SHELL.search(r.name)):
            continue
        k = norm(r.name)
        cov = back = False
        tick = None
        if k in by_key.groups:
            for t in by_key.get_group(k)["ticker"].str.lower():
                if t not in spans.groups:
                    continue
                sp = spans.get_group(t)
                ok = sp[(sp["endDate"] >= r.first_25 - pd.Timedelta(days=120)) & (sp["endDate"] <= r.first_25 + pd.Timedelta(days=90))]
                if len(ok):
                    cov, tick = True, t
                    back = bool((ok["startDate"] <= r.first_25 - pd.Timedelta(days=365)).any())
                    break
        rows.append((r.cik, r.name, r.first_25.date(), r.dyear, flt, k in by_key.groups, cov, back, tick))
    d = pd.DataFrame(rows, columns=["cik", "name", "first_25", "dyear", "float", "named", "covered", "covered_1y_back", "ticker"])
    d["window"] = np.where(d["dyear"] <= 2014, "2009-2014", "2016-2017")
    d.to_csv(out_csv, index=False)
    print(d.groupby("window").agg(n=("cik", "size"), named=("named", "mean"), covered=("covered", "mean"), covered_1y_back=("covered_1y_back", "mean")).round(3).to_string())
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]))
