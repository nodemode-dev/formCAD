"""Builds a part again from its feature list: extrusions, cuts, revolves, drilled holes and chamfers.

The list and the outlines of the sketches come from the file. Where a sketch lies and how far a feature reaches is found on the
stored solid: a line of an outline leaves a flat face, an arc a cylinder. The rebuilt part takes the place of the solid only when
volume, area and bounds agree; anything not understood leaves the finished solid as it is."""

import math

import numpy as np

from app.interchange.solidworks import sketches

SAME = 1e-4
NEAR = 1e-3
MAX_STEPS = 60
MAX_WORK = 400000
STANDARD = (((1, 0, 0), (0, 1, 0)), ((1, 0, 0), (0, 0, -1)), ((0, 0, -1), (0, 1, 0)))
TURNS = tuple((sx, sy, swap) for swap in (False, True) for sx in (1, -1) for sy in (1, -1))


class Stop(Exception):
    """Why the part stays a finished solid."""


class Walls:
    """The flat and round faces of the stored solid, with the points of their edges."""

    def __init__(self, body) -> None:
        self.flat, self.round, self.cones, points = [], [], [], []
        for face in body.faces():
            s, pts = face.surface, []
            for loop in face.loops:
                for edge, _way in loop.edges:
                    for v in (edge.v0, edge.v1):
                        if v is not None:
                            pts.append(v.p)
                    c = edge.curve
                    if c is not None and c.kind == "circle":
                        o, x, z = (np.asarray(c[k], float) for k in "pxz")
                        pts.append(o)
                        if edge.v0 is None or edge.v0 is edge.v1:
                            y = np.cross(z, x)
                            pts += [o + x * c["r"], o - x * c["r"], o + y * c["r"], o - y * c["r"]]
            if not pts:
                continue
            pts = np.asarray(pts, float)
            points.append(pts)
            if s.kind == "plane":
                n = np.asarray(s["z"], float) * (1.0 if face.same else -1.0)
                self.flat.append((np.asarray(s["p"], float), n, pts))
            elif s.kind == "cylinder":
                self.round.append((np.asarray(s["p"], float), np.asarray(s["z"], float), float(s["r"]), pts, bool(face.same)))
            elif s.kind == "cone":
                self.cones.append((np.asarray(s["p"], float), np.asarray(s["z"], float), pts))
        if not points:
            raise Stop("the solid has no plain faces")
        P = np.concatenate(points)
        self.lo, self.hi = P.min(axis=0), P.max(axis=0)
        self.size = float(np.linalg.norm(self.hi - self.lo)) or 1.0


class Frame:
    def __init__(self, x, y, origin=(0.0, 0.0, 0.0)) -> None:
        self.x, self.y = np.asarray(x, float), np.asarray(y, float)
        self.n = np.cross(self.x, self.y)
        self.o = np.asarray(origin, float)

    def at(self, p):
        return self.o + self.x * p[0] + self.y * p[1]


def frames():
    for a, b in STANDARD:
        a, b = np.asarray(a, float), np.asarray(b, float)
        for sx, sy, swap in TURNS:
            yield Frame(b * sx, a * sy) if swap else Frame(a * sx, b * sy)


def _reach(pts, n) -> tuple:
    d = pts @ n
    return round(float(d.min()), 6), round(float(d.max()), 6)


def side_of(curve, frame, walls):
    """The faces an outline curve leaves when it is pulled along the frame's normal: their reach and whether the
    material lies to the left of the curve."""
    n, tol, out = frame.n, SAME * walls.size + 1e-6, []
    if curve["t"] == "line":
        a, b = frame.at(curve["a"]), frame.at(curve["b"])
        way = b - a
        length = float(np.linalg.norm(way))
        way /= length
        left = np.cross(n, way)
        for p, fn, pts in walls.flat:
            if abs(fn @ n) > 1e-7 or abs(fn @ way) > 1e-7 or abs((a - p) @ fn) > tol:
                continue
            along = (pts - a) @ way
            if along.max() < tol or along.min() > length - tol:
                continue
            out.append((_reach(pts, n), bool(fn @ left < 0)))
        return out
    c = frame.at(curve["c"])
    for p, z, r, pts, same in walls.round:
        if abs(abs(z @ n) - 1.0) > 1e-9 or abs(r - curve["r"]) > tol:
            continue
        off = c - p
        if float(np.linalg.norm(off - (off @ z) * z)) > tol:
            continue
        out.append((_reach(pts, n), same))
    return out


def place(outline, walls):
    """The frame on which the outline lies, by the share of its curves that find a face, and those faces."""
    real = [c for c in outline["curves"] if c["real"]]
    if len(real) * (len(walls.flat) + len(walls.round)) > MAX_WORK:
        raise Stop("the part has too many faces")
    best, share = None, 0.0
    for frame in frames():
        found = [side_of(c, frame, walls) for c in real]
        got = sum(1 for f in found if f) / len(real)
        if got > share + 1e-9:
            best, share = (frame, found), got
            if got == 1.0:
                break
    if best is None or share < 0.5:
        raise Stop("a sketch does not lie on the solid")
    return best


