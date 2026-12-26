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


def _shared(a: list, b: list) -> float:
    pc = pyclipper.Pyclipper()
    try:
        pc.AddPath([(int(round(x)), int(round(y))) for x, y in a], pyclipper.PT_SUBJECT, True)
        pc.AddPath([(int(round(x)), int(round(y))) for x, y in b], pyclipper.PT_CLIP, True)
    except pyclipper.ClipperException:
        return 0.0
    return sum(abs(pyclipper.Area(p)) for p in pc.Execute(pyclipper.CT_INTERSECTION, pyclipper.PFT_NONZERO, pyclipper.PFT_NONZERO))


def _matched(here: list, found: list) -> dict:
    """Which enclosed shape each room has now: the one around its middle, else the free one it overlaps most. One shape is one room."""
    out, taken = {}, set()
    for e in here:
        if any(_inside(e["follow"], q) for q in e.get("holes") or []):
            e["follow"] = seed(e["outline"], e["holes"])
    for e in sorted(here, key=lambda x: (bool(x.get("loose")), -abs(M.area(x["outline"])))):
        k = next((i for i, r in enumerate(found) if _inside(e["follow"], r["outline"]) and not any(_inside(e["follow"], q) for q in r.get("holes") or [])), None)
        if k is not None and k not in taken:
            out[e["id"]] = found[k]
            taken.add(k)
    for e in here:
        if e["id"] in out or e.get("loose") or any(_inside(e["follow"], r["outline"]) for r in found):
            continue
        best = max(((_shared(e["outline"], r["outline"]), i) for i, r in enumerate(found) if i not in taken), default=(0.0, -1))
        if best[0] > 0.1 * abs(M.area(e["outline"])):
            out[e["id"]] = found[best[1]]
            taken.add(best[1])
    return out


def follow(old: dict, h: dict) -> list:
    storeys = {e["storey"] for e in h["elements"].values() if e["kind"] == "space" and e.get("follow")}
    moved = []
    for s in storeys:
        if old and _line(old, s) == _line(h, s):
            continue
        times: dict = {}
        for x in h["elements"].values():
            if x["kind"] == "space" and x["storey"] == s and x.get("follow"):
                times.setdefault(phases.span(h, x)[0], []).append(x)
        rows = []
        for here in times.values():
            found = detect(h, s, here[0])
            got = _matched(here, found)
            rows += [(e, got.get(e["id"]), found) for e in here]
        for e, hit, found in rows:
            if hit is None:
                if not e.get("loose"):
                    twin = any(_inside(e["follow"], r["outline"]) for r in found)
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


def make_spaces(h: dict, storey: str, prefix: str = "", at=None, name: str = "") -> list:
    st = M.storey(h, storey)
    existing = [e for e in h["elements"].values() if e["kind"] == "space" and e["storey"] == storey and phases.together(h, {"status": "new"}, e)]
    made = []
    taken = {e.get("number") for e in existing}
    n = 0
    for r in detect(h, storey):
        c = seed(r["outline"], r.get("holes"))
        if at is not None and not _inside(at, r["outline"]):
            continue
        if any(_inside(c, e["outline"]) for e in existing):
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
