import math

import manifold3d as mf
import numpy as np

from app.building import model as M

ARC_STEP = math.radians(6.0)
KIND_COLOUR = {
    "wall": (0.86, 0.84, 0.80), "slab": (0.62, 0.64, 0.68), "roof": (0.58, 0.30, 0.26), "column": (0.70, 0.66, 0.60), "beam": (0.55, 0.58, 0.64),
    "stair": (0.74, 0.70, 0.64), "railing": (0.40, 0.42, 0.46), "curtain": (0.55, 0.72, 0.86), "door": (0.55, 0.40, 0.28), "window": (0.60, 0.78, 0.92),
    "space": (0.48, 0.70, 0.52), "mass": (0.78, 0.74, 0.92), "object": (0.82, 0.70, 0.52), "freeform": (0.80, 0.80, 0.84),
    "connection": (0.36, 0.40, 0.48), "rebar": (0.70, 0.30, 0.22),
}
STATUS_COLOUR = {"new": (0.86, 0.30, 0.25), "existing": (0.62, 0.62, 0.62), "demolish": (0.95, 0.80, 0.20), "temporary": (0.30, 0.55, 0.90)}
IFC = {"wall": "IfcWall", "slab": "IfcSlab", "roof": "IfcRoof", "column": "IfcColumn", "beam": "IfcBeam", "stair": "IfcStair", "railing": "IfcRailing",
       "curtain": "IfcCurtainWall", "door": "IfcDoor", "window": "IfcWindow", "space": "IfcSpace", "mass": "IfcBuildingElementProxy", "object": "IfcFurniture", "freeform": "IfcBuildingElementProxy",
       "connection": "IfcPlate", "rebar": "IfcReinforcingBar"}


def axis_points(e: dict) -> list:
    a, b = np.asarray(e["start"], float), np.asarray(e["end"], float)
    bulge = float(e.get("bulge", 0.0))
    if abs(bulge) < 1e-9:
        return [a, b]
    theta = 4.0 * math.atan(bulge)
    chord = np.linalg.norm(b - a)
    r = chord / (2.0 * math.sin(abs(theta) / 2.0))
    mid = (a + b) / 2.0
    n = np.array([-(b - a)[1], (b - a)[0]]) / chord
    d = math.sqrt(max(r * r - (chord / 2.0) ** 2, 0.0))
    c = mid + n * d * (1 if (theta > 0) == (abs(theta) < math.pi) else -1)
    a0 = math.atan2(a[1] - c[1], a[0] - c[0])
    steps = max(2, int(abs(theta) / ARC_STEP) + 1)
    return [c + r * np.array([math.cos(a0 + theta * k / steps), math.sin(a0 + theta * k / steps)]) for k in range(steps + 1)]


def _ends(h: dict) -> dict:
    walls = [w for w in h["elements"].values() if w["kind"] == "wall" and M.visible(h, w)]
    ext = {}
    for w in walls:
        pts = axis_points(w)
        out = []
        for end, p in ((0, pts[0]), (1, pts[-1])):
            best = 0.0
            for o in walls:
                if o is w or o["storey"] != w["storey"]:
                    continue
                op = axis_points(o)
                for i in range(len(op) - 1):
                    s, t = op[i], op[i + 1]
                    seg = t - s
                    L2 = float(seg @ seg)
                    if L2 < 1e-9:
                        continue
                    u = max(0.0, min(1.0, float((p - s) @ seg) / L2))
                    if np.linalg.norm(s + u * seg - p) < max(o["thickness"], w["thickness"]) * 0.51:
                        best = max(best, o["thickness"] / 2.0)
            out.append(best)
        ext[w["id"]] = out
    return ext


def _band(pts: list, t: float, ext=(0.0, 0.0), side=(-0.5, 0.5)) -> list:
    pts = [np.asarray(p, float) for p in pts]
    d0 = pts[1] - pts[0]
    d1 = pts[-1] - pts[-2]
    pts = [pts[0] - d0 / np.linalg.norm(d0) * ext[0]] + pts[1:-1] + [pts[-1] + d1 / np.linalg.norm(d1) * ext[1]]
    left, right = [], []
    for i, p in enumerate(pts):
        if i == 0:
            d = pts[1] - pts[0]
        elif i == len(pts) - 1:
            d = pts[-1] - pts[-2]
        else:
            d = pts[i + 1] - pts[i - 1]
        d = d / np.linalg.norm(d)
        n = np.array([-d[1], d[0]])
        left.append(p + n * t * side[1])
        right.append(p + n * t * side[0])
    ring = left + right[::-1]
    if M.area([list(q) for q in ring]) < 0:
        ring = ring[::-1]
    return [(float(q[0]), float(q[1])) for q in ring]


