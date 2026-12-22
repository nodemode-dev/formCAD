import json
import math

import numpy as np

from app.part import sections
from app.part.features_direct import compose, free, kcall, refused, rows_of, unit
from app.part.registry import FeatureType, Param, PartError, RefLost, RefSlot, register
from app.solid import work
from app.solid.work import SolidError

MAX_COPIES = 2000
MAX_PATTERN = 500
WAYS = ["points", "curve", "fill", "table"]
GRIDS = ["square", "hex", "circles"]


def renamed(res, roles) -> None:
    made = (res.get("created") or {}).get("faces")
    if isinstance(made, dict):
        for k, role in made.items():
            head, sep, tail = role.partition("#")
            made[k] = roles.get(head, head) + sep + tail


def sequence(step, calls):
    wid, rows, made, res = step.base, None, {}, None
    for method, params, tag in calls:
        ask = dict(params)
        if wid is not None:
            ask["id"] = wid
        try:
            res = refused(kcall(method, ask))
        except (SolidError, PartError):
            if wid is not None and wid != step.base:
                free(wid)
            raise
        free(res.get("tool"))
        got = rows_of(res, wid) if wid is not None else {"faces": {}, "edges": {}}
        if wid is not None and wid != step.base:
            carried = {}
            for i, role in made.items():
                for n, j in enumerate((got["faces"].get(i) or {}).get("to") or []):
                    carried.setdefault(str(j), role if n == 0 else "%s#%d" % (role, n))
            made = carried
            rows = compose(rows, got) if rows is not None else None
            free(wid)
        else:
            rows = got if step.base is not None else None
        for i, role in ((res.get("created") or {}).get("faces") or {}).items():
            made.setdefault(str(i), tag + role)
        wid = res["id"]
    out = dict(res)
    out.pop("tool", None)
    out["created"] = {"faces": made, "edges": {}}
    out["history"] = {"inputs": [dict(rows, id=step.base)]} if step.base is not None else {"inputs": []}
    return out


def ends_of(step, which):
    kind = step.p(which + "_kind") or "none"
    if kind == "none":
        return None
    out = {"kind": kind, "magnitude": float(step.p(which + "_magnitude") or 0.3)}
    if kind == "direction":
        d = step.p(which + "_dir")
        if not d or not any(d):
            raise PartError("Enter the %s direction." % which)
        out["direction"] = [float(c) for c in d]
    return out


def side_roles(skin):
    return {"side:L0:E%d" % i: "side:%s" % r if r else "side:%d" % i for i, r in enumerate(skin.s[0].roles)}


