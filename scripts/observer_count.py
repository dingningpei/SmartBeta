"""Observer input inventory, step 1: count one month of EDGAR filings of the candidate types (2026-11-15).

Rules written before the fetch; nothing here reads prices or returns.

* Month: October 2026 (the last full month), from the EDGAR daily form indexes.
* Tradable: the filer's CIK is in SEC ``company_tickers_exchange.json`` on Nasdaq, NYSE or Cboe
  (taken on the fetch date, so it is today's listing, not October's).
* Candidate types, grouped by who is obliged to act (campaign discussion of 2026-11-15):
    company by contract   S-1, S-1/A, 424B4 (IPO terms incl. lock-ups), 424B5 / 424B3 (offerings), SC TO-I
    company by rule       NT 10-K, NT 10-Q, 25-NSE, 25
    investors by rule     144, SC 13D, SC 13D/A, SC TO-T, SC 14D9, DEFM14A
    rule changes          SR filings are not on EDGAR's form index; not counted here
  8-Ks are counted, and their item codes (1.01, 2.03, 2.04, 3.01, 3.02) are read from each filing's
  header for tradable filers only.
* Output: per type, filings in the month, of which by tradable filers, distinct tradable issuers,
  and per 8-K item the same.  ``../data_store/observer/edgar_2026-10/`` keeps the raw indexes
  (gzipped) and ``counts.json``.
* The share of documents that state an obligation, and whether it can be checked afterwards, is
  step 2: a random sample of tradable filings per type (seed 0, 5 each), read in full.
* The contact for the SEC User-Agent comes from ``SEC_CONTACT`` and is never written to disk.
  At most 5 requests a second.

Run from main/:  source ~/.secrets && .venv/bin/python -m scripts.observer_count"""
import gzip, json, os, re, sys, time, urllib.request
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

OUT = Path("../data_store/observer/edgar_2026-10")
TYPES = ("S-1", "S-1/A", "424B4", "424B5", "424B3", "SC TO-I", "NT 10-K", "NT 10-Q", "25-NSE", "25",
         "144", "SC 13D", "SC 13D/A", "SC TO-T", "SC 14D9", "DEFM14A", "8-K")
ITEMS = ("1.01", "2.03", "2.04", "3.01", "3.02")
EXCHANGES = {"Nasdaq", "NYSE", "CBOE"}
UA = f"SmartBeta-Observer {os.environ.get('SEC_CONTACT', '').strip()}"
_last = [0.0]


def get(url: str) -> bytes:
    wait = 0.2 - (time.time() - _last[0])
    if wait > 0:
        time.sleep(wait)
    for attempt in range(4):
        _last[0] = time.time()
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=60) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code in (403, 404):          # SEC answers 403 for some missing archive paths
                print(f"HTTP {e.code} {url}", file=sys.stderr, flush=True)
                return b""
            time.sleep(2 ** attempt)
        except urllib.error.URLError:
            time.sleep(2 ** attempt)
    raise RuntimeError(url)


def parse_index(text: str) -> list[dict]:
    rows, body = [], False
    for line in text.splitlines():
        if line.startswith("---"):
            body = True
            continue
        if not body or not line.strip():
            continue
        m = re.match(r"^(.+?)\s{2,}(.+?)\s{2,}(\d+)\s{2,}(\d{8})\s{2,}(\S+)\s*$", line)
        if m:
            rows.append({"form": m[1].strip(), "company": m[2].strip(), "cik": int(m[3]), "date": m[4], "path": m[5]})
    return rows


def main() -> int:
    if UA.endswith("Observer"):
        print("SEC_CONTACT is not set; refusing", file=sys.stderr)
        return 2
    OUT.mkdir(parents=True, exist_ok=True)
    tick = json.loads(get("https://www.sec.gov/files/company_tickers_exchange.json"))
    listed = {int(r[0]) for r in tick["data"] if r[3] in EXCHANGES}
    rows = []
    d = date(2026, 10, 1)
    while d <= date(2026, 10, 31):
        if d.weekday() >= 5:
            d += timedelta(days=1)
            continue
        raw = get(f"https://www.sec.gov/Archives/edgar/daily-index/2026/QTR4/form.{d:%Y%m%d}.idx")
        if raw:
            (OUT / f"form.{d:%Y%m%d}.idx.gz").write_bytes(gzip.compress(raw))
            rows += parse_index(raw.decode("latin-1"))
        d += timedelta(days=1)
    counts = {}
    for t in TYPES:
        r = [x for x in rows if x["form"] == t]
        tr = [x for x in r if x["cik"] in listed]
        counts[t] = {"filings": len(r), "tradable_filings": len(tr), "tradable_issuers": len({x["cik"] for x in tr})}
    eightk = [x for x in rows if x["form"] == "8-K" and x["cik"] in listed]
    items, issuers = Counter(), defaultdict(set)
    for i, x in enumerate(eightk):
        acc = x["path"].rsplit("/", 1)[1].replace(".txt", "")
        head = get(f"https://www.sec.gov/Archives/edgar/data/{x['cik']}/{acc.replace('-', '')}/{acc}.hdr.sgml")
        codes = {c.decode() for c in re.findall(rb"<ITEMS>\s*(\d\.\d\d)", head)}
        for it in ITEMS:
            if it in codes:
                items[it] += 1
                issuers[it].add(x["cik"])
        if i % 500 == 0:
            print(f"8-K headers {i}/{len(eightk)}", flush=True)
    counts["8-K items (tradable)"] = {it: {"filings": items[it], "issuers": len(issuers[it])} for it in ITEMS}
    counts["_meta"] = {"index_rows": len(rows), "listed_ciks": len(listed), "trading_days_indexed": len(list(OUT.glob("form.*.idx.gz")))}
    (OUT / "counts.json").write_text(json.dumps(counts, indent=1))
    print(json.dumps(counts, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
