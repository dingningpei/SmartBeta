"""EDGAR companyfacts archive -> point-in-time fundamentals (eleven base fields + market cap).

One point-in-time rule (PLAN_V2 D-5, CLAUDE.md §5 step 2):

* **Availability.** A value is usable from the first trading session strictly after its
  ``filed`` date (``available``).  It counts as known at that session's close, the same
  convention as an unlagged close price; panel inputs add their usual one-session lag.
* **First report wins.** For each field and reporting period, the value from the earliest
  filing is kept.  Later restatements never replace it.  Ties within one filing go to the
  higher-priority concept.
* **Flows are TTM.**  At a 10-K the 12-month value is used directly.  At a 10-Q,
  TTM = prior fiscal year + current YTD - prior-year YTD, all three first-reported and all
  known by the output date.  This works for cash-flow lines that are reported YTD only.
* **As-of.** At any date the value with the latest period end among those already available
  is in force; a late filing for an older period never overwrites a newer one.

Selection never uses the ``fy`` / ``fp`` / ``frame`` tags of companyfacts: ``fy``/``fp`` describe
the filing a comparative sits in, and ``frame`` is assigned by SEC after the fact.  The period
is the record's own ``(start, end)``.  Only 10-K / 10-Q (and /A, T variants) facts count.

Market cap = shares x unadjusted Tiingo ``close``, with the share count carried forward
through Tiingo ``splitFactor`` events after its as-of date.  Shares are dei
``EntityCommonStockSharesOutstanding`` (cover date).  A periodic filing without a usable dei
count (absent or below ``SHARES_FLOOR``, i.e. a placeholder) falls back to the same filing's
us-gaap ``WeightedAverageNumberOfSharesOutstandingBasic`` (latest period end, quarter over YTD;
``method="WA"``).  WA is restated for splits up to issuance (ASC 260), so its split base is
``filed``, not the period end.  companyfacts drops dimensional facts: multi-class filers that
tag dei per class have no dei count and get WA only where they also tag a combined total
(GOOGL from 2024).  Keys that share a CIK with overlapping intervals are flagged, not split.

**Scale check.**  Filers sometimes tag values in thousands or millions.  For the fields in
``SCALE_FIELDS``, a change point whose ratio to the last accepted value is within 2x of
10^3, 10^6 or 10^9 (either direction) is rejected and the previous value stays in force.  The
series re-anchors at the new level once ``_REANCHOR`` consecutive values (2 for USD fields,
4 for shares) agree within 2x of each other: shells and SPACs really do change assets 1000x,
listed share counts do not (splits come from Tiingo), and filer scale errors in shares often
persist for two or three filings.  Only the same and earlier filings are used.  net_income
and cfo are exempt (they cross zero).

Financials are flagged by submissions ``sic`` in 6000-6999 (current SIC only, not PIT).

Output (``build``): ``events.parquet`` with one row per (key, field, available) change point,
``rejected.parquet`` (CIK-level change points dropped by the scale check), ``mcap.parquet`` (daily date, key, shares, close, mcap, shared_cik), ``entities.parquet``
(cik, name, sic, is_financial), ``manifest.json``.  ``asof_matrix`` turns events into a dense
(T, K) grid.  The calendar is the raw Tiingo session list; filings after its last session
(2026-08-31 in batch b-c21b…) fall back to the next weekday.

Usage (from main/):

    .venv/bin/python -m smart_beta.data.sources.edgar_fields build \
        --facts '../data_store/edgar_fundamentals/raw/companyfacts/*.json.gz' \
        --submissions ../data_store/edgar_fundamentals/raw/submissions \
        --identity '../data_store/discovery_dataset_v1/derived/edgar-*/identity_map.parquet' \
        --prices ../data_store/discovery_dataset_v1/raw/b-c21b48190918f21f \
        --assignment '../data_store/discovery_dataset_v1/derived/identity/i-*/identity_assignment.parquet' \
        --out ../data_store/edgar_fundamentals/derived/fields_v1
"""

from __future__ import annotations

import argparse
import glob
import gzip
import hashlib
import json
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

# --------------------------------------------------------------------------- field registry


