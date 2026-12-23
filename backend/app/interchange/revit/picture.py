"""The stored picture of an element, turned into triangles. The picture is a tree: groups, filters that tie a part to a kind
of view, placed symbols, and boundary models whose faces lie on exact surfaces and share their edges."""

import numpy as np

from app.interchange.revit import surfaces
from app.interchange.revit.decode import ident

CHORD = 0.005
MAX_FACE = 20000
MAX_WALK = 10000
FINE = 3
SPACE_VIEW = 3


def shown(conditions, detail: int = FINE) -> bool:
    """Whether a part is seen in an uncut 3D view with this detail, 3 for fine down to 1 for coarse."""
    for c in conditions:
        if c is None:
            continue
        if c.kind in ("GConditionDir", "GConditionCut"):
            if not c.get("m_negateDirCondition"):
                return False
        elif c.kind == "GConditionInt":
            now = {1: SPACE_VIEW, 3: detail}.get(c.get("m_param"), 0)
            same = now == c.get("m_value")
            if same == (c.get("m_comp") == 3):
                return False
        else:
            return False
    return True


def transform(trf) -> np.ndarray:
    """Three rows of a turn, then the origin."""
    M = np.eye(4)
    M[:3, :3] = np.asarray(trf["m_3x3"], dtype=np.float64)
    M[:3, 3] = trf["m_or"]
    return M


class Parts:
    """What one picture holds: meshes in its own frame, and placements of other pictures."""

    def __init__(self):
        self.meshes = []
        self.places = []
        self.failed = 0


def seen(node, numbered: dict) -> Parts:
    """The finest picture that holds a shape. Thin rods and some fittings have one for coarse views only."""
    out = Parts()
    for detail in (FINE, 2, 1):
        out = collect(node, numbered, -1, detail)
        if out.meshes or out.places or out.failed:
            break
    return out


def collect(node, numbered: dict, category: int = -1, detail: int = FINE) -> Parts:
    out = Parts()
    stack = [(node, category, 0)]
    while stack:
        n, cat, depth = stack.pop()
        if n is None or depth > 60:
            continue
        info = n.get("m_GInfo")
        if info:
            own = ident(info.get("m_categoryId"))
            cat = own if own != -1 else cat
        k = n.kind
        if k == "GFilter" and not shown(n.get("m_oConditions") or (), detail):
            continue
        if k == "Geometry":
            if n["m_pFaces"]:
                body(n, numbered, cat, out)
        elif k == "GPolyMesh":
            faceted(n, cat, out)
        elif k == "GInstance":
            at = n.get("m_instanceInfo")
            if at is not None and "m_Trf" in at:
                own = n.get("m_oEmbeddedSymbolGRep")
                M = transform(at["m_Trf"])
                if own is not None and own.kind:
                    inner = collect(own, numbered, cat, detail)
                    out.failed += inner.failed
                    for mat, c, v, t in inner.meshes:
                        out.meshes.append((mat, c, v @ M[:3, :3].T + M[:3, 3], t[:, ::-1] if np.linalg.det(M[:3, :3]) < 0 else t))
                    out.places.extend((sym, M @ m, c) for sym, m, c in inner.places)
                else:
                    out.places.append((ident(at.get("m_symbolId")), M, cat))
        subs = n.get("m_subNodes") if k != "GInstance" else None
        if subs:
            solid = any(s is not None and s.kind == "Geometry" and s["m_pFaces"] for s in subs)
            for s in reversed(subs):
                if s is not None and not (solid and s.kind == "GGroup"):
                    stack.append((s, cat, depth + 1))
    return out


def swings(node) -> list:
    """Level quarter circles that a picture shows only where it is seen or cut from above."""
    out, stack = [], [(node, False, 0)]
    while stack:
        n, cut, depth = stack.pop()
        if n is None or depth > 60:
            continue
        if n.kind == "GFilter":
            cut = cut or any(c is not None and c.kind in ("GConditionCut", "GConditionDir") and abs(c["m_dir"][2]) > 0.99 for c in n.get("m_oConditions") or ())
        elif n.kind == "GArc" and cut:
            a, b = n["m_endParams"]
            x, y, o, r = (np.asarray(n[k], dtype=np.float64) for k in ("m_xVec", "m_yVec", "m_center", "m_radius"))
            if 1.0 < abs(b - a) < 1.8 and abs(x[2]) < 1e-6 and abs(y[2]) < 1e-6:
                m = (a + b) / 2.0
                out.append((o, o + r * (np.cos(m) * x + np.sin(m) * y), float(r)))
        stack.extend((s, cut, depth + 1) for s in n.get("m_subNodes") or ())
    return out


