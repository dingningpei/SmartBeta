"""Build the explore-tier Panel from Dataset v1.2 ``derived`` + ``raw`` sources.

Usage::

    python -m smart_beta.panel.build [--data-store PATH] [--out PATH] [--jobs N]

See ``docs/planning/PANEL_DESIGN.md`` §4 for the steps.  The builder never
opens ``reserve_sealed`` and records every source it read in ``manifest.json``.
"""

from __future__ import annotations

import argparse
import json
import resource
import sys
import time
from datetime import date, timedelta
from multiprocessing import get_context
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from smart_beta.panel.ohlc import read_ohlc
from smart_beta.panel.sources import Sources, fingerprint, panel_id_from, resolve_sources

BUILDER_VERSION = "panel-builder-0.4.0"
EPOCH = date(1970, 1, 1)
EA_EVENT_TYPE = "EA_8K202"
LOOKBACK_SESSIONS = 504
FIRST_RESEARCH_FORMATION = date(2016, 1, 29)
DEVELOPMENT_END = date(2023, 6, 30)


class PanelBuildError(RuntimeError):
    pass


def _d2i(s: pd.Series) -> np.ndarray:
    return (pd.to_datetime(s).values.astype("datetime64[D]").astype(np.int64)).astype(np.int32)


def _log(msg: str, t0: float) -> None:
    print(f"[{time.time() - t0:7.1f}s] {msg}", flush=True)


# --------------------------------------------------------------------------- axes

def _load_axes(src: Sources) -> tuple[np.ndarray, list[str], dict[str, pd.DataFrame]]:
    frames = {}
    for name in ("daily_total_return", "dollar_volume", "total_return_index"):
        frames[name] = pd.read_parquet(src.trusted_inputs / f"{name}.parquet")
    dates = np.unique(np.concatenate([_d2i(frames[n]["row_date"]) for n in ("daily_total_return", "dollar_volume")]))
    keys = sorted(set().union(*(set(frames[n]["security_key"].unique()) for n in frames)))
    # Weak calendar check: weekdays only, no gap longer than a long weekend + holiday (5 days).
    dow = ((dates + 3) % 7)  # 1970-01-01 was a Thursday -> +3 makes Monday == 0
    if (dow >= 5).any():
        raise PanelBuildError("a row_date falls on a weekend")
    gaps = np.diff(dates)
    if gaps.max() > 5:
        raise PanelBuildError(f"session gap of {gaps.max()} days in row_date axis")
    return dates, keys, frames


def _pivot(frame: pd.DataFrame, dates: np.ndarray, kidx: dict[str, int], T: int, K: int) -> np.ndarray:
    out = np.full((T, K), np.nan, dtype=np.float64)
    r = np.searchsorted(dates, _d2i(frame["row_date"]))
    c = frame["security_key"].map(kidx).to_numpy()
    if np.isnan(c.astype(float)).any():
        raise PanelBuildError("unmapped security_key in trusted input")
    out[r, c.astype(np.int64)] = frame["value"].to_numpy(dtype=np.float64)
    return out


def _assert_one_session_lag(frame: pd.DataFrame, dates: np.ndarray, name: str) -> None:
    r = np.searchsorted(dates, _d2i(frame["row_date"]))
    s = _d2i(frame["source_session"])
    prev = np.where(r > 0, dates[np.maximum(r - 1, 0)], -1)
    bad = (r > 0) & (s != prev)
    if bad.any():
        raise PanelBuildError(f"{name}: {int(bad.sum())} rows whose source_session is not the previous session")


# --------------------------------------------------------------------------- ohlc

