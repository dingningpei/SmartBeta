"""SEC probe fetch (2026-10-25): 10 XBRL frames + 6 companyfacts requests, archived raw.

Read-only. Reads the SEC fair-access contact from SEC_CONTACT (refuses without it;
the contact is never written to disk). Requests are spaced 0.3 s apart (SEC
limit is 10/s). Each response body is stored gzipped under <out>/raw/ with its
status, size, elapsed time and SHA-256 in <out>/manifest.json.

Usage (from main/):  .venv/bin/python -I docs/edgar_probe_2026-10-25/sec_fetch.py ../data_store/edgar_probe_2026-10-25
"""

import gzip
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

UA_PREFIX = "SmartBeta-EDGAR-Probe-2026-10-25"
FRAMES = [f"https://data.sec.gov/api/xbrl/frames/dei/EntityPublicFloat/USD/CY{y}Q2I.json" for y in range(2009, 2019)]
COMPANYFACTS = {
    "AAPL_320193": 320193,          # current large cap
    "JPM_19617": 19617,             # financial: different statement concepts
    "WYETH_5187": 5187,             # acquired by Pfizer 2009: XBRL start limit
    "BNSF_934612": 934612,          # acquired by Berkshire 2010: XBRL start limit
    "TWX_1105705": 1105705,         # Time Warner, acquired by AT&T 2018: delisted name in the 2016-2019 window
    "TXRH_1289460": 1289460,        # mid-ranked MAPPED key of the v1.2 identity map (median top-1000 rank 695)
}


def main(out: str) -> int:
    contact = os.environ.get("SEC_CONTACT", "").strip()
    if not contact:
        print("SEC_CONTACT is not set in this shell; refusing (SEC fair-access policy needs a contact).", file=sys.stderr)
        return 2
    ua = f"{UA_PREFIX} {contact}"
    raw = os.path.join(out, "raw")
    os.makedirs(raw, exist_ok=True)
    jobs = [(f"frames_EntityPublicFloat_CY{u[-11:-7]}Q2I", u) for u in FRAMES]
    jobs += [(f"companyfacts_{k}", f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json") for k, cik in COMPANYFACTS.items()]
    manifest = {"probe_utc": datetime.now(timezone.utc).isoformat(), "user_agent_prefix": UA_PREFIX, "calls": []}
    for name, url in jobs:
        req = urllib.request.Request(url, headers={"User-Agent": ua, "Accept-Encoding": "identity"})
        t0 = time.time()
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                status, body = r.status, r.read()
        except urllib.error.HTTPError as e:
            status, body = e.code, e.read()
        except urllib.error.URLError as e:
            status, body = -1, str(e).encode()
        dt = time.time() - t0
        with gzip.open(os.path.join(raw, f"{name}.json.gz"), "wb") as f:
            f.write(body)
        manifest["calls"].append({"name": name, "url": url, "http_status": status, "bytes": len(body),
                                  "elapsed_s": round(dt, 2), "sha256": hashlib.sha256(body).hexdigest()})
        print(f"{name:44s} {status} {len(body):>10d} B {dt:5.2f}s", flush=True)
        time.sleep(0.3)
    with open(os.path.join(out, "manifest.json"), "w") as f:
        json.dump(manifest, f, indent=1)
    bad = [c["name"] for c in manifest["calls"] if c["http_status"] != 200]
    print(f"done: {len(jobs)} requests, {len(bad)} not 200 {bad}")
    return 0 if not bad else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]))
