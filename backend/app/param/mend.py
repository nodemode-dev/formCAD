"""Relations after an edit that changes what an object is: trimmed, rounded, broken, exploded, turned."""

import copy
import math

import numpy as np

from app.param import adapt, intent, marks
from app.param import store as S
from app.param import units as U

RESHAPES = ("TRIM", "EXTEND", "BREAK", "BREAKATPOINT", "FILLET", "CHAMFER", "BLEND", "LENGTHEN", "EXPLODE", "JOIN", "PEDIT", "ROTATE", "SCALE", "MIRROR", "ALIGN", "REVERSE", "OVERKILL", "GRIP ROTATE", "GRIP SCALE", "GRIP MIRROR")
REORDERS = ("REVERSE", "PEDIT", "JOIN", "OVERKILL")
HOLDS = 1e-7


class Change:
    def __init__(self, d, tx):
        from app.doc.entities import entity_from_dict
        from app.doc.undo import held

        self.d = d
        self.label = str(tx.label or "").upper()
        self.old, self.made, self.gone, self.changed = {}, [], set(), set()
        for key, was in list(held(tx.before)):
            if key[0] != "e":
                continue
            h = key[1]
            now = d.get(h)
            if was is None:
                if now is not None:
                    self.made.append(h)
                continue
            ent = entity_from_dict(tx.before[key])
            if not adapt.constrainable(ent):
                continue
            self.old[h] = ent
            if now is None:
                self.gone.add(h)
            elif now.kind != ent.kind or adapt.params_of(now) != adapt.params_of(ent) or bends(now) != bends(ent):
                self.changed.add(h)
        self.recut = {h for h in self.changed if layout(d.get(h)) != layout(self.old[h])}
        if self.label.startswith(REORDERS):
            self.recut |= self.changed
        self.reshaped = self.label.startswith(RESHAPES) or bool(self.recut)
        self.new_pieces = None
        self.frames = set()

    def was(self, h):
        return self.old.get(h) or self.d.get(h)

    def successors(self, h) -> list:
        mine = [] if h in self.gone else [self.d.get(h)]
        if self.new_pieces is None:
            self.new_pieces = [e for e in (self.d.get(k) for k in list(self.made) + sorted(self.changed)) if e is not None and adapt.constrainable(e)]
        return mine + [e for e in self.new_pieces if e.handle != h and e.owner == self.old[h].owner and (not mine or e.handle in self.made)]

    def stretches(self, h, part) -> list:
        """Every piece that a side or an arc of the old object became."""
        src = next((p for p in intent.pieces(self.old[h]) if p.part in (part, "s" + part[1:])), None)
        return [] if src is None else [q for e in self.successors(h) for q in intent.pieces(e) if same_curve(src, q)]

    def renamed(self, h, part):
        """What a reference is called now: the same stretch of the same line, or the same corner. None when it is gone."""
        if h not in self.gone and h not in self.recut:
            return [h, part]
        was = self.old[h]
        part = adapt.sanitize_part(part)
        if part[:1] in ("s", "c") and part[1:].isdigit() or part == "whole" and was.kind in ("line", "arc", "circle"):
            hits = self.stretches(h, part)
            if not hits:
                return None
            q = max(hits, key=lambda k: k.r * ((k.a1 - k.a0) % math.tau) if k.kind == "arc" else math.dist(k.a, k.b) if k.kind == "line" else 0.0)
            return [q.h, q.part if part[:1] != "c" else "c" + q.part[1:] if q.part != "whole" else "center"]
        at = marks.point_of(was, part) if part not in ("ring", "center") or was.kind != "lwpolyline" else None
        if at is None:
            return None
        tol = 1e-9 * max(1.0, abs(at[0]), abs(at[1]))
        for e in self.successors(h):
            for name, p, _end in intent.anchors(e):
                if intent.close(p, at, tol):
                    return [e.handle, name]
        return None


def layout(ent):
    return (ent.kind, len(ent.vertices), bool(ent.closed)) if ent.kind == "lwpolyline" else (ent.kind,)


def bends(ent):
    return [float(v.get("bulge") or 0.0) for v in ent.vertices] if ent.kind == "lwpolyline" else None