def _build_ohlc(src: Sources, dates: np.ndarray, keys: list[str], jobs: int, t0: float) -> tuple[dict[str, np.ndarray], dict[str, int], list[Path]]:
    ia = pd.read_parquet(src.identity / "identity_assignment.parquet", columns=["security_key", "ticker", "listed_start", "listed_end"])
    ia = ia[ia["security_key"].isin(keys)].drop_duplicates("security_key").set_index("security_key")
    if len(ia) != len(keys):
        raise PanelBuildError(f"identity rows {len(ia)} != keys {len(keys)}")
    T, K = len(dates), len(keys)
    arrs = {f: np.full((T, K), np.nan, dtype=np.float64) for f in ("open", "high", "low", "close")}
    tasks, raw_files = [], []
    for j, k in enumerate(keys):
        row = ia.loc[k]
        p = src.raw_prices / f"{row['ticker']}.json.gz"
        if not p.is_file():
            raise PanelBuildError(f"raw file missing for {k}: {p}")
        raw_files.append(p)
        tasks.append((j, str(p), str(row["listed_start"]), str(row["listed_end"]), ""))
    n_rows_total = n_rows_dropped = 0
    ctx = get_context("spawn")
    with ctx.Pool(processes=max(1, jobs)) as pool:
        for j, days, vals in pool.imap_unordered(read_ohlc, tasks, chunksize=32):
            n_rows_total += len(days)
            r = np.searchsorted(dates, days)
            ok = (r < T) & (dates[np.minimum(r, T - 1)] == days)
            n_rows_dropped += int((~ok).sum())
            r = r[ok]
            v = vals[ok]
            for i, f in enumerate(("open", "high", "low", "close")):
                arrs[f][r, j] = v[:, i]
    _log(f"ohlc: {n_rows_total} raw rows, {n_rows_dropped} outside the panel axis", t0)
    # Consistency rules (PANEL_DESIGN §2.1): whole row -> NaN.
    o, h, l, c = (arrs[f] for f in ("open", "high", "low", "close"))
    with np.errstate(invalid="ignore"):
        bad = (h < l) | (h < np.maximum(o, c)) | (l > np.minimum(o, c))
    anynan = np.isnan(o) | np.isnan(h) | np.isnan(l) | np.isnan(c)
    present = ~anynan
    bad &= present
    # qc day_flags CORRUPT (OHLC_INCONSISTENT) -> NaN as well
    df = pd.read_parquet(src.qc / "day_flags.parquet", columns=["security_key", "date", "disposition"])
    df = df[(df["disposition"] == "CORRUPT") & df["security_key"].isin(keys)]
    kidx = {k: i for i, k in enumerate(keys)}
    rr = np.searchsorted(dates, _d2i(df["date"]))
    cc = df["security_key"].map(kidx).to_numpy(dtype=np.int64)
    inb = (rr < T) & (dates[np.minimum(rr, T - 1)] == _d2i(df["date"]))
    corrupt = np.zeros((T, K), dtype=bool)
    corrupt[rr[inb], cc[inb]] = True
    kill = bad | corrupt | anynan
    for f in arrs:
        arrs[f][kill] = np.nan
    counts = {
        "ohlc_rows_present": int(present.sum()),
        "ohlc_inconsistent": int(bad.sum()),
        "ohlc_qc_corrupt": int((corrupt & present).sum()),
        "ohlc_partial_nan": int((anynan & (~np.isnan(c))).sum()),
    }
    return arrs, counts, raw_files


def _derive_ohlc(arrs: dict[str, np.ndarray], ret_realized: np.ndarray) -> dict[str, np.ndarray]:
    o, h, l, c = (arrs[f] for f in ("open", "high", "low", "close"))
    with np.errstate(invalid="ignore", divide="ignore"):
        intraday = c / o - 1.0
        overnight = (1.0 + ret_realized) / (1.0 + intraday) - 1.0
        rng = (h - l) / c
        hl = h - l
        clv = np.where(hl > 0, (c - l) / hl, np.nan)
        gk = 0.5 * np.log(h / l) ** 2 - (2.0 * np.log(2.0) - 1.0) * np.log(c / o) ** 2
    return {"intraday": intraday, "overnight": overnight, "range": rng, "clv": clv, "gk_var": gk}


def _lag_one(a: np.ndarray) -> np.ndarray:
    """Row d <- value of row d-1 (one-session information lag); row 0 becomes NaN."""
    out = np.empty_like(a)
    out[0] = np.nan
    out[1:] = a[:-1]
    return out


# --------------------------------------------------------------------------- quarantine overlay

PQ_INPUTS = {"daily_total_return": "ret", "dollar_volume": "dv", "total_return_index": "tri"}