def _prism(ring: list, z0: float, z1: float):
    if z1 - z0 <= 1e-6:
        return mf.Manifold()
    if M.area([list(p) for p in ring]) < 0:
        ring = ring[::-1]
    return mf.CrossSection([ring]).extrude(z1 - z0).translate([0.0, 0.0, z0])


def _box(cx, cy, cz, sx, sy, sz, angle=0.0):
    b = mf.Manifold.cube([sx, sy, sz], True)
    if angle:
        b = b.rotate([0.0, 0.0, math.degrees(angle)])
    return b.translate([cx, cy, cz])


def _profile_section(p: dict):
    w, d = p["w"], p["d"]
    t = p.get("t")
    if p["kind"] == "circle":
        if t:
            return mf.CrossSection.circle(w / 2.0, 32) - mf.CrossSection.circle(w / 2.0 - t, 32)
        return mf.CrossSection.circle(w / 2.0, 32)
    if p["kind"] == "rect" and t:
        return mf.CrossSection.square([w, d], True) - mf.CrossSection.square([w - 2 * t, d - 2 * t], True)
    if p["kind"] == "channel":
        tw, tf = p["tw"], p["tf"]
        return mf.CrossSection([[(-w / 2, -d / 2), (w / 2, -d / 2), (w / 2, -d / 2 + tf), (-w / 2 + tw, -d / 2 + tf), (-w / 2 + tw, d / 2 - tf), (w / 2, d / 2 - tf), (w / 2, d / 2), (-w / 2, d / 2)]])
    if p["kind"] == "tee":
        tw, tf = p["tw"], p["tf"]
        return mf.CrossSection([[(-tw / 2, -d / 2), (tw / 2, -d / 2), (tw / 2, d / 2 - tf), (w / 2, d / 2 - tf), (w / 2, d / 2), (-w / 2, d / 2), (-w / 2, d / 2 - tf), (-tw / 2, d / 2 - tf)]])
    if p["kind"] == "angle":
        return mf.CrossSection([[(-w / 2, -d / 2), (w / 2, -d / 2), (w / 2, -d / 2 + t), (-w / 2 + t, -d / 2 + t), (-w / 2 + t, d / 2), (-w / 2, d / 2)]])
    if p["kind"] == "i":
        tw, tf = p["tw"], p["tf"]
        ring = [(-w / 2, -d / 2), (w / 2, -d / 2), (w / 2, -d / 2 + tf), (tw / 2, -d / 2 + tf), (tw / 2, d / 2 - tf), (w / 2, d / 2 - tf), (w / 2, d / 2), (-w / 2, d / 2), (-w / 2, d / 2 - tf), (-tw / 2, d / 2 - tf), (-tw / 2, -d / 2 + tf), (-w / 2, -d / 2 + tf)]
        return mf.CrossSection([ring])
    return mf.CrossSection.square([w, d], True)


def _opening(h: dict, host: dict, o: dict, extra: float = 2.0):
    pts = axis_points(host)
    a, b = pts[0], pts[-1]
    d = (b - a) / np.linalg.norm(b - a)
    c = a + d * o["at"]
    z0 = M.base_z(h, host) + o["sill"]
    return _box(c[0], c[1], z0 + o["height"] / 2.0, o["width"], host["thickness"] + extra * 2, o["height"], math.atan2(d[1], d[0]))