def same_curve(p, q) -> bool:
    if p.kind == "line" and q.kind == "line":
        u = intent.unit(p.a, p.b)
        tol = 1e-8 * max(1.0, *(abs(v) for v in p.a + p.b))
        if any(abs(u[0] * (x[1] - p.a[1]) - u[1] * (x[0] - p.a[0])) > tol for x in (q.a, q.b)):
            return False
        t = sorted((x[0] - p.a[0]) * u[0] + (x[1] - p.a[1]) * u[1] for x in (q.a, q.b))
        return min(t[1], math.dist(p.a, p.b)) - max(t[0], 0.0) > tol
    if "line" in (p.kind, q.kind):
        return False
    return math.dist(p.c, q.c) + abs(p.r - q.r) <= 1e-8 * max(1.0, p.r, abs(p.c[0]), abs(p.c[1]))


def holds(d, rec) -> bool:
    try:
        net = adapt.Network(d)
        net.add_record(rec)
        c = net.sk.cons[rec["id"]]
        x = net.sk.xarray()
        return float(np.max(np.abs(c.fn(x)))) <= HOLDS * max(1.0, float(np.max(np.abs(x))))
    except (S.ParamError, ValueError):
        return False


def fresh_ctx(d, rec) -> dict:
    net = adapt.Network(d)
    net.add_record({**rec, "ctx": {}})
    return copy.deepcopy(net.sk.cons[rec["id"]].ctx)


def spans(ch, rec):
    """A size between two corners of which one was rounded or cut off, measured between the sides instead: (kind, refs) or None."""
    kind = rec["kind"]
    if kind not in ("distance", "hdistance", "vdistance"):
        return None
    refs = [[int(h), adapt.sanitize_part(p)] for h, p in rec["refs"]]
    if any(ch.was(h) is None for h, _p in refs):
        return None
    if len(refs) == 1:
        src = next((p for p in intent.pieces(ch.was(refs[0][0])) if p.part == refs[0][1] and p.kind == "line"), None)
        if src is None:
            return None
        refs = [[src.h, src.ends[0]], [src.h, src.ends[1]]]
    items = []
    for h, part in refs:
        ent = ch.was(h)
        side = next((p for p in intent.pieces(ent) if p.part == part), None) if part == "whole" or part[:1] == "s" and part[1:].isdigit() else None
        items.append((side, None, [h, part]) if side is not None else (None, marks.point_of(ent, part), [h, part]))
    if any(s is None and p is None or s is not None and s.kind != "line" for s, p, _r in items) or all(s is not None for s, _p, _r in items):
        return None
    if kind == "distance":
        side = next((s for s, _p, _r in items if s is not None), None)
        u = intent.unit(side.a, side.b) if side is not None else None
        m = [-u[1], u[0]] if u else intent.unit(items[0][1], items[1][1])
    else:
        m = [1.0, 0.0] if kind == "hdistance" else [0.0, 1.0]
    space = ch.was(refs[0][0]).owner
    lines, points = [], []
    olds = None
    for side, at, ref in items:
        now = ch.renamed(*ref)
        if side is not None:
            if now is None:
                return None
            lines.append(now)
            continue
        ent = ch.d.get(now[0]) if now else None
        spot = marks.point_of(ent, now[1]) if ent is not None else None
        tol = 1e-8 * max(1.0, abs(at[0]), abs(at[1]))
        if spot is not None and intent.close(spot, at, tol):
            points.append(now)
            continue
        if olds is None:
            olds = [p for h in set(ch.d.spaces.get(space, [])) | set(ch.old) if h not in ch.made and ch.was(h) is not None and ch.was(h).owner == space for p in intent.pieces(ch.was(h)) if p.kind == "line"]
        near = [p for p in olds if (intent.close(p.a, at, tol) or intent.close(p.b, at, tol)) and abs(sum(a * b for a, b in zip(intent.unit(p.a, p.b), m))) <= 1e-9]
        got = next((g for g in (ch.renamed(p.h, p.part) for p in near) if g is not None), None)
        if got is None:
            return None
        lines.append(got)
    if not lines:
        return None
    if len(lines) == 2:
        far = next(p for p in intent.pieces(ch.d.get(lines[1][0])) if p.part == lines[1][1])
        points.append([far.h, far.ends[0]])
        lines = lines[:1]
    return "distance", [lines[0], points[0]]