def spans(found) -> list:
    """How far the faces of an outline reach along its normal, the most common reach first."""
    votes: dict = {}
    for faces in found:
        for reach, _left in faces:
            votes[reach] = votes.get(reach, 0) + 1
    rows = sorted(votes, key=lambda k: (-votes[k], -(k[1] - k[0])))
    lo, hi = min(k[0] for k in rows), max(k[1] for k in rows)
    return rows + ([(lo, hi)] if (lo, hi) not in votes else [])


def chosen(rows, depth, unit) -> tuple:
    """The reach that fits the depth named in the list; without one, the most common."""
    if depth is not None:
        want, digits = depth
        for u in dict.fromkeys((unit, 25.4, 1.0)):
            fit = [r for r in rows if abs(r[1] - r[0] - want * u) <= 0.51 * 10 ** -digits * u + NEAR]
            if fit:
                return min(fit, key=lambda r: round(abs(r[1] - r[0] - want * u), 3))
    good = [r for r in rows if r[1] - r[0] > NEAR]
    if not good:
        raise Stop("a feature without a depth")
    return good[0]


def named(row, *words) -> bool:
    return any(w in (row["kind"] + " " + row["name"]).lower() for w in words)


def _pairs(listed) -> list:
    """Every feature with the sketches it was made from: those the list names, else the ones made just before it."""
    loose, out = [], []
    by_id = {r["id"]: r for r in listed}
    for r in listed:
        if r["tag"] == "Sketch":
            loose.append(r)
            continue
        own = [by_id[i] for i in r["below"] if i in by_id and by_id[i]["tag"] == "Sketch"]
        if not own:
            own = loose[-2:] if named(r, "hole") else loose[-1:]
        loose = [s for s in loose if s not in own]
        out.append((r, own))
    return out


def plan(box, config: int, body, unit: float) -> tuple:
    """The steps that make the part, in millimetres, and the sketches and features left out because nothing uses them in this
    configuration. Raises Stop with the reason when one of the others is not understood."""
    listed = sketches.rows(box)
    drawn = sketches.read(box, config, listed)
    walls = Walls(body)
    steps: list = []
    pairs = _pairs(listed)
    left = [r["name"] for r in listed if r["tag"] == "Sketch" and not any(r in own for _row, own in pairs)]
    if not pairs or len(pairs) > MAX_STEPS:
        raise Stop("no list of features")
    for row, own in pairs:
        if named(row, "revol"):
            steps.append(revolve(row, _outline(own, drawn), walls))
        elif named(row, "clearance hole", "holewizard", "hole wizard") or row["tag"] == "Hole":
            hole = drill(row, own, walls, unit, steps)
            if hole is None:
                left.append(row["name"])
            else:
                steps.append(hole)
        elif row["kind"] in ("Boss-Extrude", "Extrusion", "Cut-Extrude", "Cut") or row["tag"] in ("Extrusion", "Cut"):
            steps.append(extrude(row, _outline(own, drawn), walls, unit, not steps))
        elif row["kind"] == "Chamfer":
            steps.append(chamfer(row, walls))
        elif row["kind"] == "LPattern":
            steps.append(pattern(row, walls, unit, steps))
        else:
            raise Stop('"%s" is a feature FormCAD does not build from the file yet' % row["name"])
    return steps, left


def _outline(own, drawn):
    if not own:
        raise Stop("a feature without its sketch")
    got = drawn.get(own[-1]["name"])
    if got is None or not any(c["real"] for c in got["curves"]) or len(got["points"]) > 200 + 6 * len(got["curves"]):
        raise Stop('the outline of "%s" was not fully read' % own[-1]["name"])
    return {**got, "name": own[-1]["name"]}


def _inside_left(curves) -> dict:
    """For each closed ring of an outline, whether its inside lies to the left of its curves as drawn."""
    ends: dict = {}
    key = lambda p: (round(p[0], 4), round(p[1], 4))
    for i, c in enumerate(curves):
        if c["t"] != "circle":
            for p in (c["a"], c["b"]):
                ends.setdefault(key(p), []).append(i)
    left, seen, rings = {}, set(), []
    for start, c in enumerate(curves):
        if start in seen:
            continue
        if c["t"] == "circle":
            seen.add(start)
            left[start] = True
            rings.append([start])
            continue
        ring, at, area = [], key(c["a"]), 0.0
        i = start
        while i not in seen:
            seen.add(i)
            d = curves[i]
            forward = key(d["a"]) == at
            p, q = (d["a"], d["b"]) if forward else (d["b"], d["a"])
            area += p[0] * q[1] - q[0] * p[1]
            if d["t"] == "arc":
                turn = _sweep(d)
                area += (1.0 if forward else -1.0) * d["r"] ** 2 * (turn - math.sin(turn))
            ring.append((i, forward))
            at = key(q)
            i = next((j for j in ends[at] if j not in seen), i)
        for i, forward in ring:
            left[i] = (area > 0) == forward
        rings.append([i for i, _f in ring])
    return {"left": left, "rings": rings}


