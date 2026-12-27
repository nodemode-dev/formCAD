"""Flat objects in a tilted plane (a direction in group 210 that is not straight up or down). They are shown where they are in the world,
seen from above: a circle becomes the exact curve of its outline in space, a text stands at its place. What the file said is kept
beside it, and goes back into the next file when the object was at most moved."""

import math

from ezdxf.math import OCS, Vec3

from app.doc.entities import Polyline3d, Spline, entity_from_dict
from app.interchange import dxfcommon as C

KEY = "tilted"
NEAR = 1e-5
UP = [0.0, 0.0, 1.0]
COMMON = tuple(k for k in C.COMMON_FIELDS if k not in ("normal", "thickness", "extra"))
POINTS = {"circle": ("center",), "arc": ("center",), "ellipse": ("center",), "text": ("position", "align_point"), "attdef": ("position", "align_point"), "insert": ("position",)}


def nearly_up(normal) -> bool:
    size = math.sqrt(sum(float(c) ** 2 for c in normal))
    return size > 0 and normal[2] > 0 and max(abs(normal[0]), abs(normal[1])) <= NEAR * size


def _w(ocs, p, z=None) -> list:
    return [float(c) for c in ocs.to_wcs((p[0], p[1], p[2] if z is None and len(p) > 2 else z or 0.0))]


def _curve(steps: list) -> Spline:
    """One exact curve of second degree. A step is a line (start, end) or an arc (centre, axis, other axis, from, to)."""
    points, weights = [], []

    def add(a, mid, b, weight):
        points.extend([mid, b] if points else [a, mid, b])
        weights.extend([weight, 1.0] if weights else [1.0, weight, 1.0])

    for step in steps:
        if len(step) == 2:
            a, b = Vec3(step[0]), Vec3(step[1])
            add(a, (a + b) / 2, b, 1.0)
            continue
        centre, u, v, t0, t1 = step
        n = max(1, math.ceil(abs(t1 - t0) / (math.pi / 2) - 1e-9))
        for i in range(n):
            a, b = t0 + (t1 - t0) * i / n, t0 + (t1 - t0) * (i + 1) / n
            m, k = (a + b) / 2, math.cos((b - a) / 2)
            add(centre + u * math.cos(a) + v * math.sin(a), centre + (u * math.cos(m) + v * math.sin(m)) / k, centre + u * math.cos(b) + v * math.sin(b), k)
    pieces = (len(points) - 1) // 2
    knots = [0.0] * 3 + [float(i) for i in range(1, pieces) for _ in range(2)] + [float(pieces)] * 3
    return Spline(degree=2, knots=knots, control_points=[[float(c) for c in p] for p in points], weights=weights)