def faceted(n, cat, out: Parts) -> None:
    top = n.get("m_pFacetedTopology")
    if top is None or "m_pointsArr" not in top or "m_facetsArr" not in top:
        out.failed += 1
        return
    v = np.asarray(top["m_pointsArr"], dtype=np.float64).reshape(-1, 3)
    t = np.asarray(top["m_facetsArr"], dtype=np.int64).reshape(-1, 3)
    if len(v) and len(t):
        t = np.where(t < 0, t + 65536, t)
        if t.max() < len(v):
            out.meshes.append((("material", ident(n.get("m_materialID"))), cat, v, t))
            return
    out.failed += 1


def walk(loop, face: int, numbered: dict):
    """The edges of a loop in order, each with the side that belongs to this face."""
    out, num, before = [], loop["m_next"], loop.num
    while num != loop.num:
        e = numbered.get(num)
        if e is None or e.kind != "Edge" or len(out) > MAX_WALK:
            raise ValueError("an edge is missing")
        sides = [i for i in (0, 1) if e["m_pFace"][i] == face]
        if not sides:
            raise ValueError("an edge belongs to another face")
        side = sides[0]
        if len(sides) == 2:
            side = next((i for i in sides if e["m_prev"][i] == before and (num, i) not in out), sides[0])
        out.append((num, side))
        before, num = num, e["m_next"][side]
    return out


def edge_points(num: int, e, numbered: dict, cache: dict):
    """The points of an edge in space, the same for both faces."""
    got = cache.get(num)
    if got is None:
        ends = e["m_firstAndLastEdgePnts"]
        rows = [ends[0]["uv"]] + [q["uv"] for q in e["m_interiorEdgePnts"]] + [ends[1]["uv"]]
        uv = np.asarray(rows, dtype=np.float64)
        space = None
        for side in (0, 1):
            f = numbered.get(e["m_pFace"][side])
            if f is None or f.get("m_pSurf") is None:
                continue
            space = surfaces.surface(f["m_pSurf"], uv[:, side])
            break
        if space is None or not np.isfinite(space).all():
            raise ValueError("an edge has no place")
        got = cache[num] = (uv, space)
    return got


def ring(loop, face: int, numbered: dict, cache: dict):
    """One loop as points in the face's own numbers and in space."""
    uvs, pts = [], []
    steps = walk(loop, face, numbered)
    rows = []
    for num, side in steps:
        uv, space = edge_points(num, numbered[num], numbered, cache)
        rows.append((uv[:, side], space))
    for i, (uv, space) in enumerate(rows):
        after = rows[(i + 1) % len(rows)][0]
        if len(rows) > 1:
            ahead = min(np.abs(uv[-1] - after[0]).sum(), np.abs(uv[-1] - after[-1]).sum())
            back = min(np.abs(uv[0] - after[0]).sum(), np.abs(uv[0] - after[-1]).sum())
            if back < ahead or (back == ahead and uvs and np.abs(uvs[-1][-1] - uv[-1]).sum() < np.abs(uvs[-1][-1] - uv[0]).sum()):
                uv, space = uv[::-1], space[::-1]
        uvs.append(uv)
        pts.append(space)
    if len(uvs) == 2:
        if np.abs(uvs[0][-1] - uvs[1][0]).sum() > np.abs(uvs[0][-1] - uvs[1][-1]).sum():
            uvs[1], pts[1] = uvs[1][::-1], pts[1][::-1]
    return np.concatenate([u[:-1] for u in uvs]), np.concatenate([p[:-1] for p in pts])


