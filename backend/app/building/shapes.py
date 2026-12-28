import math

import manifold3d as mf
import numpy as np

from app.building import model as M
from app.building import skeleton, slant, walls

STEP_LIP = 25.0


def _ccw(ring: list) -> list:
    r = [(float(p[0]), float(p[1])) for p in ring]
    return r if M.area([list(p) for p in r]) > 0 else r[::-1]


def prism(rings, z0: float, z1: float):
    if z1 - z0 <= 1e-6:
        return mf.Manifold()
    if rings and not isinstance(rings[0][0], (list, tuple)):
        rings = [_ccw(rings)]
    return mf.CrossSection(rings).extrude(z1 - z0).translate([0.0, 0.0, z0])


def box(cx, cy, cz, sx, sy, sz, angle=0.0):
    b = mf.Manifold.cube([sx, sy, sz], True)
    if angle:
        b = b.rotate([0.0, 0.0, math.degrees(angle)])
    return b.translate([cx, cy, cz])


def bar(p, q, size: float):
    p, q = np.asarray(p, float), np.asarray(q, float)
    L = float(np.linalg.norm(q - p))
    if L < 1e-6:
        return mf.Manifold()
    t = (q - p) / L
    side = np.cross([0.0, 0.0, 1.0], t)
    side = side / np.linalg.norm(side) if np.linalg.norm(side) > 1e-9 else np.array([1.0, 0.0, 0.0])
    up = np.cross(t, side)
    m = np.stack([side, up, t, p], axis=1)
    return mf.Manifold.cube([size, size, L]).translate([-size / 2.0, -size / 2.0, 0.0]).transform(m)


def slopes(e: dict) -> list:
    n = len(e["outline"])
    base = float(e.get("slope", 30.0))
    own = e.get("edges") or []
    out = []
    for i in range(n):
        o = own[i] if i < len(own) and isinstance(own[i], dict) else {}
        out.append(None if o.get("gable") else float(o.get("slope") or base))
    if e["roof"] == "gable" and not any(isinstance(o, dict) and o.get("gable") for o in own):
        ring = e["outline"]
        L = [math.dist(ring[i], ring[(i + 1) % n]) for i in range(n)]
        long = max(range(n), key=lambda i: L[i])
        d = ((ring[(long + 1) % n][0] - ring[long][0]) / L[long], (ring[(long + 1) % n][1] - ring[long][1]) / L[long])
        for i in range(n):
            u = ((ring[(i + 1) % n][0] - ring[i][0]) / (L[i] or 1.0), (ring[(i + 1) % n][1] - ring[i][1]) / (L[i] or 1.0))
            if abs(u[0] * d[0] + u[1] * d[1]) < 0.35:
                before = ring[i - 1]
                after = ring[(i + 2) % n]
                sgn = 1.0 if M.area(ring) > 0 else -1.0
                convex = all(((q[0] - p[0]) * (r[1] - q[1]) - (q[1] - p[1]) * (r[0] - q[0])) * sgn > 0 for p, q, r in ((before, ring[i], ring[(i + 1) % n]), (ring[i], ring[(i + 1) % n], after)))
                if convex:
                    out[i] = None
    return out


def faces(e: dict) -> list | None:
    if e["roof"] == "flat" or (e["roof"] != "single" and e.get("slope", 0) <= 0):
        return None
    if e["roof"] == "single":
        return None
    sp = [0.0 if s is None else 1.0 / math.tan(math.radians(s)) for s in slopes(e)]
    if all(s <= 0 for s in sp):
        return None
    return skeleton.faces(e["outline"], sp)


def _lift(e: dict) -> float:
    s = [x for x in slopes(e) if x is not None] if e["roof"] in ("hip", "gable") else [float(e.get("slope", 0.0))]
    return e["thickness"] / math.cos(math.radians(max(s or [0.0])))


def roof_stretch(e: dict) -> tuple:
    """The surface of a roof along its slopes over its plan area, and how thick it stands upright."""
    if e["roof"] == "flat" or e.get("slope", 0) <= 0:
        return 1.0, float(e["thickness"])
    fs = faces(e) if e["roof"] in ("hip", "gable") else None
    if fs is None:
        c = math.cos(math.radians(e["slope"]))
        return 1.0 / c, e["thickness"] / c
    sl = slopes(e)
    plan = [(abs(M.area([list(p) for p in f])), sl[i] or 0.0) for i, f in fs if f is not None]
    whole = sum(a for a, _s in plan)
    return (sum(a / math.cos(math.radians(s)) for a, s in plan) / whole if whole else 1.0), _lift(e)