def _build_pq_masks(src: Sources, dates: np.ndarray, kidx: dict[str, int], T: int, K: int) -> tuple[dict[str, np.ndarray], dict[str, int]]:
    """P-Q v2 overlay (quarantine rules Q3): input cells in state QUARANTINED (1) or
    PROPAGATED (2) are masked to NaN before any factor evaluation (legacy
    ``pqv2_evaluation._alias_frames`` / ``quarantine.Overlay.mask``).  Keyed on the
    lagged ``row_date`` grid, exactly like the trusted inputs."""
    st = pd.read_parquet(src.quarantine / "input_states.parquet", columns=["input", "row_date", "security_key", "state"])
    st = st[st["state"].isin([1, 2]) & st["security_key"].isin(kidx)]
    masks = {f: np.zeros((T, K), dtype=bool) for f in PQ_INPUTS.values()}
    counts = {}
    for name, fld in PQ_INPUTS.items():
        sub = st[st["input"] == name]
        r = np.searchsorted(dates, _d2i(sub["row_date"]))
        inb = (r < T) & (dates[np.minimum(r, T - 1)] == _d2i(sub["row_date"]))
        c = sub["security_key"].map(kidx).to_numpy(dtype=np.int64)
        masks[fld][r[inb], c[inb]] = True
        counts[f"pq_masked_{fld}"] = int(masks[fld].sum())
    return masks, counts


# --------------------------------------------------------------------------- universe / events

def _build_universe(src: Sources, dates: np.ndarray, kidx: dict[str, int]) -> dict[str, np.ndarray]:
    fm = pd.read_parquet(src.universe / "formations.parquet")
    fm = fm[fm["partition"] == "DEVELOPMENT"].sort_values("formation_date")
    f_days = _d2i(fm["formation_date"])
    f_rows = np.searchsorted(dates, f_days)
    if not np.array_equal(dates[f_rows], f_days):
        raise PanelBuildError("a DEVELOPMENT formation date is not a panel session")
    u = pd.read_parquet(src.universe / "universe_development.parquet")
    F, K = len(f_rows), len(kidx)
    frow = {int(d): i for i, d in enumerate(f_days)}
    fi = _d2i(u["formation_date"])
    fi = np.array([frow[int(d)] for d in fi])
    ci = u["security_key"].map(kidx)
    if ci.isna().any():
        raise PanelBuildError("universe member not in the key axis")
    ci = ci.to_numpy(dtype=np.int64)
    rank = np.zeros((F, K), dtype=np.int16)
    rank[fi, ci] = u["rank"].to_numpy(dtype=np.int16)
    masks = {}
    for n in (200, 500, 1000):
        m = np.zeros((F, K), dtype=bool)
        m[fi, ci] = u[f"top_{n}"].to_numpy(dtype=bool)
        masks[f"top{n}_m"] = m
    # weekly grid: last session of each ISO week, from the first monthly formation onward
    d0 = int(np.searchsorted(dates, f_days[0]))
    iso = [(EPOCH + timedelta(days=int(x))).isocalendar()[:2] for x in dates[d0:]]
    last_of_week: dict[tuple[int, int], int] = {}
    for off, yw in enumerate(iso):
        last_of_week[yw] = d0 + off
    f_w = np.array(sorted(last_of_week.values()), dtype=np.int32)
    univ_of_w = (np.searchsorted(f_rows, f_w, side="right") - 1).astype(np.int16)
    if (univ_of_w < 0).any():
        raise PanelBuildError("weekly formation before the first monthly universe")
    return {"rank_m": rank, **masks, "formations_m": f_rows.astype(np.int32), "formations_w": f_w, "universe_of_w": univ_of_w}