def _sweep(c) -> float:
    a = math.atan2(c["a"][1] - c["c"][1], c["a"][0] - c["c"][0])
    b = math.atan2(c["b"][1] - c["c"][1], c["b"][0] - c["c"][0])
    return (b - a) % (2 * math.pi) or 2 * math.pi


def _adds(outline, found) -> bool:
    """Whether the outline's own inside is material: then the feature added it."""
    real = [c for c in outline["curves"] if c["real"]]
    left = _inside_left(real)["left"]
    votes = 0
    for i, faces in enumerate(found):
        c = real[i]
        for _reach_, material_left in faces:
            inside = material_left if c["t"] == "line" else material_left
            votes += 1 if inside == left[i] else -1
    return votes >= 0


def extrude(row, outline, walls, unit, first) -> dict:
    frame, found = place(outline, walls)
    ends = sorted(float(v) for v in (walls.lo * frame.n, walls.hi * frame.n) for v in [v.sum()])
    lo, hi = chosen(spans(found) + [(ends[0], ends[1])], row["dims"].get("D1") or next(iter(row["dims"].values()), None), unit)
    cut = not first and (named(row, "cut") or (not named(row, "boss", "base") and not _adds(outline, found)))
    whole = cut and not row["dims"]
    if whole:
        lo, hi = ends
    return {"do": "extrude_cut" if cut else "extrude", "label": row["name"], "sketch": outline["name"], "curves": outline["curves"], "frame": Frame(frame.x, frame.y, frame.n * lo),
            "depth": hi - lo, "through": whole}


def drill(row, own, walls, unit, steps) -> dict:
    """The round holes of the size a hole feature names, or None when this configuration has none of them. Its placing sketch
    holds points only, so the solid gives the places."""
    sizes = []
    for s in own:
        for name, (value, digits) in s["dims"].items():
            if name.lower() in ("thru hole dia.", "hole dia.", "tap drill dia."):
                sizes += [(value * u / 2.0, 0.51 * 10 ** -digits * u / 2.0 + NEAR) for u in dict.fromkeys((unit, 25.4, 1.0))]
    if not sizes:
        raise Stop('the size of the hole "%s" is not in the file' % row["name"])
    taken = [(s["frame"].at(c["c"]), s["frame"].n, c["r"]) for s in steps for c in s.get("curves", []) if c["real"] and c["t"] != "line"]
    for want, near in sizes:
        holes = [(p, z, r, _reach(pts, z)) for p, z, r, pts, same in walls.round if not same and abs(r - want) <= near and not _known(p, z, r, taken)]
        if holes:
            break
    if not holes:
        return None
    z = holes[0][1]
    if any(abs(abs(h[1] @ z) - 1.0) > 1e-9 for h in holes):
        raise Stop('the holes of "%s" look different ways' % row["name"])
    x = np.eye(3)[int(np.argmin(np.abs(z)))]
    x = x - (x @ z) * z
    x /= np.linalg.norm(x)
    ends = [h[3] if h[1] @ z > 0 else (-h[3][1], -h[3][0]) for h in holes]
    lo, hi = min(e[0] for e in ends), max(e[1] for e in ends)
    frame = Frame(x, np.cross(z, x), z * lo)
    rings: dict = {}
    for p, _z, r, _e in holes:
        c = (round(float((p - frame.o) @ frame.x), 6), round(float((p - frame.o) @ frame.y), 6))
        rings[c] = {"t": "circle", "c": c, "r": r, "real": True}
    return {"do": "extrude_cut", "label": row["name"], "sketch": own[0]["name"] if own else row["name"], "curves": list(rings.values()), "frame": frame, "depth": hi - lo,
            "through": hi - lo > abs(float((walls.hi - walls.lo) @ np.abs(z))) - NEAR}


def _known(p, z, r, taken) -> bool:
    return any(abs(abs(z @ n) - 1) < 1e-9 and abs(r - r2) < NEAR and np.linalg.norm((p - c) - ((p - c) @ z) * z) < NEAR for c, n, r2 in taken)