def roof_shell(e: dict, z: float):
    ring = _ccw(e["outline"])
    t = e["thickness"]
    if e["roof"] == "flat" or e.get("slope", 0) <= 0:
        return prism(ring, z, z + t)
    fs = faces(e) if e["roof"] in ("hip", "gable") else None
    if fs is not None:
        lift = _lift(e)
        return skeleton.solid(fs, z + lift, z) - skeleton.solid(fs, z, z - 10.0)
    from app.building import geometry as G

    return G.planes_roof(e, z)


def roof_under(e: dict, z: float, floor: float, top: bool = False):
    ring = _ccw(e["outline"])
    lift = _lift(e) if top else 0.0
    if e["roof"] == "flat" or e.get("slope", 0) <= 0:
        return prism(ring, floor, z + (e["thickness"] if top else 0.0))
    fs = faces(e) if e["roof"] in ("hip", "gable") else None
    if fs is not None:
        return skeleton.solid(fs, z + lift, min(floor, z + lift - 1.0))
    k = math.tan(math.radians(e["slope"]))
    i = e.get("edge", 0) % len(ring)
    p0, p1 = np.asarray(ring[i]), np.asarray(ring[(i + 1) % len(ring)])
    d = (p1 - p0) / np.linalg.norm(p1 - p0)
    nin = np.array([-d[1], d[0]])
    span = float(np.ptp(np.asarray(ring), axis=0).max())
    n = np.array([k * nin[0], k * nin[1], -1.0])
    L = np.linalg.norm(n)
    return prism(ring, floor, z + k * span * 1.5 + lift + 1.0).trim_by_plane((n / L).tolist(), float((k * (nin @ p0) - (z + lift)) / L))


def roof_height(e: dict, p) -> tuple | None:
    if e["roof"] == "flat" or e.get("slope", 0) <= 0:
        return 0.0, None, 0.0
    if e["roof"] == "single":
        ring = _ccw(e["outline"])
        fs = [(e.get("edge", 0) % len(ring), None)]
        sl = [float(e["slope"])] * len(ring)
    else:
        ring = [tuple(map(float, q)) for q in e["outline"]]
        fs = faces(e) or []
        sl = slopes(e)
    sgn = 1.0 if M.area([list(q) for q in ring]) > 0 else -1.0
    for i, f in fs:
        if f is not None and not inside(p, f):
            continue
        a, b = ring[i], ring[(i + 1) % len(ring)]
        L = math.dist(a, b)
        d = ((b[0] - a[0]) / L, (b[1] - a[1]) / L)
        n = (-d[1] * sgn, d[0] * sgn)
        k = math.tan(math.radians(sl[i])) if sl[i] else 0.0
        return k * ((p[0] - a[0]) * n[0] + (p[1] - a[1]) * n[1]), (-n[0], -n[1]), k
    return None


def inside(p, ring) -> bool:
    x, y = float(p[0]), float(p[1])
    c = False
    for i in range(len(ring)):
        a, b = ring[i], ring[i - 1]
        if (a[1] > y) != (b[1] > y) and x < (b[0] - a[0]) * (y - a[1]) / ((b[1] - a[1]) or 1e-12) + a[0]:
            c = not c
    return c


