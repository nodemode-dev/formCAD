import math

import pyclipper

from app.building import holding, phases, slant, walls
from app.building import model as M

SCALE = 1000.0
GAP = 2.0
LINE = 0.05


def grow(paths: list, d: float) -> list:
    co = pyclipper.PyclipperOffset(10.0)
    co.AddPaths(paths, pyclipper.JT_MITER, pyclipper.ET_CLOSEDPOLYGON)
    return co.Execute(d * SCALE)


def bounds(h: dict, storey: str, room: dict | None = None) -> list:
    room = room or {"status": "new"}
    found = [w for w in h["elements"].values() if w["storey"] == storey and w["kind"] in ("wall", "curtain", "separator") and M.chosen(h, w) and phases.together(h, room, w)]
    plain = [slant.thick(w) for w in found if w["kind"] == "wall"]
    rings = [r for j in walls.network(plain).values() for r in j["rings"]]
    for c in found:
        if c["kind"] == "separator":
            u = walls._unit(c["start"], c["end"])
            a, b = (c["start"][0] - u[0] * GAP, c["start"][1] - u[1] * GAP), (c["end"][0] + u[0] * GAP, c["end"][1] + u[1] * GAP)
            n = (-u[1] * LINE, u[0] * LINE)
            rings.append([(a[0] - n[0], a[1] - n[1]), (b[0] - n[0], b[1] - n[1]), (b[0] + n[0], b[1] + n[1]), (a[0] + n[0], a[1] + n[1])])
        if c["kind"] == "curtain":
            L = math.dist(c["start"], c["end"])
            u = ((c["end"][0] - c["start"][0]) / L, (c["end"][1] - c["start"][1]) / L)
            a, b, n = c["start"], c["end"], (-u[1] * 75.0, u[0] * 75.0)
            far = 100.0
            a, b = (a[0] - u[0] * far, a[1] - u[1] * far), (b[0] + u[0] * far, b[1] + u[1] * far)
            rings.append([(a[0] - n[0], a[1] - n[1]), (b[0] - n[0], b[1] - n[1]), (b[0] + n[0], b[1] + n[1]), (a[0] + n[0], a[1] + n[1])])
    return rings


def closed(rings: list) -> list:
    """Wall outlines as one shape, gaps of a few millimetres shut."""
    return grow(walls.union([[(int(round(p[0] * SCALE)), int(round(p[1] * SCALE))) for p in r] for r in rings]), GAP)


def detect(h: dict, storey: str, room: dict | None = None) -> list:
    """The shapes that walls and separators enclose on a storey, in the phase of a room or in the present one."""
    rings = bounds(h, storey, room)
    if not rings:
        return []
    out = []
    shut = closed(rings)
    islands = [p for p in shut if pyclipper.Area(p) > 0]
    for p in shut:
        if pyclipper.Area(p) >= 0:
            continue
        inner = [q for q in islands if q is not p and pyclipper.PointInPolygon(q[0], p) == 1]
        around = max(grow([p[::-1]], GAP) or [[]], key=lambda r: abs(pyclipper.Area(r)) if r else 0.0)
        ring = [[x / SCALE, y / SCALE] for x, y in pyclipper.CleanPolygon(around, 1.0 * SCALE)] if around else []
        if len(ring) < 3 or abs(M.area(ring)) < 1e4:
            continue
        rec = {"outline": ring}
        inner = [q for q in inner if not any(q2 is not q and pyclipper.PointInPolygon(q[0], q2) == 1 for q2 in inner)]
        inner = [max(grow([q], -GAP) or [q], key=lambda r: abs(pyclipper.Area(r))) for q in inner]
        holes = [[[x / SCALE, y / SCALE] for x, y in q] for q in inner]
        if holes:
            rec["holes"] = holes
        out.append(rec)
    return out


def seed(ring: list, holes=()) -> list:
    """A point inside a room: its middle, or the middle of its widest part when the middle lies outside or in a hole."""
    holes = holes or []
    cx, cy = (sum(p[i] for p in ring) / len(ring) for i in (0, 1))
    if _inside((cx, cy), ring) and not any(_inside((cx, cy), q) for q in holes):
        return [cx, cy]
    edges = [s for r in (ring, *holes) for s in zip(r, r[1:] + r[:1])]
    ys = sorted({p[1] for p, _ in edges})
    best = None
    for a, b in zip(ys, ys[1:]):
        y = (a + b) / 2.0
        xs = sorted(p[0] + (q[0] - p[0]) * (y - p[1]) / (q[1] - p[1]) for p, q in edges if (p[1] > y) != (q[1] > y))
        for x0, x1 in zip(xs[::2], xs[1::2]):
            score = min(x1 - x0, b - a)
            if best is None or score > best[0]:
                best = (score, [(x0 + x1) / 2.0, y])
    return best[1] if best else [cx, cy]


