import math

from app.doc import geom
from app.drawann import viewsrc
from app.doc.entities import Arc, Circle, Ellipse, Insert, Line, LwPolyline, MText, Point, Spline, Text

RANK = {"start": 0, "end": 0, "vertex": 0, "center": 1, "segcenter": 1, "mid": 2, "segmid": 2, "ins": 0, "pos": 0}


def _p(v):
    return (float(v[0]), float(v[1]))


def segment_arc(e, i):
    """Centre, radius, start angle and signed sweep of an arc segment of a polyline, or None."""
    n = len(e.vertices)
    if not (0 <= i < n and (i + 1 < n or e.closed)):
        return None
    b = float(e.vertices[i].get("bulge", 0.0) or 0.0)
    a = e.vertices[i]["p"]
    arc = geom.bulge_to_arc(a, e.vertices[(i + 1) % n]["p"], b)
    if arc is None:
        return None
    return arc[0], arc[1], math.atan2(a[1] - arc[0][1], a[0] - arc[0][0]), 4.0 * math.atan(b)


def segment_link(e, i, p):
    """A link to the place on an arc segment that the ray from its centre through p meets."""
    c, _r, a0, sweep = segment_arc(e, i)
    off = math.remainder(math.atan2(p[1] - c[1], p[0] - c[0]) - a0 - sweep / 2.0, math.tau)
    return {"h": e.handle, "t": "segarc", "i": i, "f": 0.5 + off / sweep}


def round_of(e, link):
    """Centre and radius of the round shape a link belongs to, or None."""
    if isinstance(e, (Arc, Circle)):
        return _p(e.center), float(e.radius)
    if isinstance(e, LwPolyline) and link.get("t") in ("segcenter", "segarc"):
        arc = segment_arc(e, int(link.get("i", -1)))
        return (_p(arc[0]), arc[1]) if arc else None
    return None


def turned_link(e, link, p):
    """The same link turned to p, when p still lies on the round shape."""
    found = round_of(e, link)
    if found is None or link.get("t") not in ("ang", "segarc"):
        return None
    c, r = found
    if abs(math.hypot(p[0] - c[0], p[1] - c[1]) - r) > 1e-7 * max(1.0, r):
        return None
    return circle_link(e, p) if link["t"] == "ang" else segment_link(e, int(link["i"]), p)