def dormer(roof: dict, e: dict, z: float) -> dict:
    got = roof_height(roof, e["at"])
    if got is None or got[1] is None:
        raise M.BuildingError("A dormer stands on a sloping face of its roof.")
    h0, out, k = got
    w, hgt, t = e["width"], e["height"], e["wall"]
    lift = _lift(roof)
    base = z + h0
    ang = math.atan2(out[1], out[0])
    s = math.radians(e["slope"])
    rise = 0.0 if e["roof"] == "flat" else (w / 2.0 + e["eave"]) * math.tan(s)
    deep = (hgt + rise + lift + e["thickness"] * 2 + 500.0) / max(k, 0.05) + 200.0
    deep = min(deep, 20000.0)

    def place(cs, y0: float, y1: float):
        m = np.array([[-math.sin(ang), 0.0, math.cos(ang), e["at"][0]], [math.cos(ang), 0.0, math.sin(ang), e["at"][1]], [0.0, 1.0, 0.0, base]])
        return cs.extrude(y1 - y0).translate([0.0, 0.0, y0]).transform(m)

    def outline(half: float, wall_h: float, extra: float, low: float) -> list:
        if e["roof"] == "flat":
            return [(-half, low), (half, low), (half, wall_h + extra), (-half, wall_h + extra)]
        top = wall_h + half * math.tan(s) + extra
        return [(-half, low), (half, low), (half, wall_h + extra), (0.0, top), (-half, wall_h + extra)]

    half = w / 2.0
    wall_h = hgt
    inner_low = -h0 - 50.0
    inner = place(mf.CrossSection([outline(half - t, wall_h + t * (0.0 if e["roof"] == "flat" else math.tan(s)), 0.0, inner_low)]), -deep, -t)
    body = place(mf.CrossSection([outline(half, wall_h, 0.0, inner_low)]), -deep, 0.0)
    cover = e["thickness"] / (1.0 if e["roof"] == "flat" else math.cos(s))
    hw = half + e["eave"]
    drop = 0.0 if e["roof"] == "flat" else e["eave"] * math.tan(s)
    if e["roof"] == "flat":
        ring = [(-hw, wall_h), (hw, wall_h), (hw, wall_h + cover), (-hw, wall_h + cover)]
    else:
        pk = wall_h + half * math.tan(s)
        ring = [(-hw, wall_h - drop), (0.0, pk), (hw, wall_h - drop), (hw, wall_h - drop + cover), (0.0, pk + cover), (-hw, wall_h - drop + cover)]
    lid = place(mf.CrossSection([ring]), -deep, e["eave"])
    main = roof_under(roof, z, z - 5000.0, top=True)
    shell = (body - inner) + lid
    win = e.get("window") or {}
    glass = mf.Manifold()
    if win.get("width"):
        x = min(win["width"], w - 2 * t - 50.0) / 2.0
        y0 = win.get("sill", 300.0) + lift
        y1 = min(y0 + win["height"], hgt - 30.0)
        if x > 50 and y1 - y0 > 50:
            hole = [(-x, y0), (x, y0), (x, y1), (-x, y1)]
            shell = shell - place(mf.CrossSection([hole]), -t - 10.0, 10.0)
            f = 50.0
            frame = mf.CrossSection([hole]) - mf.CrossSection([[(-x + f, y0 + f), (x - f, y0 + f), (x - f, y1 - f), (-x + f, y1 - f)]])
            glass = place(frame, -t * 0.75, -t * 0.25) + place(mf.CrossSection([hole]), -t / 2 - 6.0, -t / 2 + 6.0)
    return {"solid": (shell - main) + glass, "cut": inner - roof_under(roof, z, z - 5000.0)}


def under_of(h: dict, t: dict, floor: float):
    z = M.base_z(h, t)
    if t["kind"] == "roof":
        return roof_under(t, z, floor), prism(t["outline"], floor, z + 1.0e5)
    if t["kind"] == "ceiling":
        z += t["height"]
    else:
        z -= t["thickness"]
    return prism(t["outline"], floor, z), prism(t["outline"], floor, z + 1.0e5)


def face_solid(w: dict, ring: list, thick: float):
    pts = walls.axis(w)
    L = walls.length(w)
    big = thick * 3.0
    cs = mf.CrossSection([_ccw(ring)])
    for p, q in zip(ring, ring[1:] + ring[:1]):
        lo, hi = min(p[1], q[1]), max(p[1], q[1])
        if hi - lo > 1e-6 and (max(p[0], q[0]) <= 1.0 or min(p[0], q[0]) >= L - 1.0):
            x0, x1 = (-big, 1.5) if p[0] <= 1.0 else (L - 1.5, L + big)
            cs += mf.CrossSection([[(x0, lo), (x1, lo), (x1, hi), (x0, hi)]])
    if len(pts) == 2:
        d = ((pts[1][0] - pts[0][0]) / L, (pts[1][1] - pts[0][1]) / L)
        m = np.array([[d[0], 0.0, d[1], pts[0][0] - d[1] * thick / 2.0], [d[1], 0.0, -d[0], pts[0][1] + d[0] * thick / 2.0], [0.0, 1.0, 0.0, 0.0]])
        return cs.extrude(thick).transform(m)
    step = max(50.0, L / (4.0 * (len(pts) - 1)))
    flat = cs.extrude(thick).refine_to_length(step)
    P = np.asarray(pts, float)
    seg = np.diff(P, axis=0)
    sl = np.linalg.norm(seg, axis=1)
    cum = np.concatenate([[0.0], np.cumsum(sl)])
    u = seg / sl[:, None]
    nn = np.vstack([u[:1], u[:-1] + u[1:], u[-1:]])
    nn /= np.linalg.norm(nn, axis=1)[:, None]

    def bend(v):
        v = np.asarray(v, float)
        s = v[:, 0]
        i = np.clip(np.searchsorted(cum, s, side="right") - 1, 0, len(sl) - 1)
        f = (s - cum[i]) / sl[i]
        g = np.clip(f, 0.0, 1.0)
        c = P[i] + seg[i] * f[:, None]
        d = nn[i] * (1.0 - g[:, None]) + nn[i + 1] * g[:, None]
        d /= np.linalg.norm(d, axis=1)[:, None]
        o = thick / 2.0 - v[:, 2]
        return np.stack([c[:, 0] - d[:, 1] * o, c[:, 1] + d[:, 0] * o, v[:, 1]], axis=1)

    return flat.warp_batch(bend)