def _build_events(src: Sources, dates: np.ndarray, kidx: dict[str, int], tri: np.ndarray) -> tuple[dict[str, np.ndarray], dict[str, int]]:
    """P-Q v2.3 §2 event primitives, replicating ``pqv2_events.build_event_inputs``.

    Per key and scenario (K0 = recorded k_session; K1 = next session for a B_e
    event, i.e. one accepted in [15:45, 16:00) America/New_York on a trusted
    session):
    * ``days_since[row]`` = (row-1) - K for the latest event with K + 1 <= row-1
      and K >= row-1-504 (so days >= 1), else NaN;
    * ``ear[row]`` = TRI_dated(K+1) / TRI_dated(K-1) - 1 for that event, where
      TRI_dated(d) is the (unmasked) tri input at the first row_date > d.
    Only ``EA_8K202`` events with a k_session on the grid are usable.
    """
    from datetime import datetime, time
    from zoneinfo import ZoneInfo

    eastern = ZoneInfo("America/New_York")
    b_start, b_end = time(15, 45), time(16, 0)
    T, K = tri.shape
    ev = pd.read_parquet(src.edgar / "events.parquet", columns=["security_key", "event_type", "k_session", "acceptance_et"])
    im = pd.read_parquet(src.edgar / "identity_map.parquet", columns=["security_key"])
    ev = ev[(ev["event_type"] == EA_EVENT_TYPE) & ev["k_session"].notna() & ev["security_key"].isin(set(im["security_key"]) & set(kidx))]
    k_days = _d2i(ev["k_session"])
    kr = np.searchsorted(dates, k_days)
    on_grid = (kr < T) & (dates[np.minimum(kr, T - 1)] == k_days)
    grid_set = set(int(d) for d in dates)

    def is_b_e(text) -> bool:
        if text is None or (isinstance(text, float) and np.isnan(text)):
            return False
        t = str(text).strip()
        if not t:
            return False
        try:
            dt = datetime.fromisoformat(t[:-1] + "+00:00" if t.endswith("Z") else t)
        except ValueError:
            return False
        dt = dt.replace(tzinfo=eastern) if dt.tzinfo is None else dt.astimezone(eastern)
        if (dt.date() - EPOCH).days not in grid_set:
            return False
        return b_start <= dt.time() < b_end

    out = {}
    counts = {}
    for scen in ("K0", "K1"):
        days = np.full((T, K), np.nan, dtype=np.float32)
        ears = np.full((T, K), np.nan, dtype=np.float32)
        by_key: dict[int, set[int]] = {}
        n_shift = 0
        for key, r, ok, acc in zip(ev["security_key"].to_numpy(), kr, on_grid, ev["acceptance_et"].to_numpy()):
            if not ok:
                continue
            pos = int(r)
            if scen == "K1" and is_b_e(acc):
                pos += 1
                n_shift += 1
                if pos >= T:
                    continue
            by_key.setdefault(kidx[key], set()).add(pos)
        for j, poss in by_key.items():
            ks = sorted(poss)
            for a, b in zip(ks, ks[1:] + [T]):
                # rows where this event is the latest observed: K+2 .. (next K)+1, and days <= 504
                lo, hi = a + 2, min(b + 2, T, a + 2 + LOOKBACK_SESSIONS)
                if lo >= hi:
                    continue
                days[lo:hi, j] = (np.arange(lo, hi) - 1 - a).astype(np.float32)
                # TRI_dated(K-1) at row a (first row_date > session a-1), TRI_dated(K+1) at row a+2
                if a - 1 >= 0 and a + 2 < T:
                    low, high = tri[a, j], tri[a + 2, j]
                    if np.isfinite(low) and np.isfinite(high) and low > 0.0:
                        ears[lo:hi, j] = np.float32(high / low - 1.0)
        out[f"ea_days_since_{scen}"] = days
        out[f"ea_ear_{scen}"] = ears
        counts[f"ea_events_{scen}"] = int(sum(len(v) for v in by_key.values()))
        counts[f"ea_keys_{scen}"] = len(by_key)
        if scen == "K1":
            counts["ea_b_e_shifted"] = n_shift
    return out, counts


# --------------------------------------------------------------------------- main build

