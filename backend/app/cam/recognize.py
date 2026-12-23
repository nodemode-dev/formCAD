import math

import numpy as np

from app.cam import geom, limits, model, store, tools
from app.cam.limits import CamError
from app.solid import work

PLANE, CYLINDER, CONE = 0, 1, 2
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

    def moved(self, s):
        out = dict(s, c=[float(v) for v in model.apply_m(self.m, np.array(s["c"], dtype=float))])
        if s.get("n"):
            out["n"] = [float(v) for v in self.m[:3, :3] @ np.array(s["n"], dtype=float)]
        return out

    def hollow(self, f) -> bool:
        """Whether the axis of a round face runs through air next to that face."""
        if f not in self.inside:
            c = np.array(self.faces[f]["c"])
            d = np.array([0.3713, 0.1291, 0.0173])
            d /= np.linalg.norm(d)
            origin = [float(v) for v in model.apply_m(self.back, c)]
            way = [float(v) for v in self.back[:3, :3] @ d]
            hits = work.kcall("feat_rays", {"id": self.wid, "origin": origin, "dir": way}, work.SHORT).get("hits") or []
            self.inside[f] = sum(1 for h in hits if float(h["t"]) > 1e-7) % 2 == 0
        return self.inside[f]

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
            if not full or not b.hollow(f):
                continue
            stack_at(s["c"][0], s["c"][1])["walls"].append({"face": f, "r": r, "lo": lo, "hi": hi})
        else:
            ends = cone_of(b, f)
            if ends is None or not b.hollow(f):
                continue
            stack_at(s["c"][0], s["c"][1])["cones"].append({"face": f, "ends": ends})
    out = []
    for s in stacks:
        walls = sorted(s["walls"], key=lambda w: (w["r"], w["lo"]))
        if not walls:
            continue
        r = walls[0]["r"]
        core = [w for w in walls if abs(w["r"] - r) <= EPS]
        lo, hi = min(w["lo"] for w in core), max(w["hi"] for w in core)
        tip, sinks, through = 0.0, [], True
        for c in s["cones"]:
            (z0, r0), (z1, r1) = c["ends"]
            if min(r0, r1) <= 1e-6:
                if max(z0, z1) <= lo + EPS:
                    through = False
                    tip = 2.0 * math.degrees(math.atan2(max(r0, r1), abs(z1 - z0)))
            elif r1 > r0:
                sinks.append({"diameter": 2.0 * r1, "top": z1, "bottom": z0, "angle": 2.0 * math.degrees(math.atan2(r1 - r0, z1 - z0))})
        for w in core:
            for e in b.rim.get(w["face"], []):
                if abs(b.edges[e]["c"][2] - lo) <= EPS:
                    g = b.faces.get(b.other(e, w["face"]))
                    if g and g.get("k") == PLANE and g["n"][2] > ALONG:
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
        for e in rims:
            g = b.other(e, f)
            if g is None:
                continue
            c = b.edges[e]["c"]
            on_outer = min(abs(geom.nearest_vertex_distance([ring], (c[0], c[1]))), edge_gap(ring, (c[0], c[1]))) <= 0.02
            rises = b.faces[g]["c"][2] > z + EPS
            if on_outer:
                (up if rises else open_edges).append(e)
                if rises:
                    walls.append(g)
        if not up or any(g in taken for g in walls) and len(set(walls)) == 1:
            continue
        rings = [ring if geom.is_ccw(ring) else ring[::-1]]
        islands = []
        for lp in got["loops"]:
            if lp["outer"]:
                continue
            pts = ring_points(lp["verts"], got["frame"], b.m)
            edges = [e for e in rims if edge_gap(pts, (b.edges[e]["c"][0], b.edges[e]["c"][1])) <= 0.02]
            if any(b.faces[b.other(e, f)]["c"][2] > z + EPS for e in edges if b.other(e, f) is not None):
                islands.append(pts if not geom.is_ccw(pts) else pts[::-1])
        top = max(b.span(g)[1] for g in walls)
        shut = min(b.span(g)[1] for g in walls)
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
    holes, pockets = [], []
    for b in bodies_of(doc, setup):
        limits.need(len(b.faces), "triangles", "Faces")
        mine = holes_in(b)
        taken = {f for h in mine for f in h["faces"]}
        holes += mine
        pockets += pockets_in(b, taken)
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
    return {"setup": setup["id"], "features": rows, "holes": len(holes), "pockets": len(pockets)}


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


def plan(doc, setup, ids=None) -> dict:
    """Operations for the features found: drills, bores for stepped holes, pockets."""
    d = doc.drawing
    found = find(doc, setup)["features"]
    if ids:
        unknown = set(ids) - {f["id"] for f in found}
        if unknown:
            raise CamError("There is no feature %s here." % ", ".join(sorted(unknown)))
        found = [f for f in found if f["id"] in ids]
    made, ops, notes = [], [], []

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

    def add(kind, label, tool, geometry, params, top, bottom):
        rec = store.add_op(d, {"type": kind, "label": label, "setup": setup["id"], "tool": tool, "geometry": geometry, "params": params, "feeds": feeds_for(tool), "heights": {"top": round(top, 6), "bottom": round(bottom, 6)}})
        ops.append({"id": rec["id"], "type": kind, "label": label, "tool": tool})

    order = sorted(found, key=lambda f: (0 if f["kind"] != "hole" else 1, -f["bottom"]))
    for f in order:
        try:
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
                    add("drill", "%s drill %g" % (f["id"], round(size, 3)), t, spots, {"cycle": "peck", "peck": size, "through": f["through"]} if deep else {"through": f["through"]}, f["wall_top"], f["bottom"])
                else:
                    add("bore", "%s bore %g" % (f["id"], round(size, 3)), cutter(d, 0.6 * size, made), spots, {"diameter": size}, f["wall_top"], f["bottom"])
                for s in f["sinks"]:
                    notes.append("%s has a countersink of %g mm and %g degrees; add a chamfer tool for it." % (f["id"], round(s["diameter"], 3), round(s["angle"], 2)))
                continue
            limit = min(0.9 * f["width"], 2.0 * f["corner_radius"] if f["corner_radius"] else 0.5 * f["width"])
            t = cutter(d, limit, made)
            size = float(model.get_tool(d, t)["diameter"])
            shape = geom.difference(opened(f, 0.6 * size), [r[::-1] for r in f["islands"]]) if f["islands"] else opened(f, 0.6 * size)
            add("pocket", "%s %s" % (f["id"], "open pocket" if f["open"] else "pocket"), t, {"kind": "polygons", "frame": "wcs", "paths": [[[round(x, 5), round(y, 5)] for x, y in r] for r in shape]}, {}, f["top"], f["bottom"])
            if f["sharp"] and not f["open"]:
                notes.append("%s has sharp corners; a round cutter leaves material there." % f["id"])
            if f["floor_radius"]:
                notes.append("%s has a floor radius of %g mm; finish it with a bull nose cutter." % (f["id"], round(f["floor_radius"], 3)))
        except CamError as err:
            notes.append("%s: %s" % (f["id"], err))
    if slow:
        notes.append("Give a spindle speed and feed for %s; no cutting data is known for %s." % (", ".join("T%d" % n for n in sorted(slow)), "it" if len(slow) == 1 else "them"))
    return {"ops": ops, "tools": made, "notes": notes}
