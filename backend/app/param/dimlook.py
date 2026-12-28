"""Where the dimensions of a sketch stand: beside the shape, the short ones nearest, with the two points each one measures."""

import math

from app.param import intent
from app.param import store as S

STEP = 0.07


def pieces_by_part(ent) -> dict:
    return {p.part: p for p in intent.pieces(ent)}


def foot(line, p):
    u = intent.unit(line.a, line.b)
    t = (p[0] - line.a[0]) * u[0] + (p[1] - line.a[1]) * u[1]
    return [line.a[0] + t * u[0], line.a[1] + t * u[1]]


def measured(d, rec, point_of):
    """The two points a distance runs between and its direction, or None."""
    ends = []
    for h, part in rec["refs"]:
        ent = d.get(int(h))
        if ent is None:
            return None
        side = pieces_by_part(ent).get(part)
        ends.append(side if side is not None and side.kind == "line" else point_of(ent, part))
    if len(ends) == 1:
        if not isinstance(ends[0], intent.Piece):
            return None
        a, b = ends[0].a, ends[0].b
    else:
        a, b = ends[0], ends[1]
        if isinstance(a, intent.Piece) and isinstance(b, intent.Piece):
            b = [(b.a[k] + b.b[k]) / 2.0 for k in (0, 1)]
        if isinstance(a, intent.Piece):
            a = foot(a, b)
        elif isinstance(b, intent.Piece):
            b = foot(b, a)
        if a is None or b is None:
            return None
    kind = rec["kind"]
    u = [1.0, 0.0] if kind == "hdistance" else [0.0, 1.0] if kind == "vdistance" else intent.unit(a, b)
    return (a, b, u) if math.dist(a, b) > 1e-12 else None


def looks(d, name, recs, point_of) -> dict:
    """Constraint id to {p, a, b, u} for the distances of one sketch and {p, a, c} for its radii and diameters."""
    boxes = [b for b in (d.get(h).bounds() for h in S.members(d, S.get_sketch(d, name)) if d.get(h) is not None) if b]
    if not boxes:
        return {}
    box = [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)]
    step = STEP * max(box[2] - box[0], box[3] - box[1], 1e-9)
    mid = [(box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0]
    out = {}
    lanes = {}
    rows = []
    for r in recs:
        if r["kind"] in ("radius", "diameter"):
            ent = d.get(int(r["refs"][0][0]))
            arc = pieces_by_part(ent).get(r["refs"][0][1]) if ent is not None else None
            if arc is None or arc.kind == "line":
                continue
            t = arc.a0 + ((arc.a1 - arc.a0) % math.tau) / 2.0 if arc.kind == "arc" else math.pi / 4.0
            v = [math.cos(t), math.sin(t)]
            out[r["id"]] = {"p": [arc.c[0] + (arc.r + step) * v[0], arc.c[1] + (arc.r + step) * v[1]], "a": [arc.c[0] + arc.r * v[0], arc.c[1] + arc.r * v[1]], "c": list(arc.c)}
        elif r["kind"] in ("distance", "hdistance", "vdistance"):
            got = measured(d, r, point_of)
            if got is not None:
                rows.append((abs((got[1][0] - got[0][0]) * got[2][0] + (got[1][1] - got[0][1]) * got[2][1]), r["id"], got))
    for size, cid, (a, b, u) in sorted(rows, key=lambda q: (q[0], q[1])):
        at = [(a[k] + b[k]) / 2.0 for k in (0, 1)]
        level = abs(u[1]) <= 1e-9 or abs(u[0]) <= 1e-9
        if level:
            k = 1 if abs(u[1]) <= 1e-9 else 0
            near = min(a[k], b[k]) - box[k] <= box[k + 2] - max(a[k], b[k])
            span = sorted((a[1 - k], b[1 - k]))
            lane = lanes.setdefault((k, near), [])
            n = next(i for i in range(len(lane) + 1) if i == len(lane) or all(span[1] <= s[0] + 1e-9 or span[0] >= s[1] - 1e-9 for s in lane[i]))
            if n == len(lane):
                lane.append([])
            lane[n].append(span)
            off = (n + 1) * step
            at[k] = box[k] - off if near else box[k + 2] + off
        else:
            m = [-u[1], u[0]]
            s = 1.0 if (at[0] - mid[0]) * m[0] + (at[1] - mid[1]) * m[1] >= 0 else -1.0
            at = [at[0] + s * step * m[0], at[1] + s * step * m[1]]
        out[cid] = {"p": at, "a": list(a), "b": list(b), "u": u}
    return out
