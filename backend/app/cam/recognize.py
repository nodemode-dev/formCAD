import math

import numpy as np

from app.cam import geom, limits, model, outer, store, tools
from app.cam.limits import CamError
from app.cam.standing import Standing, disc
from app.solid import work

PLANE, CYLINDER, CONE, TORUS = 0, 1, 2, 4
ALONG = 0.9999
EPS = 1e-4
TIP_MIN = 0.02
MAX_FEATURES = 2000
CUTTERS = (25.0, 20.0, 16.0, 12.0, 10.0, 8.0, 6.0, 5.0, 4.0, 3.0, 2.0, 1.5, 1.0, 0.5)


class Body:
    """A solid with its faces and edges seen in the work coordinate system of a setup."""

    def __init__(self, wid, m):
        self.wid, self.m, self.back = wid, m, np.linalg.inv(m)
        top = work.kcall("feat_topology", {"id": wid}, work.LONG)
        self.touch = top["adjacency"]
        sig = work.kcall("feat_signatures", {"id": wid, "faces": "all", "edges": "all"}, work.LONG)
        self.faces = {int(i): self.moved(s) for i, s in (sig.get("faces") or {}).items()}
        self.edges = {int(i): self.moved(s) for i, s in (sig.get("edges") or {}).items()}
        self.rim = {}
        for e, faces in enumerate(self.touch):
            for f in faces:
                self.rim.setdefault(f, []).append(e)
        self.inside = {}
        self.left = set()
        self.mids = np.array([s["c"] for s in self.edges.values()], dtype=float).reshape(-1, 3)

    def moved(self, s):
        out = dict(s, c=[float(v) for v in model.apply_m(self.m, np.array(s["c"], dtype=float))])
        if s.get("n"):
            out["n"] = [float(v) for v in self.m[:3, :3] @ np.array(s["n"], dtype=float)]
        return out

    def ray(self, p, d) -> list:
        """The faces a line meets, as (distance from p, face); a shared edge counts once."""
        origin = [float(v) for v in model.apply_m(self.back, np.array(p, dtype=float))]
        way = [float(v) for v in self.back[:3, :3] @ np.array(d, dtype=float)]
        out = []
        for h in work.kcall("feat_rays", {"id": self.wid, "origin": origin, "dir": way}, work.SHORT).get("hits") or []:
            if not out or float(h["t"]) - out[-1][0] > 1e-6:
                out.append((float(h["t"]), int(h["face"])))
        return out

    def hollow(self, f, lo, hi) -> bool:
        """Whether a round face is the wall of a hole: material outside it, not inside as on a boss."""
        if f not in self.inside:
            self.inside[f] = False
            x, y, _ = self.faces[f]["c"]
            for part, turn in ((0.4371, 0.3347), (0.6183, 2.1193), (0.2917, 4.0719), (0.7129, 5.3311)):
                hits = self.ray((x, y, lo + part * (hi - lo)), (math.cos(turn), math.sin(turn), 0.0))
                at = next((t for t, g in hits if g == f and t > 0.0), None)
                if at is not None and len(hits) % 2 == 0:
                    self.inside[f] = sum(1 for t, _g in hits if t > at) % 2 == 1
                    break
        return self.inside[f]

    def clear(self, x, y, r, z) -> bool:
        """Whether no edge of the body lies above the height z inside the circle."""
        m = self.mids
        return not bool(np.any((m[:, 2] > z + EPS) & (np.hypot(m[:, 0] - x, m[:, 1] - y) < r - 2e-3)))

    def above(self, z, ring) -> list:
        """Edge middles higher than z that lie inside the ring and not on it."""
        a = np.asarray(ring, dtype=float)
        m = self.mids
        near = m[(m[:, 2] > z + EPS) & np.all((m[:, :2] > a.min(axis=0)) & (m[:, :2] < a.max(axis=0)), axis=1)]
        return [(p[0], p[1]) for p in near.tolist() if geom.inside((p[0], p[1]), [ring]) and edge_gap(ring, p) > 0.02]

    def rises(self, e, g, z, ring, inner) -> bool:
        """Whether the face g goes up from the edge e of a floor at height z."""
        lo, hi = self.span(g)
        c = self.faces[g]["c"][2]
        if max(hi, c) <= z + EPS:
            return False
        if min(lo, c) >= z - EPS:
            return True
        p = self.edges[e]["c"]
        out = outward(ring, p)
        if inner:
            out = (-out[0], -out[1])
        s = self.faces[g]
        if s.get("k") == PLANE:
            return s["n"][0] * out[0] + s["n"][1] * out[1] < 0.0
        hits = self.ray((p[0] + 0.01 * out[0], p[1] + 0.01 * out[1], z + 1e-3), (0.0, 0.0, 1.0))
        return sum(1 for t, _g in hits if t > 0.0) % 2 == 1

    def crest(self, g, f) -> float:
        """Where the wall above a floor f ends; the rounding between floor and wall is not the wall."""
        s = self.faces[g]
        if s.get("k") == TORUS or s.get("k") == CYLINDER and abs(s["n"][2]) < 1.0 - ALONG:
            return max(self.span(n)[1] for e in self.rim[g] for n in self.touch[e] if n != f)
        return self.span(g)[1]

    def beside(self, f, g) -> bool:
        return f == g or any(g in self.touch[e] for e in self.rim.get(f, []))

    def other(self, edge, face):
        return next((g for g in self.touch[edge] if g != face), None)

    def span(self, f):
        zs = [self.edges[e]["c"][2] for e in self.rim.get(f, [])]
        return (min(zs), max(zs)) if zs else (self.faces[f]["c"][2],) * 2