class Corners:
    """The corner a fillet or a chamfer took away, kept as a construction point where the two sides would meet."""

    def __init__(self, ch):
        self.ch = ch
        self.made = {}

    def sides(self, at, space):
        ch = self.ch
        tol = 1e-8 * max(1.0, abs(at[0]), abs(at[1]))
        out = []
        for h in list(dict.fromkeys(list(ch.d.spaces.get(space, [])) + sorted(ch.old))):
            was = ch.was(h)
            if h in ch.made or h in ch.frames or was is None or was.owner != space or not adapt.constrainable(was):
                continue
            for p in intent.pieces(was):
                if p.a is not None and (intent.close(p.a, at, tol) or intent.close(p.b, at, tol)):
                    now = ch.renamed(p.h, p.part)
                    if now is not None and now not in out:
                        out.append(now)
        return out

    def point(self, at, space):
        key = (space, round(at[0], 9), round(at[1], 9))
        if key in self.made:
            return self.made[key]
        self.made[key] = None
        sides = self.sides(at, space)
        if len(sides) != 2:
            return None
        from app.doc.entities import Point

        d = self.ch.d
        h = d.add_entity(Point(position=[at[0], at[1], 0.0]), space)
        name = space[7:]
        sk = copy.deepcopy(S.get_sketch(d, name))
        sk["entities"].append(h)
        sk["construction"].append(h)
        S.put_sketch(d, sk)
        for side in sides:
            rec = {"id": S.next_id(d), "kind": "coincident", "refs": [[h, "whole"], side], "sketch": name, "label": "", "expr": "", "value": None, "driving": True, "ctx": {}, "auto": True}
            S.put_con(d, rec)
        self.made[key] = h
        return h

    def place(self, h, part):
        """(what the reference is called now, whether it went to a kept corner)"""
        ch = self.ch
        now = ch.renamed(h, part)
        was = ch.was(h)
        if was is None or not cornerlike(part) or not ch.label.startswith(("FILLET", "CHAMFER")) or not str(was.owner).startswith("sketch:") or S.get_sketch(ch.d, was.owner[7:]) is None:
            return now, False
        at = marks.point_of(was, part)
        ent = ch.d.get(now[0]) if now else None
        spot = marks.point_of(ent, now[1]) if ent is not None else None
        tol = 1e-8 * max(1.0, abs(at[0]), abs(at[1]))
        if spot is not None and intent.close(spot, at, tol):
            return now, False
        got = self.point(at, was.owner)
        return ([got, "whole"], True) if got is not None else (now, False)


def cornerlike(part) -> bool:
    return part in ("start", "end") or part[:1] == "v" and part[1:].isdigit()


def keep_rings(ch) -> None:
    """A regular polygon whose corners are rounded or cut stays regular: its old outline is kept as construction and the sides lie on it."""
    d = ch.d
    if not ch.label.startswith(("FILLET", "CHAMFER")):
        return
    for rec in [r for r in S.constraints(d) if r["kind"] == "regular" and not r.get("dangling")]:
        h = int(rec["refs"][0][0])
        was = ch.old.get(h)
        name = str(was.owner)[7:] if was is not None and str(was.owner).startswith("sketch:") else ""
        if h not in ch.changed or S.get_sketch(d, name) is None:
            continue
        frame = copy.deepcopy(was)
        frame.handle = None
        frame = d.add_entity(frame, was.owner)
        ch.frames.add(frame)
        sk = copy.deepcopy(S.get_sketch(d, name))
        sk["entities"].append(frame)
        sk["construction"].append(frame)
        S.put_sketch(d, sk)
        for r in S.constraints(d):
            if h in adapt.handles_of(r):
                S.put_con(d, {**r, "refs": [[frame if int(k) == h else int(k), p] for k, p in r["refs"]]})
        for p in intent.pieces(was):
            for q in ch.stretches(h, p.part):
                S.put_con(d, {"id": S.next_id(d), "kind": "collinear", "refs": [[frame, p.part], q.ref()], "sketch": name, "label": "", "expr": "", "value": None, "driving": True, "ctx": {}, "auto": True})


def by_ends(ch, rec):
    """A level or a size of a side that is no longer straight, held between its two corners instead; None when a corner is gone too."""
    refs = [[int(h), adapt.sanitize_part(p)] for h, p in rec["refs"]]
    if len(refs) != 1 or rec["kind"] not in ("distance", "hdistance", "vdistance", "horizontal", "vertical"):
        return None
    src = next((p for p in intent.pieces(ch.was(refs[0][0])) if p.part == refs[0][1] and p.kind == "line"), None)
    if src is None:
        return None
    got = [ch.renamed(src.h, e) for e in src.ends]
    return got if None not in got and got[0] != got[1] else None


