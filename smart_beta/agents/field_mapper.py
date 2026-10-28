"""XBRL concept -> standard field mapping: rules for the frequent names, an LLM for the long tail.

The rule table lives in ``smart_beta.data.sources.edgar_fields.FIELDS``.  This module finds
where the rules leave gaps and proposes extra concepts:

1. **scan** every 10-K in the archive.  A filing's report period is the latest ``end`` among its
   facts.  A field is *covered* in that filing when a rule concept has a fact for the report
   period (a ~12-month duration for flows, an instant for stocks).  For each uncovered
   (filing, field), the concepts in that filing with the right period shape whose name or label
   passes a broad keyword filter become candidates.  Candidates are aggregated per concept
   across companies (concept names are shared by every filer, so the map is global).
2. **classify** the candidates.  The LLM sees only the concept name, its taxonomy label and
   description, the period type and the field definitions: no company, ticker, value,
   date or return (CLAUDE.md §3.6).  It returns a field or ``none``, a confidence and a reason.
3. **map** = ``edgar_field_map.json`` (in the repo, next to edgar_fields.py).  A row is
   ``accepted`` when a human verdict says so, or when the LLM gives a field with confidence
   >= ``ACCEPT``.  ``edgar_fields build --mapping`` uses accepted rows after the rules.
4. **gold**: the ``REVIEW_N`` lowest-confidence LLM rows go to ``field_mapper_gold.json`` with an
   empty ``verdict`` for a human to fill (a field name or ``none``).  Filled verdicts override the
   LLM in the map and are the regression set (``regress``) for later prompt or model changes.

Totals only: a company that reports revenue as components (e.g. food + franchise revenue) and no
total stays uncovered; sums of components are out of scope for v1.

Usage (from main/):

    .venv/bin/python -m smart_beta.agents.field_mapper scan \
        --facts '../data_store/edgar_fundamentals/raw/companyfacts/*.json.gz' --out ../data_store/edgar_fundamentals/mapper
    .venv/bin/python -m smart_beta.agents.field_mapper classify --scan ../data_store/edgar_fundamentals/mapper \
        [--max-concepts 300] [--model claude-opus-5-5] [--dry-run]
    .venv/bin/python -m smart_beta.agents.field_mapper review      # writes / extends the gold sheet
    .venv/bin/python -m smart_beta.agents.field_mapper regress     # map vs filled gold verdicts
"""

from __future__ import annotations

import argparse
import glob
import json
import re
import sys
from datetime import date
from pathlib import Path
from typing import Callable, Iterable

import pandas as pd

from smart_beta.data.sources.edgar_fields import FIELDS, concept_table, load_companyfacts

HERE = Path(__file__).resolve().parent
MAP_PATH = HERE.parent / "data" / "sources" / "edgar_field_map.json"
GOLD_PATH = HERE / "field_mapper_gold.json"
ACCEPT = 0.8
REVIEW_N = 30
DEFAULT_MODEL = "claude-opus-5-5"

ANNUAL_FORMS = frozenset({"10-K", "10-KT"})

# broad name/label filter per field: only decides what the LLM is shown, never what is accepted
KEYWORDS: dict[str, re.Pattern] = {
    "revenue": re.compile(r"revenue|sales", re.I),
    "cogs": re.compile(r"cost", re.I),
    "sga": re.compile(r"administrative|selling|marketing|overhead", re.I),
    "interest_expense": re.compile(r"interest", re.I),
    "net_income": re.compile(r"net ?income|profit ?loss|net ?earnings|net ?loss", re.I),
    "cfo": re.compile(r"operating ?activities", re.I),
    "operating_income": re.compile(r"operating ?(income|profit|loss)|income ?from ?operations", re.I),
    "total_assets": re.compile(r"assets", re.I),
    "equity": re.compile(r"equity", re.I),
    "lt_debt": re.compile(r"debt|borrowing|notes ?payable", re.I),
}
EXCLUDE = re.compile(r"PerShare|Percent|Ratio|Policy|TextBlock|IncreaseDecrease|Proceeds|Payments|Repayments|"
                     r"Tax|Deferred|FairValue|Unrecognized|Segment|Weighted|ProForma|BusinessAcquisition|"
                     r"Discontinued|Disposal|Gain|Loss(es)?OnExtinguishment|Amortization$|"
                     r"Noncontrolling|MinorityInterest|Securities|AvailableForSale|HeldToMaturity|Capitalized|"
                     r"InterestPaid|DefinedBenefit|DefinedContribution|Sharebased|ShareBased|Lease(Cost|Expense)?$|"
                     r"Receivable|Maturities|Allowance|Impairment", re.I)