def bodies_of(doc, setup) -> list:
    from app.views import sources
    from app.views.model import ViewError

    try:
        items = sources.resolve(doc, {}, True)
    except ViewError as err:
        raise CamError("Holes and pockets are read from solid bodies: %s" % err)
    want = {str(h) for h in setup.get("bodies") or []}
    drop = {str(h) for h in setup.get("fixtures") or []}
    to = model.to_wcs_setup(doc, setup)
    out = []
    for it in items:
        name = it.component or str(it.body.handle)
        if want and name not in want or name in drop:
            continue
        place = np.eye(4)
        if it.matrix:
            place[:3, :] = np.array(it.matrix, dtype=float).reshape(3, 4)
        out.append(Body(it.wid, to @ place))
    return out


def cone_of(b, f):
    """Radii and heights of the two ends of a cone; a pointed one has radius 0 at its tip."""
    rows = {}
    for e in b.rim.get(f, []):
        s = b.edges[e]
        if s.get("r"):
            rows[round(s["c"][2], 7)] = float(s["r"])
    if len(rows) == 1:
        z, r = next(iter(rows.items()))
        away = b.faces[f]["c"][2] - z
        return [(z, r), (z + 3.0 * away, 0.0)] if abs(away) > 1e-9 else None
    return sorted(rows.items()) if len(rows) == 2 else None