def _line(h: dict, storey: str) -> bytes:
    from app.building import solids

    keys = ("start", "end", "bulge", "thickness", "layers", "priority", "unjoined", "option", "slant")
    if not h.get("options"):
        return b""
    return solids.pack([(e["id"], [e.get(k) for k in keys], phases.span(h, e)) for e in (h.get("elements") or {}).values() if e.get("storey") == storey and e["kind"] in ("wall", "curtain", "separator")]
                       + [(e["id"], phases.span(h, e)) for e in (h.get("elements") or {}).values() if e.get("storey") == storey and e["kind"] == "space"] + [h.get("options", {}).get("active")])


def _paths(r: dict) -> list:
    return [[(int(round(x)), int(round(y))) for x, y in q] for q in (r["outline"], *(r.get("holes") or []))]


def _shared(a: list, b: list) -> float:
    """The area that two rooms have in common, their holes left out."""
    pc = pyclipper.Pyclipper()
    try:
        pc.AddPaths(a, pyclipper.PT_SUBJECT, True)
        pc.AddPaths(b, pyclipper.PT_CLIP, True)
        got = pc.Execute(pyclipper.CT_INTERSECTION, pyclipper.PFT_EVENODD, pyclipper.PFT_EVENODD)
    except pyclipper.ClipperException:
        return 0.0
    return abs(sum(pyclipper.Area(p) for p in got))


def _within(p, r: dict) -> bool:
    return _inside(p, r["outline"]) and not any(_inside(p, q) for q in r.get("holes") or [])


def _net(r: dict) -> float:
    return abs(M.area(r["outline"])) - sum(abs(M.area(q)) for q in r.get("holes") or [])


def _box(r: dict) -> tuple:
    xs, ys = zip(*r["outline"])
    return min(xs), min(ys), max(xs), max(ys)


def _faces(r: dict, lines: list) -> dict:
    """The sides of walls and separators that a room lies against, and how long it does."""
    from app.building import edges

    b = _box(r)
    near = [w for w in lines if min(w["start"][0], w["end"][0]) - 1e3 < b[2] and max(w["start"][0], w["end"][0]) + 1e3 > b[0] and min(w["start"][1], w["end"][1]) - 1e3 < b[3] and max(w["start"][1], w["end"][1]) + 1e3 > b[1]
            or abs(w.get("bulge") or 0.0) > 1e-9]
    out: dict = {}
    for k, q in enumerate((r["outline"], *(r.get("holes") or []))):
        for p0, p1, t in edges.tie(q if (M.area(q) > 0) == (k == 0) else q[::-1], near, 3.0):
            if t:
                out[(t["w"], t["d"])] = out.get((t["w"], t["d"]), 0.0) + math.dist(p0, p1)
    return out


def _lines(h: dict, storey: str) -> list:
    return [slant.thick(w) for w in (h.get("elements") or {}).values() if w.get("storey") == storey and w["kind"] in ("wall", "curtain", "separator")]


def _matched(here: list, found: list, was: list, now: list) -> dict:
    """Which enclosed shape each room has now. It keeps the area it had and the walls it lay against; both count the same, and where
    two shapes are as good, the one around its middle is taken. One shape is one room."""
    box = _box
    shapes =[(i, r, box(r), _paths(r), _net(r)) for i, r in enumerate(found)]
    pairs = []
    for n, e in enumerate(here):
        b, mine, size = box(e), _paths(e), _net(e)
        for i, r, c, paths, area in shapes:
            if b[0] >= c[2] or c[0] >= b[2] or b[1] >= c[3] or c[1] >= b[3]:
                continue
            share, middle = _shared(mine, paths), _within(e["follow"], r)
            if middle or share > 0.1 * min(size, area):
                pairs.append((n, i, share / (size or 1.0) + (0.02 if middle else 0.0)))
    asked: dict = {}
    for n, i, _score in pairs:
        asked.setdefault(("room", n), []).append(i)
        asked.setdefault(("shape", i), []).append(n)
    old, new, rows = {}, {}, []
    for n, i, score in pairs:
        if len(asked[("room", n)]) > 1 or len(asked[("shape", i)]) > 1:
            if n not in old:
                old[n] = _faces(here[n], was)
            if i not in new:
                new[i] = _faces(found[i], now)
            score += sum(1 for k in old[n] if k in new[i]) / (len(old[n]) or 1)
        rows.append((bool(here[n].get("loose")), -score, n, i))
    out, taken = {}, set()
    for _loose, _score, n, i in sorted(rows):
        if here[n]["id"] not in out and i not in taken:
            out[here[n]["id"]] = found[i]
            taken.add(i)
    for n, e in enumerate(here):
        free = [i for i in range(len(found)) if i not in taken]
        if e["id"] in out or not free:
            continue
        mine = old[n] if n in old else _faces(e, was)
        for i in free:
            new.setdefault(i, None)
            new[i] = _faces(found[i], now) if new[i] is None else new[i]
        best = max(free, key=lambda i: sum(1 for k in mine if k in new[i]))
        if mine and sum(1 for k in mine if k in new[best]) > 0.6 * len(mine):
            out[e["id"]] = found[best]
            taken.add(best)
    return out