def split_sides(ch, rec) -> None:
    """A level side that was cut in two stays level in both parts."""
    if rec["kind"] not in ("horizontal", "vertical") or len(rec["refs"]) != 1:
        return
    h, part = int(rec["refs"][0][0]), adapt.sanitize_part(rec["refs"][0][1])
    if h not in ch.recut | ch.gone or not (part == "whole" or part[:1] == "s"):
        return
    d = ch.d
    for q in ch.stretches(h, part):
        if not any(r["kind"] == rec["kind"] and [[int(a), b] for a, b in r["refs"]] == [q.ref()] for r in S.constraints(d)):
            S.put_con(d, {**rec, "id": S.next_id(d), "refs": [q.ref()], "ctx": {}, "auto": True})


def stretched(ch, rec):
    """The references of a relation, with the length of one side written as the distance between its two ends."""
    refs = [[int(h), adapt.sanitize_part(p)] for h, p in rec["refs"]]
    if len(refs) == 1 and rec["kind"] in ("distance", "hdistance", "vdistance") and ch.was(refs[0][0]) is not None:
        src = next((p for p in intent.pieces(ch.was(refs[0][0])) if p.part == refs[0][1] and p.kind == "line"), None)
        if src is not None:
            return [[src.h, src.ends[0]], [src.h, src.ends[1]]]
    return refs


def mend(doc, tx) -> list:
    """Runs before the solver follows the edit, so that it is asked only for what the edit left true. Returns lines to say."""
    from app.param import explain

    d = doc.drawing
    if not S.has_constraints(d):
        return []
    ch = Change(d, tx)
    if not ch.gone and not ch.changed:
        return []
    keep_rings(ch)
    kept = Corners(ch)
    dropped, sizes, lost = [], [], []
    for r in S.constraints(d):
        mine = set(adapt.handles_of(r))
        if r.get("dangling") or not mine & (ch.gone | ch.changed):
            continue
        if r.get("at") and mine & ch.changed and not ch.reshaped:
            carry_centre(ch, r)
            continue
        if not ch.reshaped and not mine & ch.gone:
            continue
        q = copy.deepcopy(r)
        ends = [kept.place(h, p) for h, p in stretched(ch, r)]
        if any(moved for _ref, moved in ends):
            refs = [ref for ref, _moved in ends]
            if len(refs) == 2 and refs[0] == refs[1]:
                S.drop_con(d, r["id"])
                continue
            if r["kind"] == "fix":
                q["ctx"] = {"pt": list(d.get(refs[0][0]).position[:2])}
        else:
            refs = [ch.renamed(int(h), p) for h, p in r["refs"]]
        whole = None not in refs
        if whole and r["kind"] == "coincident" and refs[0] == refs[1]:
            S.drop_con(d, r["id"])
            continue
        if whole:
            q["refs"] = refs
            if refs != [[int(h), adapt.sanitize_part(p)] for h, p in r["refs"]] and r["kind"] != "fix":
                q["ctx"] = {}
        if whole and holds(d, q):
            if q != r:
                q["ctx"] = fresh_ctx(d, q)
                S.put_con(d, q)
            split_sides(ch, r)
            continue
        ends = by_ends(ch, r) if not whole else None
        if ends is not None and holds(d, {**q, "refs": ends, "ctx": {}}):
            q.update(refs=ends, ctx={})
            q["ctx"] = fresh_ctx(d, q)
            S.put_con(d, q)
            continue
        if not r.get("label"):
            if r.get("auto") or not mine & ch.gone:
                S.drop_con(d, r["id"])
                if not (r.get("auto") and mine & ch.gone):
                    dropped.append(explain.text_of(d, r))
            continue
        got = spans(ch, r) if ch.label.startswith(("FILLET", "CHAMFER")) else None
        if got is not None:
            q.update(kind=got[0], refs=got[1], ctx={})
            if holds(d, q):
                q["ctx"] = fresh_ctx(d, q)
                S.put_con(d, q)
                continue
            q = copy.deepcopy(r)
            if whole:
                q["refs"] = refs
        if whole:
            net = adapt.Network(d)
            try:
                size = net.measure(q)
            except S.ParamError:
                continue
            if r.get("driving", True):
                q.update(expr=U.format_value(size), value=float(U.format_value(size)), ctx={})
                q["ctx"] = fresh_ctx(d, q)
                sizes.append("%s = %s" % (q["label"], q["expr"]))
            else:
                q["value"] = size
            S.put_con(d, q)
        elif not mine & ch.gone:
            q = copy.deepcopy(r)
            q["dangling"] = True
            S.put_con(d, q)
            lost.append(r["label"])
    if ch.label.startswith("CHAMFER"):
        lost_corners(ch, kept)
    out = []
    if dropped:
        out.append("Removed, because they no longer hold: %s%s." % (", ".join(dropped[:6]), " and %d more" % (len(dropped) - 6) if len(dropped) > 6 else ""))
    if sizes:
        out.append("The edit gave these dimensions a new value: %s." % ", ".join(sizes))
    if lost:
        out.append("These dimensions lost what they measured: %s." % ", ".join(lost))
    return out


