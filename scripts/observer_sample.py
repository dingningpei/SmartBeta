"""Observer input inventory, step 2: does a document of each candidate type state an obligation that can
be checked afterwards?  (2026-11-15; rules written before the fetch; no prices or returns.)

* Sample: from the October 2026 indexes saved by step 1, tradable filers only, random with seed 0,
  3 filings per type; for 8-Ks, headers are read in random order until 3 filings carry each item.
* Text: the first <DOCUMENT> of the full submission, tags stripped.
* Snippets: up to 3 sentences per document that contain an obligation phrase (a deadline, an expiry,
  a lock-up, a maturity, a compliance period, a conversion or redemption term) and a date or a number;
  each at most 300 characters, quoted verbatim, with its character offset.
* The judgement per document (is there a party, an action and a date or quantity; can it be checked
  afterwards from a later public record) is made by reading the snippets and is recorded by hand in
  the commit that reports this step.  The rules above are not changed after seeing the snippets.

Run from main/:  source ~/.secrets && .venv/bin/python -m scripts.observer_sample"""
import gzip, html, json, random, re
from pathlib import Path
from scripts.observer_count import EXCHANGES, OUT, get, parse_index

TYPES = ("S-1", "424B4", "424B5", "NT 10-K", "NT 10-Q", "25-NSE", "144", "SCHEDULE 13D", "SC TO-T", "DEFM14A")   # EDGAR now names it "SCHEDULE 13D"; step 1 counted the old name and found 0
ITEMS = ("1.01", "2.03", "3.01")
PHRASE = re.compile(r"(no later than|on or before|within \d+ (?:calendar |business )?days|expir|deadline|lock-?up|matur|"
                    r"compliance period|convert|conversion price|redeem|redemption|delist|must|is required to|shall)", re.I)
NUMBER = re.compile(r"(\d{1,2},? \d{4}|\d{4}-\d{2}-\d{2}|\$\s?[\d,.]+|\d+ (?:days|months|shares)|\d[\d,]{3,})")


def text_of(path: str) -> str:
    raw = get("https://www.sec.gov/Archives/" + path).decode("latin-1")
    doc = raw.split("<DOCUMENT>", 2)[1] if "<DOCUMENT>" in raw else raw
    doc = re.sub(r"<[^>]+>", " ", doc.split("</DOCUMENT>")[0])
    return re.sub(r"\s+", " ", html.unescape(doc))


def snippets(t: str, k: int = 3) -> list[dict]:
    out = []
    for m in re.finditer(r"[^.]{20,600}\.", t):
        s = m.group(0).strip()
        if PHRASE.search(s) and NUMBER.search(s):
            out.append({"offset": m.start(), "text": s[:300]})
        if len(out) == k:
            break
    return out


def main() -> int:
    rows = []
    for p in sorted(OUT.glob("form.*.idx.gz")):
        rows += parse_index(gzip.decompress(p.read_bytes()).decode("latin-1"))
    tick = json.loads(get("https://www.sec.gov/files/company_tickers_exchange.json"))
    listed = {int(r[0]) for r in tick["data"] if r[3] in EXCHANGES}
    rng = random.Random(0)
    res = {}
    for t in TYPES:
        pool = [x for x in rows if x["form"] == t and x["cik"] in listed]
        pick = rng.sample(pool, min(3, len(pool)))
        res[t] = [{"company": x["company"], "date": x["date"], "path": x["path"], "chars": len(tx := text_of(x["path"])), "snippets": snippets(tx)} for x in pick]
        print(t, len(pool), [r["chars"] for r in res[t]], flush=True)
    eightk = [x for x in rows if x["form"] == "8-K" and x["cik"] in listed]
    rng.shuffle(eightk)
    want = {it: [] for it in ITEMS}
    for x in eightk:
        if all(len(v) == 3 for v in want.values()):
            break
        acc = x["path"].rsplit("/", 1)[1].replace(".txt", "")
        codes = {c.decode() for c in re.findall(rb"<ITEMS>\s*(\d\.\d\d)", get(f"https://www.sec.gov/Archives/edgar/data/{x['cik']}/{acc.replace('-', '')}/{acc}.hdr.sgml"))}
        for it in ITEMS:
            if it in codes and len(want[it]) < 3:
                tx = text_of(x["path"])
                want[it].append({"company": x["company"], "date": x["date"], "path": x["path"], "items": sorted(codes), "chars": len(tx), "snippets": snippets(tx)})
                break
    for it, v in want.items():
        res[f"8-K {it}"] = v
    (OUT / "sample.json").write_text(json.dumps(res, indent=1))
    print("written", OUT / "sample.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