def _filler(h: dict, host: dict, o: dict):
    pts = axis_points(host)
    a, b = pts[0], pts[-1]
    d = (b - a) / np.linalg.norm(b - a)
    ang = math.atan2(d[1], d[0])
    c = a + d * o["at"]
    z0 = M.base_z(h, host) + o["sill"]
    f = 50.0
    depth = min(host["thickness"], 120.0)
    outer = _box(0, 0, 0, o["width"], depth, o["height"])
    inner = _box(0, 0, -f / 2 if o["kind"] == "door" else 0, o["width"] - 2 * f, depth + 2, o["height"] - (f if o["kind"] == "door" else 2 * f))
    frame = outer - inner
    leaf = _box(0, 0, -f / 2 if o["kind"] == "door" else 0, o["width"] - 2 * f, 40.0 if o["kind"] == "door" else 12.0, o["height"] - (f if o["kind"] == "door" else 2 * f))
    return (frame + leaf).rotate([0.0, 0.0, math.degrees(ang)]).translate([c[0], c[1], z0 + o["height"] / 2.0])


def _roof(h: dict, e: dict):
    ring = [tuple(p) for p in e["outline"]]
    if M.area([list(p) for p in ring]) < 0:
        ring = ring[::-1]
    z = M.base_z(h, e)
    t = e["thickness"]
    if e["roof"] == "flat" or e["slope"] <= 0:
        return _prism(ring, z, z + t)
    k = math.tan(math.radians(e["slope"]))
    span = max(np.ptp(np.asarray(ring)[:, 0]), np.ptp(np.asarray(ring)[:, 1]))
    top = z + k * span + t * 2
    solid = _prism(ring, z, top)
    edges = range(len(ring)) if e["roof"] == "hip" else [e["edge"] % len(ring)]

    def cut(s, lift):
        for i in edges:
            p0, p1 = np.asarray(ring[i]), np.asarray(ring[(i + 1) % len(ring)])
            d = (p1 - p0) / np.linalg.norm(p1 - p0)
            nin = np.array([-d[1], d[0]])
            n = np.array([k * nin[0], k * nin[1], -1.0])
            L = np.linalg.norm(n)
            s = s.trim_by_plane((n / L).tolist(), float((k * (nin @ p0) - (z + lift)) / L))
        return s

    parts = _convex_cover(ring) if e["roof"] == "hip" else [ring]
    if len(parts) > 1:
        lift = t / math.cos(math.radians(e["slope"]))
        outer, inner = mf.Manifold(), mf.Manifold()
        for part in parts:
            outer += _hip_under(part, z, top, k, lift)
            inner += _hip_under(part, z - 1.0, top, k, 0.0, z)
        return (outer - inner) ^ solid
    outer = cut(solid, t / math.cos(math.radians(e["slope"])))
    inner = cut(_prism(ring, z - 1.0, top), 0.0)
    return outer - inner


def _hip_under(ring: list, z0: float, top: float, k: float, lift: float, eave: float | None = None):
    eave = z0 if eave is None else eave
    s = _prism(ring, z0, top)
    for i in range(len(ring)):
        p0, p1 = np.asarray(ring[i]), np.asarray(ring[(i + 1) % len(ring)])
        d = (p1 - p0) / np.linalg.norm(p1 - p0)
        nin = np.array([-d[1], d[0]])
        n = np.array([k * nin[0], k * nin[1], -1.0])
        L = np.linalg.norm(n)
        s = s.trim_by_plane((n / L).tolist(), float((k * (nin @ p0) - (eave + lift)) / L))
    return s


def _half_plane(p, d, size: float):
    n = np.array([-d[1], d[0]])
    a, b = p - d * size, p + d * size
    return mf.CrossSection([[tuple(a), tuple(b), tuple(b + n * size), tuple(a + n * size)]])


