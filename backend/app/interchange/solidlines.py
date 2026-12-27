"""Solids and surfaces as the lines, arcs and curves of their edges, for files that hold no solids."""

import copy
import math
import os
import struct
import tempfile

from app.solid import work

MAX_EXACT = 5000
MAX_EDGES = 200_000
HEAD = "<16I"
LINE, CIRCLE = 0, 1


def _polylines(wid, summary) -> list:
    """[(kind, points)] of every edge, from the kernel's picture of the body."""
    linear, angular = work.detail_params(summary, 1.0)
    with tempfile.TemporaryDirectory(prefix="fcedges_") as tmp:
        at = os.path.join(tmp, "e.mesh")
        work.kcall("tessellate", {"id": wid, "linear": linear, "angular": min(angular, 0.1), "path": at}, work.LONG)
        with open(at, "rb") as fh:
            data = fh.read()
    head = struct.unpack_from(HEAD, data, 0)
    count, points, table, places = head[5], head[6], head[13], head[14]
    flat = struct.unpack_from("<%df" % (3 * points), data, places)
    out = []
    for i in range(count):
        _n, first, length, kind = struct.unpack_from("<4I", data, table + 16 * i)
        out.append((kind, [flat[3 * j:3 * j + 3] for j in range(first, first + length)]))
    return out


def _near(a, b, room) -> bool:
    return math.dist(a, b) <= room


def edges(wid, summary) -> list:
    """The edges in millimetres: ("line", a, b), ("circle", centre, r), ("arc", centre, r, from, to) or ("curve", points). The
    line along which a round face is closed is not an edge anyone sees, and is left out."""
    rows, raw = [], _polylines(wid, summary)
    box = summary.get("bbox") or [0.0] * 6
    room = 1e-6 * max(1.0, math.dist(box[:3], box[3:]))
    for i, (kind, pts) in enumerate(raw):
        if len(pts) < 2:
            continue
        g = work.kcall("geometry", {"id": wid, "edge": i}, work.LONG) if kind in (LINE, CIRCLE) and len(raw) <= MAX_EXACT else None
        if g is None or g["kind"] not in ("line", "circle"):
            rows.append(("curve", [tuple(p) for p in pts], _near(pts[0], pts[-1], room)))
            continue
        a, b, shut = g["start"], g["end"], _near(g["start"], g["end"], room)
        if g["kind"] == "line":
            rows.append(("line", [a, b], False))
        elif abs(abs(g["axis"][2]) - 1.0) > 1e-9:
            rows.append(("curve", [tuple(p) for p in pts], shut))
        elif shut:
            rows.append(("circle", [a, a], True, g["centre"], g["radius"]))
        else:
            c, up = g["centre"], g["axis"][2] > 0
            angle = lambda p: math.atan2(p[1] - c[1], p[0] - c[0]) % math.tau
            s, m, e = angle(a), angle(g["mid"]), angle(b)
            if (m - s) % math.tau > (e - s) % math.tau or not up and (m - s) % math.tau == 0:
                s, e = e, s
            rows.append(("arc", [a, b], False, c, g["radius"], s, e))
    ends = [(k, p) for k, r in enumerate(rows) for p in (r[1][0], r[1][-1])]
    grid = {}
    for k, p in ends:
        grid.setdefault(tuple(round(v / (10 * room)) for v in p), set()).add(k)

    def others(k, p):
        base = [round(v / (10 * room)) for v in p]
        got = set()
        for x in (-1, 0, 1):
            for y in (-1, 0, 1):
                for z in (-1, 0, 1):
                    got |= grid.get((base[0] + x, base[1] + y, base[2] + z), set())
        return got - {k}

    out = []
    for k, r in enumerate(rows):
        if not r[2]:
            touch = [others(k, p) for p in (r[1][0], r[1][-1])]
            if any(touch) and all(all(rows[o][2] for o in t) for t in touch):
                continue
        out.append(r)
    return out


def entities(d, body) -> list:
    from app.doc.entities import Arc, Circle, Line, Polyline3d
    from app.param.units import mm_per_unit

    s = mm_per_unit(d)
    at = lambda p: [float(v) / s for v in p]
    out = []
    for r in edges(work.worker_id(d, body), body.summary):
        if r[0] == "line":
            e = Line(start=at(r[1][0]), end=at(r[1][1]))
            if not e.valid():
                e = Polyline3d(points=[e.start, e.end])
        elif r[0] == "circle":
            e = Circle(center=at(r[3]), radius=r[4] / s)
        elif r[0] == "arc":
            e = Arc(center=at(r[3]), radius=r[4] / s, start_angle=r[5], end_angle=r[6])
        else:
            pts = r[1][:-1] if r[2] and len(r[1]) > 3 else r[1]
            e = Polyline3d(points=[at(p) for p in pts], closed=bool(r[2] and len(r[1]) > 3))
        e.layer = body.layer
        if len(body.rgb or []) == 3:
            e.color = "#%02X%02X%02X" % tuple(min(255, max(0, round(255 * v))) for v in body.rgb)
        out.append(e)
    return out


def with_edges(d, report, doc=None):
    """A copy of the drawing that holds the edges of its solids in their place. The drawing itself when it has no solids."""
    from app.assembly import flat
    from app.doc.model import SPACE_MODEL

    x = flat.drawing(doc, report)[0] if doc is not None and doc.drawing is d and flat.shown(doc)[0] else d
    solids = [e for e in x.entities(SPACE_MODEL) if e.kind == "solidbody"]
    if not solids:
        return d
    if x is d:
        x = copy.copy(d)
        x.ents = dict(d.ents)
        x.recorder = None
        x.way_back = {}
    gone = {e.handle for e in solids}
    made, left, total = [], [], 0
    for e in solids:
        try:
            got = entities(x, e)
        except work.SolidError as err:
            left.append(e.handle)
            report.warn('The edges of "%s" are not in the file. %s' % (e.name, err))
            continue
        total += len(got)
        if total > MAX_EDGES:
            left.append(e.handle)
            continue
        made += got
    x.spaces = {**d.spaces, SPACE_MODEL: [h for h in x.spaces.get(SPACE_MODEL, ()) if h not in gone or h in left]}
    for e in made:
        x.add_entity(e, SPACE_MODEL)
    n = len(solids) - len(left)
    if n:
        report.convert("solidbody", n)
        report.warn("%d solid%s in the file as %s edges only: lines, arcs and curves, without faces or volume. Choose STEP to keep %s." % (n, " is" if n == 1 else "s are", "its" if n == 1 else "their", "it" if n == 1 else "them"))
    return x