def holes_in(b) -> list:
    stacks = []

    def stack_at(x, y):
        for s in stacks:
            if math.hypot(s["x"] - x, s["y"] - y) <= 1e-3:
                return s
        stacks.append({"x": x, "y": y, "walls": [], "cones": []})
        return stacks[-1]

    for f, s in b.faces.items():
        if s.get("k") not in (CYLINDER, CONE) or not s.get("n") or abs(s["n"][2]) < ALONG:
            continue
        if not any(b.edges[e].get("r") for e in b.rim.get(f, [])):
            continue
        if s["k"] == CYLINDER:
            r = float(s["r"])
            lo, hi = b.span(f)
            full = abs(float(s["a"]) - 2.0 * math.pi * r * (hi - lo)) <= 1e-3 * float(s["a"]) + 1e-6
            if not full or not b.hollow(f, lo, hi):
                continue
            if not b.clear(s["c"][0], s["c"][1], r, lo):
                b.left.add(f)
                continue
            stack_at(s["c"][0], s["c"][1])["walls"].append({"face": f, "r": r, "lo": lo, "hi": hi})
        else:
            ends = cone_of(b, f)
            if ends is None or not b.hollow(f, *sorted(z for z, _r in ends)):
                continue
            stack_at(s["c"][0], s["c"][1])["cones"].append({"face": f, "ends": ends})
    out = []
    for s in stacks:
        walls = sorted(s["walls"], key=lambda w: (w["r"], w["lo"]))
        if not walls:
            continue
        aside = 0.37 * walls[0]["r"]
        down = b.ray((s["x"] + aside * math.cos(0.3347), s["y"] + aside * math.sin(0.3347), 0.0), (0.0, 0.0, 1.0))
        solid, floor = down[-1] if down else (-math.inf, None)
        b.left |= {w["face"] for w in walls if w["hi"] <= solid + EPS}
        b.left |= {c["face"] for c in s["cones"] if c["ends"][0][1] > c["ends"][1][1] > 1e-6}
        walls = [w for w in walls if w["hi"] > solid + EPS]
        if not walls:
            continue
        r = walls[0]["r"]
        core = [w for w in walls if abs(w["r"] - r) <= EPS]
        lo, hi = min(w["lo"] for w in core), max(w["hi"] for w in core)
        tip, sinks, through = 0.0, [], True
        for c in s["cones"]:
            (z0, r0), (z1, r1) = c["ends"]
            if min(r0, r1) <= 1e-6:
                base, apex = (z0, z1) if r0 > r1 else (z1, z0)
                if abs(base - lo) <= EPS and apex < base:
                    through = False
                    tip = 2.0 * math.degrees(math.atan2(max(r0, r1), base - apex))
            elif r1 > r0 > r - EPS and z1 > solid + EPS and b.clear(s["x"], s["y"], r0, z0):
                sinks.append({"diameter": 2.0 * r1, "top": z1, "bottom": z0, "angle": 2.0 * math.degrees(math.atan2(r1 - r0, z1 - z0))})
        for w in core:
            for e in b.rim.get(w["face"], []):
                if abs(b.edges[e]["c"][2] - lo) <= EPS:
                    i = b.other(e, w["face"])
                    g = b.faces.get(i)
                    if g and (g["n"][2] > ALONG if g.get("k") == PLANE else floor is not None and b.beside(i, floor)):
                        through = False
        steps = [{"diameter": 2.0 * w["r"], "top": w["hi"], "bottom": w["lo"]} for w in walls if w["r"] > r + EPS]
        top = max([hi] + [q["top"] for q in steps + sinks])
        out.append({"kind": "hole", "x": s["x"], "y": s["y"], "diameter": 2.0 * r, "top": top, "bottom": lo, "wall_top": hi, "through": through, "tip_angle": round(tip, 3), "steps": sorted(steps, key=lambda q: -q["top"]), "sinks": sinks, "faces": [w["face"] for w in walls] + [c["face"] for c in s["cones"]]})
    return out


def ring_points(verts, fr, m, tol=0.01) -> list:
    pts = []
    o, x, y = (np.array(fr[k], dtype=float) for k in ("origin", "xdir", "ydir"))
    n = len(verts)
    flat = []
    for i in range(n):
        (ax, ay, bulge), (bx, by, _) = verts[i], verts[(i + 1) % n]
        flat.append((ax, ay))
        if abs(bulge) > 1e-9:
            sweep = 4.0 * math.atan(bulge)
            half = math.hypot(bx - ax, by - ay) / 2.0
            r = half / abs(math.sin(sweep / 2.0))
            h = half / math.tan(sweep / 2.0)
            cx, cy = (ax + bx) / 2.0 - (by - ay) / (2.0 * half) * h, (ay + by) / 2.0 + (bx - ax) / (2.0 * half) * h
            count = max(2, int(math.ceil(abs(sweep) / (2.0 * math.acos(max(0.0, 1.0 - tol / r)) if r > tol else 1.0))))
            a0 = math.atan2(ay - cy, ax - cx)
            flat.extend((cx + r * math.cos(a0 + sweep * k / count), cy + r * math.sin(a0 + sweep * k / count)) for k in range(1, count))
    for u, v in flat:
        p = model.apply_m(m, o + x * u + y * v)
        pts.append((float(p[0]), float(p[1])))
    return pts


def loop_radius(verts) -> list:
    out = []
    for i in range(len(verts)):
        (ax, ay, bulge), (bx, by, _) = verts[i], verts[(i + 1) % len(verts)]
        if abs(bulge) > 1e-9:
            out.append((bulge, math.hypot(bx - ax, by - ay) / 2.0 / abs(math.sin(2.0 * math.atan(bulge)))))
    return out


def widest(rings) -> float:
    """The largest circle that fits inside the rings."""
    lo, hi = 0.0, max(geom.bounds(rings)[2] - geom.bounds(rings)[0], geom.bounds(rings)[3] - geom.bounds(rings)[1]) / 2.0
    for _ in range(24):
        mid = (lo + hi) / 2.0
        if geom.offset(rings, -mid):
            lo = mid
        else:
            hi = mid
    return 2.0 * lo


