"""Expression AST (legacy-compatible JSON in, immutable nodes out)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

BINARY = ("add", "sub", "mul", "div")
ROLLING_FNS = ("mean", "sum", "std", "min", "max")
CROSS_FNS = ("rank", "standardize")


class ExprError(ValueError):
    pass


@dataclass(frozen=True)
class Expr:
    op: str
    role: str | None = None            # field
    value: float | None = None         # const
    left: "Expr | None" = None         # binary
    right: "Expr | None" = None
    operand: "Expr | None" = None      # lag / rolling / cross_section
    periods: int | None = None         # lag
    fn: str | None = None              # rolling / cross_section
    window: int | None = None          # rolling

    def children(self) -> tuple["Expr", ...]:
        return tuple(c for c in (self.left, self.right, self.operand) if c is not None)

    def roles(self) -> set[str]:
        out: set[str] = set()
        stack = [self]
        while stack:
            n = stack.pop()
            if n.op == "field":
                out.add(n.role)  # type: ignore[arg-type]
            stack.extend(n.children())
        return out

    def lookback(self) -> int:
        """Maximum number of past sessions the expression depends on."""
        if self.op in ("field", "const"):
            return 0
        if self.op == "lag":
            return self.periods + self.operand.lookback()  # type: ignore[operator, union-attr]
        if self.op == "rolling":
            return self.window - 1 + self.operand.lookback()  # type: ignore[operator, union-attr]
        if self.op == "cross_section":
            return self.operand.lookback()  # type: ignore[union-attr]
        return max(self.left.lookback(), self.right.lookback())  # type: ignore[union-attr]

    def to_dict(self) -> dict[str, Any]:
        if self.op == "field":
            return {"op": "field", "role": self.role}
        if self.op == "const":
            return {"op": "const", "value": self.value}
        if self.op in BINARY:
            return {"op": self.op, "left": self.left.to_dict(), "right": self.right.to_dict()}  # type: ignore[union-attr]
        if self.op == "lag":
            return {"op": "lag", "operand": self.operand.to_dict(), "periods": self.periods}  # type: ignore[union-attr]
        if self.op == "rolling":
            return {"op": "rolling", "fn": self.fn, "operand": self.operand.to_dict(), "window": self.window}  # type: ignore[union-attr]
        return {"op": "cross_section", "fn": self.fn, "operand": self.operand.to_dict()}  # type: ignore[union-attr]


def parse(payload: Mapping[str, Any] | str) -> Expr:
    """Parse a legacy expression dict (a bare string is a field reference)."""
    if isinstance(payload, str):
        return Expr(op="field", role=payload)
    if not isinstance(payload, Mapping) or "op" not in payload:
        raise ExprError(f"not an expression payload: {payload!r}")
    op = payload["op"]
    if op == "field":
        return Expr(op="field", role=str(payload["role"]))
    if op in ("const", "literal"):
        v = float(payload["value"])
        if v != v or v in (float("inf"), float("-inf")):
            raise ExprError("const must be finite")
        return Expr(op="const", value=v + 0.0)
    if op in BINARY:
        return Expr(op=op, left=parse(payload["left"]), right=parse(payload["right"]))
    if op == "lag":
        p = int(payload["periods"])
        if p < 0:
            raise ExprError("lag periods must be >= 0")
        return Expr(op="lag", operand=parse(payload["operand"]), periods=p)
    if op == "rolling":
        fn = str(payload["fn"])
        if fn not in ROLLING_FNS:
            raise ExprError(f"unknown rolling fn {fn!r}")
        w = int(payload["window"])
        if w < 1:
            raise ExprError("rolling window must be >= 1")
        return Expr(op="rolling", fn=fn, operand=parse(payload["operand"]), window=w)
    if op == "cross_section":
        fn = str(payload["fn"])
        if fn not in CROSS_FNS:
            raise ExprError(f"unsupported cross-sectional fn {fn!r}")
        return Expr(op="cross_section", fn=fn, operand=parse(payload["operand"]))
    raise ExprError(f"unknown op {op!r}")


def to_text(e: Expr) -> str:
    if e.op == "field":
        return str(e.role)
    if e.op == "const":
        v = e.value
        return str(int(v)) if v is not None and float(v).is_integer() else repr(v)
    if e.op in BINARY:
        sym = {"add": "+", "sub": "-", "mul": "*", "div": "/"}[e.op]
        return f"({to_text(e.left)} {sym} {to_text(e.right)})"  # type: ignore[arg-type]
    if e.op == "lag":
        return f"lag({to_text(e.operand)}, {e.periods})"  # type: ignore[arg-type]
    if e.op == "rolling":
        return f"rolling_{e.fn}({to_text(e.operand)}, {e.window})"  # type: ignore[arg-type]
    return f"{e.fn}({to_text(e.operand)})"  # type: ignore[arg-type]
