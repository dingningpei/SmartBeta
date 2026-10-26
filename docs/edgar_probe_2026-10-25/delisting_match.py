"""Probe A (offline part): match Form 25 issuers to Tiingo and test price coverage around the delisting date."""
import json, re, sys
import numpy as np, pandas as pd

S = sys.argv[1]
d = pd.read_parquet(f"{S}/form25_2009_2019.parquet")
EXCH = re.compile(r"STOCK MARKET|STOCK EXCHANGE|\bNYSE\b|EXCHANGE LLC|CBOE|\bBATS\b|NASDAQ OMX|ARCA|AMERICAN STOCK EXCHANGE|IEX|INVESTORS EXCHANGE|MIAX|CHICAGO STOCK", re.I)
d = d[~d["name"].str.contains(EXCH)]
d["date"] = pd.to_datetime(d["date"])
ev = d.sort_values("date").groupby("cik").agg(name=("name", "first"), first_25=("date", "min"), last_25=("date", "max"), n=("date", "size"), year=("year", "min")).reset_index()

def norm(s: str) -> str:
    s = s.upper()
    s = re.sub(r"/[A-Z]{2,3}/?$", " ", s)               # EDGAR state suffixes like /DE/ /MD/
    s = re.sub(r"[^A-Z0-9 ]", " ", s)
    s = re.sub(r"\b(THE|INC|INCORPORATED|CORP|CORPORATION|CO|COMPANY|LTD|LIMITED|PLC|LLC|LP|L P|HOLDINGS?|GROUP|TRUST|SA|NV|AG|N V|S A|DEL|NEW)\b", " ", s)
    return re.sub(r"\s+", " ", s).strip()

meta = pd.DataFrame(json.load(open(sys.argv[2])))
meta["key"] = meta["name"].fillna("").map(norm)
meta = meta[meta["key"] != ""]
by_key = meta.groupby("key")
st = pd.read_csv(sys.argv[3])
st = st[st["exchange"].isin(["NYSE", "NASDAQ", "NYSE MKT", "AMEX", "NYSE ARCA"]) & (st["assetType"] == "Stock") & (st["priceCurrency"] == "USD")]
st["ticker"] = st["ticker"].str.lower()
st["startDate"] = pd.to_datetime(st["startDate"], errors="coerce")
st["endDate"] = pd.to_datetime(st["endDate"], errors="coerce")
spans = st.groupby("ticker")

out = []
for r in ev.itertuples(index=False):
    k = norm(r.name)
    status, tick = "NO_NAME_MATCH", None
    if k in by_key.groups:
        cands = by_key.get_group(k)
        status = "NAME_MATCH_NO_PRICE_SPAN"
        for t in cands["ticker"].str.lower():
            if t not in spans.groups:
                continue
            sp = spans.get_group(t)
            # a price span that covers the year before the delisting and ends near it, or continues (exchange move)
            near = sp[(sp["startDate"] <= r.first_25 - pd.Timedelta(days=365)) & (sp["endDate"] >= r.first_25 - pd.Timedelta(days=120))]
            if len(near):
                tick = t
                status = "COVERED_ENDS_NEAR" if (near["endDate"] <= r.last_25 + pd.Timedelta(days=60)).any() else "COVERED_CONTINUES"
                break
    out.append((r.cik, r.name, k, r.first_25.date(), r.year, status, tick))
res = pd.DataFrame(out, columns=["cik", "name", "key", "first_25", "year", "status", "ticker"])
res["period"] = np.where(res["year"] <= 2014, "2009-2014", "2016-2019")
res.to_parquet(f"{S}/form25_tiingo_match.parquet", index=False)
tab = pd.crosstab(res["period"], res["status"], normalize="index").round(3)
print("issuers:", res.groupby("period").size().to_dict()); print(tab.to_string())
print("\nby year, share COVERED_*:"); print(res.assign(cov=res["status"].str.startswith("COVERED")).groupby("year")["cov"].mean().round(3).to_dict())