def pockets_in(b, taken) -> list:
    out = []
    for f, s in b.faces.items():
        if s.get("k") != PLANE or s["n"][2] < ALONG:
            continue
        z = s["c"][2]
        got = work.kcall("ecad_face_outline", {"id": b.wid, "face": f}, work.LONG)
        outer = next(lp for lp in got["loops"] if lp["outer"])
        rims = [e for e in b.rim.get(f, [])]
        up, open_edges, walls = [], [], []
        ring = ring_points(outer["verts"], got["frame"], b.m)
        near = geom.normalize([ring])
        if not near:
            continue
        inner = [ring_points(lp["verts"], got["frame"], b.m) for lp in got["loops"] if not lp["outer"]]
        loops = [[] for _ in range(len(inner) + 1)]
        for e in rims:
            g = b.other(e, f)
            if g is None:
                continue
            gaps = [edge_gap(r, b.edges[e]["c"]) for r in [ring] + inner]
            at = gaps.index(min(gaps))
            rises = b.rises(e, g, z, ([ring] + inner)[at], at > 0)
            loops[at].append(rises)
            if at == 0:
                (up if rises else open_edges).append(e)
                if rises:
                    walls.append(g)
        if not up or any(g in taken for g in walls) and len(set(walls)) == 1:
            continue
        rings = [ring if geom.is_ccw(ring) else ring[::-1]]
        islands = []
        for pts, rises in zip(inner, loops[1:]):
            if any(rises) or b.above(z, pts):
                if got.get("approximated"):
                    pts = max(geom.offset([pts], bow(pts)), key=lambda r: abs(geom.area(r)), default=pts)
                islands.append(pts if not geom.is_ccw(pts) else pts[::-1])
        if any(not geom.inside(p, islands) and min([edge_gap(i, p) for i in islands] or [1.0]) > 0.02 for p in b.above(z, ring)):
            b.left.add(f)
            continue
        p = b.edges[up[0]]["c"]
        out_x, out_y = outward(ring, p)
        if any(t > EPS for t, _g in b.ray((p[0] - 0.01 * out_x, p[1] - 0.01 * out_y, z), (0.0, 0.0, 1.0))):
            b.left.add(f)
            continue
        ends = [b.crest(g, f) for g in walls]
        top, shut = max(ends), min(ends)
        radii = [r for bulge, r in loop_radius(outer["verts"]) if (bulge > 0) == geom.is_ccw([(v[0], v[1]) for v in outer["verts"]] if len(outer["verts"]) > 2 else ring)]
        floor_radius = min([float(b.faces[g]["r"]) for g in walls if b.faces[g].get("k") == CYLINDER and b.faces[g].get("r") and abs(b.faces[g]["n"][2]) < 1.0 - ALONG] or [0.0])
        reach = []
        for e in open_edges:
            s_e = b.edges[e]
            if s_e.get("r") or not s_e.get("n"):
                continue
            half = float(s_e["l"]) / 2.0
            d = np.array([s_e["n"][0], s_e["n"][1]])
            size = np.linalg.norm(d)
            if size < 1e-9:
                continue
            reach.append({"mid": s_e["c"][:2], "dir": [float(v) for v in d / size], "half": half})
        shape = geom.normalize(rings + islands)
        out.append({"kind": "pocket" if not open_edges else "open_pocket", "outline": rings, "islands": islands, "top": shut if not open_edges else top, "bottom": z, "corner_radius": round(min(radii), 6) if radii else 0.0, "floor_radius": floor_radius, "width": round(widest(shape), 4), "area": round(sum(geom.area(r) for r in shape), 4), "open": reach, "faces": [f] + sorted(set(walls)), "sharp": not radii})
    return out


def outward(ring, p) -> tuple:
    """The direction square to the ring at its side nearest to p, away from its inside."""
    i = min(range(len(ring)), key=lambda k: edge_gap([ring[k - 1], ring[k]], p))
    (ax, ay), (bx, by) = ring[i - 1], ring[i]
    size = math.hypot(bx - ax, by - ay) or 1.0
    s = 1.0 if geom.is_ccw(ring) else -1.0
    return s * (by - ay) / size, -s * (bx - ax) / size