@dataclass(frozen=True)
class FieldSpec:
    name: str
    kind: str                       # "flow" (TTM) | "stock" (instant) | "shares" (dei, instant)
    unit: str                       # companyfacts unit key
    concepts: tuple[tuple[str, str], ...]   # (taxonomy, concept) in priority order: the rule table
    definition: str                 # plain-language definition, also given to the field mapper
    optional: bool = False


FIELDS: dict[str, FieldSpec] = {f.name: f for f in (
    FieldSpec("revenue", "flow", "USD", (
        ("us-gaap", "Revenues"),
        ("us-gaap", "RevenueFromContractWithCustomerExcludingAssessedTax"),
        ("us-gaap", "RevenueFromContractWithCustomerIncludingAssessedTax"),
        ("us-gaap", "SalesRevenueNet"),
        ("us-gaap", "SalesRevenueGoodsNet"),
        ("us-gaap", "SalesRevenueServicesNet"),
    ), "Total revenue / net sales for the period (top line of the income statement)."),
    FieldSpec("cogs", "flow", "USD", (
        ("us-gaap", "CostOfRevenue"),
        ("us-gaap", "CostOfGoodsAndServicesSold"),
        ("us-gaap", "CostOfGoodsSold"),
        ("us-gaap", "CostOfServices"),
        ("us-gaap", "CostOfGoodsAndServiceExcludingDepreciationDepletionAndAmortization"),
        ("us-gaap", "CostOfGoodsSoldExcludingDepreciationDepletionAndAmortization"),
    ), "Total cost of revenue / cost of goods and services sold."),
    FieldSpec("sga", "flow", "USD", (
        ("us-gaap", "SellingGeneralAndAdministrativeExpense"),
        ("us-gaap", "GeneralAndAdministrativeExpense"),
    ), "Selling, general and administrative expense (total SG&A; G&A alone when that is the only line)."),
    FieldSpec("interest_expense", "flow", "USD", (
        ("us-gaap", "InterestExpense"),
        ("us-gaap", "InterestAndDebtExpense"),
        ("us-gaap", "InterestExpenseNonoperating"),
        ("us-gaap", "InterestExpenseDebt"),
        ("us-gaap", "InterestExpenseOperating"),
    ), "Total interest expense for the period (gross, not net of interest income)."),
    FieldSpec("net_income", "flow", "USD", (
        ("us-gaap", "NetIncomeLoss"),
        ("us-gaap", "ProfitLoss"),
        ("us-gaap", "NetIncomeLossAvailableToCommonStockholdersBasic"),
    ), "Net income attributable to the parent (consolidated net income incl. NCI as fallback)."),
    FieldSpec("cfo", "flow", "USD", (
        ("us-gaap", "NetCashProvidedByUsedInOperatingActivities"),
        ("us-gaap", "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"),
    ), "Net cash provided by (used in) operating activities."),
    FieldSpec("operating_income", "flow", "USD", (
        ("us-gaap", "OperatingIncomeLoss"),
    ), "Operating income (loss) as reported: revenue less all operating expenses, before interest and tax."),
    FieldSpec("total_assets", "stock", "USD", (
        ("us-gaap", "Assets"),
    ), "Total assets at the balance-sheet date."),
    FieldSpec("equity", "stock", "USD", (
        ("us-gaap", "StockholdersEquity"),
        ("us-gaap", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"),
    ), "Total stockholders' equity attributable to the parent (incl. NCI as fallback)."),
    FieldSpec("shares", "shares", "shares", (
        ("dei", "EntityCommonStockSharesOutstanding"),
    ), "Common shares outstanding as of the cover-page date (dei)."),
    FieldSpec("lt_debt", "stock", "USD", (
        ("us-gaap", "LongTermDebt"),
        ("us-gaap", "LongTermDebtNoncurrent"),
        ("us-gaap", "LongTermDebtAndCapitalLeaseObligations"),
        ("us-gaap", "LongTermDebtAndFinanceLeaseObligations"),
    ), "Long-term debt (total incl. current portion where reported; noncurrent otherwise).", optional=True),
)}

FORMS = frozenset({"10-K", "10-K/A", "10-Q", "10-Q/A", "10-KT", "10-KT/A", "10-QT", "10-QT/A"})

# duration classes in days (end - start + 1); 52/53-week fiscal years need the slack
_DUR = ((3, 84, 98), (6, 175, 189), (9, 266, 280), (12, 350, 380))
_FY_GAP_TOL = 7       # prior FY must end within this many days of (YTD start - 1)
_YOY_TOL = 14         # prior-year YTD start/end within this many days of one year earlier

SHARES_FLOOR = 1e4    # share counts below this are placeholders (0, 1, 100, 1,000 seen)
WA_SHARES = ("us-gaap", "WeightedAverageNumberOfSharesOutstandingBasic")
SCALE_FIELDS = frozenset({"shares", "total_assets", "equity", "lt_debt", "revenue", "cogs", "sga",
                          "interest_expense"})
_SCALES = (1e3, 1e6, 1e9, 1e-3, 1e-6, 1e-9)
_REANCHOR = {"shares": 4}   # consecutive agreeing values needed to accept a new level; default 2

EVENT_COLUMNS = ["key", "cik", "field", "available", "value", "period_start", "period_end",
                 "filed", "accn", "concept", "form", "method"]


def concept_table(extra: list[dict] | None = None) -> pd.DataFrame:
    """Rule table (+ accepted field-mapper rows) as (taxonomy, concept, field, priority, source).

    ``extra`` rows carry at least taxonomy, concept, field; they rank after every rule concept of
    their field, in the order given.  A concept may map to one field only; rules win conflicts.
    """
    rows = [{"taxonomy": t, "concept": c, "field": f.name, "priority": i, "source": "rule"}
            for f in FIELDS.values() for i, (t, c) in enumerate(f.concepts)]
    seen = {(r["taxonomy"], r["concept"]) for r in rows}
    nxt = {f: len(FIELDS[f].concepts) for f in FIELDS}
    for e in extra or []:
        k = (e["taxonomy"], e["concept"])
        if e["field"] not in FIELDS or k in seen:
            continue
        rows.append({"taxonomy": k[0], "concept": k[1], "field": e["field"], "priority": nxt[e["field"]],
                     "source": e.get("source", "extra")})
        nxt[e["field"]] += 1
        seen.add(k)
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- loading


def load_companyfacts(path: str | Path) -> dict:
    with gzip.open(path, "rt") if str(path).endswith(".gz") else open(path) as f:
        return json.load(f)


def facts_frame(cf: dict, concepts: pd.DataFrame | None = None) -> pd.DataFrame:
    """Flatten the mapped concepts of one companyfacts document into one row per fact."""
    concepts = concept_table() if concepts is None else concepts
    facts = cf.get("facts", {})
    out = []
    for r in concepts.itertuples(index=False):
        node = facts.get(r.taxonomy, {}).get(r.concept)
        if not node:
            continue
        unit = FIELDS[r.field].unit
        for x in node.get("units", {}).get(unit, []):
            if x.get("form") not in FORMS or x.get("val") is None:
                continue
            out.append((r.field, r.taxonomy, r.concept, r.priority, x.get("start"), x["end"], float(x["val"]),
                        x["filed"], x.get("accn"), x["form"]))
    df = pd.DataFrame(out, columns=["field", "taxonomy", "concept", "priority", "start", "end", "val",
                                    "filed", "accn", "form"])
    for c in ("start", "end", "filed"):
        df[c] = pd.to_datetime(df[c])
    df.insert(0, "cik", int(cf.get("cik", -1)))
    return df


def first_reported(df: pd.DataFrame) -> pd.DataFrame:
    """One row per (field, start, end): earliest filing, ties to the higher-priority concept."""
    if df.empty:
        return df
    df = df.drop_duplicates(["field", "concept", "start", "end", "accn", "val"])
    df = df.sort_values(["field", "start", "end", "filed", "priority", "accn"], na_position="first")
    return df.drop_duplicates(["field", "start", "end"], keep="first").reset_index(drop=True)


def _months(start: pd.Series, end: pd.Series) -> pd.Series:
    days = (end - start).dt.days + 1
    m = pd.Series(np.nan, index=start.index)
    for months, lo, hi in _DUR:
        m[(days >= lo) & (days <= hi)] = months
    return m


def ttm(fr: pd.DataFrame) -> pd.DataFrame:
    """TTM values per (field, period end) from first-reported flow rows of one company."""
    cols = ["field", "period_start", "period_end", "value", "filed", "accn", "concept", "form", "method"]
    if fr.empty:
        return pd.DataFrame(columns=cols)
    fr = fr.assign(months=_months(fr["start"], fr["end"])).dropna(subset=["months"])
    out = []
    for field, g in fr.groupby("field", sort=False):
        fy = g[g.months == 12]
        for r in fy.itertuples(index=False):
            out.append((field, r.start, r.end, r.val, r.filed, r.accn, r.concept, r.form, "FY"))
        if fy.empty:
            continue
        fy_end = fy["end"].to_numpy()
        for r in g[g.months < 12].itertuples(index=False):
            gap = np.abs((fy_end - (r.start - pd.Timedelta(days=1)).to_datetime64()) / np.timedelta64(1, "D"))
            if gap.min() > _FY_GAP_TOL:
                continue                      # not a YTD record (e.g. a discrete Q2/Q3) or FY break
            prev_fy = fy.iloc[int(gap.argmin())]
            same = g[g.months == r.months]
            d_end = ((same["end"] - (r.end - pd.DateOffset(years=1))).dt.days).abs()
            d_start = ((same["start"] - (r.start - pd.DateOffset(years=1))).dt.days).abs()
            cand = same[(d_end <= _YOY_TOL) & (d_start <= _YOY_TOL)]
            if cand.empty:
                continue
            prior = cand.loc[d_end[cand.index].idxmin()]
            filed = max(r.filed, prev_fy.filed, prior.filed)
            out.append((field, prior.end + pd.Timedelta(days=1), r.end, prev_fy.val + r.val - prior.val,
                        filed, r.accn, r.concept, r.form, "YTD"))
    res = pd.DataFrame(out, columns=cols)
    # one TTM per (field, period_end): the earliest-known version
    return (res.sort_values(["field", "period_end", "filed", "method"])
               .drop_duplicates(["field", "period_end"], keep="first").reset_index(drop=True))


def stocks(fr: pd.DataFrame) -> pd.DataFrame:
    """Instant values per (field, end) from first-reported stock/shares rows."""
    return pd.DataFrame({"field": fr["field"], "period_start": pd.NaT, "period_end": fr["end"],
                         "value": fr["val"], "filed": fr["filed"], "accn": fr["accn"], "concept": fr["concept"],
                         "form": fr["form"], "method": "INSTANT"})


def shares_fallback(cf: dict, dei_accns: set) -> pd.DataFrame:
    """Same-filing WA basic shares for periodic filings with no usable dei count.

    Per filing: the record with the latest period end, the shortest duration at that end.
    Across filings the first report of a period wins.
    """
    node = cf.get("facts", {}).get(WA_SHARES[0], {}).get(WA_SHARES[1], {})
    rows = [(x["start"], x["end"], float(x["val"]), x["filed"], x["accn"], x["form"])
            for x in node.get("units", {}).get("shares", [])
            if x.get("form") in FORMS and x.get("start") and x.get("val") is not None
            and x["val"] >= SHARES_FLOOR and x.get("accn") not in dei_accns]
    cols = ["field", "period_start", "period_end", "value", "filed", "accn", "concept", "form", "method"]
    if not rows:
        return pd.DataFrame(columns=cols)
    df = pd.DataFrame(rows, columns=["start", "end", "val", "filed", "accn", "form"])
    for c in ("start", "end", "filed"):
        df[c] = pd.to_datetime(df[c])
    df = df.sort_values(["accn", "end", "start"]).groupby("accn").tail(1)
    df = df.sort_values(["start", "end", "filed", "accn"]).drop_duplicates(["start", "end"], keep="first")
    return pd.DataFrame({"field": "shares", "period_start": df["start"], "period_end": df["end"],
                         "value": df["val"], "filed": df["filed"], "accn": df["accn"],
                         "concept": WA_SHARES[1], "form": df["form"], "method": "WA"})[cols]


# --------------------------------------------------------------------------- calendar and as-of


CALENDAR_TICKERS = ("AAPL", "MSFT", "JPM", "XOM", "JNJ", "PG", "KO", "PFE", "WMT", "INTC",
                    "CSCO", "T", "VZ", "MRK", "CVX", "HD", "IBM", "MCD", "DIS", "BAC")


def trading_calendar(prices_dir: str | Path, tickers: tuple[str, ...] = CALENDAR_TICKERS) -> np.ndarray:
    """Sorted trading sessions (datetime64[D]): union of dates in 20 long-lived raw Tiingo files.

    On 2015-01-05 .. 2023-06-29 this equals the trusted daily-return calendar session for
    session (checked 2026-10-27); the trusted table stops there, the raw files run to 2026-08-31.
    """
    days: set[str] = set()
    for t in tickers:
        p = Path(prices_dir) / f"{t}.json.gz"
        if p.exists():
            with gzip.open(p, "rt") as f:
                days |= {r["date"][:10] for r in json.load(f)}
    if not days:
        raise FileNotFoundError(f"no calendar tickers under {prices_dir}")
    return np.array(sorted(days), dtype="datetime64[D]")


def next_session(filed: pd.Series, calendar: np.ndarray) -> pd.Series:
    """First trading session strictly after each filed date; weekdays outside the calendar span."""
    f = filed.to_numpy().astype("datetime64[D]")
    i = np.searchsorted(calendar, f, side="right")
    inside = (f >= calendar[0]) & (i < len(calendar))
    out = np.busday_offset(f, 1, roll="forward").astype("datetime64[D]")   # weekday fallback
    out[inside] = calendar[i[inside]]
    return pd.Series(out.astype("datetime64[ns]"), index=filed.index)


def as_of(ev: pd.DataFrame) -> pd.DataFrame:
    """Keep change points only: drop values whose period end is older than one already in force."""
    if ev.empty:
        return ev
    ev = ev.sort_values(["field", "available", "period_end"]).reset_index(drop=True)
    newest = ev.groupby("field")["period_end"].cummax()
    ev = ev[ev["period_end"] >= newest]
    # several periods released the same session: keep the newest
    return ev.drop_duplicates(["field", "available"], keep="last").reset_index(drop=True)


def _scale_error(ratio: float) -> bool:
    a = abs(ratio)
    return any(0.5 * f <= a <= 2 * f for f in _SCALES)


def scale_check(ev: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Split change points into (kept, rejected) by the scale rule (module docstring)."""
    if ev.empty:
        return ev, ev.iloc[:0]
    ev = ev.sort_values(["field", "available"]).reset_index(drop=True)
    rej = np.zeros(len(ev), dtype=bool)
    val = ev["value"].to_numpy(dtype=float)
    for field, idx in ev.groupby("field", sort=False).indices.items():
        if field not in SCALE_FIELDS:
            continue
        need = _REANCHOR.get(field, 2)
        last, pend = None, []
        for i in idx:
            v = val[i]
            if last and _scale_error(v / last):
                pend = pend + [v] if pend and 0.5 <= abs(v / pend[-1]) <= 2 else [v]
                if len(pend) >= need:                       # enough in a row at the new level
                    last, pend = v, []
                else:
                    rej[i] = True
                continue
            last, pend = v, []
    return ev[~rej].reset_index(drop=True), ev[rej].reset_index(drop=True)


def company_events(cf: dict, calendar: np.ndarray, concepts: pd.DataFrame | None = None,
                   rejected: list | None = None) -> pd.DataFrame:
    """Per-CIK change-point table for all fields (no security key yet).

    Scale-check rejections are appended to ``rejected`` when a list is given.
    """
    ff = facts_frame(cf, concepts)
    ff = ff[(ff["field"] != "shares") | (ff["val"] >= SHARES_FLOOR)]
    fr = first_reported(ff)
    kind = fr["field"].map(lambda f: FIELDS[f].kind) if not fr.empty else pd.Series(dtype=object)
    wa = shares_fallback(cf, set(ff.loc[ff["field"] == "shares", "accn"]))
    parts = [p for p in (ttm(fr[kind == "flow"]), stocks(fr[kind != "flow"]), wa) if not p.empty]
    if not parts:
        return pd.DataFrame(columns=["cik"] + EVENT_COLUMNS[2:])
    ev = pd.concat(parts, ignore_index=True)
    ev["available"] = next_session(ev["filed"], calendar)
    ev, rej = scale_check(as_of(ev))
    cik = int(cf.get("cik", -1))
    ev.insert(0, "cik", cik)
    if rejected is not None and not rej.empty:
        rejected.append(rej.assign(cik=cik)[["cik"] + EVENT_COLUMNS[2:]])
    return ev


def attach_keys(ev: pd.DataFrame, identity: pd.DataFrame) -> pd.DataFrame:
    """CIK events -> key events, clipped to each key's identity interval.

    The last value of each field known before ``interval_start`` is carried in, re-dated to
    ``interval_start``; events after ``interval_end`` are dropped.
    """
    idm = identity[identity["status"] == "MAPPED"][["security_key", "cik", "interval_start", "interval_end"]].copy()
    idm["cik"] = idm["cik"].astype("int64")
    idm["interval_start"] = pd.to_datetime(idm["interval_start"].astype("datetime64[ns]"))
    idm["interval_end"] = pd.to_datetime(idm["interval_end"].astype("datetime64[ns]"))
    m = ev.merge(idm, on="cik", how="inner")
    if m.empty:
        return pd.DataFrame(columns=EVENT_COLUMNS)
    m = m[m["available"] <= m["interval_end"]]
    before = m["available"] < m["interval_start"]
    carry = (m[before].sort_values("available").groupby(["security_key", "field"]).tail(1)
             .assign(available=lambda x: x["interval_start"]))
    m = pd.concat([carry, m[~before]], ignore_index=True)
    m = m.sort_values(["security_key", "field", "available"]).drop_duplicates(
        ["security_key", "field", "available"], keep="last")
    return m.rename(columns={"security_key": "key"})[EVENT_COLUMNS].reset_index(drop=True)


def asof_matrix(events: pd.DataFrame, field: str, dates: np.ndarray, keys: list[str],
                column: str = "value") -> np.ndarray:
    """Dense (T, K) as-of grid of ``column`` for one field; NaN before a key's first event.

    ``dates`` are datetime64 session dates.  Use ``column="period_end"`` (returns datetime64)
    to measure staleness.  No staleness cut-off is applied here.
    """
    d = np.asarray(dates).astype("datetime64[ns]")
    ev = events[events["field"] == field]
    is_time = column in ("period_end", "period_start", "filed", "available")
    out = np.full((len(d), len(keys)), np.datetime64("NaT", "ns") if is_time else np.nan,
                  dtype="datetime64[ns]" if is_time else float)
    kidx = {k: j for j, k in enumerate(keys)}
    for key, g in ev.groupby("key", sort=False):
        j = kidx.get(key)
        if j is None:
            continue
        g = g.sort_values("available")
        i = np.searchsorted(g["available"].to_numpy().astype("datetime64[ns]"), d, side="right") - 1
        ok = i >= 0
        out[ok, j] = g[column].to_numpy()[i[ok]]
    return out


# --------------------------------------------------------------------------- market cap and entities


def read_close_split(path: str | Path) -> pd.DataFrame:
    """Raw Tiingo file -> (date, close, split_factor), unadjusted."""
    with gzip.open(path, "rt") as f:
        rows = json.load(f)
    df = pd.DataFrame(rows, columns=["date", "close", "splitFactor"])
    df["date"] = pd.to_datetime(df["date"].str[:10])
    df["close"] = pd.to_numeric(df["close"], errors="coerce").where(lambda s: s > 0)
    df["split_factor"] = pd.to_numeric(df["splitFactor"], errors="coerce").fillna(1.0).where(lambda s: s > 0, 1.0)
    return df[["date", "close", "split_factor"]].sort_values("date").reset_index(drop=True)


def market_cap(share_events: pd.DataFrame, prices: pd.DataFrame) -> pd.DataFrame:
    """Daily market cap for one key.

    ``share_events``: this key's ``shares`` events (available, period_end, value; filed and
    method when present).  ``prices``: ``read_close_split`` output.  dei shares are as of their
    cover date (``period_end``), WA shares as of ``filed``; every Tiingo split strictly after that
    date and up to the pricing date multiplies them.  ``shares_asof`` is the period end.
    """
    if share_events.empty or prices.empty:
        return pd.DataFrame(columns=["date", "shares", "shares_asof", "close", "mcap"])
    p = prices.sort_values("date").reset_index(drop=True)
    cum = np.cumprod(p["split_factor"].to_numpy())           # cum[t] = product of splits on/before t
    ev = share_events.sort_values("available")
    i = np.searchsorted(ev["available"].to_numpy().astype("datetime64[ns]"),
                        p["date"].to_numpy().astype("datetime64[ns]"), side="right") - 1
    ok = i >= 0
    sh = np.full(len(p), np.nan)
    asof = np.full(len(p), np.datetime64("NaT", "ns"), dtype="datetime64[ns]")
    sh[ok] = ev["value"].to_numpy()[i[ok]]
    asof[ok] = ev["period_end"].to_numpy().astype("datetime64[ns]")[i[ok]]
    base_date = ev["period_end"]
    if "method" in ev and "filed" in ev:
        base_date = base_date.where(ev["method"] != "WA", ev["filed"])
    # cumulative split product at the base date (splits on/before it are already in the count)
    j = np.searchsorted(p["date"].to_numpy().astype("datetime64[ns]"),
                        base_date.to_numpy().astype("datetime64[ns]")[i[ok]], side="right") - 1
    base = np.where(j >= 0, cum[np.clip(j, 0, None)], 1.0)
    adj = np.full(len(p), np.nan)
    adj[ok] = cum[ok] / base
    shares = sh * adj
    out = pd.DataFrame({"date": p["date"], "shares": shares, "shares_asof": asof, "close": p["close"]})
    out["mcap"] = out["shares"] * out["close"]
    return out[ok].reset_index(drop=True)


def entities(submissions_dir: str | Path, ciks: list[int]) -> pd.DataFrame:
    """(cik, name, sic, is_financial) from submissions JSON; financial = SIC 6000-6999 (current SIC)."""
    rows = []
    for c in ciks:
        p = Path(submissions_dir) / f"CIK{int(c):010d}.json.gz"
        if not p.exists():
            rows.append((int(c), None, None, None))
            continue
        d = load_companyfacts(p)
        sic = pd.to_numeric(d.get("sic"), errors="coerce")
        rows.append((int(c), d.get("name"), None if pd.isna(sic) else int(sic),
                     None if pd.isna(sic) else bool(6000 <= sic <= 6999)))
    return pd.DataFrame(rows, columns=["cik", "name", "sic", "is_financial"]).astype(
        {"cik": "int64", "name": "string", "sic": "Int64", "is_financial": "boolean"})


# --------------------------------------------------------------------------- build


def _sha256(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _git_head() -> str | None:
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True,
                              cwd=Path(__file__).resolve().parent, check=True).stdout.strip()
    except Exception:
        return None


def _latest(pattern: str) -> str:
    files = sorted(glob.glob(pattern))
    if not files:
        raise FileNotFoundError(pattern)
    return files[-1]


def shared_cik_keys(identity: pd.DataFrame) -> set[str]:
    """MAPPED keys whose CIK is also mapped to another key with an overlapping interval."""
    m = identity[identity["status"] == "MAPPED"]
    out: set[str] = set()
    for _, g in m.groupby("cik"):
        rows = list(g[["security_key", "interval_start", "interval_end"]].itertuples(index=False))
        for a in rows:
            for b in rows:
                if a.security_key != b.security_key and a.interval_start <= b.interval_end and b.interval_start <= a.interval_end:
                    out.add(a.security_key)
    return out


def market_cap_table(events: pd.DataFrame, prices_dir: str | Path, assignment: pd.DataFrame,
                     identity: pd.DataFrame) -> pd.DataFrame:
    """Daily (date, key, shares, shares_asof, close, mcap, shared_cik) for every key with shares."""
    tick = dict(zip(assignment["security_key"], assignment["ticker"]))
    shared = shared_cik_keys(identity)
    mapped = identity[identity["status"] == "MAPPED"]
    span = {k: (pd.Timestamp(str(s)), pd.Timestamp(str(e)))
            for k, s, e in zip(mapped["security_key"], mapped["interval_start"], mapped["interval_end"])}
    sh = events[events["field"] == "shares"]
    parts = []
    for key, g in sh.groupby("key", sort=True):
        t = tick.get(key)
        p = Path(prices_dir) / f"{t}.json.gz" if t else None
        if p is None or not p.exists():
            continue
        start, end = span.get(key, (pd.Timestamp(key.rsplit(":", 1)[-1]), pd.Timestamp.max))
        px = read_close_split(p)
        mc = market_cap(g, px[(px["date"] >= start) & (px["date"] <= end)])   # identity interval only
        if mc.empty:
            continue
        mc.insert(1, "key", key)
        mc["shared_cik"] = key in shared
        parts.append(mc)
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(
        columns=["date", "key", "shares", "shares_asof", "close", "mcap", "shared_cik"])


def build(facts_glob: str, identity_glob: str, prices_dir: str, out: Path, *,
          assignment_glob: str | None = None, submissions: str | None = None, mapping: str | None = None) -> dict:
    files = sorted(glob.glob(facts_glob))
    if not files:
        raise FileNotFoundError(facts_glob)
    identity_path = _latest(identity_glob)
    identity = pd.read_parquet(identity_path)
    cal = trading_calendar(prices_dir)
    extra = json.loads(Path(mapping).read_text())["rows"] if mapping else None
    concepts = concept_table([r for r in extra or [] if r.get("accepted")])
    parts, rejected, n_err = [], [], 0
    for i, f in enumerate(files, 1):
        try:
            parts.append(company_events(load_companyfacts(f), cal, concepts, rejected))
        except Exception as e:                      # a malformed file must not stop the build
            n_err += 1
            print(f"error {f}: {e!r}", file=sys.stderr)
        if i % 200 == 0:
            print(f"[{i}/{len(files)}]", flush=True)
    cik_ev = pd.concat(parts, ignore_index=True)
    ev = attach_keys(cik_ev, identity)
    out.mkdir(parents=True, exist_ok=True)
    ev.to_parquet(out / "events.parquet", index=False)
    rej = pd.concat(rejected, ignore_index=True) if rejected else pd.DataFrame(columns=["cik"] + EVENT_COLUMNS[2:])
    rej.to_parquet(out / "rejected.parquet", index=False)
    written = {"events": out / "events.parquet", "rejected": out / "rejected.parquet"}
    if assignment_glob:
        mc = market_cap_table(ev, prices_dir, pd.read_parquet(_latest(assignment_glob)), identity)
        mc.to_parquet(out / "mcap.parquet", index=False)
        written["mcap"] = out / "mcap.parquet"
    if submissions:
        entities(submissions, sorted(cik_ev["cik"].unique())).to_parquet(out / "entities.parquet", index=False)
        written["entities"] = out / "entities.parquet"
    man = {
        "built_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "git_head": _git_head(),
        "inputs": {"facts_glob": facts_glob, "n_facts_files": len(files), "n_errors": n_err,
                   "identity": identity_path, "identity_sha256": _sha256(identity_path),
                   "prices_dir": prices_dir, "calendar_span": [str(cal[0]), str(cal[-1])],
                   "assignment": _latest(assignment_glob) if assignment_glob else None,
                   "submissions": submissions,
                   "mapping": mapping, "mapping_sha256": _sha256(mapping) if mapping else None},
        "concepts": concepts.to_dict("records"),
        "counts": {"events": len(ev), "keys": int(ev["key"].nunique()), "ciks": int(ev["cik"].nunique()),
                   "keys_by_field": {k: int(v) for k, v in ev.groupby("field")["key"].nunique().items()},
                   "shares_wa_events": int(((ev["field"] == "shares") & (ev["method"] == "WA")).sum()),
                   "rejected_by_field": {k: int(v) for k, v in rej.groupby("field").size().items()}},
        "rules": {"shares_floor": SHARES_FLOOR, "shares_fallback": "/".join(WA_SHARES),
                  "scale_fields": sorted(SCALE_FIELDS), "scale_factors": list(_SCALES),
                  "reanchor": {f: _REANCHOR.get(f, 2) for f in sorted(SCALE_FIELDS)}},
        "sha256": {k: _sha256(v) for k, v in written.items()},
    }
    (out / "manifest.json").write_text(json.dumps(man, indent=1, default=str))
    return man


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--facts", required=True, help="glob of companyfacts *.json.gz")
    b.add_argument("--identity", required=True, help="glob of identity_map.parquet (CIK <-> key)")
    b.add_argument("--prices", required=True, help="raw Tiingo dir (<TICKER>.json.gz): calendar, close, splits")
    b.add_argument("--assignment", default=None, help="glob of identity_assignment.parquet (key -> ticker); enables mcap")
    b.add_argument("--submissions", default=None, help="dir of submissions CIK##########.json.gz; enables entities")
    b.add_argument("--mapping", default=None, help="field_mapper JSON; rows with accepted=true extend the rules")
    b.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    man = build(a.facts, a.identity, a.prices, Path(a.out), assignment_glob=a.assignment,
                submissions=a.submissions, mapping=a.mapping)
    print(json.dumps(man["counts"], indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