def body(n, numbered: dict, cat: int, out: Parts) -> None:
    cache, by = {}, {}
    for f in n["m_pFaces"]:
        try:
            rgb = ("style", ident(f.get("m_renderStyleId")))
            tri = face(f, numbered, cache)
        except (ValueError, KeyError, IndexError, TypeError, ZeroDivisionError, FloatingPointError):
            out.failed += 1
            continue
        if tri is not None:
            by.setdefault(rgb, []).append(tri)
    for rgb, rows in by.items():
        at, vs, ts = 0, [], []
        for v, t in rows:
            vs.append(v)
            ts.append(t + at)
            at += len(v)
        out.meshes.append((rgb, cat, np.concatenate(vs), np.concatenate(ts)))


def face(f, numbered: dict, cache: dict):
    from app.interchange.sketchup.bring import cut_up

    s = f["m_pSurf"]
    if s is None or f.num == 0:
        raise ValueError("a face has no surface")
    rings, loop = [], f["m_pFirstLoop"]
    while loop is not None and len(rings) < 5000:
        rings.append(ring(loop, f.num, numbered, cache))
        loop = loop.get("m_nextLoop")
    rings = [r for r in rings if len(r[0]) >= 3]
    if not rings:
        return None
    size = [area(r[0]) for r in rings]
    lead = max(range(len(size)), key=lambda i: abs(size[i]))
    rings.insert(0, rings.pop(lead))
    size.insert(0, size.pop(lead))
    uv = np.concatenate([r[0] for r in rings])
    pts = np.concatenate([r[1] for r in rings])
    flat = s.kind == "Plane"
    wide = np.ones(2) if flat else scale(s, uv)
    if not flat and len(rings) == 1:
        got = net(s, uv, pts, wide)
        if got is not None:
            return facing(*got, size[0] > 0)
    at, ids = 0, []
    for r in rings:
        ids.append(list(range(at, at + len(r[0]))))
        at += len(r[0])
    cut = cut_up((uv * wide).tolist(), ids)
    if not cut:
        raise ValueError("a face cannot be cut into triangles")
    tri = np.asarray(cut, dtype=np.int64)
    if not flat:
        uv, pts, tri = refine(s, uv, pts, tri, wide)
    return facing(uv, pts, tri, size[0] > 0)


def net(s, uv, pts, wide):
    """A face that fills a rectangle of its surface, with the same steps on opposite sides, as a net of cells. None for
    any other face."""
    lo, hi = uv.min(axis=0), uv.max(axis=0)
    eps = 1e-6 * np.maximum(hi - lo, 1e-12)
    west, east = np.abs(uv[:, 0] - lo[0]) <= eps[0], np.abs(uv[:, 0] - hi[0]) <= eps[0]
    south, north = np.abs(uv[:, 1] - lo[1]) <= eps[1], np.abs(uv[:, 1] - hi[1]) <= eps[1]
    if not (west | east | south | north).all():
        return None

    def steps(mask, i):
        rows = np.nonzero(mask)[0]
        return rows[np.argsort(uv[rows, i])]

    a, b, c, d = steps(south, 0), steps(north, 0), steps(west, 1), steps(east, 1)
    if (len(a) == 1) != (len(b) == 1) and s.kind == "SurfRev":
        return capped(s, uv, pts, a, b, c, d, eps)
    if min(len(a), len(b), len(c), len(d)) < 2 or max(len(a), len(b)) * max(len(c), len(d)) > MAX_FACE or len(uv) != len(a) + len(b) + len(c) + len(d) - 4:
        return None
    if len(a) != len(b) or len(c) != len(d) or np.abs(uv[a, 0] - uv[b, 0]).max() > 10 * eps[0] or np.abs(uv[c, 1] - uv[d, 1]).max() > 10 * eps[1]:
        return framed(s, uv, pts, uv[a if len(a) >= len(b) else b, 0][1:-1], uv[c if len(c) >= len(d) else d, 1][1:-1], wide)
    us, vs = uv[a, 0], uv[c, 1]
    grid = np.stack(np.meshgrid(us, vs, indexing="ij"), axis=-1)
    space = np.zeros(grid.shape[:2] + (3,))
    if len(us) > 2 and len(vs) > 2:
        space[1:-1, 1:-1] = surfaces.surface(s, grid[1:-1, 1:-1].reshape(-1, 2)).reshape(len(us) - 2, len(vs) - 2, 3)
    space[:, 0], space[:, -1], space[0, :], space[-1, :] = pts[a], pts[b], pts[c], pts[d]
    return grid.reshape(-1, 2), space.reshape(-1, 3), cells(len(us), len(vs))