def opening_ring(o: dict) -> list:
    w, h = o["width"], o["height"]
    form = o.get("form", "rect")
    if form == "round":
        return [(w / 2.0 * math.cos(2 * math.pi * k / 40), h / 2.0 + h / 2.0 * math.sin(2 * math.pi * k / 40)) for k in range(40)]
    if form == "arch":
        r = w / 2.0
        s = max(h - r, 0.0)
        top = h - s
        return [(-r, 0.0), (r, 0.0)] + [(r * math.cos(math.pi * k / 20), s + top * math.sin(math.pi * k / 20)) for k in range(21)]
    return [(-w / 2.0, 0.0), (w / 2.0, 0.0), (w / 2.0, h), (-w / 2.0, h)]


def opening(h: dict, host: dict, o: dict, extra: float = 2.0):
    c, d, n, sag = walls.frame_at(host, o["at"], o["width"])
    z0 = M.base_z(h, host) + o["sill"]
    deep = host["thickness"] + 2.0 * (sag + extra)
    deep /= math.cos(math.radians(host.get("slant") or 0.0))

    def lean(s):
        return slant.along(host, M.base_z(h, host), s)

    if o.get("form", "rect") == "rect":
        return lean(box(c[0], c[1], z0 + o["height"] / 2.0, o["width"], deep, o["height"], math.atan2(d[1], d[0])))
    m = np.array([[d[0], 0.0, d[1], c[0] - d[1] * deep / 2.0], [d[1], 0.0, -d[0], c[1] + d[0] * deep / 2.0], [0.0, 1.0, 0.0, z0]])
    return lean(mf.CrossSection([_ccw(opening_ring(o))]).extrude(deep).transform(m))


def in_opening(h: dict, host: dict, o: dict) -> list:
    """The frame of an opening: along the wall, to its left, up, from the middle of the sill in the wall's own middle."""
    c, d, n, _ = walls.frame_at(host, o["at"], o["width"])
    k, up = slant.of(host), o["sill"]
    return [d[0], n[0], n[0] * k, c[0] + n[0] * k * up, d[1], n[1], n[1] * k, c[1] + n[1] * k * up, 0.0, 0.0, 1.0, M.base_z(h, host) + up]