def _convex_cover(ring: list) -> list:
    pts = np.asarray(ring, float)
    n = len(pts)
    def turn(i: int) -> float:
        a, b = pts[i] - pts[i - 1], pts[(i + 1) % n] - pts[i]
        return float(a[0] * b[1] - a[1] * b[0])

    reflex = [i for i in range(n) if turn(i) < -1e-9]
    if not reflex or n > 64:
        return [ring]
    whole = mf.CrossSection([ring])
    total = whole.area()
    size = 4.0 * float(np.ptp(pts, axis=0).max() + 1.0)
    pieces = [whole]
    for i in reflex:
        for d in (pts[i] - pts[i - 1], pts[i] - pts[(i + 1) % n]):
            d = d / np.linalg.norm(d)
            h = _half_plane(pts[i], d, size)
            nxt = []
            for pc in pieces:
                for q in (pc ^ h, pc - h):
                    if q.area() > total * 1e-6:
                        nxt.append(q)
            pieces = nxt
            if len(pieces) > 200:
                return [ring]
    covers = []
    seen = set()
    for s in range(len(pieces)):
        group = {s}
        u = pieces[s]
        grown = True
        while grown:
            grown = False
            for j in range(len(pieces)):
                if j in group:
                    continue
                v = u + pieces[j]
                if v.hull().area() - v.area() <= total * 1e-6:
                    u, grown = v, True
                    group.add(j)
        key = frozenset(group)
        if key not in seen and not any(key <= other for other in seen):
            seen = {o for o in seen if not o <= key}
            seen.add(key)
    for key in seen:
        u = mf.CrossSection()
        for j in key:
            u += pieces[j]
        poly = u.to_polygons()
        if poly:
            covers.append([tuple(map(float, q)) for q in max(poly, key=lambda r: abs(M.area([list(x) for x in r])))])
    return covers or [ring]


def _stair(h: dict, e: dict):
    z = M.base_z(h, e)
    r = e["rise"] / e["risers"]
    ang = math.radians(e["direction"])
    d = np.array([math.cos(ang), math.sin(ang)])
    s = np.asarray(e["start"], float)
    shape = e.get("shape", "straight")
    if shape == "spiral":
        return _spiral(e, z, r, ang, s)
    if shape == "straight":
        return _flight(s, d, 0, e["risers"], e["going"], e["width"], z, r)
    side = 1.0 if e.get("turn", "left") == "left" else -1.0
    nrm = np.array([-d[1], d[0]]) * side
    w = e["width"]
    n1 = e["risers"] // 2
    end1 = s + d * (e["going"] * n1)
    parts = _flight(s, d, 0, n1, e["going"], w, z, r)
    zl = z + r * n1
    if shape == "l":
        lc = end1 + d * (w / 2.0)
        parts += _box(lc[0], lc[1], zl - r / 2.0, w, w, r, ang)
        start2 = end1 + d * (w / 2.0) + nrm * (w / 2.0)
        return parts + _flight(start2, nrm, n1, e["risers"] - n1, e["going"], w, z, r, offset=0.0)
    lc = end1 + d * (w / 2.0) + nrm * (w / 2.0)
    parts += _box(lc[0], lc[1], zl - r / 2.0, w, 2.0 * w, r, ang)
    start2 = end1 + nrm * w
    return parts + _flight(start2, -d, n1, e["risers"] - n1, e["going"], w, z, r)


def _flight(s, d, first: int, count: int, going: float, width: float, z: float, r: float, offset: float = 0.0):
    ang = math.atan2(d[1], d[0])
    parts = mf.Manifold()
    for i in range(count):
        c = s + d * (going * (i + 0.5) + offset)
        k = first + i
        parts += _box(c[0], c[1], z + r * (k + 1) / 2.0, going, width, r * (k + 1), ang)
    return parts


def _spiral(e: dict, z: float, r: float, ang: float, s):
    inner = max(e.get("radius", 150.0), 40.0)
    outer = inner + e["width"]
    slab = min(60.0, r)
    step = e["going"] / (inner + e["width"] / 2.0)
    side = 1.0 if e.get("turn", "left") == "left" else -1.0
    centre = s + np.array([-math.sin(ang), math.cos(ang)]) * side * (inner + e["width"] / 2.0)
    a0 = math.atan2(s[1] - centre[1], s[0] - centre[0])
    parts = mf.Manifold()
    for k in range(e["risers"]):
        t0, t1 = a0 + side * step * k, a0 + side * step * (k + 1)
        arc = [t0 + (t1 - t0) * j / 6.0 for j in range(7)]
        ring = [(centre[0] + (inner - 10.0) * math.cos(t), centre[1] + (inner - 10.0) * math.sin(t)) for t in arc] + [(centre[0] + outer * math.cos(t), centre[1] + outer * math.sin(t)) for t in arc[::-1]]
        parts += _prism(ring, z + r * (k + 1) - slab, z + r * (k + 1))
    post = [(centre[0] + inner * math.cos(2 * math.pi * j / 24), centre[1] + inner * math.sin(2 * math.pi * j / 24)) for j in range(24)]
    return parts + _prism(post, z, z + r * e["risers"])