def capped(s, uv, pts, a, b, c, d, eps):
    """A net that runs together in one point, as at the end of a ball."""
    low = len(a) == 1
    pole, wide = (a[0], b) if low else (b[0], a)
    ends = [[r for r in side if r != pole] for side in (c, d)]
    if len(ends[0]) != len(ends[1]) or len(wide) < 3 or len(uv) != len(wide) + 2 * len(ends[0]) - 1:
        return None
    if np.abs(uv[ends[0], 1] - uv[ends[1], 1]).max() > 10 * eps[1]:
        return None
    us, vs = uv[wide, 0], uv[ends[0], 1]
    grid = np.stack(np.meshgrid(us, vs, indexing="ij"), axis=-1)
    space = surfaces.surface(s, grid.reshape(-1, 2)).reshape(len(us), len(vs), 3)
    space[0, :], space[-1, :] = pts[ends[0]], pts[ends[1]]
    space[:, -1 if low else 0] = pts[wide]
    first = 0 if low else len(vs) - 1
    n = len(us) * len(vs)
    i = np.arange(len(us) - 1)
    fan = np.stack([np.full(len(i), n), i * len(vs) + first, (i + 1) * len(vs) + first], 1)
    tri = np.concatenate([cells(len(us), len(vs)), fan]) if len(vs) > 1 else fan
    return np.concatenate([grid.reshape(-1, 2), [[float(us.mean()), uv[pole, 1]]]]), np.concatenate([space.reshape(-1, 3), pts[pole][None, :]]), tri


def cells(rows: int, cols: int):
    i, j = np.meshgrid(np.arange(rows - 1), np.arange(cols - 1), indexing="ij")
    q = (i * cols + j).ravel()
    return np.concatenate([np.stack([q, q + cols, q + cols + 1], 1), np.stack([q, q + cols + 1, q + 1], 1)])


def framed(s, uv, pts, us, vs, wide):
    """A net of cells inside, and a frame of triangles between it and the uneven outer edges."""
    from app.interchange.sketchup.bring import cut_up

    if len(us) < 2 or len(vs) < 2:
        return None
    grid = np.stack(np.meshgrid(us, vs, indexing="ij"), axis=-1).reshape(-1, 2)
    rows, cols, m = len(us), len(vs), len(uv)
    rim = [i * cols for i in range(rows)] + [(rows - 1) * cols + j for j in range(1, cols)] + [i * cols + cols - 1 for i in range(rows - 2, -1, -1)] + list(range(cols - 2, 0, -1))
    whole = np.concatenate([uv, grid])
    cut = cut_up((whole * wide).tolist(), [list(range(m)), [m + k for k in rim]])
    if not cut:
        return None
    return whole, np.concatenate([pts, surfaces.surface(s, grid)]), np.concatenate([np.asarray(cut, dtype=np.int64), cells(rows, cols) + m])


def facing(uv, pts, tri, forward: bool):
    """Every triangle runs the way its face's outer loop runs."""
    a = uv[tri]
    turn = (a[:, 1, 0] - a[:, 0, 0]) * (a[:, 2, 1] - a[:, 0, 1]) - (a[:, 1, 1] - a[:, 0, 1]) * (a[:, 2, 0] - a[:, 0, 0])
    good = turn > 0
    tri = np.where(good[:, None], tri, tri[:, [0, 2, 1]])
    if not forward:
        tri = tri[:, [0, 2, 1]]
    return pts, tri


def area(p) -> float:
    q = np.roll(p, -1, axis=0)
    return float((p[:, 0] * q[:, 1] - q[:, 0] * p[:, 1]).sum()) / 2.0


def scale(s, uv) -> np.ndarray:
    """How long a step of one is along each of the two numbers of a surface."""
    lo, hi = uv.min(axis=0), uv.max(axis=0)
    mid, span = (lo + hi) / 2.0, np.maximum(hi - lo, 1e-9)
    out = []
    for i in (0, 1):
        t = np.linspace(-0.5, 0.5, 9)
        q = np.repeat(mid[None, :], 9, 0)
        q[:, i] += t * span[i]
        p = surfaces.surface(s, q)
        out.append(max(float(np.linalg.norm(np.diff(p, axis=0), axis=1).sum()) / span[i], 1e-9))
    return np.asarray(out)