def feature_point(e, link):
    t = link.get("t")
    if isinstance(e, Line):
        if t == "start":
            return _p(e.start)
        if t == "end":
            return _p(e.end)
        if t == "mid":
            return ((e.start[0] + e.end[0]) / 2.0, (e.start[1] + e.end[1]) / 2.0)
    elif isinstance(e, Arc):
        a0, a1 = e.start_angle, e.end_angle
        if t == "start":
            return _p(geom.polar(e.center, e.radius, a0))
        if t == "end":
            return _p(geom.polar(e.center, e.radius, a1))
        if t == "mid":
            return _p(geom.polar(e.center, e.radius, a0 + geom.ccw_sweep(a0, a1) / 2.0))
        if t == "center":
            return _p(e.center)
        if t == "ang":
            return _p(geom.polar(e.center, e.radius, float(link.get("a", 0.0))))
    elif isinstance(e, Circle):
        if t == "center":
            return _p(e.center)
        if t == "ang":
            return _p(geom.polar(e.center, e.radius, float(link.get("a", 0.0))))
    elif isinstance(e, Ellipse):
        if t == "center":
            return _p(e.center)
    elif isinstance(e, LwPolyline):
        i = int(link.get("i", -1))
        n = len(e.vertices)
        if t == "vertex" and 0 <= i < n:
            return _p(e.vertices[i]["p"])
        if t == "segmid" and 0 <= i < n and (i + 1 < n or e.closed):
            arc = segment_arc(e, i)
            if arc is not None:
                return _p(geom.polar(arc[0], arc[1], arc[2] + arc[3] / 2.0))
            a, b = e.vertices[i]["p"], e.vertices[(i + 1) % n]["p"]
            return ((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0)
        if t == "corner":
            return corner_point(e, i)
        if t in ("segcenter", "segarc"):
            arc = segment_arc(e, i)
            if arc is None:
                return None
            return _p(arc[0]) if t == "segcenter" else _p(geom.polar(arc[0], arc[1], arc[2] + arc[3] * float(link.get("f", 0.5))))
    elif isinstance(e, Point):
        if t == "start":
            return _p(e.position)
    elif isinstance(e, (Insert, Text, MText)):
        if t == "ins":
            return _p(getattr(e, "align_point", None) or e.position) if isinstance(e, Text) else _p(e.position)
    elif isinstance(e, Spline):
        pts = e.fit_points or e.control_points
        if pts and t == "start":
            return _p(pts[0])
        if pts and t == "end":
            return _p(pts[-1])
    return None


def features_of(e):
    out = []
    if isinstance(e, Line):
        out += [({"t": "start"}), ({"t": "end"}), ({"t": "mid"})]
    elif isinstance(e, Arc):
        out += [{"t": "start"}, {"t": "end"}, {"t": "center"}, {"t": "mid"}]
    elif isinstance(e, (Circle, Ellipse)):
        out += [{"t": "center"}]
    elif isinstance(e, LwPolyline):
        n = len(e.vertices)
        out += [{"t": "vertex", "i": i} for i in range(n)]
        cnt = n if e.closed else n - 1
        out += [{"t": "segmid", "i": i} for i in range(max(cnt, 0))]
        out += [{"t": "segcenter", "i": i} for i in range(max(cnt, 0)) if e.vertices[i].get("bulge")]
    elif isinstance(e, Point):
        out += [{"t": "start"}]
    elif isinstance(e, (Insert, Text, MText)):
        out += [{"t": "ins"}]
    elif isinstance(e, Spline):
        out += [{"t": "start"}, {"t": "end"}]
    return out


def find_link(d, p, space, tol):
    best = None
    px, py = float(p[0]), float(p[1])
    for e in d.entities(space):
        if e.kind == "dimension" or not d.visible(e):
            continue
        if viewsrc.is_view(e):
            hit = viewsrc.nearest_link(d, e, (px, py), tol)
            if hit:
                return hit
            continue
        for link in features_of(e):
            fp = feature_point(e, link)
            if fp is None:
                continue
            if abs(fp[0] - px) <= tol and abs(fp[1] - py) <= tol:
                rank = RANK.get(link["t"], 3)
                if best is None or rank < best[0]:
                    best = (rank, dict(link, h=e.handle))
                    if rank == 0:
                        return best[1]
    return best[1] if best else None


def _meet(a, b, c, d):
    """Where the endless lines through a, b and through c, d meet, or None."""
    ux, uy, vx, vy = b[0] - a[0], b[1] - a[1], d[0] - c[0], d[1] - c[1]
    den = ux * vy - uy * vx
    if abs(den) <= 1e-9 * math.hypot(ux, uy) * math.hypot(vx, vy) or not den:
        return None
    k = ((c[0] - a[0]) * vy - (c[1] - a[1]) * vx) / den
    return a[0] + ux * k, a[1] + uy * k


def corner_point(e, i):
    """The sharp corner that segment i of a polyline rounds or cuts off."""
    n = len(e.vertices)
    if n < 4 or not (0 <= i < n) or not (e.closed or 1 <= i <= n - 3):
        return None
    at = [e.vertices[(i + k) % n] for k in (-1, 0, 1, 2)]
    if abs(at[0].get("bulge") or 0.0) >= geom.TINY_BULGE or abs(at[2].get("bulge") or 0.0) >= geom.TINY_BULGE:
        return None
    return _meet(*(v["p"] for v in at))


def corner_link(e, p, tol):
    """A link to a sharp corner at p that is rounded or cut off now."""
    if isinstance(e, LwPolyline):
        for i in range(len(e.vertices)):
            q = corner_point(e, i)
            if q and abs(q[0] - p[0]) <= tol and abs(q[1] - p[1]) <= tol:
                return {"h": e.handle, "t": "corner", "i": i}
    return None


def cross_point(e, other):
    return _meet(e.start, e.end, other.start, other.end) if isinstance(e, Line) and isinstance(other, Line) else None


def rim_link(e, p, tol):
    """A link to the place p on the rim of a circle, an arc or an arc segment of a polyline."""
    if isinstance(e, (Arc, Circle)):
        return circle_link(e, p) if abs(math.hypot(p[0] - e.center[0], p[1] - e.center[1]) - e.radius) <= tol else None
    if isinstance(e, LwPolyline):
        for i, v in enumerate(e.vertices):
            arc = segment_arc(e, i) if v.get("bulge") else None
            if arc is None or abs(math.hypot(p[0] - arc[0][0], p[1] - arc[0][1]) - arc[1]) > tol:
                continue
            link = segment_link(e, i, p)
            if -1e-6 <= link["f"] <= 1.0 + 1e-6:
                return link
    return None


def find_round(d, c, r, space, tol):
    """The first circle, arc or polyline arc with this centre and radius: the object and the link of its centre."""
    for e in d.entities(space):
        if not d.visible(e):
            continue
        rows = [{"t": "center"}] if isinstance(e, (Arc, Circle)) else [{"t": "segcenter", "i": i} for i, v in enumerate(e.vertices) if v.get("bulge")] if isinstance(e, LwPolyline) else []
        for link in rows:
            found = round_of(e, link) if link["t"] == "segcenter" else (_p(e.center), float(e.radius))
            if found and abs(found[1] - r) <= tol and math.hypot(found[0][0] - c[0], found[0][1] - c[1]) <= tol:
                return e, dict(link, h=e.handle)
    return None


def circle_link(e, p):
    a = math.atan2(p[1] - e.center[1], p[0] - e.center[0])
    return {"h": e.handle, "t": "ang", "a": a}
