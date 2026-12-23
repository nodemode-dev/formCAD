"""Stored shapes as solids, and the question whether a building element that FormCAD makes has the same shape. Lengths are
millimetres."""

import math

import manifold3d as mf
import numpy as np

from app.building import forms

TOL = 3.0
GAP = 0.05
MAX_FLOOR = 5000


def solid(rows):
    """One solid from the pieces of a stored shape, or None when they do not close."""
    at, vs, ts = 0, [], []
    for v, t in rows:
        vs.append(v)
        ts.append(np.asarray(t, np.int64) + at)
        at += len(v)
    if not vs:
        return None
    v, t = np.concatenate(vs), np.concatenate(ts)
    s = closed(v, t, GAP)
    if s is None and len(t) < 20000:
        from app.meshes import core
        from app.meshes.core import Mesh, MeshError

        for gap in (0.05, 0.5, 1.0):
            try:
                m, _n = core.weld(Mesh(v, t), gap)
                m, _n = core.remove_degenerate(m)
                m, _n = core.unify(m)
            except (MeshError, ValueError):
                return None
            s = closed(m.v, m.t, gap)
            if s is not None:
                break
    return s


def closed(v, t, gap: float):
    try:
        s = forms.solid(v, t, gap)
    except (RuntimeError, ValueError):
        return None
    return s if s is not None and s.volume() > 1.0 else None


def thick(part) -> float:
    """How thick a left-over piece is on average."""
    a = part.surface_area()
    return 2.0 * part.volume() / a if a > 0 else 0.0


def rest(a, b, tol: float = TOL) -> list:
    """The pieces of a outside b that are thicker than the tolerance."""
    d = a - b
    if d.is_empty() or (thick(d) < 0.02 and d.volume() < 1e4):
        return []
    return [p for p in d.decompose() if thick(p) > tol]


def same(a, b, tol: float = TOL) -> bool:
    if a is None or b is None or a.is_empty() or b.is_empty():
        return False
    p, q = a.bounding_box(), b.bounding_box()
    if max(abs(x - y) for x, y in zip(p, q)) > tol:
        return False
    return not rest(a, b, tol) and not rest(b, a, tol)


def rings(cs, eps: float = 0.05) -> list:
    """The outlines of a section, the largest first, without points that lie on a straight line."""
    out = []
    for r in cs.simplify(eps).to_polygons():
        pts = [[float(x), float(y)] for x, y in r]
        if len(pts) >= 3 and abs(area(pts)) > 1.0:
            out.append(pts)
    out.sort(key=lambda r: -abs(area(r)))
    return out


def area(r) -> float:
    return 0.5 * sum(r[i][0] * r[(i + 1) % len(r)][1] - r[(i + 1) % len(r)][0] * r[i][1] for i in range(len(r)))


def parts(cs, eps: float = 0.05) -> tuple:
    """Outer outlines and holes of a section."""
    rs = rings(cs, eps)
    return [r for r in rs if area(r) > 0], [r for r in rs if area(r) < 0]


def box_of(ring):
    """Left, bottom, right and top of a ring that is an upright rectangle, or None."""
    xs, ys = [p[0] for p in ring], [p[1] for p in ring]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    return (x0, y0, x1, y1) if abs(abs(area(ring)) - (x1 - x0) * (y1 - y0)) < 0.5 * (x1 - x0 + y1 - y0) else None


def prism(s):
    """Section, bottom and top when a solid is a straight upright prism, else None."""
    b = s.bounding_box()
    z0, z1 = b[2], b[5]
    if z1 - z0 < 1.0:
        return None
    cs = s.slice((z0 + z1) / 2.0)
    if cs.is_empty():
        return None
    return (cs, z0, z1) if same(cs.extrude(z1 - z0).translate([0.0, 0.0, z0]), s) else None


def ground(rows) -> tuple | None:
    """The outline of a room on its main floor, its holes, the floor's height, the highest point, and the volume when the
    stored shape is closed. Doors with a step make small floors of their own below; they do not count."""
    at, vs, ts = 0, [], []
    for v, t in rows:
        vs.append(v)
        ts.append(np.asarray(t, np.int64) + at)
        at += len(v)
    v, t = np.concatenate(vs), np.concatenate(ts)
    s = solid(rows)
    n = np.cross(v[t[:, 1]] - v[t[:, 0]], v[t[:, 2]] - v[t[:, 0]])
    size = np.linalg.norm(n, axis=1)
    flat = np.nonzero(np.abs(n[:, 2]) > 0.9999 * np.maximum(size, 1e-9))[0]
    if not len(flat):
        return None
    z = v[t[flat, 0], 2]
    middle = (v[:, 2].min() + v[:, 2].max()) / 2.0
    low = {}
    for k, h in zip(flat, z):
        if h < middle:
            low[round(float(h))] = low.get(round(float(h)), 0.0) + float(size[k])
    if not low:
        return None
    floor = max(low, key=low.get)
    z0 = float(np.median(z[np.abs(z - floor) < 1.0]))
    if s is not None:
        cs = s.slice(z0 + 1.0)
        if len(parts(cs)[0]) != 1:
            cs = s.slice((z0 + float(v[:, 2].max())) / 2.0)
    else:
        tri = [v[t[k]][:, :2] for k, h in zip(flat, z) if abs(h - floor) < 1.0]
        if len(tri) > MAX_FLOOR:
            return None
        cs = mf.CrossSection([q if area(q) > 0 else q[::-1] for q in tri], mf.FillRule.NonZero).offset(0.2, mf.JoinType.Miter, 4.0).offset(-0.2, mf.JoinType.Miter, 4.0)
    outer, holes = parts(cs)
    if len(outer) != 1:
        return None
    return outer[0], holes, z0, float(v[:, 2].max()), float(s.volume()) if s is not None else 0.0