def _railing(h: dict, e: dict):
    z = M.base_z(h, e)
    parts = mf.Manifold()
    pts = [np.asarray(p, float) for p in e["path"]]
    for a, b in zip(pts, pts[1:]):
        L = float(np.linalg.norm(b - a))
        if L < 1e-6:
            continue
        ang = math.atan2(*(b - a)[::-1])
        mid = (a + b) / 2
        parts += _box(mid[0], mid[1], z + e["height"] - 25, L, 50, 50, ang)
        n = max(1, int(L // 1000))
        for k in range(n + 1):
            p = a + (b - a) * k / n
            parts += _box(p[0], p[1], z + e["height"] / 2, 40, 40, e["height"], ang)
    return parts


def _curtain(h: dict, e: dict):
    z = M.base_z(h, e)
    a, b = np.asarray(e["start"], float), np.asarray(e["end"], float)
    L = float(np.linalg.norm(b - a))
    ang = math.atan2(*(b - a)[::-1])
    d = (b - a) / L
    m = e["mullion"]
    parts = mf.Manifold()
    for i in range(e["cols"] + 1):
        p = a + d * (L * i / e["cols"])
        parts += _box(p[0], p[1], z + e["height"] / 2, m, 150, e["height"], ang)
    for j in range(e["rows"] + 1):
        mid = (a + b) / 2
        parts += _box(mid[0], mid[1], z + e["height"] * j / e["rows"], L, 150, m, ang)
    mid = (a + b) / 2
    parts += _box(mid[0], mid[1], z + e["height"] / 2, L, 24, e["height"], ang)
    return parts


def _rebar(e: dict):
    r = e["diameter"] / 2.0
    k = 8
    ang = np.linspace(0.0, 2.0 * math.pi, k, endpoint=False)
    verts, tris = [], []
    n = 0
    for bar in e["bars"]:
        pts = np.asarray(bar, float)
        for a, b in zip(pts, pts[1:]):
            t = b - a
            L = float(np.linalg.norm(t))
            if L < 1e-6:
                continue
            t /= L
            x = np.cross([0.0, 0.0, 1.0], t)
            if np.linalg.norm(x) < 1e-9:
                x = np.array([1.0, 0.0, 0.0])
            x /= np.linalg.norm(x)
            y = np.cross(t, x)
            ring = np.array([np.cos(q) * x * r + np.sin(q) * y * r for q in ang])
            verts.append(np.vstack([a + ring, b + ring]))
            for i in range(k):
                j = (i + 1) % k
                tris += [[n + i, n + j, n + k + j], [n + i, n + k + j, n + k + i]]
            n += 2 * k
    if not verts:
        return ("raw", np.zeros((0, 3)), np.zeros((0, 3), np.uint32))
    return ("raw", np.vstack(verts), np.asarray(tris, np.uint32))


def element_solid(h: dict, e: dict, ext: dict, hosted: dict):
    k = e["kind"]
    z = M.base_z(h, e)
    if k == "wall":
        ring = _band(axis_points(e), e["thickness"], tuple(ext.get(e["id"], (0.0, 0.0))))
        s = _prism(ring, z, M.top_z(h, e, e["height"]))
        for o in hosted.get(e["id"], []):
            s = s - _opening(h, e, o)
        return s
    if k == "slab":
        return _prism([tuple(p) for p in e["outline"]], z - e["thickness"], z)
    if k == "space":
        return _prism([tuple(p) for p in e["outline"]], z + 1.0, z + e["height"] - 1.0)
    if k == "mass":
        return _prism([tuple(p) for p in e["outline"]], z, z + e["height"])
    if k == "roof":
        return _roof(h, e)
    if k in ("column", "beam"):
        from app.building import detailing, steel

        ca, cb = detailing.cut_axis(h, e)
        if k == "column":
            body = _profile_section(e["profile"]).rotate(e["rotation"]).extrude(float(cb[2] - ca[2])).translate([e["at"][0], e["at"][1], float(ca[2])])
        else:
            a, t, side, up = steel.frame(h, e)
            L = float(np.linalg.norm(cb - ca))
            m = np.eye(4)
            m[0:3, 0], m[0:3, 1], m[0:3, 2], m[0:3, 3] = side, up, t, ca
            body = _profile_section(e["profile"]).extrude(L).transform(m[0:3, :])
        hl = steel.holes(h).get(e["id"]) if any(c["kind"] == "connection" for c in h["elements"].values()) else None
        if hl:
            cut = steel.hole_cutters(h, e, hl)
            if cut is not None:
                body = body - cut
        if e.get("cuts"):
            cut = detailing.cutters(h, e)
            if cut is not None:
                body = body - cut
        return body
    if k == "connection":
        from app.building import steel

        return steel.connection_solid(h, e)
    if k == "rebar":
        return _rebar(e)
    if k == "stair":
        return _stair(h, e)
    if k == "railing":
        return _railing(h, e)
    if k == "curtain":
        return _curtain(h, e)
    if k in M.HOSTED:
        return _filler(h, h["elements"][e["host"]], e)
    if k == "object":
        from app.building import objects

        return objects.solid(h, e)
    if k == "freeform":
        v = np.asarray(e["mesh"]["verts"], np.float64)
        t = np.asarray(e["mesh"]["tris"], np.uint32)
        try:
            s = mf.Manifold(mf.Mesh(vert_properties=v.astype(np.float32), tri_verts=t))
            if not s.is_empty():
                return s
        except Exception:
            pass
        w = e.get("wrapped")
        if w and w.get("verts"):
            try:
                s = mf.Manifold(mf.Mesh(vert_properties=np.asarray(w["verts"], np.float32), tri_verts=np.asarray(w["tris"], np.uint32)))
                if not s.is_empty():
                    return s
            except Exception:
                pass
        return ("raw", v, t)
    raise M.BuildingError("Unknown element kind %s." % k)


WRAP_MAX = 64
WRAP_CLOSE = 3


def wrapped_of(e: dict, prev=None):
    import hashlib

    v = np.asarray(e["mesh"]["verts"], np.float64)
    t = np.asarray(e["mesh"]["tris"], np.uint32)
    cell = float(e.get("wrap_cell") or 0.0)
    key = hashlib.sha1(v.tobytes() + t.tobytes() + repr(cell).encode()).hexdigest()
    if isinstance(prev, dict) and prev.get("key") == key:
        return prev
    try:
        if not mf.Manifold(mf.Mesh(vert_properties=v.astype(np.float32), tri_verts=t)).is_empty():
            return None
    except Exception:
        pass
    s = wrap(v, t, cell)
    if s is None:
        return None
    m = s.to_mesh()
    return {"key": key, "verts": np.round(np.asarray(m.vert_properties, np.float64)[:, :3], 4).tolist(), "tris": np.asarray(m.tri_verts, np.int64).tolist(), "volume": round(float(s.volume()), 3)}


def wrap(v, t, cell: float = 0.0):
    from scipy import ndimage

    if len(v) < 3 or len(t) < 1:
        return None
    lo, hi = v.min(axis=0), v.max(axis=0)
    ext = float(np.max(hi - lo))
    if ext <= 0:
        return None
    c = max(cell, ext / (WRAP_MAX - 6))
    org = lo - 3 * c
    dims = np.minimum(np.ceil((hi - lo) / c).astype(int) + 7, WRAP_MAX + 8)
    occ = np.zeros(tuple(dims), bool)
    tri = v[t.astype(np.int64)]
    for a, b, d in tri:
        n = int(min(200, max(1, math.ceil(max(np.linalg.norm(b - a), np.linalg.norm(d - a), np.linalg.norm(d - b)) / (0.5 * c)))))
        u, w = np.meshgrid(np.arange(n + 1), np.arange(n + 1))
        keep = (u + w) <= n
        u, w = u[keep] / n, w[keep] / n
        p = a + np.outer(u, b - a) + np.outer(w, d - a)
        ijk = np.clip(np.floor((p - org) / c).astype(int), 0, dims - 1)
        occ[ijk[:, 0], ijk[:, 1], ijk[:, 2]] = True
    shell = ndimage.binary_dilation(occ, iterations=WRAP_CLOSE)
    lab, _ = ndimage.label(~shell)
    solid = lab != lab[0, 0, 0]
    solid = ndimage.binary_erosion(solid, iterations=WRAP_CLOSE, border_value=0) | occ
    if not solid.any():
        return None
    sdf = (ndimage.distance_transform_edt(solid) - ndimage.distance_transform_edt(~solid)) * c
    nx, ny, nz = sdf.shape

    def f(x, y, z):
        fx, fy, fz = (x - org[0]) / c - 0.5, (y - org[1]) / c - 0.5, (z - org[2]) / c - 0.5
        i, j, k = int(math.floor(fx)), int(math.floor(fy)), int(math.floor(fz))
        if i < 0 or j < 0 or k < 0 or i >= nx - 1 or j >= ny - 1 or k >= nz - 1:
            return -c
        dx, dy, dz = fx - i, fy - j, fz - k
        s = sdf[i:i + 2, j:j + 2, k:k + 2]
        a = s[0] * (1 - dx) + s[1] * dx
        b = a[0] * (1 - dy) + a[1] * dy
        return float(b[0] * (1 - dz) + b[1] * dz)

    top = org + dims * c
    try:
        out = mf.Manifold.level_set(f, [float(org[0]), float(org[1]), float(org[2]), float(top[0]), float(top[1]), float(top[2])], c, 0.0)
    except Exception:
        return None
    if out.is_empty():
        return None
    try:
        thin = out.simplify(0.3 * c)
        if not thin.is_empty() and thin.genus() == out.genus():
            out = thin
    except Exception:
        pass
    return out


def colour(e: dict, mode: str) -> tuple:
    if mode == "renovation":
        return STATUS_COLOUR.get(e.get("status", "new"), STATUS_COLOUR["new"])
    return KIND_COLOUR.get(e["kind"], (0.8, 0.8, 0.8))


def build(h: dict, mode: str = "material", storey: str = "", kinds=None, upto: int = 0) -> list:
    hosted = {}
    for e in h["elements"].values():
        if e["kind"] in M.HOSTED and M.visible(h, e):
            hosted.setdefault(e["host"], []).append(e)
    ext = _ends(h)
    out = []
    for e in sorted(h["elements"].values(), key=lambda x: (x["kind"], x["id"])):
        if not M.visible(h, e) or (storey and e["storey"] != storey) or (kinds and e["kind"] not in kinds) or (upto and e.get("seq") and e["seq"] > upto):
            continue
        s = element_solid(h, e, ext, hosted)
        if isinstance(s, tuple):
            v, t = s[1], s[2]
        else:
            if s.is_empty():
                continue
            mesh = s.to_mesh()
            v = np.asarray(mesh.vert_properties, np.float64)[:, :3]
            t = np.asarray(mesh.tri_verts, np.uint32)
        if not len(t):
            continue
        out.append({"id": e["id"], "kind": e["kind"], "class": IFC[e["kind"]] if e["kind"] not in ("object", "freeform") else e.get("ifc_class", IFC[e["kind"]]), "verts": v, "tris": t,
                    "colour": colour(e, mode) + ((0.35,) if e["kind"] in ("space", "mass") else (0.55,) if e["kind"] == "curtain" else (1.0,))})
    return out


def arrays(parts: list, numbers: dict | None = None) -> dict:
    verts, tris, t0, cols = [], [], [], []
    nv = nt = 0
    for p in parts:
        verts.append(p["verts"])
        tris.append(p["tris"].astype(np.int64) + nv)
        t0.append(nt)
        cols.append(p["colour"])
        nv += len(p["verts"])
        nt += len(p["tris"])
    return {
        "verts": np.concatenate(verts) if verts else np.zeros((0, 3)), "tris": np.concatenate(tris).astype(np.uint32) if tris else np.zeros((0, 3), np.uint32),
        "tstart": np.asarray(t0, np.int64), "colours": np.asarray(cols, np.float32).reshape(-1, 4),
        "ids": np.asarray([(numbers or {}).get(p["id"], i + 1) for i, p in enumerate(parts)], np.int64), "guids": np.asarray([p["id"] for p in parts]), "classes": np.asarray([p["class"] for p in parts]),
    }


def solid_volume(h: dict, e: dict) -> float:
    hosted = {}
    for o in h["elements"].values():
        if o["kind"] in M.HOSTED and M.visible(h, o):
            hosted.setdefault(o["host"], []).append(o)
    s = element_solid(h, e, _ends(h), hosted)
    return 0.0 if isinstance(s, tuple) else float(s.volume())