def filler(h: dict, host: dict, o: dict):
    c, d, n, _ = walls.frame_at(host, o["at"], o["width"])
    z0 = M.base_z(h, host) + o["sill"]
    door = o["kind"] == "door"
    f = min(float(o.get("frame") or 50.0), o["width"] / 4.0, o["height"] / 4.0)
    depth = min(host["thickness"], 120.0)
    outer = mf.CrossSection([_ccw(opening_ring(o))])
    if door:
        inner = mf.CrossSection([_ccw([(p[0] * (1 - 2 * f / o["width"]), max(p[1], 0.0) * (1 - f / o["height"])) for p in opening_ring(o)])])
    else:
        inner = outer.offset(-f, mf.JoinType.Miter, 2.0)
    parts = (outer - inner).extrude(depth).translate([0.0, 0.0, -depth / 2.0])
    leaf = 40.0 if door else 12.0
    if door and int(o.get("leaves") or 1) == 2:
        for s in (-1.0, 1.0):
            half = inner ^ mf.CrossSection([[(min(0.0, s * 1e5) + (1.5 if s > 0 else 0.0), -1e5), (max(0.0, s * 1e5) - (1.5 if s < 0 else 0.0), -1e5), (max(0.0, s * 1e5) - (1.5 if s < 0 else 0.0), 1e5), (min(0.0, s * 1e5) + (1.5 if s > 0 else 0.0), 1e5)]])
            parts += half.extrude(leaf).translate([0.0, 0.0, -leaf / 2.0])
    else:
        parts += inner.extrude(leaf).translate([0.0, 0.0, -leaf / 2.0])
    if not door:
        bars = mf.CrossSection()
        cols, rows = int(o.get("cols") or 1), int(o.get("rows") or 1)
        for i in range(1, cols):
            x = -o["width"] / 2.0 + o["width"] * i / cols
            bars += mf.CrossSection.square([40.0, o["height"] * 2], True).translate([x, 0.0])
        for i in range(1, rows):
            bars += mf.CrossSection.square([o["width"] * 2, 40.0], True).translate([0.0, o["height"] * i / rows])
        if not bars.is_empty():
            parts += (bars ^ inner).extrude(depth * 0.6).translate([0.0, 0.0, -depth * 0.3])
    m = np.array([[d[0], 0.0, d[1], c[0]], [d[1], 0.0, -d[0], c[1]], [0.0, 1.0, 0.0, z0]])
    return slant.along(host, M.base_z(h, host), parts.transform(m))