def turned(s, x, y, z, origin):
    """The solid in a frame of its own: x, y, z are its axes in space."""
    R = np.stack([np.asarray(x, float), np.asarray(y, float), np.asarray(z, float)])
    return s.transform(np.concatenate([R, (-R @ np.asarray(origin, float))[:, None]], axis=1))


def profile_turned(cs):
    """A section and the quarter turns, in degrees, that its outline stands turned by."""
    for a in (0.0, 90.0, 180.0, 270.0):
        p = profile(cs.rotate(-a) if a else cs)
        if p:
            c = math.cos(math.radians(a)), math.sin(math.radians(a))
            x, y = p.pop("mid")
            return p, a, (x * c[0] - y * c[1], x * c[1] + y * c[0])
    return None, 0.0, (0.0, 0.0)


def round_one(outer, holes):
    """A circle, or a pipe, whose points all lie on it."""
    ring = np.asarray(outer)
    q = np.roll(ring, -1, axis=0)
    k = ring[:, 0] * q[:, 1] - q[:, 0] * ring[:, 1]
    mid = ((ring + q) * k[:, None]).sum(axis=0) / (3.0 * k.sum())
    r = np.linalg.norm(ring - mid, axis=1)
    if len(ring) < 10 or np.ptp(r) > 0.5 or np.linalg.norm(q - ring, axis=1).max() > 0.7 * r.max():
        return None
    p = {"kind": "circle", "w": round(2.0 * float(r.max()), 3), "d": round(2.0 * float(r.max()), 3), "mid": (float(mid[0]), float(mid[1]))}
    if holes:
        i = np.linalg.norm(np.asarray(holes[0]) - mid, axis=1)
        if np.ptp(i) > 0.5:
            return None
        p["t"] = round(float(r.max() - i.max()), 3)
    return p


def profile(cs):
    """The section that a flat outline is, and where its middle lies, or None: rectangle, circle, I, channel, angle, tee, or
    a hollow rectangle or circle."""
    outer, holes = parts(cs, 0.02)
    if len(outer) != 1 or len(holes) > 1:
        return None
    got = round_one(outer[0], holes)
    if got:
        return got
    b = cs.bounds()
    w, d = b[2] - b[0], b[3] - b[1]
    if w < 1.0 or d < 1.0:
        return None
    cs = cs.translate([-(b[0] + b[2]) / 2.0, -(b[1] + b[3]) / 2.0])
    from app.building import geometry as G

    tries = []
    t = 0.0
    if holes:
        xs = [p[0] for p in holes[0]]
        t = (w - (max(xs) - min(xs))) / 2.0
        if t < 0.5:
            return None
    size = {"w": round(w, 3), "d": round(d, 3)}
    if t:
        size["t"] = round(t, 3)
    tries.append({"kind": "rect", **size})
    if not holes:
        web = section_width(cs, 0.0, True)
        flange = section_width(cs, 0.42 * w, False, True)
        if web and flange and web < 0.7 * w and flange < 0.45 * d:
            thin = {"w": size["w"], "d": size["d"], "tw": round(web, 3), "tf": round(flange, 3)}
            tries += [{"kind": k, **thin} for k in ("i", "channel", "tee")]
        leg = section_width(cs, 0.42 * w, False)
        if leg and leg < 0.45 * d:
            tries.append({"kind": "angle", **size, "t": round(leg, 3)})
    for p in tries:
        try:
            made = G._profile_section(p)
        except Exception:
            continue
        if close(made, cs):
            return {**p, "mid": ((b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0)}
    return None


def section_width(cs, at: float, across: bool, lowest: bool = False) -> float:
    """The length of the cut of an outline along a line at height y (across) or at place x."""
    big = 1e5
    strip = mf.CrossSection.square([2 * big, 0.02], True).translate([0.0, at]) if across else mf.CrossSection.square([0.02, 2 * big], True).translate([at, 0.0])
    got = [p for p in (cs ^ strip).to_polygons()]
    if not got:
        return 0.0
    i = 0 if across else 1
    spans = sorted((min(p[i] for p in r), max(p[i] for p in r)) for r in got)
    return float(spans[0][1] - spans[0][0]) if lowest or len(spans) == 1 else 0.0


def close(a, b, tol: float = TOL) -> bool:
    """Whether two flat outlines are the same within the tolerance, piece by piece."""
    for x, y in ((a, b), (b, a)):
        for r in (x - y).decompose():
            around = sum(math.dist(p, q) for ring in r.to_polygons() for p, q in zip(ring, list(ring[1:]) + [ring[0]]))
            if around and 2.0 * r.area() / around > tol:
                return False
    return True