def skin_loft(step, op, profiles, guides, closed):
    if closed and len(profiles) < 3:
        raise PartError("A closed loft needs at least three sections around the loop.")
    if len(profiles) < 2:
        raise PartError("A loft needs at least two sections.")
    skin, rails, marks = sections.build(profiles, guides, None if closed else ends_of(step, "start"), None if closed else ends_of(step, "end"), closed)
    base = {"op": op, "ruled": False, "smoothing": False, "check_compatibility": False}
    roles = side_roles(skin)

    def part(ws):
        return dict(base, sections=[sections.spec(skin, w, rails) for w in ws])

    def run(st):
        if not closed:
            res = refused(kcall("feat_loft", dict(part(marks), **({"id": st.base} if st.base is not None else {}))))
            renamed(res, roles)
            return res
        half = float(len(profiles) // 2)
        first, second = [w for w in marks if w <= half + 1e-9], [w for w in marks if w >= half - 1e-9]
        res = sequence(st, [("feat_loft", part(first), "a/"), ("feat_loft", part(second), "b/")])
        for k, role in res["created"]["faces"].items():
            head, sep, tail = role.partition("#")
            half_tag, _s, name = head.partition("/")
            res["created"]["faces"][k] = roles.get(name, name) + (":2" if half_tag == "b" else "") + sep + tail
        return res

    return {"run": run}


def planar(sig, what):
    if sig.get("k") != 0 or not sig.get("n"):
        raise PartError("%s must be a flat face." % what)
    return np.asarray(sig["c"], dtype=float), np.asarray(unit(sig["n"]), dtype=float)


def edges_between(step, one, two):
    one, two = set(one), set(two)
    return [i for i, faces in enumerate(step.prev.adjacency or []) if len(faces) == 2 and (faces[0] in one and faces[1] in two or faces[1] in one and faces[0] in two)]


def face_fillet_plan(step):
    a, b = step.faces("first"), step.faces("second")
    if set(a) & set(b):
        raise PartError("A face is in both sets; each face belongs to one side only.")
    shared = edges_between(step, a, b)
    if not shared:
        raise PartError("The two sides share no edge, so nothing can be rounded between them. Pick faces that meet, or join them first.")
    r = step.length("radius")
    if not r or r <= 0:
        raise PartError("The radius must be positive.")
    return {"method": "feature_fillet", "params": {"edges": shared, "radius": r, "profile": step.p("profile") or "rational"}}


def face_edges(step, face):
    out = []
    for i, faces in enumerate(step.prev.adjacency or []):
        if face in faces:
            other = next((f for f in faces if f != face), None)
            out.append((i, other, kcall("geometry", {"id": step.base, "edge": i}, work.SHORT)))
    return out


def tangent_circle(rows):
    m = np.array([[n[0], n[1], 1.0] for n, _d in rows])
    if abs(np.linalg.det(m)) < 1e-9:
        raise PartError("The three faces have no circle that touches them all.")
    x, y, r = np.linalg.solve(m, np.array([d for _n, d in rows]))
    if r <= 1e-6:
        raise PartError("The three faces have no circle that touches them all from inside the body.")
    return np.array([x, y]), float(r)


def arc_cut(c, r, na, nm, nb, reach):
    a, m, b = c + r * na, c + r * nm, c + r * nb
    turn = math.atan2(a[1] - c[1], a[0] - c[0]) - math.atan2(b[1] - c[1], b[0] - c[0])
    via = math.atan2(m[1] - c[1], m[0] - c[0]) - math.atan2(b[1] - c[1], b[0] - c[0])
    turn, via = turn % (2 * math.pi), via % (2 * math.pi)
    sweep = turn if via < turn else turn - 2 * math.pi
    pts = [a, a + reach * na, a + reach * na + (r + reach) * nm, b + reach * nb + (r + reach) * nm, b + reach * nb, b]
    segs = [{"t": "line", "a": p.tolist(), "b": q.tolist(), "bulge": 0.0, "role": "out%d" % i} for i, (p, q) in enumerate(zip(pts, pts[1:])) if np.linalg.norm(q - p) > 1e-9]
    segs.append({"t": "arc", "a": b.tolist(), "b": a.tolist(), "bulge": math.tan(sweep / 4.0), "role": "round"})
    return {"regions": [{"outer": {"closed": True, "segs": segs}, "holes": []}], "open": [], "points": [], "axis_lines": {}}


def full_round_plan(step):
    mid = step.face("centre")
    sig = step.signatures("faces").get(str(mid)) or {}
    c0, n = planar(sig, "The middle face")
    sigs = step.signatures("faces")
    around = face_edges(step, mid)
    given = step.faces("sides") if step.refs("sides") else []
    rims = [(i, f, g) for i, f, g in around if f is not None and (sigs.get(str(f)) or {}).get("k") in (0, 1)]
    if given:
        rims = [q for q in rims if q[1] in given]
    circles = [q for q in rims if (sigs[str(q[1])]).get("k") == 1 and q[2].get("kind") == "circle"]
    if len({q[1] for q in circles}) == 2:
        return ring_round(step, c0, n, circles, sigs)
    lines = sorted((q for q in rims if q[2].get("kind") == "line" and sigs[str(q[1])].get("k") == 0), key=lambda q: -math.dist(q[2]["start"], q[2]["end"]))
    for i, one in enumerate(lines):
        d1 = np.asarray(unit(one[2]["direction"]))
        for two in lines[i + 1:]:
            if two[1] != one[1] and abs(abs(float(np.asarray(unit(two[2]["direction"])) @ d1)) - 1.0) < 1e-6:
                return bar_round(step, c0, n, d1, one, two, sigs)
    raise PartError("Pick a flat middle face with two parallel straight sides, or the flat rim between two round faces.")


def bar_round(step, c0, n, t, one, two, sigs):
    x = np.cross(n, t)
    side = []
    for q in (one, two):
        c, m = planar(sigs[str(q[1])], "A side")
        if abs(float(m @ t)) > 1e-6:
            raise PartError("The two sides must run along the middle face without twisting.")
        side.append((np.array([float(m @ x), float(m @ n)]), float(m @ (c - c0))))
    mid = np.array([0.0, 1.0])
    c, r = tangent_circle([side[0], (mid, 0.0), side[1]])
    ends = [float((np.asarray(q[2][k]) - c0) @ t) for q in (one, two) for k in ("start", "end")]
    lo, hi = min(ends), max(ends)
    prof = arc_cut(c, r, side[0][0], mid, side[1][0], 0.25 * r)
    prof["frame"] = {"origin": (c0 + t * lo).tolist(), "normal": np.cross(x, n).tolist(), "xdir": x.tolist()}
    along = float(np.cross(x, n) @ t)
    return {"method": "feat_extrude", "params": {"op": "cut", "profile": prof, "flip": along < 0, "start_offset": 0.0, "end1": {"type": "blind", "depth": hi - lo}, "draft1": 0.0, "draft2": 0.0}}


def ring_round(step, c0, n, circles, sigs):
    centre = np.asarray(circles[0][2]["centre"], dtype=float)
    rows = []
    for _i, f, g in circles[:2]:
        if np.linalg.norm(np.asarray(g["centre"]) - centre) > 1e-6:
            raise PartError("The two round sides do not share an axis.")
        rows.append((float(g["radius"]), f))
    rows.sort()
    inner, outer = rows[0][0], rows[1][0]
    c, r = tangent_circle([(np.array([-1.0, 0.0]), -inner), (np.array([0.0, 1.0]), 0.0), (np.array([1.0, 0.0]), outer)])
    x = np.asarray(unit(np.cross(n, [1.0, 0.0, 0.0] if abs(n[0]) < 0.9 else [0.0, 1.0, 0.0])))
    prof = arc_cut(c, r, np.array([-1.0, 0.0]), np.array([0.0, 1.0]), np.array([1.0, 0.0]), min(0.25 * r, 0.5 * inner))
    prof["frame"] = {"origin": centre.tolist(), "normal": np.cross(x, n).tolist(), "xdir": x.tolist()}
    return {"method": "feat_revolve", "params": {"op": "cut", "profile": prof, "axis": {"origin": centre.tolist(), "dir": n.tolist()}, "flip": False, "angle1": 360.0, "angle2": 0.0, "mid": False}}


def seed_points(step):
    from app.part.features_shapes import world_points

    refs = step.refs("seed")
    rec = None
    from app.part import store

    for ref in refs[:1]:
        rec = store.get(step.d, ref.get("id"))
    sk = ((rec or {}).get("refs") or {}).get("sketch")
    e = step.rb.cache.entries.get(sk.get("id")) if isinstance(sk, dict) else None
    if e is None or e.profile is None:
        return None, None
    prof = e.profile
    pts, normal, _x = world_points(prof)
    if pts:
        return np.asarray(pts[0]), np.asarray(normal)
    o, x, y, n = sections.frame(prof["frame"])
    regions = prof.get("regions") or []
    if not regions:
        return o, n
    uv = np.concatenate([sections.segment_points(s, 33)[:-1] for s in regions[0]["outer"]["segs"]])
    mid = (uv.min(axis=0) + uv.max(axis=0)) / 2.0
    return o + x * mid[0] + y * mid[1], n


def shift(v) -> np.ndarray:
    m = np.eye(4)
    m[:3, 3] = v
    return m


def turned(about, axis, angle) -> np.ndarray:
    a = np.asarray(axis, dtype=float)
    a = a / np.linalg.norm(a)
    k = np.array([[0, -a[2], a[1]], [a[2], 0, -a[0]], [-a[1], a[0], 0]])
    m = np.eye(4)
    m[:3, :3] = np.eye(3) + math.sin(angle) * k + (1 - math.cos(angle)) * (k @ k)
    m[:3, 3] = np.asarray(about) - m[:3, :3] @ np.asarray(about)
    return m


def at_points(step):
    from app.part.features_shapes import world_points

    here, _n = seed_points(step)
    if here is None:
        raise PartError("This feature has no sketch, so it has no place to start from; use a table of offsets instead.")
    pts, _normal, _x = world_points(step.profile("layout"))
    if not pts:
        raise PartError("Put points into the layout sketch, one for each copy.")
    out = [(i + 1, shift(np.asarray(p) - here)) for i, p in enumerate(pts)]
    return [(i, m) for i, m in out if np.linalg.norm(m[:3, 3]) > 1e-6]


def path_line(prof):
    runs = [r["segs"] for r in prof.get("open") or []] or [r["outer"]["segs"] for r in (prof.get("regions") or [])[:1]]
    if len(runs) != 1:
        raise PartError("The layout sketch needs one curve to follow.")
    o, x, y, n = sections.frame(prof["frame"])
    uv = np.concatenate([sections.segment_points(s, 2 if s["t"] == "line" else 241)[:-1] for s in runs[0]] + [sections.segment_points(runs[0][-1], 2 if runs[0][-1]["t"] == "line" else 241)[-1:]])
    return o + uv[:, :1] * x + uv[:, 1:2] * y, n


def along_curve(step):
    line, n = path_line(step.profile("layout"))
    here, _sn = seed_points(step)
    at = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))])
    closed = np.linalg.norm(line[0] - line[-1]) < 1e-6
    count, gap = int(step.p("count") or 2), step.length("spacing")
    if count < 2:
        raise PartError("The pattern needs at least two places.")
    if not gap:
        gap = at[-1] / (count if closed else count - 1)
    if gap * (count - 1) > at[-1] + 1e-6:
        raise PartError("%d places %.4g mm apart need %.4g mm, but the curve is %.4g mm long." % (count, gap, gap * (count - 1), at[-1]))

    def place(s):
        p = np.array([np.interp(s, at, line[:, i]) for i in range(3)])
        h = max(at[-1] * 1e-5, 1e-7)
        a, b = max(s - h, 0.0), min(s + h, at[-1])
        q = np.array([np.interp(b, at, line[:, i]) - np.interp(a, at, line[:, i]) for i in range(3)])
        return p, q / max(np.linalg.norm(q), 1e-15)

    p0, t0 = place(0.0)
    pivot = here if here is not None else p0
    out = []
    for i in range(1, count):
        p, t = place(i * gap)
        m = shift(p - p0)
        if step.p("align"):
            m = m @ turned(pivot, n, math.atan2(float(np.cross(t0, t) @ n), float(t0 @ t)))
        out.append((i, m))
    return out


