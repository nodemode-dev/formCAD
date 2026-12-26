"""A size typed while drawing in a sketch stays as a dimension of what was drawn."""

import math
import re

from app.cmd import units
from app.param import adapt, intent, ops
from app.param import store as S

TOOLS = ("LINE", "PLINE", "RECTANG", "CIRCLE", "ARC", "POLYGON", "SLOT")
NOT_A_SIZE = re.compile(r"number|sides|angle|rotation|width|thickness|elevation|chamfer", re.I)
MODIFIERS = ("<Offset>", "Base point", "First point of mid", "Second point of mid", "First tracking", "Next point (Press", "(need", ".", "Specify temporary")
MOST = 40
PLACES = 4


def rough(v: float) -> bool:
    """A value with more decimals than a person types comes from the pointer."""
    return abs(v - round(v, PLACES)) > 1e-12 * max(1.0, abs(v))


def entries(history: list) -> list:
    """What was typed since the last command began: ('len', v), ('step', dx, dy), ('radius', v), ('diameter', v) or ('size', v)."""
    start = next((i for i in range(len(history) - 1, -1, -1) if history[i].startswith("Command: ")), None)
    out = []
    for line in history[start + 1:] if start is not None else []:
        prompt, sep, text = line.rpartition(": ")
        text = text.strip()
        if not sep or not text or line.startswith(MODIFIERS):
            continue
        if text.startswith("@"):
            body = text[1:]
            m = re.match(r"^([^<]+)<{1,3}(.+)$", body)
            if m:
                v = units.parse_distance(m.group(1))
                if v and not rough(v):
                    out.append(("len", abs(v)))
                continue
            vals = [units.parse_distance(p) for p in body.split(",")[:2]]
            if len(vals) == 2 and None not in vals:
                out.append(("step", *vals))
            continue
        if "," in text or "<" in text or NOT_A_SIZE.search(prompt.split(" or [")[0]):
            continue
        v = units.parse_distance(text)
        if v is None or not v > 0:
            continue
        word = prompt.split(" or [")[0].lower()
        out.append(("diameter" if "diameter" in word else "radius" if "radius" in word else "size", v))
    return out[:MOST]


def same(a, b) -> bool:
    return abs(a - b) <= 1e-9 * max(1.0, abs(a), abs(b))


class Match:
    def __init__(self, d, handles):
        self.d = d
        self.ents = [e for e in (d.get(h) for h in handles) if e is not None and adapt.constrainable(e)]
        self.pieces = [p for e in self.ents for p in intent.pieces(e)]
        self.used = set()

    def take(self, key, rows):
        if key in self.used:
            return None
        self.used.add(key)
        return rows

    def straight(self, v, way=""):
        for p in self.pieces:
            if p.kind == "line" and same(math.dist(p.a, p.b), v) and (not way or intent.level(p) == way):
                got = self.take((p.h, p.part), [("distance", [p.ref()], v)])
                if got:
                    return got
        return None

    def across(self, v, way):
        """The gap between two level sides, for a shape whose corners are round."""
        sides = [p for p in self.pieces if p.kind == "line" and intent.level(p) == ("horizontal" if way == "vertical" else "vertical")]
        k = 1 if way == "vertical" else 0
        for i, p in enumerate(sides):
            for q in sides[i + 1:]:
                if same(abs(p.a[k] - q.a[k]), v):
                    return self.take((p.h, p.part, q.part), [("distance", [p.ref(), [q.h, q.ends[0]]], v)])
        return None

    def centres(self, v):
        arcs = [p for p in self.pieces if p.kind == "arc" and p.part != "whole"]
        for i, p in enumerate(arcs):
            for q in arcs[i + 1:]:
                if p.h == q.h and same(math.dist(p.c, q.c), v):
                    return self.take((p.h, "centres"), [("distance", [[p.h, "c" + p.part[1:]], [q.h, "c" + q.part[1:]]], v)])
        return None

    def round(self, v, kind):
        for p in self.pieces:
            if p.kind != "line" and same(p.r * (2.0 if kind == "diameter" else 1.0), v):
                got = self.take((p.h, p.part), [(kind, [p.ref()], v)])
                if got:
                    return got
        return None

    def reach(self, v):
        """The radius of a regular polygon, to its corners or to its sides."""
        for e in self.ents:
            if e.kind != "lwpolyline" or not intent.is_regular([p for p in self.pieces if p.h == e.handle]):
                continue
            n = len(e.vertices)
            c = [sum(q["p"][k] for q in e.vertices) / n for k in (0, 1)]
            side = next(p for p in self.pieces if p.h == e.handle)
            mid = [(side.a[k] + side.b[k]) / 2.0 for k in (0, 1)]
            if same(math.dist(c, side.a), v):
                return self.take((e.handle, "reach"), [("distance", [[e.handle, "center"], [e.handle, "v0"]], v)])
            if same(math.dist(c, mid), v):
                return self.take((e.handle, "reach"), [("distance", [side.ref(), [e.handle, "center"]], v)])
        return None

    def step(self, dx, dy):
        if same(dx, 0.0) or same(dy, 0.0):
            v = math.hypot(dx, dy)
            return self.straight(v) or self.centres(v)
        for p in self.pieces:
            if p.kind != "line":
                continue
            u = [p.b[k] - p.a[k] for k in (0, 1)]
            if same(u[0], dx) and same(u[1], dy) or same(-u[0], dx) and same(-u[1], dy):
                ends = [[p.h, e] for e in p.ends]
                return self.take((p.h, p.part), [("hdistance", ends, abs(dx)), ("vdistance", ends, abs(dy))])
        out = []
        for v, way in ((abs(dx), "horizontal"), (abs(dy), "vertical")):
            out += self.straight(v, way) or self.across(v, way) or []
        return out

    def rows(self, spec):
        kind = spec[0]
        if kind == "step":
            return self.step(*spec[1:])
        v = spec[1]
        if kind == "len":
            return self.straight(v) or self.centres(v)
        if kind == "size":
            return self.straight(v) or self.across(v, "horizontal") or self.across(v, "vertical")
        return self.round(v, kind) or self.reach(v)


def dimension(doc, label, handles) -> list:
    """Adds a driving dimension for each typed size that nothing else gives yet. Returns 'name = value' for each."""
    runner = getattr(doc, "runner", None)
    if runner is None or not label.startswith(TOOLS):
        return []
    specs = entries(runner.history)
    if not specs:
        return []
    d = doc.drawing
    match = Match(d, handles)
    made = []
    for spec in specs:
        for kind, refs, v in match.rows(spec) or []:
            if rough(v):
                continue
            try:
                res = ops.add_constraint(d, kind, refs, value=v)
            except S.ParamError:
                continue
            made.append("%s = %s" % (res["label"], res["expr"]))
    return made
