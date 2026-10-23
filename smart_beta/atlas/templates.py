"""Template enumeration: economic families as parameterised legacy-JSON expressions."""

from __future__ import annotations

from dataclasses import dataclass
from itertools import product
from typing import Any, Iterator

# --- grids (coarse by default; a fine grid multiplies these) -----------------
A_GRID = (0, 5, 10, 21, 42, 63)                       # TRI ratio skip
B_GRID = (5, 10, 15, 21, 42, 63, 126, 189, 252, 378, 504)
W_RET = (5, 10, 21, 42, 63, 126, 252)                 # ret rolling windows
W_DV = (5, 10, 21, 42, 63, 126, 252)                  # dv rolling windows
W_OHLC = (5, 10, 21, 63)
LAGS = (5, 21)

COARSE = {"A": A_GRID, "B": B_GRID, "W_RET": W_RET, "W_DV": W_DV, "W_OHLC": W_OHLC, "LAGS": LAGS,
          "T4_W": (21, 63, 126, 252), "T5_TRI": ((0, 21), (0, 63), (21, 252), (0, 252)), "T5_DV": ((5, 63), (21, 126), (5, 252)),
          "T6_TRI": ((0, 21), (21, 126), (21, 252), (63, 252)), "T6_DV": ((5, 63), (5, 126), (21, 126), (21, 252))}

FINE = {"A": (0, 3, 5, 10, 15, 21, 42, 63), "B": (5, 10, 15, 21, 30, 42, 63, 84, 126, 189, 252, 378, 504),
        "W_RET": (5, 10, 15, 21, 30, 42, 63, 84, 126, 189, 252), "W_DV": (5, 10, 15, 21, 30, 42, 63, 84, 126, 189, 252),
        "W_OHLC": (5, 10, 15, 21, 42, 63, 126), "LAGS": (5, 21),
        "T4_W": (10, 21, 42, 63, 126, 252),
        "T5_TRI": ((0, 5), (0, 10), (0, 21), (0, 63), (0, 126), (21, 126), (21, 252), (0, 252), (63, 252)),
        "T5_DV": ((5, 21), (5, 63), (10, 63), (21, 126), (5, 252), (21, 252)),
        "T6_TRI": ((0, 10), (0, 21), (5, 21), (21, 63), (21, 126), (21, 252), (63, 252), (0, 252)),
        "T6_DV": ((5, 21), (5, 63), (10, 63), (5, 126), (21, 126), (21, 252), (5, 252), (63, 252))}
GRIDS = {"coarse": COARSE, "fine": FINE}


def F(role: str) -> dict:
    return {"op": "field", "role": role}


def C(v: float) -> dict:
    return {"op": "const", "value": float(v)}


def lag(e: dict, p: int) -> dict:
    return {"op": "lag", "operand": e, "periods": int(p)} if p else e


def roll(fn: str, e: dict, w: int) -> dict:
    return {"op": "rolling", "fn": fn, "operand": e, "window": int(w)}


def cs(fn: str, e: dict) -> dict:
    return {"op": "cross_section", "fn": fn, "operand": e}


def div(a: dict, b: dict) -> dict:
    return {"op": "div", "left": a, "right": b}


def mul(a: dict, b: dict) -> dict:
    return {"op": "mul", "left": a, "right": b}


def sub(a: dict, b: dict) -> dict:
    return {"op": "sub", "left": a, "right": b}


def tri_ratio(a: int, b: int) -> dict:
    return div(lag(F("tri"), a), lag(F("tri"), b))


@dataclass(frozen=True)
class TemplateSpec:
    template: str            # T1 .. T13
    spec_id: str
    params: tuple[tuple[str, Any], ...]
    expression: dict
    certifiable: bool        # inside the P-Q v2.3 SIMPLE_G / STD_X_RANK_G grammar (no OHLC, no sum/min/max)

    def to_legacy_spec(self) -> dict:
        return {"id": self.spec_id, "expression": self.expression, "template": self.template, "params": dict(self.params)}