def refine(s, uv, pts, tri, wide):
    """Turns and halves the inner edges until the triangles follow the surface; the outer edges stay as they are, so
    that the next face still fits."""
    uv, pts = [tuple(x) for x in uv.tolist()], [tuple(x) for x in pts.tolist()]
    tris = {i: list(t) for i, t in enumerate(tri.tolist())}
    owner = {}
    for i, t in tris.items():
        for a, b in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
            owner.setdefault((a, b) if a < b else (b, a), set()).add(i)
    known = {}
    size = float(np.linalg.norm(np.ptp(np.asarray(pts), axis=0)))
    chord = max(CHORD, 0.005 * size)

    def measure(keys):
        """How far the surface stands off the middle of each edge, many edges at once."""
        new = [k for k in dict.fromkeys(keys) if k not in known]
        if not new:
            return
        k = np.asarray(new)
        U, P = np.asarray(uv), np.asarray(pts)
        mid = (U[k[:, 0]] + U[k[:, 1]]) / 2.0
        p = surfaces.surface(s, mid)
        off = np.linalg.norm(p - (P[k[:, 0]] + P[k[:, 1]]) / 2.0, axis=1)
        for key, d, q, m in zip(new, off.tolist(), p.tolist(), mid.tolist()):
            known[key] = (d, tuple(q), tuple(m))

    def key_of(a, b):
        return (a, b) if a < b else (b, a)

    def turn(a, b, c):
        return ((uv[b][0] - uv[a][0]) * (uv[c][1] - uv[a][1]) - (uv[b][1] - uv[a][1]) * (uv[c][0] - uv[a][0])) * wide[0] * wide[1]

    def drop(i):
        t = tris.pop(i)
        for a, b in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
            owner[key_of(a, b)].discard(i)

    def add(i, t):
        tris[i] = t
        for a, b in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
            owner.setdefault(key_of(a, b), set()).add(i)

    def pair(key):
        two = owner.get(key)
        if two is None or len(two) != 2:
            return None
        i, j = two
        c = next((x for x in tris[i] if x not in key), None)
        d = next((x for x in tris[j] if x not in key), None)
        return None if c is None or d is None else (i, j, c, d)

    fresh = len(tris)
    dirty = list(owner)
    for _round in range(12):
        for _pass in range(12):
            rows = [(k, g) for k, g in ((k, pair(k)) for k in dict.fromkeys(dirty)) if g is not None]
            measure([k for k, _g in rows] + [key_of(g[2], g[3]) for _k, g in rows if g[2] != g[3]])
            dirty = []
            for key, _old in rows:
                got = pair(key)
                if got is None:
                    continue
                i, j, c, d = got
                a, b = key
                cross = key_of(c, d)
                if c == d or owner.get(cross) or cross not in known or known[cross][0] >= known[key][0] - 1e-9:
                    continue
                if turn(a, d, c) * turn(d, b, c) <= 1e-18:
                    continue
                drop(i)
                drop(j)
                add(i, [a, d, c])
                add(j, [d, b, c])
                dirty += [key_of(a, d), key_of(d, b), key_of(b, c), key_of(c, a), cross]
            if not dirty:
                break
        split = [k for k in owner if len(owner[k]) == 2]
        measure(split)
        split = [k for k in split if known[k][0] > chord]
        if not split or len(tris) > MAX_FACE:
            break
        dirty = []
        for key in split:
            got = pair(key)
            if got is None:
                continue
            i, j, c, d = got
            a, b = key
            _e, p, mid = known[key]
            m = len(uv)
            uv.append(mid)
            pts.append(p)
            drop(i)
            drop(j)
            add(i, [a, m, c])
            add(j, [m, b, c])
            add(fresh, [a, d, m])
            add(fresh + 1, [m, d, b])
            fresh += 2
            dirty += [key_of(a, m), key_of(m, b), key_of(m, c), key_of(m, d), key_of(a, c), key_of(c, b), key_of(b, d), key_of(d, a)]
    return np.asarray(uv), np.asarray(pts), np.asarray(list(tris.values()), dtype=np.int64)
