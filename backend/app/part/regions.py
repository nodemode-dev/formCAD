import math

from app.doc import curves2d as C
from app.doc import planar as P
from app.doc.entities import Arc, Circle, Line, LwPolyline
from app.part.registry import PartError

FACE = "face"
MAX_SHAPES = 2000


def uv_of(p, fr):
    o, x, n = fr["origin"], fr["x"], fr["normal"]
    y = [n[1] * x[2] - n[2] * x[1], n[2] * x[0] - n[0] * x[2], n[0] * x[1] - n[1] * x[0]]
    w = [float(p[i]) - o[i] for i in range(3)]
    return [sum(w[i] * x[i] for i in range(3)), sum(w[i] * y[i] for i in range(3))]


def world_of(q, fr):
    o, x, n = fr["origin"], fr["x"], fr["normal"]
    y = [n[1] * x[2] - n[2] * x[1], n[2] * x[0] - n[0] * x[2], n[0] * x[1] - n[1] * x[0]]
    return [o[i] + x[i] * q[0] + y[i] * q[1] for i in range(3)]


def three_arc(a, m, b):
    ax, ay, bx, by, cx, cy = a[0], a[1], m[0], m[1], b[0], b[1]
    d = 2.0 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if abs(d) < 1e-12 * max(1.0, math.dist(a, b) ** 2):
        return None
    u = ((ax * ax + ay * ay) * (by - cy) + (bx * bx + by * by) * (cy - ay) + (cx * cx + cy * cy) * (ay - by)) / d
    v = ((ax * ax + ay * ay) * (cx - bx) + (bx * bx + by * by) * (ax - cx) + (cx * cx + cy * cy) * (bx - ax)) / d
    r = math.hypot(ax - u, ay - v)
    a0, am, a1 = (math.atan2(p[1] - v, p[0] - u) for p in (a, m, b))
    ccw = (am - a0) % (2 * math.pi) < (a1 - a0) % (2 * math.pi)
    return ([u, v], r, a0, a1) if ccw else ([u, v], r, a1, a0)


def entity(shape, fr):
    kind = shape.get("type")
    if kind == "line":
        a, b = uv_of(shape["a"], fr), uv_of(shape["b"], fr)
        if math.dist(a, b) < 1e-9:
            raise PartError("The line has no length.")
        return Line(start=[*a, 0.0], end=[*b, 0.0])
    if kind == "circle":
        r = float(shape["r"])
        if r <= 1e-9:
            raise PartError("The circle has no radius.")
        return Circle(center=[*uv_of(shape["c"], fr), 0.0], radius=r)
    if kind == "arc":
        a, m, b = (uv_of(shape[k], fr) for k in ("a", "m", "b"))
        got = three_arc(a, m, b)
        if got is None:
            return Line(start=[*a, 0.0], end=[*b, 0.0])
        c, r, a0, a1 = got
        return Arc(center=[*c, 0.0], radius=r, start_angle=a0, end_angle=a1)
    if kind == "poly":
        pts = [uv_of(p, fr) for p in shape["points"]]
        out = []
        for p in pts:
            if not out or math.dist(out[-1], p) > 1e-9:
                out.append(p)
        closed = bool(shape.get("closed", True))
        if closed and len(out) > 2 and math.dist(out[0], out[-1]) < 1e-9:
            out.pop()
        if len(out) < (3 if closed else 2):
            raise PartError("The outline needs more points.")
        return LwPolyline(vertices=[{"p": p, "bulge": 0.0} for p in out], closed=closed)
    raise PartError("Draw a line, an arc, a circle or an outline.")