def inside(poly, pts):
    x, y = pts[:, 0], pts[:, 1]
    c = np.zeros(len(pts), dtype=bool)
    for a, b in zip(poly, np.roll(poly, -1, axis=0)):
        with np.errstate(divide="ignore", invalid="ignore"):
            c ^= ((a[1] > y) != (b[1] > y)) & (x < (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]) + a[0])
    return c


def margin(poly, pts):
    best = np.full(len(pts), np.inf)
    for a, b in zip(poly, np.roll(poly, -1, axis=0)):
        d = b - a
        t = np.clip(((pts - a) @ d) / max(float(d @ d), 1e-300), 0.0, 1.0)
        best = np.minimum(best, np.linalg.norm(pts - a - t[:, None] * d, axis=1))
    return best


def filled(step):
    prof = step.profile("layout")
    if not prof.get("regions"):
        raise PartError("The layout sketch needs a closed outline to fill.")
    here, _n = seed_points(step)
    if here is None:
        raise PartError("This feature has no sketch, so it has no place to start from.")
    o, x, y, _nn = sections.frame(prof["frame"])
    gap = step.length("spacing")
    if not gap or gap <= 0:
        raise PartError("Enter the spacing of the fill.")
    edge = step.length("margin") or 0.0
    start = np.array([float((here - o) @ x), float((here - o) @ y)])
    loops = []
    for region in prof["regions"]:
        loops.append(tuple(np.concatenate([sections.segment_points(s, 2 if s["t"] == "line" else 97)[:-1] for s in lp["segs"]]) for lp in [region["outer"]] + list(region["holes"])))
    allp = np.concatenate([lp[0] for lp in loops])
    lo, hi = allp.min(axis=0), allp.max(axis=0)
    reach = float(np.linalg.norm(hi - lo)) + float(np.linalg.norm(start - (lo + hi) / 2.0))
    k = int(math.ceil(reach / gap)) + 1
    if k > 400:
        raise PartError("That spacing gives too many places; use a larger one.")
    turn = math.radians(float(step.p("turn") or 0.0))
    kind = step.p("grid") or "square"
    if kind == "circles":
        pts = [start]
        for ring in range(1, k + 1):
            m = max(1, int(round(2 * math.pi * ring)))
            a = turn + np.arange(m) * 2 * math.pi / m
            pts += list(start + ring * gap * np.stack([np.cos(a), np.sin(a)], axis=1))
        pts = np.array(pts)
    else:
        i, j = np.meshgrid(np.arange(-k, k + 1), np.arange(-k, k + 1), indexing="ij")
        u = np.array([math.cos(turn), math.sin(turn)])
        ang = turn + math.radians(60.0 if kind == "hex" else 90.0)
        v = np.array([math.cos(ang), math.sin(ang)])
        pts = start + gap * (i.ravel()[:, None] * u + j.ravel()[:, None] * v)
    keep = np.zeros(len(pts), dtype=bool)
    for region in loops:
        ok = inside(region[0], pts) & (margin(region[0], pts) >= edge - 1e-9)
        for hole in region[1:]:
            ok &= ~inside(hole, pts) & (margin(hole, pts) >= edge - 1e-9)
        keep |= ok
    keep &= np.linalg.norm(pts - start, axis=1) > 1e-6
    pts = pts[keep]
    if not len(pts):
        raise PartError("No place of the grid lies inside the outline; use a smaller spacing or margin.")
    out = []
    for p in pts:
        out.append(("%d_%d" % tuple(np.round((p - start) / gap * 1000).astype(int)), shift((p[0] - start[0]) * x + (p[1] - start[1]) * y)))
    return out