# --------------------------------------------------------------------------- scan


def _facts_long(cf: dict, units: tuple[str, ...] = ("USD",)) -> pd.DataFrame:
    rows = []
    for tax, concepts in cf.get("facts", {}).items():
        for name, node in concepts.items():
            for u in units:
                for x in node.get("units", {}).get(u, []):
                    if x.get("form") in ANNUAL_FORMS:
                        rows.append((tax, name, x.get("start"), x["end"], x["accn"], x["filed"]))
    df = pd.DataFrame(rows, columns=["taxonomy", "concept", "start", "end", "accn", "filed"])
    for c in ("start", "end", "filed"):
        df[c] = pd.to_datetime(df[c])
    return df


def _labels(cf: dict) -> dict[tuple[str, str], tuple[str, str]]:
    return {(t, c): (n.get("label") or "", n.get("description") or "")
            for t, cs in cf.get("facts", {}).items() for c, n in cs.items()}


def scan_company(cf: dict, concepts: pd.DataFrame | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(coverage, candidates) for one company.

    coverage: one row per (accn, field): report_end, covered.
    candidates: one row per (accn, field, concept) that could fill an uncovered field.
    """
    concepts = concept_table() if concepts is None else concepts
    cik = int(cf.get("cik", -1))
    df = _facts_long(cf)
    if df.empty:
        return pd.DataFrame(), pd.DataFrame()
    days_all = (df["end"] - df["start"]).dt.days + 1
    # report period: latest end among ~12-month durations carried by at least half as many facts as
    # the best-populated end (a 10-K has ~equal counts for 3 years; a stray forward-dated fact has few)
    yr = df[days_all.between(350, 380)]
    n = yr.groupby(["accn", "end"]).size().rename("n").reset_index()
    n = n[n["n"] >= 0.5 * n.groupby("accn")["n"].transform("max")]
    rep = n.groupby("accn")["end"].max().rename("report_end").to_frame()
    rep["report_filed"] = df.groupby("accn")["filed"].min()
    df = df.join(rep, on="accn", how="inner")
    at_end = df[df["end"] == df["report_end"]]
    days = (at_end["end"] - at_end["start"]).dt.days + 1
    annual = at_end[days.between(350, 380)]
    instant = at_end[at_end["start"].isna()]
    have = {
        "flow": set(zip(annual["accn"], annual["taxonomy"], annual["concept"])),
        "stock": set(zip(instant["accn"], instant["taxonomy"], instant["concept"])),
    }
    labels = _labels(cf)
    ruled = set(zip(concepts["taxonomy"], concepts["concept"]))      # already mapped to some field
    cov, cand = [], []
    for field, spec in FIELDS.items():
        if spec.kind == "shares":
            continue                                   # dei only; nothing to map
        shape = "flow" if spec.kind == "flow" else "stock"
        mapped = {(t, c) for t, c in concepts.loc[concepts["field"] == field, ["taxonomy", "concept"]].itertuples(index=False)}
        pool = annual if shape == "flow" else instant
        for accn, r in rep.iterrows():
            ok = any((accn, t, c) in have[shape] for t, c in mapped)
            cov.append((cik, accn, r["report_end"], r["report_filed"], field, ok))
            if ok:
                continue
            for t, c in set(zip(pool.loc[pool["accn"] == accn, "taxonomy"], pool.loc[pool["accn"] == accn, "concept"])):
                lab = labels.get((t, c), ("", ""))[0]
                if (t, c) in ruled or EXCLUDE.search(c) or not (KEYWORDS[field].search(c) or KEYWORDS[field].search(lab)):
                    continue
                cand.append((cik, accn, field, t, c))
    coverage = pd.DataFrame(cov, columns=["cik", "accn", "report_end", "filed", "field", "covered"])
    candidates = pd.DataFrame(cand, columns=["cik", "accn", "field", "taxonomy", "concept"])
    if not candidates.empty:
        lab = candidates.apply(lambda r: labels.get((r["taxonomy"], r["concept"]), ("", "")), axis=1)
        candidates["label"] = [x[0] for x in lab]
        candidates["description"] = [x[1] for x in lab]
        candidates["period"] = candidates["field"].map(lambda f: "duration" if FIELDS[f].kind == "flow" else "instant")
    return coverage, candidates


def scan(files: Iterable[str], concepts: pd.DataFrame | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    covs, cands = [], []
    for i, f in enumerate(files, 1):
        try:
            c, k = scan_company(load_companyfacts(f), concepts)
        except Exception as e:
            print(f"error {f}: {e!r}", file=sys.stderr)
            continue
        covs.append(c)
        cands.append(k)
        if i % 200 == 0:
            print(f"[{i}] scanned", flush=True)
    if not any(not c.empty for c in covs):
        raise ValueError("no 10-K facts in any file")
    cov = pd.concat([c for c in covs if not c.empty], ignore_index=True)
    cand = pd.concat([c for c in cands if not c.empty], ignore_index=True) if any(not c.empty for c in cands) \
        else pd.DataFrame(columns=["cik", "accn", "field", "taxonomy", "concept", "label", "description", "period"])
    return cov, cand


def long_tail(candidates: pd.DataFrame) -> pd.DataFrame:
    """One row per (taxonomy, concept, period): how many companies / gap filings it could fill."""
    if candidates.empty:
        return pd.DataFrame(columns=["taxonomy", "concept", "period", "label", "description", "fields",
                                     "n_companies", "n_gap_filings"])
    g = candidates.groupby(["taxonomy", "concept", "period"])
    out = g.agg(label=("label", "first"), description=("description", "first"),
                fields=("field", lambda s: sorted(set(s))), n_companies=("cik", "nunique"),
                n_gap_filings=("accn", "nunique")).reset_index()
    return out.sort_values(["n_companies", "n_gap_filings", "concept"], ascending=[False, False, True]).reset_index(drop=True)


def coverage_summary(coverage: pd.DataFrame) -> pd.DataFrame:
    """Share of 10-K filings with a rule value, per field (filings and companies)."""
    g = coverage.groupby("field")
    return pd.DataFrame({"filings": g.size(), "covered_share": g["covered"].mean().round(3),
                         "companies_any_gap": coverage[~coverage["covered"]].groupby("field")["cik"].nunique()}) \
        .fillna({"companies_any_gap": 0}).astype({"companies_any_gap": int})


# --------------------------------------------------------------------------- classify


def _field_menu() -> str:
    lines = []
    for f in FIELDS.values():
        if f.kind == "shares":
            continue
        shape = "duration (flow)" if f.kind == "flow" else "instant (balance)"
        lines.append(f"- {f.name} [{shape}]: {f.definition}")
    return "\n".join(lines)


SYSTEM = """You map US-GAAP XBRL concepts to a fixed set of standard financial-statement fields.
You see only a concept's name, taxonomy label, description and period type. Choose the one field whose
definition the concept measures as a complete total for the reporting entity. Answer "none" when the
concept is a component, a subtotal of a different line, a per-share or ratio item, a segment or
geographic split, a different statement line, or when it could only match after adding other lines.
A duration concept can only map to a duration field; an instant concept only to an instant field.
Confidence is your probability that the mapping is right for a typical filer that reports this concept
instead of the standard concept; use low values when the concept is often a component for some filers."""


def _schema(n_fields: list[str]) -> dict:
    return {"type": "object", "additionalProperties": False, "required": ["results"],
            "properties": {"results": {"type": "array", "items": {
                "type": "object", "additionalProperties": False,
                "required": ["id", "field", "confidence", "reason"],
                "properties": {"id": {"type": "integer"}, "field": {"type": "string", "enum": n_fields + ["none"]},
                               "confidence": {"type": "number"}, "reason": {"type": "string"}}}}}}


def prompt_for(batch: list[dict]) -> str:
    items = [{"id": i, "concept": f"{b['taxonomy']}:{b['concept']}", "label": b["label"],
              "description": b["description"], "period_type": b["period"]} for i, b in enumerate(batch)]
    return ("Fields:\n" + _field_menu() + "\n\nConcepts (JSON):\n" + json.dumps(items, indent=1) +
            "\n\nReturn one result per concept id.")


class AnthropicClassifier:
    """Blind batch classifier on the Claude API (credentials from the environment)."""

    def __init__(self, model: str = DEFAULT_MODEL, effort: str = "medium"):
        import anthropic

        self.client = anthropic.Anthropic()
        self.model = model
        self.effort = effort

    def __call__(self, batch: list[dict]) -> list[dict]:
        fields = [f.name for f in FIELDS.values() if f.kind != "shares"]
        resp = self.client.beta.messages.create(
            model=self.model, max_tokens=16000, system=SYSTEM,
            betas=["server-side-fallback-2026-07-01"], fallbacks="default",
            output_config={"effort": self.effort, "format": {"type": "json_schema", "schema": _schema(fields)}},
            messages=[{"role": "user", "content": prompt_for(batch)}],
        )
        if resp.stop_reason == "refusal":
            raise RuntimeError(f"refused: {getattr(resp, 'stop_details', None)}")
        text = next(b.text for b in resp.content if b.type == "text")
        return json.loads(text)["results"]


def classify(tail: pd.DataFrame, classifier: Callable[[list[dict]], list[dict]], *, model: str,
             batch_size: int = 40, today: str | None = None) -> list[dict]:
    """Map rows for the long-tail concepts; LLM answers are validated against the period type."""
    today = today or date.today().isoformat()
    recs = tail.to_dict("records")
    out = []
    for s in range(0, len(recs), batch_size):
        batch = recs[s:s + batch_size]
        res = {int(r["id"]): r for r in classifier(batch)}
        for i, b in enumerate(batch):
            r = res.get(i, {"field": "none", "confidence": 0.0, "reason": "no answer"})
            field = r["field"] if r["field"] in FIELDS else "none"
            shape_ok = field == "none" or (FIELDS[field].kind == "flow") == (b["period"] == "duration")
            conf = min(max(float(r.get("confidence", 0.0)), 0.0), 1.0)
            field, conf = (field, round(conf, 3)) if shape_ok else ("none", 0.0)
            out.append({"taxonomy": b["taxonomy"], "concept": b["concept"], "period": b["period"],
                        "label": b["label"], "field": field, "confidence": conf,
                        "llm_field": field, "llm_confidence": conf,
                        "reason": r.get("reason", "") if shape_ok else f"period mismatch ({r['field']})",
                        "source": "llm", "model": model, "date": today,
                        "n_companies": int(b["n_companies"]), "n_gap_filings": int(b["n_gap_filings"])})
        print(f"classified {min(s + batch_size, len(recs))}/{len(recs)}", flush=True)
    return out


# --------------------------------------------------------------------------- map, gold, regression


def load_json(path: Path, default: dict) -> dict:
    return json.loads(path.read_text()) if path.exists() else default


def apply_gold(rows: list[dict], gold: dict) -> list[dict]:
    """Effective field = human verdict if any, else the LLM answer; ``accepted`` recomputed."""
    verdict = {(g["taxonomy"], g["concept"]): g["verdict"] for g in gold.get("items", []) if g.get("verdict")}
    out = []
    for r in rows:
        r = dict(r)
        v = verdict.get((r["taxonomy"], r["concept"]))
        if v is not None:
            r.update(field=v, source="human", confidence=1.0)
        else:
            r.update(field=r["llm_field"], source="llm", confidence=r["llm_confidence"])
        r["accepted"] = r["field"] != "none" and (r["source"] == "human" or r["confidence"] >= ACCEPT)
        out.append(r)
    return out


def merge_rows(old: list[dict], new: list[dict]) -> list[dict]:
    """New LLM answers replace old ones for the same concept (verdicts are re-applied by apply_gold)."""
    keep = {(r["taxonomy"], r["concept"]): r for r in old}
    for r in new:
        keep[(r["taxonomy"], r["concept"])] = r
    return sorted(keep.values(), key=lambda r: (-r.get("n_companies", 0), r["concept"]))


def review_items(rows: list[dict], gold: dict, n: int = REVIEW_N) -> dict:
    """Extend the gold sheet with the n lowest-confidence LLM rows not yet on it."""
    have = {(g["taxonomy"], g["concept"]) for g in gold.get("items", [])}
    llm = sorted((r for r in rows if (r["taxonomy"], r["concept"]) not in have),
                 key=lambda r: (r["llm_confidence"], -r.get("n_companies", 0)))
    items = list(gold.get("items", []))
    for r in llm[:max(0, n - len(items))]:
        items.append({"taxonomy": r["taxonomy"], "concept": r["concept"], "label": r["label"], "period": r["period"],
                      "llm_field": r["llm_field"], "llm_confidence": r["llm_confidence"], "llm_reason": r["reason"],
                      "verdict": None})
    return {"note": "verdict: one of " + ", ".join(f for f in FIELDS if f != "shares") + ", or none", "items": items}


def regress(rows: list[dict], gold: dict) -> dict:
    """Agreement of the map's current LLM answers with the filled gold verdicts."""
    llm = {(r["taxonomy"], r["concept"]): r["llm_field"] for r in rows}
    done = [g for g in gold.get("items", []) if g.get("verdict")]
    hits = [(g, llm[(g["taxonomy"], g["concept"])]) for g in done if (g["taxonomy"], g["concept"]) in llm]
    agree = sum(1 for g, f in hits if f == g["verdict"])
    return {"filled": len(done), "compared": len(hits), "agree": agree,
            "agreement": round(agree / len(hits), 3) if hits else None,
            "disagreements": [{"concept": g["concept"], "llm": f, "verdict": g["verdict"]}
                              for g, f in hits if f != g["verdict"]]}


# --------------------------------------------------------------------------- CLI


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scan")
    s.add_argument("--facts", required=True)
    s.add_argument("--out", required=True)
    c = sub.add_parser("classify")
    c.add_argument("--scan", required=True, help="scan output dir (long_tail.parquet)")
    c.add_argument("--max-concepts", type=int, default=300)
    c.add_argument("--min-companies", type=int, default=1)
    c.add_argument("--model", default=DEFAULT_MODEL)
    c.add_argument("--effort", default="medium")
    c.add_argument("--redo", action="store_true", help="reclassify concepts already in the map (after a prompt/model change)")
    c.add_argument("--dry-run", action="store_true", help="print the first prompt and the batch count, call nothing")
    sub.add_parser("review")
    sub.add_parser("regress")
    a = ap.parse_args(argv)

    if a.cmd == "scan":
        files = sorted(glob.glob(a.facts))
        cov, cand = scan(files)
        out = Path(a.out)
        out.mkdir(parents=True, exist_ok=True)
        cov.to_parquet(out / "coverage.parquet", index=False)
        cand.to_parquet(out / "candidates.parquet", index=False)
        tail = long_tail(cand)
        tail.to_parquet(out / "long_tail.parquet", index=False)
        print(coverage_summary(cov).to_string())
        print(f"\nlong tail: {len(tail)} concepts")
        print(tail.head(40)[["concept", "period", "fields", "n_companies", "n_gap_filings"]].to_string())
        return 0

    gold = load_json(GOLD_PATH, {"items": []})
    mp = load_json(MAP_PATH, {"rows": []})
    if a.cmd == "classify":
        tail = pd.read_parquet(Path(a.scan) / "long_tail.parquet")
        done = set() if a.redo else {(r["taxonomy"], r["concept"]) for r in mp["rows"]}
        tail = tail[(tail["n_companies"] >= a.min_companies) &
                    ~tail.apply(lambda r: (r["taxonomy"], r["concept"]) in done, axis=1)].head(a.max_concepts)
        print(f"{len(tail)} concepts to classify in {-(-len(tail) // 40)} calls to {a.model}")
        if a.dry_run or tail.empty:
            if len(tail):
                print(prompt_for(tail.head(40).to_dict("records"))[:4000])
            return 0
        rows = classify(tail, AnthropicClassifier(a.model, a.effort), model=a.model)
        mp = {"accept_threshold": ACCEPT, "rows": apply_gold(merge_rows(mp["rows"], rows), gold)}
        MAP_PATH.write_text(json.dumps(mp, indent=1) + "\n")
        print(f"map: {len(mp['rows'])} rows, {sum(r['accepted'] for r in mp['rows'])} accepted -> {MAP_PATH}")
        return 0
    if a.cmd == "review":
        g = review_items(mp["rows"], gold)
        GOLD_PATH.write_text(json.dumps(g, indent=1) + "\n")
        mp["rows"] = apply_gold(mp["rows"], g)
        MAP_PATH.write_text(json.dumps(mp, indent=1) + "\n")
        print(f"gold sheet: {len(g['items'])} items, {sum(1 for x in g['items'] if x['verdict'])} filled -> {GOLD_PATH}")
        return 0
    if a.cmd == "regress":
        print(json.dumps(regress(mp["rows"], gold), indent=1))
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