def stair_layout(e: dict, z: float) -> dict:
    r = e["rise"] / e["risers"]
    n, g, w = e["risers"], e["going"], e["width"]
    a = math.radians(e["direction"])
    d = np.array([math.cos(a), math.sin(a)])
    s = np.asarray(e["start"], float)
    side = 1.0 if e.get("turn", "left") == "left" else -1.0
    nrm = np.array([-d[1], d[0]]) * side
    shape = e.get("shape", "straight")
    treads, landings, flights = [], [], []
    rails = {"left": [], "right": []}

    def flight(p, u, first: int, count: int):
        v = np.array([-u[1], u[0]])
        for i in range(count):
            q0, q1 = p + u * g * i, p + u * g * (i + 1)
            treads.append(([tuple(q0 - v * w / 2), tuple(q1 - v * w / 2), tuple(q1 + v * w / 2), tuple(q0 + v * w / 2)], z + r * (first + i + 1)))
        end = p + u * g * count
        flights.append((p, u, first, count))
        for key, sg in (("left", 1.0), ("right", -1.0)):
            o = v * sg * (w / 2 - 50.0)
            rails[key] += [[*(p + o), z + r * (first + 1)], [*(p + o + u * g * max(count - 1, 0)), z + r * (first + count)]]
        return end

    if shape == "spiral":
        inner = max(e.get("radius", 150.0), 40.0)
        outer = inner + w
        step = g / (inner + w / 2.0)
        centre = s + np.array([-math.sin(a), math.cos(a)]) * side * (inner + w / 2.0)
        a0 = math.atan2(s[1] - centre[1], s[0] - centre[0])
        for k in range(n):
            t0, t1 = a0 + side * step * k, a0 + side * step * (k + 1)
            arc = [t0 + (t1 - t0) * j / 6.0 for j in range(7)]
            ring = [(centre[0] + (inner - 10.0) * math.cos(t), centre[1] + (inner - 10.0) * math.sin(t)) for t in arc] + [(centre[0] + outer * math.cos(t), centre[1] + outer * math.sin(t)) for t in arc[::-1]]
            treads.append((ring, z + r * (k + 1)))
            m = (t0 + t1) / 2.0
            rails["right" if side > 0 else "left"].append([centre[0] + (outer - 50.0) * math.cos(m), centre[1] + (outer - 50.0) * math.sin(m), z + r * (k + 1)])
        return {"treads": treads, "landings": [], "flights": [], "rails": {k: v for k, v in rails.items() if v}, "post": (centre, inner), "riser": r}
    if shape == "straight":
        flight(s, d, 0, n)
        return {"treads": treads, "landings": landings, "flights": flights, "rails": rails, "riser": r}
    wind = int(e.get("winders") or 3) if shape in ("winder", "uwinder") else 0
    turns = 2 if shape in ("u", "uwinder") else 1
    walk = n - wind * turns
    n1 = max(1, min(int(e.get("first") or walk // 2), walk - 1)) if wind or e.get("first") else n // 2
    end1 = flight(s, d, 0, n1)
    corner = end1 + nrm * w / 2.0
    out_key, in_key = ("right", "left") if side > 0 else ("left", "right")
    off = w - 50.0
    if wind:
        count = wind * turns
        for k in range(count):
            t0, t1 = -math.pi / 2 + math.pi * turns / 2 * k / count, -math.pi / 2 + math.pi * turns / 2 * (k + 1) / count

            def edge(t):
                x, y = math.cos(t), math.sin(t)
                f = w / max(abs(x), abs(y), 1e-9)
                return x * f, y * f

            ring = [(0.0, 0.0), edge(t0)]
            ring += [(w, y) for y, tc in ((-w, -math.pi / 4), (w, math.pi / 4)) if t0 + 1e-9 < tc < t1 - 1e-9]
            ring.append(edge(t1))
            treads.append(([tuple(corner + d * x + nrm * y) for x, y in ring], z + r * (n1 + k + 1)))
        outer = [(0.0, -off), (off, -off), (off, 0.0)] if turns == 1 else [(0.0, -off), (off, -off), (off, off), (0.0, off)]
        z0, z1 = z + r * (n1 + 1), z + r * (n1 + count)
        total = sum(math.dist(p, q) for p, q in zip(outer, outer[1:]))
        run = 0.0
        for i, (p, q) in enumerate(zip([None, *outer], outer)):
            if p is not None:
                run += math.dist(p, q)
            if 0 < i < len(outer) - 1:
                rails[out_key].append([*(corner + d * q[0] + nrm * q[1]), z0 + (z1 - z0) * run / total])
        first2 = n1 + count
    else:
        zl = z + r * n1
        size = (w, w) if turns == 1 else (w, 2.0 * w)
        lc = end1 + d * w / 2.0 + (nrm * w / 2.0 if turns == 2 else 0.0)
        landings.append((lc, size, zl))
        corners = [(off, -off)] if turns == 1 else [(off, -off), (off, off)]
        for x, y in corners:
            rails[out_key].append([*(corner + d * x + nrm * y), zl])
        first2 = n1
    if turns == 1:
        start2, u2 = corner + d * w / 2.0, nrm
    else:
        start2, u2 = end1 + nrm * w, -d
    flight(start2, u2, first2, n - first2)
    return {"treads": treads, "landings": landings, "flights": flights, "rails": rails, "riser": r, "inner": in_key}


def stair(e: dict, z: float):
    lay = stair_layout(e, z)
    r = lay["riser"]
    waist = float(e.get("waist") or 0.0)
    parts = []
    if "post" in lay:
        slab = min(60.0, r)
        parts = [prism(ring, top - slab, top) for ring, top in lay["treads"]]
        c, inner = lay["post"]
        parts.append(prism([(c[0] + inner * math.cos(2 * math.pi * j / 24), c[1] + inner * math.sin(2 * math.pi * j / 24)) for j in range(24)], z, z + r * e["risers"]))
        return mf.Manifold.batch_boolean(parts, mf.OpType.Add)
    if waist <= 0:
        parts = [prism(ring, z, top) for ring, top in lay["treads"]]
    else:
        g = e["going"]
        drop = waist * math.hypot(1.0, r / g)
        straight = sum(f[3] for f in lay["flights"])
        wedge = [t for t in lay["treads"]]
        i = 0
        cut = []
        for p, u, first, count in lay["flights"]:
            top0 = z + r * first
            steps = mf.Manifold.batch_boolean([prism(ring, z, top) for ring, top in wedge if abs((top - z) / r - round((top - z) / r)) < 1e-6 and first < round((top - z) / r) <= first + count], mf.OpType.Add)
            n = np.array([-r / g * u[0], -r / g * u[1], 1.0])
            L = np.linalg.norm(n)
            steps = steps.trim_by_plane((n / L).tolist(), float((-(r / g) * (u @ p) + top0 - drop) / L))
            cut.append(steps)
            i += count
        used = {first + k + 1 for _, _, first, count in lay["flights"] for k in range(count)}
        for ring, top in wedge:
            if round((top - z) / r) not in used:
                cut.append(prism(ring, max(z, top - r - waist), top))
        parts = cut
    a = math.atan2(math.sin(math.radians(e["direction"])), math.cos(math.radians(e["direction"])))
    for c, size, zl in lay["landings"]:
        t = max(r, waist)
        parts.append(box(c[0], c[1], zl - t / 2.0, size[0], size[1], t, a))
    return mf.Manifold.batch_boolean(parts, mf.OpType.Add)


def rail_path(h: dict, e: dict) -> list:
    host = h["elements"].get(e.get("host") or "")
    if host is not None and host["kind"] in ("stair", "ramp"):
        from app.building import ramps

        lay = (ramps.layout if host["kind"] == "ramp" else stair_layout)(host, M.base_z(h, host))
        side = e.get("side", "left")
        got = lay["rails"].get(side) or next((v for v in lay["rails"].values() if v), [])
        out = []
        for p in got:
            if not out or math.dist(out[-1], p) > 1.0:
                out.append([float(c) for c in p])
        return out
    z = M.base_z(h, e)
    return [[p[0], p[1], z] for p in e["path"]]


def railing(h: dict, e: dict):
    pts = rail_path(h, e)
    hgt = e["height"]
    gap = float(e.get("spacing") or 1000.0)
    parts = []
    for a, b in zip(pts, pts[1:]):
        flat = math.dist(a[:2], b[:2])
        if math.dist(a, b) < 1e-6:
            continue
        parts.append(bar([a[0], a[1], a[2] + hgt - 25.0], [b[0], b[1], b[2] + hgt - 25.0], 50.0))
        n = max(1, int(flat // gap))
        for k in range(n + 1):
            u = k / n
            p = [a[i] + (b[i] - a[i]) * u for i in range(3)]
            parts.append(box(p[0], p[1], p[2] + hgt / 2.0 - 12.5, 40.0, 40.0, hgt - 25.0, math.atan2(b[1] - a[1], b[0] - a[0])))
        if e.get("infill") == "balusters":
            m = max(1, int(math.ceil(flat / 110.0)))
            for k in range(1, m):
                u = k / m
                p = [a[i] + (b[i] - a[i]) * u for i in range(3)]
                parts.append(box(p[0], p[1], p[2] + hgt / 2.0 + 20.0, 14.0, 14.0, hgt - 130.0))
            parts.append(bar([a[0], a[1], a[2] + 90.0], [b[0], b[1], b[2] + 90.0], 30.0))
        elif e.get("infill") == "rails":
            for f in (0.25, 0.5, 0.75):
                parts.append(bar([a[0], a[1], a[2] + hgt * f], [b[0], b[1], b[2] + hgt * f], 20.0))
        elif e.get("infill") == "glass":
            ang = math.atan2(b[1] - a[1], b[0] - a[0])
            m = np.array([[math.cos(ang), 0.0, math.sin(ang), a[0]], [math.sin(ang), 0.0, -math.cos(ang), a[1]], [0.0, 1.0, 0.0, 0.0]])
            pane = mf.CrossSection([[(0.0, a[2] + 100.0), (flat, b[2] + 100.0), (flat, b[2] + hgt - 80.0), (0.0, a[2] + hgt - 80.0)]])
            parts.append(pane.extrude(12.0).translate([0.0, 0.0, -6.0]).transform(m))
    return mf.Manifold.batch_boolean(parts, mf.OpType.Add) if parts else mf.Manifold()


def stair_well(h: dict, e: dict, slab_z: float, headroom: float = 2000.0, gap: float = 0.0) -> list:
    z = M.base_z(h, e)
    cs = mf.CrossSection()
    if e["kind"] == "ramp":
        from app.building import ramps

        for ring in ramps.well(e, z, slab_z, headroom):
            cs += mf.CrossSection([_ccw(ring)])
        lay = {"treads": [], "landings": []}
    else:
        lay = stair_layout(e, z)
    for ring, top in lay["treads"]:
        if top + headroom > slab_z:
            cs += mf.CrossSection([_ccw(ring)])
    for c, size, zl in lay["landings"]:
        if zl + headroom > slab_z:
            cs += mf.CrossSection.square(list(size), True).rotate(float(e["direction"])).translate([float(c[0]), float(c[1])])
    if cs.is_empty():
        raise M.BuildingError("The %s stays clear of that slab; no opening is needed." % e["kind"])
    cs = cs.offset(0.5, mf.JoinType.Miter, 2.0).offset(gap - 0.5, mf.JoinType.Miter, 2.0).simplify(1.0)
    ring = max(cs.to_polygons(), key=lambda q: abs(M.area([list(x) for x in q])))
    return [[round(float(p[0]), 3), round(float(p[1]), 3)] for p in ring]