def by_table(step):
    rows = step.p("table")
    if isinstance(rows, str):
        try:
            rows = json.loads(rows)
        except ValueError:
            raise PartError("The table is a list of rows: x, y, z and an optional angle.")
    if not rows:
        raise PartError("Enter the table: one row of x, y, z and an optional angle for each copy.")
    here, n = seed_points(step)
    from app.param import store as S

    scope = S.Scope(step.d)
    out = []
    for i, row in enumerate(rows):
        try:
            v = [scope.evaluate_text(c) if isinstance(c, str) and c.strip() else float(c or 0.0) for c in (list(row) + [0.0] * 4)[:4]]
        except (TypeError, ValueError) as err:
            raise PartError("Row %d of the table: %s" % (i + 1, err))
        m = shift(np.array(v[:3]) * step.mm)
        if v[3]:
            if here is None:
                raise PartError("Row %d turns the copy, but this feature has no sketch to turn about." % (i + 1))
            m = m @ turned(here, n, math.radians(v[3]))
        out.append((i + 1, m))
    return out


PLACES = {"points": at_points, "curve": along_curve, "fill": filled, "table": by_table}


def far_apart(boxes) -> bool:
    b = np.asarray(boxes)
    for i in range(len(b) - 1):
        o = b[i + 1:]
        if np.any(np.all((b[i, :3] <= o[:, 3:] + 1e-3) & (o[:, :3] <= b[i, 3:] + 1e-3), axis=1)):
            return False
    return True