def lost_corners(ch, kept) -> None:
    for h in sorted(ch.changed):
        for p in intent.pieces(ch.old[h]):
            for part in p.ends:
                kept.place(h, part)


def carry_centre(ch, rec) -> None:
    h = int(rec["refs"][0][0])
    old, now = ch.old[h], ch.d.get(h)
    steps = [[b["p"][k] - a["p"][k] for k in (0, 1)] for a, b in zip(old.vertices, now.vertices)]
    if len(old.vertices) == len(now.vertices) and all(math.dist(s, steps[0]) <= 1e-9 * max(1.0, *(abs(v) for v in s)) for s in steps):
        S.put_con(ch.d, {**rec, "at": marks.point_of(now, "center"), "ctx": {}})


def give_sizes(doc, tx) -> list:
    """A radius for each new fillet and two distances for each new chamfer, as driving dimensions. Returns their names."""
    from app.param import ops

    d = doc.drawing
    ch = Change(d, tx)
    out = []

    def add(kind, refs):
        try:
            out.append(ops.add_constraint(d, kind, refs)["label"])
        except S.ParamError:
            pass

    if ch.label.startswith("FILLET"):
        old = [p for h in ch.changed for p in intent.pieces(ch.old[h]) if p.kind == "arc"]
        for h in sorted(ch.made) + sorted(ch.changed):
            for p in intent.pieces(d.get(h)) if d.get(h) is not None and adapt.constrainable(d.get(h)) else []:
                if p.kind == "arc" and not any(same_curve(p, q) for q in old):
                    add("radius", [p.ref()])
    elif ch.label.startswith("CHAMFER"):
        recs = [r for r in S.constraints(d) if r["kind"] == "coincident" and r.get("auto")]
        for h in sorted(ch.made):
            pt = d.get(h)
            if pt is None or pt.kind != "point":
                continue
            for r in recs:
                if [h, "whole"] not in r["refs"]:
                    continue
                side = next((p for ref in r["refs"] if ref[0] != h for p in intent.pieces(d.get(ref[0])) if p.part == ref[1] and p.kind == "line"), None)
                if side is not None:
                    end = side.ends[0] if math.dist(side.a, pt.position[:2]) < math.dist(side.b, pt.position[:2]) else side.ends[1]
                    add("distance", [[h, "whole"], [side.h, end]])
    return out


def joins(doc, tx) -> int:
    """Outside a sketch only what the edit itself made is tied: a new arc to the two sides it rounds, when those had relations."""
    d = doc.drawing
    ch = Change(d, tx)
    tied = {h for r in S.constraints(d) if not r.get("dangling") for h in adapt.handles_of(r)}
    if not ch.reshaped or not tied & (ch.changed | ch.gone | {h for h in ch.made}):
        return 0
    mine = [h for h in list(ch.made) + sorted(ch.changed) if d.get(h) is not None and not str(d.get(h).owner).startswith("sketch:")]
    old = [p for h in ch.old for p in intent.pieces(ch.old[h]) if p.kind == "arc"]
    arcs = {(p.h, p.part) for h in mine if adapt.constrainable(d.get(h)) for p in intent.pieces(d.get(h)) if p.kind == "arc" and not any(same_curve(p, q) for q in old)}
    if not arcs:
        return 0
    rows = []
    for kind, refs in intent.found(d, mine, ch.label, origin=False):
        near = {(int(h), p) for h, p in refs}
        if kind == "tangent" and near & arcs or kind == "coincident" and {h for h, _p in near} & {h for h, _p in arcs if d.get(h).kind == "arc"}:
            if tied & {h for h, _p in near}:
                rows.append((kind, refs))
    made = ops_add(d, rows) if rows else None
    return len(made or ())


def ops_add(d, rows):
    from app.param import ops

    return ops.add_relations(d, rows, auto=True)