def _bulged(verts: list, closed: bool, ocs, z: float) -> list:
    steps = []
    ux, uy = Vec3(ocs.to_wcs((1, 0, 0))), Vec3(ocs.to_wcs((0, 1, 0)))
    for i, v in enumerate(verts if closed else verts[:-1]):
        a, b, bulge = v["p"], verts[(i + 1) % len(verts)]["p"], v.get("bulge") or 0.0
        if math.dist(a, b) < 1e-12:
            continue
        if not bulge:
            steps.append((_w(ocs, a, z), _w(ocs, b, z)))
            continue
        turn = 4.0 * math.atan(bulge)
        r = math.dist(a, b) / (2.0 * math.sin(turn / 2.0))
        mx, my, h = (a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0, r * math.cos(turn / 2.0) / math.dist(a, b)
        cx, cy = mx - (b[1] - a[1]) * h, my + (b[0] - a[0]) * h
        t0 = math.atan2(a[1] - cy, a[0] - cx)
        steps.append((Vec3(_w(ocs, (cx, cy), z)), ux * abs(r), uy * abs(r), t0, t0 + turn))
    return steps


def _shown(e, ocs, near: bool):
    if near:
        out = e.clone()
        if e.kind == "lwpolyline":
            spots = [_w(ocs, v["p"], e.elevation) for v in e.vertices]
            for v, p in zip(out.vertices, spots):
                v["p"] = p[:2]
            out.elevation = spots[0][2] if spots else e.elevation
            return out
        if e.kind == "ellipse" or e.kind not in POINTS:
            return None
        for name in POINTS[e.kind]:
            if getattr(e, name) is not None:
                setattr(out, name, _w(ocs, getattr(e, name)))
        return out
    ux, uy = Vec3(ocs.to_wcs((1, 0, 0))), Vec3(ocs.to_wcs((0, 1, 0)))
    if e.kind in ("circle", "arc"):
        a, b = (0.0, math.tau) if e.kind == "circle" else (e.start_angle, e.start_angle + ((e.end_angle - e.start_angle) % math.tau or math.tau))
        return _curve([(Vec3(_w(ocs, e.center)), ux * abs(e.radius), uy * abs(e.radius), a, b)])
    if e.kind == "ellipse":
        major = Vec3(e.major)
        turn = (e.end_param - e.start_param) % math.tau or math.tau
        return _curve([(Vec3(e.center), major, Vec3(e.normal).normalize().cross(major) * e.ratio, e.start_param, e.start_param + turn)])
    if e.kind == "lwpolyline":
        if any(v.get("bulge") for v in e.vertices):
            steps = _bulged(e.vertices, e.closed, ocs, e.elevation)
            return _curve(steps) if steps else None
        return Polyline3d(points=[_w(ocs, v["p"], e.elevation) for v in e.vertices], closed=e.closed)
    if e.kind == "solid":
        out = e.clone()
        out.corners = [_w(ocs, p) for p in e.corners]
        return out
    if e.kind in ("text", "attdef") or e.kind == "insert":
        out = e.clone()
        for name in POINTS[e.kind]:
            if getattr(e, name) is not None:
                setattr(out, name, _w(ocs, getattr(e, name)))
        way = ux * math.cos(e.rotation) + uy * math.sin(e.rotation)
        if math.hypot(way.x, way.y) > 1e-6:
            out.rotation = math.atan2(way.y, way.x)
        if e.kind == "insert" and e.array:
            up = uy * math.cos(e.rotation) - ux * math.sin(e.rotation)
            c, s = math.cos(out.rotation), math.sin(out.rotation)
            out.array = {**e.array, "col_spacing": float(e.array.get("col_spacing", 0.0) or 0.0) * math.hypot(way.x, way.y), "row_spacing": float(e.array.get("row_spacing", 0.0) or 0.0) * (up.y * c - up.x * s)}
        return out
    if e.kind == "hatch":
        rings = []
        for loop in e.loops:
            ring = []
            for i, v in enumerate(loop.get("vertices", [])):
                w = loop["vertices"][(i + 1) % len(loop["vertices"])]
                ring += _flat(v["p"], w["p"], v.get("bulge") or 0.0)
            rings.append([_w(ocs, p, e.elevation) for p in ring])
        if not rings:
            return None
        ring = rings[0]
        area = abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(ring, ring[1:] + ring[:1]))) / 2.0
        size = max(math.dist(ring[0], p) for p in ring)
        if area <= 1e-6 * size * size:
            return Polyline3d(points=ring, closed=True)
        out = e.clone()
        out.elevation, out.associative = 0.0, False
        out.loops = [{**loop, "sources": [], "vertices": [{"p": p[:2], "bulge": 0.0} for p in ring]} for loop, ring in zip(e.loops, rings)]
        return out
    return None


def _flat(a, b, bulge: float) -> list:
    if not bulge or math.dist(a, b) < 1e-12:
        return [a[:2]]
    turn = 4.0 * math.atan(bulge)
    h = 1.0 / math.tan(turn / 2.0) / 2.0
    cx, cy = (a[0] + b[0]) / 2.0 - (b[1] - a[1]) * h, (a[1] + b[1]) / 2.0 + (b[0] - a[0]) * h
    n = max(2, math.ceil(abs(turn) / math.radians(5)))
    return [a[:2]] + [[cx + (a[0] - cx) * math.cos(t) - (a[1] - cy) * math.sin(t), cy + (a[0] - cx) * math.sin(t) + (a[1] - cy) * math.cos(t)] for t in (turn * i / n for i in range(1, n))]


