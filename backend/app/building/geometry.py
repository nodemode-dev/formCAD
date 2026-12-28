import math

import manifold3d as mf
import numpy as np

from app.building import model as M
from app.building import solids, walls
from app.meshes import closed

KIND_COLOUR = {
    "ceiling": (0.90, 0.90, 0.88), "dormer": (0.66, 0.40, 0.34), "opening": (0.60, 0.60, 0.60),
    "wall": (0.86, 0.84, 0.80), "slab": (0.62, 0.64, 0.68), "roof": (0.58, 0.30, 0.26), "column": (0.70, 0.66, 0.60), "beam": (0.55, 0.58, 0.64),
    "stair": (0.74, 0.70, 0.64), "railing": (0.40, 0.42, 0.46), "curtain": (0.55, 0.72, 0.86), "door": (0.55, 0.40, 0.28), "window": (0.60, 0.78, 0.92),
    "space": (0.48, 0.70, 0.52), "mass": (0.78, 0.74, 0.92), "object": (0.82, 0.70, 0.52), "freeform": (0.80, 0.80, 0.84),
    "connection": (0.36, 0.40, 0.48), "rebar": (0.70, 0.30, 0.22), "ramp": (0.74, 0.70, 0.64), "separator": (0.20, 0.55, 0.35),
}
STATUS_COLOUR = {"new": (0.86, 0.30, 0.25), "existing": (0.62, 0.62, 0.62), "demolish": (0.95, 0.80, 0.20), "temporary": (0.30, 0.55, 0.90)}
IFC = {"wall": "IfcWall", "slab": "IfcSlab", "roof": "IfcRoof", "column": "IfcColumn", "beam": "IfcBeam", "stair": "IfcStair", "railing": "IfcRailing",
       "curtain": "IfcCurtainWall", "door": "IfcDoor", "window": "IfcWindow", "space": "IfcSpace", "mass": "IfcBuildingElementProxy", "object": "IfcFurniture", "freeform": "IfcBuildingElementProxy",
       "connection": "IfcPlate", "rebar": "IfcReinforcingBar", "ceiling": "IfcCovering", "dormer": "IfcRoof", "opening": "IfcOpeningElement", "ramp": "IfcRamp", "separator": "IfcVirtualElement"}


def axis_points(e: dict) -> list:
    return [np.asarray(p, float) for p in walls.axis(e)]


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


def planes_roof(e: dict, z: float):
    ring = [tuple(p) for p in e["outline"]]
    if M.area([list(p) for p in ring]) < 0:
        ring = ring[::-1]
    t = e["thickness"]
    k = math.tan(math.radians(e["slope"]))
    span = max(np.ptp(np.asarray(ring)[:, 0]), np.ptp(np.asarray(ring)[:, 1]))
    top = z + k * span + t * 2
    solid = _prism(ring, z, top)
    edges = range(len(ring)) if e["roof"] != "single" else [e["edge"] % len(ring)]

    def cut(s, lift):
        for i in edges:
            p0, p1 = np.asarray(ring[i]), np.asarray(ring[(i + 1) % len(ring)])
            d = (p1 - p0) / np.linalg.norm(p1 - p0)
            nin = np.array([-d[1], d[0]])
            n = np.array([k * nin[0], k * nin[1], -1.0])
            L = np.linalg.norm(n)
            s = s.trim_by_plane((n / L).tolist(), float((k * (nin @ p0) - (z + lift)) / L))
        return s

    parts = _convex_cover(ring) if e["roof"] != "single" else [ring]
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


def _curtain_fills(h: dict, e: dict) -> tuple:
    """What is taken out of the glass of a curtain wall and the solid panels put in, each None without any."""
    from app.building import curtainparts

    z = M.base_z(h, e)
    a, b = np.asarray(e["start"], float), np.asarray(e["end"], float)
    L, H, m = float(np.linalg.norm(b - a)), float(e["height"]), e["mullion"]
    d, ang = (b - a) / L, math.atan2(*(b - a)[::-1])
    w, t = L / e["cols"], H / e["rows"]
    out = away = None
    for key in e.get("panels") or {}:
        row, col = (int(x) for x in key.split("-"))
        fill = curtainparts.filled(e, row, col)
        p = a + d * (w * (col - 0.5))
        cell = _box(p[0], p[1], z + t * (row - 0.5), w - m, 200.0, t - m, ang)
        away = cell if away is None else away + cell
        if fill["kind"] != "open":
            body = _box(p[0], p[1], z + t * (row - 0.5), w - m, fill["thickness"], t - m, ang)
            out = body if out is None else out + body
    return away, out