def loop_entity(verts):
    if len(verts) == 2 and abs(abs(verts[0]["bulge"]) - 1.0) < 1e-9 and abs(abs(verts[1]["bulge"]) - 1.0) < 1e-9:
        a, b = verts[0]["p"], verts[1]["p"]
        return Circle(center=[(a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0, 0.0], radius=math.dist(a, b) / 2.0)
    return LwPolyline(vertices=[{"p": list(v["p"]), "bulge": float(v.get("bulge") or 0.0)} for v in verts], closed=True)


def polyline(e, step=0.12):
    if e.kind == "line":
        return [e.start[:2], e.end[:2]]
    if e.kind == "circle":
        n = 64
        return [[e.center[0] + e.radius * math.cos(2 * math.pi * k / n), e.center[1] + e.radius * math.sin(2 * math.pi * k / n)] for k in range(n + 1)]
    if e.kind == "arc":
        sw = (e.end_angle - e.start_angle) % (2 * math.pi) or 2 * math.pi
        n = max(2, int(math.ceil(sw / step)))
        return [[e.center[0] + e.radius * math.cos(e.start_angle + sw * k / n), e.center[1] + e.radius * math.sin(e.start_angle + sw * k / n)] for k in range(n + 1)]
    if e.kind == "lwpolyline":
        pts = P.flatten_loop(e.vertices, step) if e.closed else None
        if pts is None:
            pts = P.flatten_loop(e.vertices, step)
            last = e.vertices[-1]["p"]
            cut = max((i for i, p in enumerate(pts) if math.dist(p, last) < 1e-9), default=len(pts) - 1)
            return [list(p) for p in pts[:cut + 1]]
        return [list(p) for p in pts] + [list(pts[0])]
    if e.kind in ("ellipse", "spline"):
        pts = C.ellipse_points(e) if e.kind == "ellipse" else C.spline_points(e)
        return [list(p)[:2] for p in pts]
    return []


def find(ents, outline) -> list:
    prims = face_prims(outline)
    for e in ents:
        for p in C.prims_of(e):
            prims.append(p)
    if not prims:
        return []
    if len(prims) > MAX_SHAPES * 4:
        raise PartError("There are too many lines on this face to find the areas between them.")
    try:
        g = P.Graph(prims, prune=True)
    except P.TooComplex as err:
        raise PartError(str(err))
    out = []
    outer = {c: g.outline(c) for c in g.components()}
    for c in g.components():
        for seq, area in g.faces_of(c):
            if area <= g.tol * g.tol:
                continue
            verts, sources = g.loop(seq)
            out.append({"loop": verts, "sources": sources, "ring": g.sample(seq), "area": area, "comp": c, "holes": [], "hole_rings": []})
    for c, got in outer.items():
        if got is None:
            continue
        seq = got[0]
        ring = g.sample(seq)
        home = [r for r in out if r["comp"] != c and P.point_in_ring(ring[0][0], ring[0][1], r["ring"])]
        if home:
            r = min(home, key=lambda q: q["area"])
            verts, sources = g.loop(seq)
            r["holes"].append(P.reverse_loop(verts))
            r["hole_rings"].append(ring)
            r["sources"] = r["sources"] + [s for s in sources if s not in r["sources"]]
            r["area"] -= abs(got[1])
    rings = []
    if outline:
        fg = P.Graph(face_prims(outline), prune=True)
        rings = [fg.sample(o[0]) for o in (fg.outline(c) for c in fg.components()) if o is not None]
    for r in out:
        r["point"] = inner_point(r)
        r["on_face"] = sum(1 for q in rings if P.point_in_ring(r["point"][0], r["point"][1], q)) % 2 == 1
        r["drawn"] = any(s != FACE for s in r["sources"])
    return [r for r in out if r["on_face"] or r["drawn"]]


def face_prims(outline) -> list:
    prims = []
    for seg in outline or []:
        if seg[0] == "arc":
            got = three_arc(seg[1], seg[2], seg[3])
            if got is not None:
                c, r, a0, a1 = got
                prims.append(C.arc_prim(c, r, a0, (a1 - a0) % (2 * math.pi), FACE))
                continue
            seg = ("poly", [seg[1], seg[3]])
        if seg[0] == "circle":
            prims.append(C.arc_prim(seg[1], seg[2], 0.0, 2 * math.pi, FACE))
            continue
        prims += [C.line_prim(a, b, FACE) for a, b in zip(seg[1], seg[1][1:]) if math.dist(a, b) > 1e-9]
    return prims


def inner_point(r) -> list:
    ring = r["ring"]
    ys = sorted({round(p[1], 9) for p in ring})
    best = None
    for a, b in zip(ys, ys[1:]):
        y = (a + b) / 2.0
        xs = []
        for loop in [ring] + r["hole_rings"]:
            for i in range(len(loop)):
                p, q = loop[i - 1], loop[i]
                if (p[1] > y) != (q[1] > y):
                    xs.append(p[0] + (q[0] - p[0]) * (y - p[1]) / (q[1] - p[1]))
        xs.sort()
        for u, v in zip(xs[0::2], xs[1::2]):
            w = min(v - u, b - a)
            if best is None or w > best[0]:
                best = (w, [(u + v) / 2.0, y])
        if len(ys) > 200 and best is not None and best[0] > 0:
            continue
    return best[1] if best else [sum(p[0] for p in ring) / len(ring), sum(p[1] for p in ring) / len(ring)]


def pick(rows, q):
    hit = [r for r in rows if P.point_in_ring(q[0], q[1], r["ring"]) and not any(P.point_in_ring(q[0], q[1], h) for h in r["hole_rings"])]
    return min(hit, key=lambda r: r["area"]) if hit else None