def _shape(e) -> tuple:
    """Every point of an object, and everything else that is its own, but for its colour and layer."""
    points = [list(getattr(e, n)) for n in e.POINTS if getattr(e, n) is not None]
    points += [list(p) for n in e.POINT_LISTS for p in getattr(e, n)] + [list(v["p"]) for n in e.VERTEX_LISTS for v in getattr(e, n)]
    if e.kind == "solid":
        points = [list(p) for p in e.corners]
    if e.kind == "hatch":
        points = [list(v["p"]) for loop in e.loops for v in loop["vertices"]]
    skip = {*C.COMMON_FIELDS, *e.POINTS, *e.POINT_LISTS, "corners", "loops", "vertices", "origin", "fit_method", "attributes", "elevation"}
    rest = {k: v for k, v in e.to_dict().items() if k not in skip}
    if e.VERTEX_LISTS:
        rest["bends"] = [{k: x for k, x in v.items() if k != "p"} for v in e.vertices]
    return points, rest


def stand(e):
    """The object as it is seen from above, or None when it stays as the file has it."""
    if e.kind not in POINTS and e.kind not in ("lwpolyline", "solid", "hatch"):
        return None
    near = nearly_up(e.normal)
    try:
        out = _shown(e, OCS(e.normal), near)
    except (ValueError, ZeroDivisionError, OverflowError):
        return None
    if out is None:
        return None
    for name in COMMON:
        setattr(out, name, getattr(e, name))
    was = {k: v for k, v in e.to_dict().items() if k not in COMMON and k != "extra"}
    out.normal, out.thickness = list(UP), 0.0
    if e.extra.get("old_style"):
        was["old_style"] = True
    out.extra = {k: v for k, v in e.extra.items() if k not in ("box", "old_style")}
    points, rest = _shape(out)
    out.extra[KEY] = {"was": was, "points": points, "rest": rest}
    return out


def back(e):
    """The object for a file: in its plane again when it was at most moved, else as it is shown now."""
    kept = e.extra[KEY]
    plain = e.clone()
    plain.extra.pop(KEY, None)
    points, rest = _shape(e)
    if rest != kept["rest"] or len(points) != len(kept["points"]) or not points:
        return plain
    step = [a - b for a, b in zip(points[0], kept["points"][0])]
    size = max(1.0, *(abs(c) for p in points for c in p))
    if any(abs(a - b - s) > 1e-9 * size for p, q in zip(points, kept["points"]) for a, b, s in zip(p, q, step)):
        return plain
    was = dict(kept["was"])
    if was.pop("old_style", False):
        plain.extra["old_style"] = True
    out = entity_from_dict({**was, **{k: getattr(plain, k) for k in COMMON}, "extra": plain.extra})
    if out.kind == "insert":
        out.attributes = plain.attributes
    move = Vec3(*step) if len(step) == 3 else Vec3(*step, 0.0)
    if move.magnitude <= 1e-12 * size:
        return out
    if out.kind != "ellipse":
        move = OCS(out.normal).from_wcs(move)
    for name in POINTS.get(out.kind, ()):
        p = getattr(out, name)
        if p is not None:
            setattr(out, name, [p[0] + move.x, p[1] + move.y, (p[2] if len(p) > 2 else 0.0) + move.z])
    if out.kind == "lwpolyline":
        out.elevation += move.z
        for v in out.vertices:
            v["p"] = [v["p"][0] + move.x, v["p"][1] + move.y]
    elif out.kind == "solid":
        out.corners = [[p[0] + move.x, p[1] + move.y, p[2] + move.z] for p in out.corners]
    elif out.kind == "hatch":
        out.elevation += move.z
        for loop in out.loops:
            for v in loop["vertices"]:
                v["p"] = [v["p"][0] + move.x, v["p"][1] + move.y]
        out.origin = [out.origin[0] + move.x, out.origin[1] + move.y]
    return out