def _fit(h: dict, storey: str, old: dict | None = None) -> list:
    """Brings the rooms of a storey to the walls that stand around them now; old is the building in which they were right."""
    moved, rows = [], []
    times: dict = {}
    for x in h["elements"].values():
        if x["kind"] == "space" and x["storey"] == storey and x.get("follow"):
            times.setdefault(phases.span(h, x)[0], []).append(x)
    for here in times.values():
        found = detect(h, storey, here[0])
        got = _matched(here, found, _lines(old or h, storey), _lines(h, storey))
        rows += [(e, got.get(e["id"]), found) for e in here]
    for e, hit, found in rows:
        if hit is None:
            if not e.get("loose"):
                twin = any(_within(e["follow"], r) for r in found)
                holding.say(h, ("%s now shares its walls with another room. Delete one of the two." if twin else "The walls around %s no longer close. Its area stays as it was.") % e["name"])
            e["loose"] = True
            continue
        e.pop("loose", None)
        was = e.pop("holes", None)
        if hit.get("holes"):
            e["holes"] = hit["holes"]
        if hit["outline"] != e["outline"] or (was or []) != (hit.get("holes") or []):
            e["outline"] = hit["outline"]
            e["follow"] = seed(hit["outline"], hit.get("holes"))
            moved.append(e["id"])
    return moved


def follow(old: dict, h: dict) -> list:
    storeys = {e["storey"] for e in h["elements"].values() if e["kind"] == "space" and e.get("follow")}
    return [i for s in storeys if not old or _line(old, s) != _line(h, s) for i in _fit(h, s, old)]


def make_spaces(h: dict, storey: str, prefix: str = "", at=None, name: str = "") -> list:
    st = M.storey(h, storey)
    _fit(h, storey)
    existing = [e for e in h["elements"].values() if e["kind"] == "space" and e["storey"] == storey and phases.together(h, {"status": "new"}, e)]
    made = []
    taken = {e.get("number") for e in existing}
    n = 0
    for r in detect(h, storey):
        c = seed(r["outline"], r.get("holes"))
        if at is not None and not _within(at, r):
            continue
        if any(_within(c, e) for e in existing):
            continue
        n += 1
        while "%s%02d" % (prefix or st["name"].split()[-1][:3], n) in taken:
            n += 1
        number = "%s%02d" % (prefix or st["name"].split()[-1][:3], n)
        made.append(M.add(h, {"kind": "space", "storey": storey, "outline": r["outline"], "holes": r.get("holes"), "name": name or "Room %s" % number, "number": number, "follow": c}))
    if at is not None and not made:
        raise M.BuildingError("No room is enclosed there, or it is placed already.")
    return made


def _inside(p, ring) -> bool:
    x, y = float(p[0]), float(p[1])
    c = False
    for i in range(len(ring)):
        a, b = ring[i], ring[i - 1]
        if (a[1] > y) != (b[1] > y) and x < (b[0] - a[0]) * (y - a[1]) / ((b[1] - a[1]) or 1e-12) + a[0]:
            c = not c
    return c


def measure(h: dict, e: dict) -> dict:
    a = abs(M.area(e["outline"])) - sum(abs(M.area(q)) for q in e.get("holes") or [])
    per = sum(math.dist(e["outline"][i], e["outline"][(i + 1) % len(e["outline"])]) for i in range(len(e["outline"])))
    return {"area_m2": round(a / 1e6, 3), "perimeter_m": round(per / 1000, 3), "volume_m3": round(a * e["height"] / 1e9, 3)}