def enumerate_templates(grid: dict | None = None, *, with_ohlc: bool = True, with_lags: bool = True) -> Iterator[TemplateSpec]:
    g = dict(COARSE, **(grid or {}))
    A, B, WR, WD, WO = g["A"], g["B"], g["W_RET"], g["W_DV"], g["W_OHLC"]

    def emit(t, sid, params, expr, cert):
        base = TemplateSpec(t, sid, tuple(params), expr, cert)
        yield base
        if with_lags and t not in ("T13",):
            for k in g["LAGS"]:
                yield TemplateSpec("T13", f"{sid}__lag{k}", tuple(params) + (("lag", k),), lag(expr, k), cert)

    # T1 TRI ratios (momentum / reversal with skip)
    tri_pairs = [(a, b) for a in A for b in B if a < b]
    for a, b in tri_pairs:
        yield from emit("T1", f"tri_{a}_{b}", [("a", a), ("b", b)], tri_ratio(a, b), True)
    # T2 return statistics
    for w in WR:
        yield from emit("T2", f"ret_std_{w}", [("w", w)], roll("std", F("ret"), w), True)
        yield from emit("T2", f"ret_mean_{w}", [("w", w)], roll("mean", F("ret"), w), True)
    # T3 dollar-volume ratios
    dv_pairs = [(w1, w2) for w1 in WD for w2 in WD if w1 < w2]
    for w1, w2 in dv_pairs:
        yield from emit("T3", f"dv_{w1}_{w2}", [("w1", w1), ("w2", w2)], div(roll("mean", F("dv"), w1), roll("mean", F("dv"), w2)), True)
    # T4 risk-adjusted momentum: TRI ratio / rolling_std(ret, w)
    for (a, b), w in product(tri_pairs, g["T4_W"]):
        yield from emit("T4", f"tri_{a}_{b}_over_std{w}", [("a", a), ("b", b), ("w", w)], div(tri_ratio(a, b), roll("std", F("ret"), w)), True)
    # T5 interactions: TRI ratio x dv ratio
    for (a, b), (w1, w2) in product(g["T5_TRI"], g["T5_DV"]):
        yield from emit("T5", f"tri_{a}_{b}_x_dv_{w1}_{w2}", [("a", a), ("b", b), ("w1", w1), ("w2", w2)],
                        mul(tri_ratio(a, b), div(roll("mean", F("dv"), w1), roll("mean", F("dv"), w2))), True)
    # T6 STD_X_RANK: standardize(TRI ratio) * rank(dv ratio)
    for (a, b), (w1, w2) in product(g["T6_TRI"], g["T6_DV"]):
        yield from emit("T6", f"stdx_tri_{a}_{b}_rank_dv_{w1}_{w2}", [("a", a), ("b", b), ("w1", w1), ("w2", w2)],
                        mul(cs("standardize", tri_ratio(a, b)), cs("rank", div(roll("mean", F("dv"), w1), roll("mean", F("dv"), w2)))), True)
    # T7 events (EA drift and its conditional forms)
    yield from emit("T7", "ear", [], F("event_ear_k_kp1"), True)
    for w in (5, 10, 20, 60):
        yield from emit("T7", f"ear_recent{w}", [("w", w)], mul(F("event_ear_k_kp1"), F(f"event_recent_ea_w{w}")), True)
    yield from emit("T7", "days_since_ea", [], F("event_days_since_ea"), True)
    if with_ohlc:
        # T8 intraday range
        for w in WO:
            yield from emit("T8", f"range_{w}", [("w", w)], roll("mean", F("range"), w), False)
        # T9 overnight / intraday splits
        for w in WO + (126,):
            yield from emit("T9", f"overnight_sum_{w}", [("w", w)], roll("sum", F("overnight"), w), False)
            yield from emit("T9", f"intraday_sum_{w}", [("w", w)], roll("sum", F("intraday"), w), False)
        # T10 close location
        for w in WO:
            yield from emit("T10", f"clv_{w}", [("w", w)], roll("mean", F("clv"), w), False)
        # T11 Garman-Klass volatility (rolling mean of the daily variance term)
        for w in WO + (126,):
            yield from emit("T11", f"gk_{w}", [("w", w)], roll("mean", F("gk_var"), w), False)
        # T12 extremes (lottery): rolling max of daily return / of intraday range
        for w in tuple(w for w in WO if w <= 63):
            yield from emit("T12", f"max_ret_{w}", [("w", w)], roll("max", F("ret"), w), False)
            yield from emit("T12", f"max_range_{w}", [("w", w)], roll("max", F("range"), w), False)


def count_templates(**kw) -> dict[str, int]:
    out: dict[str, int] = {}
    for t in enumerate_templates(**kw):
        out[t.template] = out.get(t.template, 0) + 1
    return dict(sorted(out.items()))