def build_panel(data_store: Path | str | None = None, out_root: Path | str | None = None, jobs: int = 4) -> Path:
    t0 = time.time()
    src = resolve_sources(data_store)
    out_root = Path(out_root) if out_root else src.data_store / "panel"
    _log(f"sources: {src.trusted_inputs.name}, {src.returns.name}, {src.universe.name}, raw {src.raw_prices.name}", t0)

    dates, keys, frames = _load_axes(src)
    T, K = len(dates), len(keys)
    kidx = {k: i for i, k in enumerate(keys)}
    _log(f"axes: T={T} ({EPOCH + timedelta(days=int(dates[0]))} .. {EPOCH + timedelta(days=int(dates[-1]))}), K={K}", t0)
    if EPOCH + timedelta(days=int(dates[-1])) > DEVELOPMENT_END:
        raise PanelBuildError("panel axis extends past DEVELOPMENT_END")

    inputs: dict[str, np.ndarray] = {}
    for name, fld in (("daily_total_return", "ret"), ("dollar_volume", "dv"), ("total_return_index", "tri")):
        _assert_one_session_lag(frames[name], dates, name)
        inputs[fld] = _pivot(frames[name], dates, kidx, T, K)
    del frames
    _log("trusted inputs pivoted (one-session lag verified)", t0)

    # segments: TRI values must lie inside admitted segments (verified, not re-applied)
    seg = pd.read_parquet(src.trusted_inputs / "segments.parquet")
    seg = seg[seg["security_key"].isin(kidx)]
    adm = np.zeros((T, K), dtype=bool)
    for k, a, b, ok in zip(seg["security_key"], _d2i(seg["anchor_session"]), _d2i(seg["last_session"]), seg["admitted"]):
        if not ok:
            continue
        # Lagged rows: the value observed at session s sits on the first row_date > s.
        lo = int(np.searchsorted(dates, a, side="right"))
        hi = int(np.searchsorted(dates, b, side="right"))
        adm[lo: hi + 1, kidx[k]] = True
    tri_outside = int((~np.isnan(inputs["tri"]) & ~adm).sum())
    if tri_outside:
        raise PanelBuildError(f"{tri_outside} TRI values lie outside admitted segments")
    _log("segments: every TRI value lies inside an admitted segment", t0)

    # realized returns: row s = session s.
    # Base: the trusted (lagged) return shifted back one row.  Authority for the
    # label side: returns/daily_returns.parquet (the D7a observed panel) -- for every
    # key it covers, its VALID rows are the realized returns and every other
    # session is NaN.  The trusted frame drops a terminated name's trailing
    # (zero-return, still VALID) sessions from its admitted segment, so without
    # this override terminal paths would end early (87 keys; e.g. YHOO 2017-06).
    realized = np.empty_like(inputs["ret"])
    realized[:-1] = inputs["ret"][1:]
    realized[-1] = np.nan
    dr = pd.read_parquet(src.returns / "daily_returns.parquet", columns=["security_key", "date", "session_status", "daily_total_return"])
    dr = dr[dr["security_key"].isin(kidx)]
    dcols = np.unique(dr["security_key"].map(kidx).to_numpy(dtype=np.int64))
    realized[:, dcols] = np.nan
    ok = dr[dr["session_status"] == "VALID"]
    r = np.searchsorted(dates, _d2i(ok["date"]))
    inb = (r < T) & (dates[np.minimum(r, T - 1)] == _d2i(ok["date"]))
    realized[r[inb], ok["security_key"].map(kidx).to_numpy(dtype=np.int64)[inb]] = ok["daily_total_return"].to_numpy(dtype=np.float64)[inb]
    n_last_fill = int(len(dcols))
    valid = ~np.isnan(realized)

    # last usable session per key
    qc = pd.read_parquet(src.qc / "security_qc.parquet", columns=["security_key", "last_usable_date"]).set_index("security_key")
    last_session = np.full(K, T, dtype=np.int32)
    n_fallback = 0
    for k, j in kidx.items():
        lu = qc["last_usable_date"].get(k)
        if lu is None or pd.isna(lu):
            nz = np.nonzero(valid[:, j])[0]
            last_session[j] = int(nz[-1]) if len(nz) else -1
            n_fallback += 1
            continue
        d = (pd.Timestamp(lu).to_pydatetime().date() - EPOCH).days
        if d > int(dates[-1]):
            last_session[j] = T
        else:
            last_session[j] = int(np.searchsorted(dates, d, side="right") - 1)
    _log(f"last_session: {n_fallback} keys without last_usable_date (fallback to last valid return)", t0)

    ohlc, ohlc_counts, raw_files = _build_ohlc(src, dates, keys, jobs, t0)
    derived = _derive_ohlc(ohlc, realized)
    for f, a in list(ohlc.items()) + list(derived.items()):
        inputs[f] = _lag_one(a).astype(np.float32)
    _log("ohlc derived and lagged", t0)

    pq_masks, pq_counts = _build_pq_masks(src, dates, kidx, T, K)
    _log(f"quarantine overlay: {pq_counts}", t0)
    uni = _build_universe(src, dates, kidx)
    _log(f"universe: {len(uni['formations_m'])} monthly, {len(uni['formations_w'])} weekly formations", t0)
    ea_fields, ea_counts = _build_events(src, dates, kidx, inputs["tri"])
    inputs.update(ea_fields)
    _log(f"events: {ea_counts}", t0)

    fp = fingerprint(src, raw_files)
    pid = panel_id_from(fp, BUILDER_VERSION)
    root = out_root / pid
    for sub in ("axes", "inputs", "realized", "universe"):
        (root / sub).mkdir(parents=True, exist_ok=True)
    np.save(root / "axes" / "dates.npy", dates.astype(np.int32))
    (root / "axes" / "keys.json").write_text(json.dumps(keys))
    for n in ("formations_m", "formations_w", "universe_of_w"):
        np.save(root / "axes" / f"{n}.npy", uni[n])
    for f, a in inputs.items():
        np.save(root / "inputs" / f"{f}.npy", a)
    for f, m in pq_masks.items():
        np.save(root / "inputs" / f"pq_mask_{f}.npy", m)
    np.save(root / "realized" / "ret.npy", realized)
    np.save(root / "realized" / "valid.npy", valid)
    np.save(root / "realized" / "last_session.npy", last_session)
    for n in ("rank_m", "top200_m", "top500_m", "top1000_m"):
        np.save(root / "universe" / f"{n}.npy", uni[n])
    elapsed = time.time() - t0
    maxrss_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024 ** 2 if sys.platform == "darwin" else 1024)
    manifest: dict[str, Any] = {
        "panel_id": pid,
        "builder_version": BUILDER_VERSION,
        "built_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "design": "docs/planning/PANEL_DESIGN.md",
        "sources": {
            "trusted_inputs": str(src.trusted_inputs), "returns": str(src.returns), "universe": str(src.universe),
            "identity": str(src.identity), "qc": str(src.qc), "quarantine": str(src.quarantine), "edgar": str(src.edgar), "raw_prices": str(src.raw_prices),
            "contract": str(src.contract) if src.contract else None,
        },
        "fingerprint": fp,
        "dims": {"T": T, "K": K, "first_date": str(EPOCH + timedelta(days=int(dates[0]))), "last_date": str(EPOCH + timedelta(days=int(dates[-1]))),
                 "formations_m": int(len(uni["formations_m"])), "formations_w": int(len(uni["formations_w"]))},
        "fields": {"inputs": sorted(inputs), "pq_masks": sorted(f"pq_mask_{f}" for f in pq_masks), "realized": ["ret", "valid", "last_session"], "universe": ["rank_m", "top200_m", "top500_m", "top1000_m"]},
        "pq_overlay": "inputs/pq_mask_{tri,ret,dv}: P-Q v2 states 1 (QUARANTINED) and 2 (PROPAGATED); apply as NaN before evaluation to match legacy B series",
        "lag": "inputs row d = value known at close(d-1) (contract §11.1); realized row d = session d (daily_returns VALID rows for covered keys, trusted-shifted elsewhere)",
        "ohlc_status": "LIVE_RECORDED / NOT_CERTIFIED (contract §7); within-day ratios only, unadjusted",
        "qc": {**ohlc_counts, **ea_counts, **pq_counts, "tri_outside_admitted_segments": tri_outside, "last_session_fallback": n_fallback, "realized_keys_from_daily_returns": n_last_fill},
        "build": {"elapsed_s": round(elapsed, 1), "max_rss_mb": round(maxrss_mb, 1), "jobs": jobs},
        "excludes": "reserve_sealed never opened; axis ends at DEVELOPMENT_END",
    }
    (root / "manifest.json").write_text(json.dumps(manifest, indent=2))
    _log(f"wrote {root}  ({elapsed:.0f}s, max RSS {maxrss_mb:.0f} MB)", t0)
    return root


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data-store", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--jobs", type=int, default=4)
    a = ap.parse_args(argv)
    build_panel(a.data_store, a.out, a.jobs)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