def revolve(row, outline, walls) -> dict:
    """The axis is a construction line of the sketch, or one of its own lines, about which its lines leave round faces."""
    real = [c for c in outline["curves"] if c["real"]]
    if any(abs(v[0] - 360.0) > 0.01 for v in row["dims"].values()):
        raise Stop('"%s" does not turn the whole way round' % row["name"])
    lines = [c for c in outline["curves"] if c["t"] == "line" and not c["real"]] + [c for c in real if c["t"] == "line"]
    tol = SAME * walls.size + 1e-6
    if len(lines) * len(real) * (len(walls.flat) + len(walls.round)) > MAX_WORK:
        raise Stop("the part has too many faces")
    best, share = None, 0.0
    for frame in frames():
        for axis in lines:
            a, b = frame.at(axis["a"]), frame.at(axis["b"])
            w = (b - a) / np.linalg.norm(b - a)
            got = n = 0
            for c in real:
                if c["t"] != "line" or c is axis:
                    continue
                p, q = frame.at(c["a"]), frame.at(c["b"])
                way = (q - p) / np.linalg.norm(q - p)
                off = (p - a) - ((p - a) @ w) * w
                rad = float(np.linalg.norm(off))
                if abs(abs(way @ w) - 1.0) < 1e-9:
                    if rad < tol:
                        continue
                    n += 1
                    got += any(abs(r - rad) < tol and abs(abs(z @ w) - 1) < 1e-9 and np.linalg.norm((o - a) - ((o - a) @ w) * w) < tol for o, z, r, _p, _s in walls.round)
                elif abs(way @ w) < 1e-9:
                    n += 1
                    got += any(abs(abs(fn @ w) - 1) < 1e-9 and abs((p - o) @ w) < tol for o, fn, _p in walls.flat)
            if n and got / n > share + 1e-9:
                best, share = (frame, axis), got / n
    if best is None or share < 0.75:
        raise Stop("a sketch does not lie on the solid")
    frame, axis = best
    return {"do": "revolve", "label": row["name"], "sketch": outline["name"], "curves": outline["curves"], "frame": frame, "axis": axis}


def chamfer(row, walls) -> dict:
    """Chamfers of round edges: every cone stands where an edge of a cylinder and a flat face was."""
    at = []
    for p, z, pts in walls.cones:
        d = (pts - p) @ z
        off = (pts - p) - d[:, None] * z
        rad = np.linalg.norm(off, axis=1)
        for o, w, r, _pts, same in walls.round:
            if abs(abs(w @ z) - 1.0) > 1e-9 or np.linalg.norm((o - p) - ((o - p) @ z) * z) > NEAR:
                continue
            touch = np.abs(rad - r) < NEAR
            rest = ~touch & (rad > NEAR)
            if touch.any() and rest.any():
                there, here = float(d[touch][0]), float(d[rest][0])
                leg = abs(there - here)
                if abs(leg - abs(float(rad[rest][0]) - r)) > NEAR:
                    raise Stop("a chamfer that is not at 45 degrees")
                x = np.eye(3)[int(np.argmin(np.abs(z)))]
                x = np.cross(z, x)
                at.append((p + z * here, z, r, leg))
    if not at or max(a[3] for a in at) - min(a[3] for a in at) > NEAR:
        raise Stop("the edges of a chamfer were not found")
    return {"do": "chamfer", "label": row["name"], "edges": at, "distance": at[0][3]}


def pattern(row, walls, unit, steps) -> dict:
    """Copies of the feature before it in one row: the way they go is the one on which the solid has their faces."""
    seed = steps[-1] if steps else None
    whole = [v for v, digits in row["dims"].values() if v == int(v) and v >= 2]
    if seed is None or "curves" not in seed or len(row["dims"]) != 2:
        raise Stop('the pattern "%s" goes more than one way' % row["name"])
    real = [c for c in seed["curves"] if c["real"]]
    best = None
    for count_name, gap_name in (("D1", "D3"), ("D1", "D2")):
        if count_name not in row["dims"] or gap_name not in row["dims"] or row["dims"][count_name][0] not in whole:
            continue
        count, f = int(row["dims"][count_name][0]), seed["frame"]
        if count > 1000:
            raise Stop('the pattern "%s" has too many copies' % row["name"])
        for u in dict.fromkeys((unit, 25.4, 1.0)):
            gap = row["dims"][gap_name][0] * u
            for way in (f.x, -f.x, f.y, -f.y):
                got = 0
                for k in range(1, count):
                    there = Frame(f.x, f.y, f.o + way * gap * k)
                    got += sum(1 for c in real if side_of(c, there, walls))
                share = got / (len(real) * (count - 1))
                if share > 0.6 and (best is None or share > best[0]):
                    best = (share, way, count, gap)
    if best is None:
        raise Stop('the copies of the pattern "%s" were not found on the solid' % row["name"])
    return {"do": "pattern", "label": row["name"], "way": [float(v) for v in best[1]], "count": best[2], "spacing": best[3], "cut": seed["do"] == "extrude_cut"}