def pattern_plan(step):
    way = step.p("way") or "points"
    places = PLACES[way](step)
    skip = {str(s) for s in step.p("skip") or []}
    places = [(name, m) for name, m in places if str(name) not in skip]
    if not places:
        raise PartError("The pattern has no copies.")
    if len(places) > MAX_PATTERN:
        raise PartError("The pattern would make %d copies; %d is the most." % (len(places), MAX_PATTERN))
    seed = step.seed("seed")
    op = step.p("op") or "auto"
    if op == "auto":
        from app.part import store

        rec = store.get(step.d, step.refs("seed")[0].get("id")) or {}
        op = "cut" if rec.get("type", "").endswith("_cut") or rec.get("type") == "hole" else "fuse"
    return {"run": lambda st: put_copies(st, seed, places, op)}


def put_copies(step, seed, places, op):
    made, joined = [], {}
    count = kcall("feat_topology", {"id": seed}, work.SHORT)
    try:
        for name, m in places:
            wid = kcall("transform", {"id": seed, "matrix": [float(v) for v in m[:3].reshape(-1)]}, work.SHORT)["id"]
            made.append(wid)
            head = "%s:i%s." % (step.feat["id"], name)
            joined[wid] = ([head + "f%d" % i for i in range(count["faces"])], [head + "e%d" % i for i in range(count["edges"])])
        res = kcall("combine", {"op": "subtract" if op == "cut" else "add", "bodies": [step.base] + made, "analyze": False})
    finally:
        free(*made)
    before = kcall("body_props", {"id": step.base, "eps": 1e-6}, work.SHORT).get("volume") or 0.0
    after = kcall("body_props", {"id": res["id"], "eps": 1e-6}, work.SHORT).get("volume") or 0.0
    if abs(after - before) <= 1e-9 * max(before, 1.0):
        free(res["id"])
        raise PartError("No copy %s; check where the copies land." % ("removes material" if op == "cut" else "adds material"))
    step.joined = joined
    return res