def bow(ring) -> float:
    """How far a smooth curve can stand out from the chords that replace it."""
    worst = 0.0
    for i in range(len(ring)):
        (ax, ay), (bx, by), (cx, cy) = ring[i - 2], ring[i - 1], ring[i]
        turn = abs(math.remainder(math.atan2(cy - by, cx - bx) - math.atan2(by - ay, bx - ax), 2.0 * math.pi))
        if turn < 0.8:
            worst = max(worst, max(math.hypot(bx - ax, by - ay), math.hypot(cx - bx, cy - by)) * turn / 8.0)
    return 1.1 * worst + 0.002


def edge_gap(ring, p) -> float:
    best = 1e18
    for i in range(len(ring)):
        (ax, ay), (bx, by) = ring[i - 1], ring[i]
        dx, dy = bx - ax, by - ay
        L = dx * dx + dy * dy
        t = 0.0 if L < 1e-18 else max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy) / L))
        best = min(best, math.hypot(ax + dx * t - p[0], ay + dy * t - p[1]))
    return best


def guess(hole) -> str:
    """What the diameter may stand for in the hole table; a hint, never a decision."""
    from app.solid import holes

    t = holes.load()
    d = hole["diameter"]
    words = [r["id"] + " tapping drill" for r in t["tap_drill"] if r.get("diameter") and abs(float(r["diameter"]) - d) <= 0.02]
    for r in t["clearance"]:
        words += ["%s clearance (%s)" % (r["id"], fit) for fit in holes.FITS if r.get(fit) and abs(float(r[fit]) - d) <= 0.005]
    return ", ".join(words[:3])


def find(doc, setup) -> dict:
    holes, pockets, notes = [], [], []
    for b in bodies_of(doc, setup):
        limits.need(len(b.faces), "triangles", "Faces")
        mine = holes_in(b)
        taken = {f for h in mine for f in h["faces"]}
        holes += mine
        mine = pockets_in(b, taken)
        pockets += mine
        if not notes and any(not any(b.beside(f, g) for p in mine for g in p["faces"]) for f in b.left):
            notes.append("Some holes or pockets cannot be reached from this side and were left out.")
    if len(holes) + len(pockets) > MAX_FEATURES:
        raise CamError("The model has more than %d holes and pockets." % MAX_FEATURES)
    groups = {}
    for h in holes:
        key = (round(h["diameter"], 3), round(h["top"], 3), round(h["bottom"], 3), h["through"], h["tip_angle"], tuple((round(s["diameter"], 3), round(s["bottom"], 3)) for s in h["steps"]), tuple((round(s["diameter"], 3), round(s["angle"], 1)) for s in h["sinks"]))
        groups.setdefault(key, []).append(h)
    rows = []
    for i, (_k, hs) in enumerate(sorted(groups.items(), key=lambda kv: kv[0])):
        first = hs[0]
        rows.append({"id": "H%d" % (i + 1), **{k: first[k] for k in ("kind", "diameter", "top", "bottom", "wall_top", "through", "tip_angle", "steps", "sinks")}, "points": [[round(h["x"], 6), round(h["y"], 6)] for h in hs], "count": len(hs), "guess": guess(first)})
    for i, p in enumerate(sorted(pockets, key=lambda p: (-p["bottom"], -p["area"]))):
        rows.append({"id": "P%d" % (i + 1), **p, "count": 1})
    more, said = outer.Outer(doc, setup, holes, pockets).rows()
    for i, r in enumerate(more):
        letter = {outer.TOP: "T", outer.AROUND: "B", outer.OUTSIDE: "E"}[r["kind"]]
        rows.append({"id": "%s%d" % (letter, sum(1 for q in more[: i + 1] if q["kind"] == r["kind"])), **r, "count": 1})
        notes.append("%s: %s" % (rows[-1]["id"], r["note"]))
    notes += said
    return {"setup": setup["id"], "features": rows, "holes": len(holes), "pockets": len(pockets), "notes": notes}


def tool_number(d) -> int:
    return max([int(r["number"]) for r in model.tool_rows(d)] + [0]) + 1


def tool_for(d, kind, ok, wanted, made) -> int:
    rows = [r for r in model.tool_rows(d) if r["tool_kind"] == kind and ok(float(r["diameter"]))]
    if rows:
        return int(max(rows, key=lambda r: float(r["diameter"]))["number"])
    shelf = [r for r in tools.load_all() if r["kind"] == kind and ok(float(r["diameter"]))]
    if shelf:
        best = max(shelf, key=lambda r: (bool(r["cutting"]), float(r["diameter"])))
        taken = {int(r["number"]) for r in model.tool_rows(d)}
        row = store.import_tool(d, {"library_id": best["id"], "number": tool_number(d) if best["number"] in taken else best["number"]})
        made.append(int(row["number"]))
        return int(row["number"])
    row = store.import_tool(d, {"tool": {"kind": kind, "diameter": wanted, "number": tool_number(d), "name": "%g mm %s" % (wanted, "drill" if kind == "drill" else "end mill")}})
    made.append(int(row["number"]))
    return int(row["number"])