def _curtain(h: dict, e: dict, solid: bool = True):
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
    glass = _box(mid[0], mid[1], z + e["height"] / 2, L, 24, e["height"], ang)
    away, own = _curtain_fills(h, e)
    parts += glass if away is None else glass - away
    return parts + own if solid and own is not None else parts


def _curtain_painted(h: dict, e: dict) -> tuple | None:
    """The mesh of a curtain wall with its solid panels in a colour of their own: vertices, triangles and the runs of colours."""
    own = _curtain_fills(h, e)[1]
    if own is None:
        return None
    one, two = (s.to_mesh64() for s in (_curtain(h, e, False), own))
    v, w = (np.asarray(m.vert_properties, np.float64)[:, :3] for m in (one, two))
    tris = np.concatenate([np.asarray(one.tri_verts, np.uint32), np.asarray(two.tri_verts, np.uint32) + len(v)])
    return np.concatenate([v, w]), tris, [[len(v), *KIND_COLOUR["curtain"]], [len(w), 0.42, 0.45, 0.50]]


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


def other_solid(h: dict, e: dict, drilled: dict):
    k = e["kind"]
    z = M.base_z(h, e)
    if k == "space":
        body = _prism([tuple(p) for p in e["outline"]], z + 1.0, z + e["height"] - 1.0)
        for q in e.get("holes") or []:
            body = body - _prism([tuple(p) for p in q], z, z + e["height"])
        return body
    if k == "mass":
        return _prism([tuple(p) for p in e["outline"]], z, z + e["height"])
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
        hl = drilled.get(e["id"])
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
    if k == "curtain":
        return _curtain(h, e)
    if k == "object":
        from app.building import objects

        return objects.solid(h, e)
    if k == "freeform":
        from app.building import forms

        if forms.stored(e["mesh"]):
            return forms.body(e["mesh"])
        v = np.asarray(e["mesh"]["verts"], np.float64)
        t = np.asarray(e["mesh"]["tris"], np.uint32)
        try:
            s = closed.solid(v, t, single=True)
            if s is not None and not s.is_empty():
                return s
        except Exception:
            pass
        w = e.get("wrapped")
        if w and w.get("verts"):
            try:
                s = closed.solid(w["verts"], w["tris"], single=True)
                if s is not None and not s.is_empty():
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
        s = closed.solid(v, t, single=True)
        if s is not None and not s.is_empty():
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


def build(h: dict, mode: str = "material", storey: str = "", kinds=None, upto: int = 0, forms: dict | None = None) -> list:
    shapes = solids.Shapes(h, forms)
    from app.building import worksets

    away = worksets.hidden(h)
    out = []
    for e in sorted(h["elements"].values(), key=lambda x: (x["kind"], x["id"])):
        if not M.visible(h, e) or (away and worksets.of(h, e) in away) or(storey and e["storey"] != storey) or (kinds and e["kind"] not in kinds) or (upto and e.get("seq") and e["seq"] > upto):
            continue
        mesh = shapes.mesh(e)
        if mesh is None:
            continue
        v, t = mesh
        out.append({"id": e["id"], "kind": e["kind"], "class": IFC[e["kind"]] if e["kind"] not in ("object", "freeform") else e.get("ifc_class", IFC[e["kind"]]), "verts": v, "tris": t,
                    "colour": colour(e, mode) + ((0.35,) if e["kind"] in ("space", "mass") else (0.55,) if e["kind"] == "curtain" else (1.0,))})
        if e.get("panels") and mode != "renovation":
            own = _curtain_painted(h, e)
            if own is not None:
                out[-1].update(verts=own[0], tris=own[1], paint=own[2])
        paint = (e.get("look") or e).get("paint") if mode != "renovation" else None
        if paint and sum(r[0] for r in paint) == len(v):
            out[-1]["paint"] = paint
            out[-1]["colour"] = (*max(paint, key=lambda r: r[0])[1:], 1.0)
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
    return solids.Shapes(h).volume(e)