def wrap_plan(step):
    face = step.face("face")
    sig = step.signatures("faces").get(str(face)) or {}
    if sig.get("k") != 1 or not sig.get("r"):
        raise PartError("Wrap works on a cylindrical face.")
    prof = step.profile("sketch")
    if not prof.get("regions"):
        raise PartError("The sketch has no closed outline or text to wrap.")
    depth = step.length("depth")
    if not depth or depth <= 0:
        raise PartError("The depth must be positive.")
    return {"run": lambda st: wrapped(st, sig, prof, depth, st.p("way") or "raise")}


def wrapped(step, sig, prof, depth, way):
    r = float(sig["r"])
    o, x, y, n = sections.frame(prof["frame"])
    axis = np.asarray(unit(sig["n"]))
    c = np.asarray(sig["c"], dtype=float)
    if abs(float(n @ axis)) > 1e-6:
        raise PartError("The sketch plane must run along the axis of the cylinder.")
    if way == "cut" and depth >= r - 1e-6:
        raise PartError("The cut is as deep as the radius; use a smaller depth.")
    foot = c + axis * float((o - c) @ axis)
    out_dir = n if float((o - foot) @ n) >= 0 else -n
    across = np.cross(axis, out_dir)
    uv = np.concatenate([sections.segment_points(s, 9) for reg in prof["regions"] for s in reg["outer"]["segs"]])
    s = np.array([float((o + x * u + y * v - foot) @ across) for u, v in uv])
    if float(np.ptp(s)) >= 2 * math.pi * r * 0.999:
        raise PartError("The sketch is wider than the way around the cylinder (%.4g mm)." % (2 * math.pi * r))
    over = 0.02 * depth + 0.01
    low, high = (-over, depth) if way == "raise" else (-depth, over)
    flat = foot + out_dir * r
    frame = {"origin": (o + (flat - o) @ out_dir * out_dir + out_dir * low).tolist(), "xdir": x.tolist(), "normal": n.tolist()}
    flip = float(n @ out_dir) < 0
    made = []
    try:
        slab = kcall("feat_extrude", {"op": "add", "profile": dict(prof, frame=frame), "flip": flip, "start_offset": 0.0, "end1": {"type": "blind", "depth": high - low}, "draft1": 0.0, "draft2": 0.0})
        made.append(slab["id"])
        half = max(float(np.max(np.abs(s))), 1e-3) * 1.01
        a, b = foot + out_dir * r - across * half, foot + out_dir * r + across * half
        turn = half / r
        bent = kcall("deform_bend", {"id": slab["id"], "start": a.tolist(), "end": b.tolist(), "angle": 2 * turn, "direction": (-out_dir).tolist(), "limit": False, "tol": 1e-3, "angtol": 0.01})
        made.append(bent["id"])
        centre = a - out_dir * r
        home = shift(foot - centre) @ turned(centre, axis, -turn)
        placed = kcall("transform", {"id": bent["id"], "matrix": [float(v) for v in home[:3].reshape(-1)]}, work.SHORT)
        made.append(placed["id"])
        res = kcall("combine", {"op": "add" if way == "raise" else "subtract", "bodies": [step.base, placed["id"]], "analyze": False, "unify": False})
        got = kcall("feat_topology", {"id": placed["id"]}, work.SHORT)
        head = "%s:w." % step.feat["id"]
        step.joined = {placed["id"]: ([head + "f%d" % i for i in range(got["faces"])], [head + "e%d" % i for i in range(got["edges"])])}
        return res
    except SolidError as err:
        raise PartError("The sketch could not be wrapped: %s" % err)
    finally:
        free(*[m for m in made if m])


