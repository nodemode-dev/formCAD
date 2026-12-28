"""The formulas of a recipe: worked out here, and written for a spreadsheet so that it works them out the same way."""

import ast
import math

from app.review import store as S

SAYS = "A formula uses numbers, the names it is given, + - * / **, comparisons, and, or, not, x if test else y, and ceil, floor, round, sqrt, max, min."
OPS = {ast.Add: ("+", lambda a, b: a + b), ast.Sub: ("-", lambda a, b: a - b), ast.Mult: ("*", lambda a, b: a * b), ast.Div: ("/", lambda a, b: a / b), ast.Pow: ("^", lambda a, b: a ** b)}
CMPS = {ast.Lt: ("<", lambda a, b: a < b), ast.LtE: ("<=", lambda a, b: a <= b), ast.Gt: (">", lambda a, b: a > b), ast.GtE: (">=", lambda a, b: a >= b), ast.Eq: ("=", lambda a, b: a == b), ast.NotEq: ("<>", lambda a, b: a != b)}


def _half(x: float, n: float = 0.0) -> float:
    k = 10.0 ** int(n)
    return math.copysign(math.floor(abs(x) * k + 0.5 + 1e-9), x) / k


FUNCS = {"ceil": (1, 1, lambda x: float(math.ceil(round(x, 9)))), "floor": (1, 1, lambda x: float(math.floor(round(x, 9)))), "round": (1, 2, _half), "sqrt": (1, 1, math.sqrt), "max": (1, 30, max), "min": (1, 30, min)}


def _tree(expr: str):
    if len(str(expr)) > 200:
        raise S.ReviewError("A formula is at most 200 characters.")
    try:
        return ast.parse(str(expr).strip(), mode="eval").body
    except (SyntaxError, ValueError):
        raise S.ReviewError("The formula %s cannot be read." % expr)


def _called(n) -> str:
    if isinstance(n.func, ast.Name) and n.func.id in FUNCS and not n.keywords and FUNCS[n.func.id][0] <= len(n.args) <= FUNCS[n.func.id][1]:
        return n.func.id
    raise S.ReviewError(SAYS)


def _is_number(n) -> bool:
    return isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool)


def value(expr: str, names: dict) -> float:
    """The number a formula gives; dividing by nothing and the like is an ArithmeticError."""
    def ev(n) -> float:
        if _is_number(n):
            return float(n.value)
        if isinstance(n, ast.Name) and n.id in names:
            return float(names[n.id])
        if isinstance(n, ast.BinOp) and type(n.op) in OPS:
            a, b = ev(n.left), ev(n.right)
            if isinstance(n.op, ast.Pow) and (abs(b) > 100 or abs(a) > 1e100):
                raise S.ReviewError("A power in a formula is at most 100.")
            return OPS[type(n.op)][1](a, b)
        if isinstance(n, ast.UnaryOp):
            a = ev(n.operand)
            if isinstance(n.op, ast.Not):
                return 0.0 if a else 1.0
            if isinstance(n.op, (ast.USub, ast.UAdd)):
                return -a if isinstance(n.op, ast.USub) else a
        if isinstance(n, ast.Compare) and all(type(o) in CMPS for o in n.ops):
            row = [ev(x) for x in (n.left, *n.comparators)]
            return float(all(CMPS[type(o)][1](a, b) for o, a, b in zip(n.ops, row, row[1:])))
        if isinstance(n, ast.BoolOp):
            return float((all if isinstance(n.op, ast.And) else any)([ev(v) for v in n.values]))
        if isinstance(n, ast.IfExp):
            return ev(n.body) if ev(n.test) else ev(n.orelse)
        if isinstance(n, ast.Call):
            try:
                return float(FUNCS[_called(n)][2](*[ev(a) for a in n.args]))
            except (ValueError, OverflowError):
                raise ArithmeticError("no result")
        raise S.ReviewError(SAYS)

    v = ev(_tree(expr))
    if isinstance(v, complex) or not math.isfinite(v):
        raise ArithmeticError("not a number")
    return v


def excel(expr: str, cells: dict) -> str:
    """The same formula with cells for its names."""
    def put(n) -> str:
        if _is_number(n):
            return repr(n.value) if isinstance(n.value, int) else format(n.value, ".15g")
        if isinstance(n, ast.Name) and n.id in cells:
            return cells[n.id]
        if isinstance(n, ast.BinOp) and type(n.op) in OPS:
            return "(%s%s%s)" % (put(n.left), OPS[type(n.op)][0], put(n.right))
        if isinstance(n, ast.UnaryOp):
            a = put(n.operand)
            return "IF(%s=0,1,0)" % a if isinstance(n.op, ast.Not) else "(0-%s)" % a if isinstance(n.op, ast.USub) else a
        if isinstance(n, ast.Compare):
            row = [put(x) for x in (n.left, *n.comparators)]
            tests = ["%s%s%s" % (a, CMPS[type(o)][0], b) for o, a, b in zip(n.ops, row, row[1:])]
            return "IF(%s,1,0)" % (tests[0] if len(tests) == 1 else "AND(%s)" % ",".join(tests))
        if isinstance(n, ast.BoolOp):
            return "IF(%s(%s),1,0)" % ("AND" if isinstance(n.op, ast.And) else "OR", ",".join("%s<>0" % put(v) for v in n.values))
        if isinstance(n, ast.IfExp):
            return "IF(%s<>0,%s,%s)" % (put(n.test), put(n.body), put(n.orelse))
        if isinstance(n, ast.Call):
            f, a = _called(n), [put(x) for x in n.args]
            if f == "ceil":
                return "(0-INT(0-ROUND(%s,9)))" % a[0]
            if f == "floor":
                return "INT(ROUND(%s,9))" % a[0]
            return "ROUND(%s,%s)" % (a[0], a[1] if len(a) > 1 else "0") if f == "round" else "%s(%s)" % (f.upper(), ",".join(a))
        raise S.ReviewError(SAYS)

    return put(_tree(expr))