def cutter(d, limit, made) -> int:
    size = next((c for c in CUTTERS if c <= limit + 1e-9), None)
    if size is None:
        raise CamError("A cutter thinner than %g mm would be needed." % CUTTERS[-1])
    return tool_for(d, "flat", lambda v: 0.35 * limit <= v <= limit + 1e-9, size, made)


def opened(p, reach) -> list:
    """The outline of an open pocket, carried past its open sides so the cutter runs out there."""
    rings = [list(r) for r in p["outline"]]
    for side in p["open"]:
        (mx, my), (dx, dy), h = side["mid"], side["dir"], side["half"]
        for s in (1.0, -1.0):
            nx, ny = -dy * s, dx * s
            if geom.inside((mx + nx * 0.01, my + ny * 0.01), p["outline"]):
                continue
            a, b = (mx - dx * h, my - dy * h), (mx + dx * h, my + dy * h)
            quad = [a, b, (b[0] + nx * reach, b[1] + ny * reach), (a[0] + nx * reach, a[1] + ny * reach)]
            rings = geom.union(rings, [quad if geom.is_ccw(quad) else quad[::-1]])
    return rings


def standing(p, tris, reach) -> list:
    """What rises above the floor of an open pocket where the cutter would run out of it."""
    z = p["bottom"] + 0.02
    x0, y0, x1, y1 = geom.bounds(p["outline"])
    lo, hi = tris.min(axis=1), tris.max(axis=1)
    near = tris[(hi[:, 2] > z) & (hi[:, 0] >= x0 - reach) & (lo[:, 0] <= x1 + reach) & (hi[:, 1] >= y0 - reach) & (lo[:, 1] <= y1 + reach)]
    shadow = []
    for t in near.tolist():
        ring = []
        for (ax, ay, az), (bx, by, bz) in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
            if az >= z:
                ring.append((ax, ay))
            if (az >= z) != (bz >= z):
                k = (z - az) / (bz - az)
                ring.append((ax + k * (bx - ax), ay + k * (by - ay)))
        if len(ring) >= 3 and geom.area(ring) > 1e-9:
            shadow.append(ring)
    if not shadow:
        return []
    shadow = geom.offset(geom.boolean("union", shadow, [], geom.pyclipper.PFT_NONZERO), 0.002)
    slack = 0.02 + min(0.0008 * float(np.linalg.norm(np.ptp(tris.reshape(-1, 3), axis=0))), 0.1 * reach)
    return geom.union(shadow, geom.difference(geom.offset(shadow, slack), geom.offset(p["outline"], 2.0 * slack)))


def shape_of(p, reach, blocked) -> list:
    rings = [list(r) for r in p["outline"]]
    if p["open"] and reach > 0.0:
        rings = geom.union(rings, geom.difference(opened(p, reach), blocked))
    return geom.difference(rings, p["islands"]) if p["islands"] else rings


def sweep_of(shape, size) -> list:
    """What a cutter that stays inside the shape can cut of it."""
    fine = min(0.002, 0.01 * size)
    return geom.offset(geom.offset(shape, -0.5 * size, arc_tol=fine), 0.5 * size, arc_tol=fine)


def passing(p, floor, blocked, limit) -> float:
    """The widest cutter up to the limit that leaves no more of the floor than its corners."""

    def missed(size) -> tuple:
        cut = sweep_of(shape_of(p, 0.6 * size, blocked), size)
        return cut, geom.offset(geom.difference(floor, cut), -0.005 * size)

    least = 0.03 * limit
    cut, rest = missed(least)
    corner = 1.1 * max([geom.area(r) for r in rest] or [0.0]) / least**2 + 0.01
    away = 1.1 * max([min(edge_gap(c, q) for c in cut) for r in rest for q in r] or [0.0]) / least + 0.02
    size = limit
    while size > max(least, CUTTERS[-1]):
        cut, rest = missed(size)
        if cut and max([geom.area(r) for r in rest] or [0.0]) <= corner * size**2 and not geom.difference(rest, geom.offset(cut, away * size)):
            return size
        size *= 0.96
    return limit