register(FeatureType("face_fillet", "Face fillet", group="dressup", plan=face_fillet_plan, params=[
    Param("radius", "length", 1.0, min=0.0, label="Radius"),
    Param("profile", "enum", "rational", choices=["rational", "quasi_angular", "polynomial"], label="Profile"),
], refs=[RefSlot("first", "face", multi=True, label="Faces on one side"), RefSlot("second", "face", multi=True, label="Faces on the other side")], roles=("~",)))

register(FeatureType("full_round", "Full round", group="dressup", plan=full_round_plan, params=[], refs=[RefSlot("centre", "face", label="Middle face"), RefSlot("sides", "face", multi=True, required=False, label="Sides")], roles=("side:*",)))

register(FeatureType("pattern_on", "Pattern on sketch, curve, area or table", group="dressup", plan=pattern_plan, params=[
    Param("way", "enum", "points", choices=WAYS, label="Places from"),
    Param("op", "enum", "auto", choices=["auto", "fuse", "cut"], label="Operation"),
    Param("count", "int", 4, min=2, max=MAX_PATTERN, label="Count along the curve"),
    Param("spacing", "length", None, min=0.0, label="Spacing"),
    Param("align", "bool", True, label="Turn with the curve"),
    Param("grid", "enum", "square", choices=GRIDS, label="Fill grid"),
    Param("margin", "length", 0.0, min=0.0, label="Fill margin"),
    Param("turn", "angle", 0.0, min=-360.0, max=360.0, label="Fill angle"),
    Param("table", "json", None, label="Table of x, y, z, angle"),
    Param("skip", "json", None, label="Skipped copies"),
], refs=[RefSlot("seed", "feature", label="Feature to repeat"), RefSlot("layout", "sketch", required=False, label="Layout sketch")], roles=("i*",)))

register(FeatureType("wrap", "Wrap", group="shape features", plan=wrap_plan, params=[
    Param("way", "enum", "raise", choices=["raise", "cut"], label="Raise or cut"),
    Param("depth", "length", 0.5, min=0.0, label="Depth"),
], refs=[RefSlot("sketch", "sketch", label="Sketch or text"), RefSlot("face", "face", label="Cylindrical face")], roles=("w.*",)))

__all__ = ["RefLost", "skin_loft"]
