"""Elements of a building that stand in each other: twice the same wall or column, openings over openings, rooms and floors that share ground."""

import math

import pyclipper

from app.building import model as M
from app.building import phases, walls

NEAR = 1.0
SHARE = 0.05
MOST = 500
SAID = {"wall": "stands in another wall", "column": "stands in another column", "beam": "lies in another beam", "object": "stands in another object", "opening": "overlaps another opening in its wall", "space": "overlaps another room", "slab": "lies in another floor"}


def _ints(ring) -> list:
    return [(int(round(p[0] * 10)), int(round(p[1] * 10))) for p in ring]


def _common(a: list, b: list) -> float:
    """The ground two rings share, in mm2."""
    pc = pyclipper.Pyclipper()
    try:
        pc.AddPath(a, pyclipper.PT_SUBJECT, True)
        pc.AddPath(b, pyclipper.PT_CLIP, True)
        got = pc.Execute(pyclipper.CT_INTERSECTION, pyclipper.PFT_NONZERO, pyclipper.PFT_NONZERO)
    except pyclipper.ClipperException:
        return 0.0
    return sum(abs(pyclipper.Area(r)) for r in got) / 100.0


def _band(e: dict) -> list:
    pc = pyclipper.PyclipperOffset()
    pc.AddPath(_ints(walls.axis(e)), pyclipper.JT_MITER, pyclipper.ET_OPENBUTT)
    got = pc.Execute(5.0 * float(e["thickness"]))
    return max(got, key=lambda r: abs(pyclipper.Area(r))) if got else []


def _box(ring) -> tuple:
    xs, ys = [p[0] for p in ring], [p[1] for p in ring]
    return min(xs), min(ys), max(xs), max(ys)


def _apart(a: tuple, b: tuple) -> bool:
    return a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1]


def _size(e: dict) -> float:
    pr = e.get("profile") or {}
    known = [float(pr[k]) for k in ("w", "d", "h", "b") if isinstance(pr.get(k), (int, float)) and pr[k] > 0]
    return min(known) if known else 100.0


def _heights(h: dict, e: dict) -> tuple:
    low = M.base_z(h, e)
    return low, low + M.tall(h, e)


def _level(a: tuple, b: tuple) -> bool:
    return min(a[1], b[1]) - max(a[0], b[0]) > NEAR


def _meet(h: dict, a: dict, b: dict) -> bool:
    """Whether both stand at the same time in some phase."""
    (c, d), (oc, od) = phases.span(h, a), phases.span(h, b)
    return max(c, oc) < min(math.inf if d is None else d, math.inf if od is None else od)


def _pairs(h: dict, rows: list, hit) -> list:
    out = []
    for i, a in enumerate(rows):
        for b in rows[i + 1:]:
            if hit(a, b) and _meet(h, a[0], b[0]):
                out.append((a[0], b[0]))
    return out


def _shared(rows: list):
    """Rings that share more than a sliver of the smaller one."""
    return lambda a, b: a[3] == b[3] and not _apart(a[2], b[2]) and _common(a[1], b[1]) > SHARE * min(abs(pyclipper.Area(a[1])), abs(pyclipper.Area(b[1]))) / 100.0


def _found(h: dict) -> list:
    by = {}
    for e in h["elements"].values():
        if M.visible(h, e):
            by.setdefault(e["kind"], []).append(e)
    out = []

    bands = [(e, r, _box(r), _heights(h, e)) for e in by.get("wall", ()) if (r := _band(e))]
    out += _pairs(h, bands, lambda a, b: not _apart(a[2], b[2]) and _level(a[3], b[3]) and _common(a[1], b[1]) > 3.0 * max(a[0]["thickness"], b[0]["thickness"]) ** 2)

    posts = [(e, e["at"], _size(e), _heights(h, e)) for e in by.get("column", ())]
    out += _pairs(h, posts, lambda a, b: math.dist(a[1][:2], b[1][:2]) < 0.5 * min(a[2], b[2]) and _level(a[3], b[3]))

    def ends(e):
        z = M.storey(h, e["storey"])["elevation"]
        return sorted([(*e["start"][:2], z + e["z"]), (*e["end"][:2], z + e["z2"])])

    out += _pairs(h, [(e, ends(e)) for e in by.get("beam", ())], lambda a, b: all(math.dist(p, q) < NEAR for p, q in zip(a[1], b[1])))

    things = [(e, e["at"], M.base_z(h, e), (e.get("object"), e.get("type"), e.get("name"))) for e in by.get("object", ()) if e.get("at")]
    out += _pairs(h, things, lambda a, b: a[3] == b[3] and abs(a[2] - b[2]) < NEAR and math.dist(a[1][:2], b[1][:2]) < NEAR)

    held = {}
    for kind in ("door", "window", "opening"):
        for e in by.get(kind, ()):
            if e.get("host") and e.get("width") and e.get("height") and isinstance(e.get("at"), (int, float)):
                held.setdefault(e["host"], []).append((e, e["at"] - e["width"] / 2, e["at"] + e["width"] / 2, float(e.get("sill") or 0.0)))
    for rows in held.values():
        out += _pairs(h, rows, lambda a, b: min(a[2], b[2]) - max(a[1], b[1]) > NEAR and min(a[3] + a[0]["height"], b[3] + b[0]["height"]) - max(a[3], b[3]) > NEAR)

    for kind in ("space", "slab"):
        rows = [(e, _ints(e["outline"]), _box(_ints(e["outline"])), (e["storey"], round(M.base_z(h, e)))) for e in by.get(kind, ()) if e.get("outline")]
        out += _pairs(h, rows, _shared(rows))
    return out


def problems(h: dict) -> list:
    """What the building check says about them: one line for the later element of each pair, with the one it is in."""
    out = []
    for a, b in _found(h)[:MOST]:
        kind = b["kind"] if b["kind"] in SAID else "opening"
        out.append({"id": b["id"], "problem": SAID[kind], "other": a["id"], "overlap": True})
    return out
