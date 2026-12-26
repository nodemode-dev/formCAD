"""The plain objects of a drawing as numbers: a line, circle, arc or polyline needs no text until someone asks for it.

A flat record is (kind, head, numbers). `write` gives the text the scene always had for it."""

import json
import math

from app.display import flatten
from app.doc import geom as G

_encode = json.JSONEncoder(separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode
LINE_FMT = '{"h":%d,"kind":"line",%s,"order":%d,"geom":{"type":"line","p1":[%r,%r],"p2":[%r,%r]},"prims":[],"grips":[{"id":"start","p":[%r,%r],"kind":"end"},{"id":"mid","p":[%r,%r],"kind":"mid"},{"id":"end","p":[%r,%r],"kind":"end"}],"bounds":[%r,%r,%r,%r]}'


def _grip(gid, p, kind):
    return {"id": gid, "p": [p[0], p[1]], "kind": kind}


def _join(h, kind, head, order, g, grips, box):
    return '{"h":%d,"kind":"%s",%s,"order":%d,"geom":%s,"prims":[],"grips":%s,"bounds":%s}' % (h, kind, head, order, _encode(g), _encode(grips), _encode(box))


def _write_line(head, n):
    h, order, x0, y0, x1, y1 = n
    return LINE_FMT % (h, head, order, x0, y0, x1, y1, x0, y0, (x0 + x1) / 2.0, (y0 + y1) / 2.0, x1, y1, min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))


def _write_circle(head, n):
    h, order, x, y, r = n
    grips = [_grip("center", (x, y), "center")] + [_grip("q%d" % k, G.polar((x, y), r, k * math.pi / 2.0), "quadrant") for k in range(4)]
    return _join(h, "circle", head, order, {"type": "circle", "c": [x, y], "r": r}, grips, [x - r, y - r, x + r, y + r])


def _write_arc(head, n):
    h, order, x, y, r, a0, a1, *box = n
    c = (x, y)
    grips = [_grip("start", G.polar(c, r, a0), "end"), _grip("mid", G.polar(c, r, a0 + G.ccw_sweep(a0, a1) / 2.0), "mid"), _grip("end", G.polar(c, r, a1), "end"), _grip("center", c, "center")]
    return _join(h, "arc", head, order, {"type": "arc", "c": [x, y], "r": r, "a0": a0, "a1": a1}, grips, box)


def _seg_mid(p, q, bulge):
    arc = G.bulge_to_arc(p, q, bulge)
    if arc:
        c, r, a0, a1, _ccw = arc
        return G.polar(c, r, a0 + G.ccw_sweep(a0, a1) / 2.0)
    return G.midpoint(p, q)


def _write_poly(head, n):
    h, order, elev, closed, count = n[:5]
    pts = [n[i:i + 3] for i in range(9, len(n), 3)]
    grips = []
    for i, p in enumerate(pts):
        grips.append(_grip("v%d" % i, p, "vertex"))
        if i < count - 1 or closed:
            grips.append(_grip("m%d" % i, _seg_mid(p[:2], pts[(i + 1) % count][:2], p[2]), "segmid"))
    g = {"type": "poly", "verts": [[p[0], p[1], p[2], 0.0, 0.0] for p in pts], "closed": bool(closed), "elev": elev}
    return _join(h, "lwpolyline", head, order, g, grips, list(n[5:9]))


WRITERS = {"line": _write_line, "circle": _write_circle, "arc": _write_arc, "poly": _write_poly}


def write(rec):
    return WRITERS[rec[0]](rec[1], rec[2])


def _sound(box):
    s = box[0] + box[1] + box[2] + box[3]
    return s - s == 0.0


def circle(e, order):
    x, y, r = float(e.center[0]), float(e.center[1]), float(e.radius)
    box = [x - r, y - r, x + r, y + r]
    return ((e.handle, order, x, y, r), box) if _sound(box) else None


def arc(e, order):
    x, y, r, a0, a1 = float(e.center[0]), float(e.center[1]), float(e.radius), float(e.start_angle), float(e.end_angle)
    if not _sound((x, y, r, a0 + a1)):
        return None
    box = [float(v) for v in G.arc_bounds((x, y), r, a0, a1)]
    return ((e.handle, order, x, y, r, a0, a1, *box), box) if _sound(box) else None


def poly(e, order):
    if getattr(e, "const_width", 0.0) or not e.vertices:
        return None
    nums = []
    bent = False
    for v in e.vertices:
        if v.get("sw") or v.get("ew"):
            return None
        b = float(v.get("bulge", 0.0) or 0.0)
        bent = bent or b != 0.0
        p = v["p"]
        nums += (float(p[0]), float(p[1]), b)
    closed = bool(e.closed)
    if bent:
        pts = flatten.poly_pts([nums[i:i + 3] for i in range(0, len(nums), 3)], closed)
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    else:
        xs, ys = nums[0::3], nums[1::3]
    box = [min(xs), min(ys), max(xs), max(ys)]
    elev = float(e.elevation)
    if not _sound(box) or elev - elev != 0.0:
        return None
    return (e.handle, order, elev, int(closed), len(e.vertices), *box, *nums), box


READERS = {"circle": ("circle", circle), "arc": ("arc", arc), "lwpolyline": ("poly", poly)}


def read(e, head, order):
    """The flat record and the box of an object, or None when it needs the long way."""
    name, fn = READERS[e.kind]
    got = fn(e, order)
    return None if got is None else ((name, head, got[0]), got[1])
