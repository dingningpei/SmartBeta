"""Whole-share execution of a target portfolio at a given account size (campaigns/3.md §8).

The account size is a run-time input and is never stored by this module.  Positions are simulated as
weights of the account; rounding uses the unadjusted close, so one share is one real share.  No share
ledger: each formation the account is taken to be ``account`` again."""

from __future__ import annotations

import numpy as np
import pandas as pd

from smart_beta.portfolio import construct, costs

BAND = 1e-3                                      # no order for a change under this share of the account, unless it opens or closes a position


def whole_shares(target: pd.Series, held: pd.Series, price: pd.Series | None, account: float, band: float = BAND,
                 lot_dollars: float | None = None) -> tuple[pd.Series, pd.Series]:
    """(weights after trading, traded weight per order).  ``target`` and ``held`` are key-indexed weights,
    ``price`` the unadjusted close.  A name is ordered when target and holding differ by at least half a
    share and the order opens, closes or moves at least ``band`` of the account.  If the result exceeds
    the account, shares come off the names furthest above target; cash left over buys whole shares of the
    names furthest below target while one is affordable.  A name without a price is
    not rounded.  ``lot_dollars`` replaces the share price as the smallest tradable amount of every name
    (fractional shares: the broker's minimum order), and ``price`` is then unused."""
    idx = target.index.union(held.index)
    t, h = target.reindex(idx).fillna(0.0), held.reindex(idx).fillna(0.0)
    lot = pd.Series(lot_dollars / account, index=idx) if lot_dollars else (price.reindex(idx) / account).fillna(0.0)
    want = t.where(lot <= 0, np.floor(t / lot.where(lot > 0, 1.0) + 0.5) * lot)
    diff = (want - h).abs()
    trade = ((diff >= 0.5 * lot - 1e-15) & (diff > 0) & ((want == 0) | (h == 0) | (diff >= band))) | ((want == 0) & (h > 0))
    new = want.where(trade, h)
    while new.sum() > 1 + 1e-12:
        over = (new - t).where((lot > 0) & (new >= lot - 1e-15), -np.inf)
        k = over.idxmax()
        if not np.isfinite(over[k]):
            break
        shares = max(1.0, np.floor(min(new.sum() - 1, max(over[k], 0.0)) / lot[k]))   # in one step: this name's overage or the whole excess
        new[k] -= shares * lot[k]
        trade[k] = True
    new = new.clip(lower=0.0)
    while True:                                                    # idle cash buys the names furthest below target
        cash = 1.0 - float(new.sum())
        short = (t - new).where((lot > 0) & (lot <= cash), -np.inf)
        k = short.idxmax() if len(short) else None
        if k is None or not short[k] > 0:
            break
        new[k] += max(1.0, np.floor(min(cash, short[k]) / lot[k])) * lot[k]
        trade[k] = True
    traded = (new - h).abs()[trade]
    return new[new > 0], traded[traded > 0]


def run(m: pd.DataFrame, targets: dict, raw_px: pd.Series | None, account: float, band: float = BAND,
        lot_dollars: float | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Monthly series and the executed weights (date, key, w) of ``targets`` traded in whole shares.
    Same conventions as ``backtest.run``; cash earns nothing.  ``raw_px`` is (date, key)-indexed."""
    idx = m.set_index(["date", "key"])
    bench = construct.benchmark(m)
    ret, dv = idx["ret_fwd"], idx["dv63"]
    at = lambda s, d, keys: s.reindex(pd.MultiIndex.from_product([[d], keys])).droplevel(0)
    rows, held, out = [], pd.Series(dtype=float), {}
    for d, w in targets.items():
        w = w[w > 0]
        px = None if lot_dollars else at(raw_px, d, w.index.union(held.index))
        new, traded = whole_shares(w, held, px, account, band, lot_dollars)
        cost = float((traded.to_numpy() * costs.one_way(at(dv, d, traded.index).to_numpy())).sum())
        r = at(ret, d, new.index)
        ok = r.notna()
        cash = 1.0 - float(new.sum())
        base = float(new[ok].sum()) + cash
        b = bench[bench["date"] == d].set_index("key")["w"]
        rb = at(ret, d, b.index)
        okb = rb.notna()
        rows.append({"month": d.to_period("M") + 1, "gross": float((new[ok] * r[ok]).sum() / base), "cost": cost,
                     "bench": float((b[okb] * rb[okb]).sum() / b[okb].sum()), "turnover": float(traded.sum() / 2),
                     "names": len(new), "orders": len(traded), "cash": cash,
                     "off_target": float(new.sub(w, fill_value=0.0).abs().sum() / 2)})
        val = new[ok] * (1 + r[ok])
        held = val / (float(val.sum()) + cash)
        out[d] = new
    s = pd.DataFrame(rows).set_index("month")
    s["net"] = s["gross"] - s["cost"]
    s["active_gross"], s["active"] = s["gross"] - s["bench"], s["net"] - s["bench"]
    return s, pd.concat(out, names=["date", "key"]).rename("w").reset_index()