def plan(doc, setup, ids=None) -> dict:
    """Operations for the features found: drills, bores for stepped holes, pockets."""
    d = doc.drawing
    seen = find(doc, setup)
    found = seen["features"]
    if ids:
        unknown = set(ids) - {f["id"] for f in found}
        if unknown:
            raise CamError("There is no feature %s here." % ", ".join(sorted(unknown)))
        found = [f for f in found if f["id"] in ids]
    else:
        found = [f for f in found if not f.get("extra")]
    chosen = {f["id"] for f in found}
    named = {"%s: %s" % (f["id"], f["note"]) for f in seen["features"] if f.get("note")}
    made, ops, notes = [], [], [] if ids else [n for n in seen["notes"] if n not in named]
    notes += ["Not added. %s: %s" % (f["id"], f["note"]) for f in seen["features"] if f.get("note") and f["id"] not in chosen]
    tris = None
    if any(f["kind"] == outer.AROUND or f.get("open") for f in found):
        tris = model.setup_triangles(doc, setup)
        clamps = model.fixture_triangles(doc, setup)
        tris = tris if clamps is None else np.concatenate([tris, clamps])

    def feeds_for(tool) -> dict:
        used = next((o["feeds"] for o in model.ops(d) if o["tool"] == tool and any((o.get("feeds") or {}).values())), None)
        if used:
            return used
        cutting = model.get_tool(d, tool).get("cutting") or {}
        material = (setup.get("stock") or {}).get("material") or ""
        name = material if material in cutting else next(iter(cutting), "")
        if not name:
            slow.add(tool)
        return {"material": name} if name else {}

    slow = set()

    left = Standing(doc, setup)

    def add(kind, label, tool, geometry, params, top, bottom):
        area = geometry["paths"] if kind in ("pocket", "rest") else left.block if kind in ("face", "contour") else geom.union([disc(q[0], q[1], params.get("diameter") or 0.1) for q in geometry["points"]], [])
        top = left.start(area, float(top))
        rec = store.add_op(d, {"type": kind, "label": label, "setup": setup["id"], "tool": tool, "geometry": geometry, "params": params, "feeds": feeds_for(tool), "heights": {"top": round(top, 6), "bottom": round(bottom, 6)}})
        left.took(rec)
        ops.append({"id": rec["id"], "type": kind, "label": label, "tool": tool})

    def around(f) -> None:
        """The stock that is no hole or pocket: faced off, cleared around what rises, or cut away outside the outline."""
        x0, y0, x1, y1 = geom.bounds(left.block)
        most = 0.5 * min(x1 - x0, y1 - y0)
        if f["kind"] == outer.TOP:
            t = cutter(d, min(CUTTERS[0], max(most, CUTTERS[-1])), made)
            high = left.top - f["bottom"]
            add("face", "%s face the top" % f["id"], t, {"kind": "stock"}, {"depth": high, "stepdown": min(high, 0.25 * float(model.get_tool(d, t)["diameter"]))}, left.top, f["bottom"])
            return
        if f["kind"] == outer.OUTSIDE:
            t = cutter(d, min(16.0, max(most, CUTTERS[-1])), made)
            size = float(model.get_tool(d, t)["diameter"])
            passes = outer.side_passes(f["width"], size)
            if passes <= 6:
                add("contour", "%s outline" % f["id"], t, polygons(f["outline"]), {"side": "outside", "radial_passes": passes}, f["top"], f["bottom"])
            else:
                add("pocket", "%s outside the outline" % f["id"], t, polygons(geom.difference(geom.offset(left.block, 1.05 * size), f["outline"])), {}, f["top"], f["bottom"])
            return
        solid = outer.shadow(tris, f["bottom"] + 0.02)
        slack = 0.02 + min(0.0008 * float(np.linalg.norm(np.ptp(tris.reshape(-1, 3), axis=0))), 0.2)
        size, _ = outer.clearing(f, solid, left.block, slack, [c for c in CUTTERS if 1.0 <= c <= max(min(16.0, most), 1.0)])
        t = cutter(d, size, made)
        size = float(model.get_tool(d, t)["diameter"])
        way = outer.room(f["outline"], solid, left.block, 1.05 * size, slack)
        add("pocket", "%s around what rises" % f["id"], t, polygons(way), {}, f["top"], f["bottom"])
        thin, stays = outer.clearing(f, solid, left.block, slack, [size] + [c for c in CUTTERS if 1.0 <= c < size], 0.0005)
        if thin < size:
            t = cutter(d, thin, made)
            add("rest", "%s narrow places" % f["id"], t, polygons(way), {"previous_diameter": size}, f["top"], f["bottom"])
        if stays > 0.0005 * outer.total(f["outline"]):
            notes.append("%s has sharp corners or gaps under %g mm between what rises; material stays there." % (f["id"], thin))

    def polygons(rings) -> dict:
        return {"kind": "polygons", "frame": "wcs", "paths": [[[round(x, 5), round(y, 5)] for x, y in r] for r in rings]}

    rank = {outer.TOP: 0, "hole": 2, outer.OUTSIDE: 3}
    order = sorted(found, key=lambda f: (rank.get(f["kind"], 1), -f["bottom"]))
    for f in order:
        try:
            if f["kind"] in (outer.TOP, outer.AROUND, outer.OUTSIDE):
                around(f)
                continue
            if f["kind"] == "hole":
                spots = {"kind": "points", "frame": "wcs", "points": f["points"]}
                for s in f["steps"]:
                    t = cutter(d, 0.8 * s["diameter"], made)
                    add("bore", "%s counterbore %g" % (f["id"], round(s["diameter"], 3)), t, spots, {"diameter": s["diameter"]}, s["top"], s["bottom"])
                size = f["diameter"]
                flat = not f["through"] and not f["tip_angle"] and size >= 3.0
                if size <= 32.0 and not flat:
                    t = tool_for(d, "drill", lambda v: abs(v - size) <= TIP_MIN, round(size, 3), made)
                    deep = size > 0 and (f["wall_top"] - f["bottom"]) > 3.0 * size
                    past, end = f["through"], f["bottom"]
                    if f["tip_angle"]:
                        point = 0.5 * size / math.tan(math.radians(f["tip_angle"] / 2.0))
                        past = float(model.get_tool(d, t)["tip_angle"]) >= f["tip_angle"] - 0.1
                        end -= 0.0 if past else point
                    add("drill", "%s drill %g" % (f["id"], round(size, 3)), t, spots, {"cycle": "peck", "peck": size, "through": past} if deep else {"through": past}, f["wall_top"], end)
                else:
                    add("bore", "%s bore %g" % (f["id"], round(size, 3)), cutter(d, 0.6 * size, made), spots, {"diameter": size}, f["wall_top"], f["bottom"])
                for s in f["sinks"]:
                    notes.append("%s has a countersink of %g mm and %g degrees; add a chamfer tool for it." % (f["id"], round(s["diameter"], 3), round(s["angle"], 2)))
                continue
            limit = min(0.9 * f["width"], 2.0 * f["corner_radius"] if f["corner_radius"] else 0.5 * f["width"])
            blocked = standing(f, tris, 0.6 * limit) if f["open"] else []
            floor = shape_of(f, 0.0, [])
            neck = passing(f, floor, blocked, limit)
            t = cutter(d, neck if neck >= 0.35 * limit else limit, made)
            size = float(model.get_tool(d, t)["diameter"])
            shape = shape_of(f, 0.6 * size, blocked)
            if blocked:
                shape = geom.union(floor, sweep_of(shape, size))
            paths = {"kind": "polygons", "frame": "wcs", "paths": [[[round(x, 5), round(y, 5)] for x, y in r] for r in shape]}
            add("pocket", "%s %s" % (f["id"], "open pocket" if f["open"] else "pocket"), t, paths, {}, f["top"], f["bottom"])
            if neck < 0.35 * limit:
                add("rest", "%s narrow places" % f["id"], cutter(d, neck, made), paths, {"previous_diameter": size}, f["top"], f["bottom"])
            if f["sharp"] and not f["open"]:
                notes.append("%s has sharp corners; a round cutter leaves material there." % f["id"])
            if f["floor_radius"]:
                notes.append("%s has a floor radius of %g mm; finish it with a bull nose cutter." % (f["id"], round(f["floor_radius"], 3)))
        except CamError as err:
            notes.append("%s: %s" % (f["id"], err))
    if slow:
        notes.append("Give a spindle speed and feed for %s; no cutting data is known for %s." % (", ".join("T%d" % n for n in sorted(slow)), "it" if len(slow) == 1 else "them"))
    return {"ops": ops, "tools": made, "notes": notes}
