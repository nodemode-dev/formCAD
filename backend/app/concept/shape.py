import math

import pyclipper

from app.building import model as M

Q = 10.0


class ConceptError(ValueError):
    pass


def _ccw(ring: list) -> list:
    a = sum(ring[i][0] * ring[(i + 1) % len(ring)][1] - ring[(i + 1) % len(ring)][0] * ring[i][1] for i in range(len(ring)))
    return ring if a > 0 else list(reversed(ring))


def _clean(ring: list) -> list:
    out = []
    for p in ring:
        if not out or math.dist(out[-1], p) > 0.5:
            out.append(p)
    if len(out) > 2 and math.dist(out[0], out[-1]) <= 0.5:
        out.pop()
    keep = []
    n = len(out)
    for i in range(n):
        a, b, c = out[i - 1], out[i], out[(i + 1) % n]
        cross = (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])
        if abs(cross) > 1e-6 * max(1.0, math.dist(a, b) * math.dist(b, c)):
            keep.append(b)
    return [[round(x, 3), round(y, 3)] for x, y in keep]


def _mass(h: dict, mid: str) -> dict:
    m = M.get(h, mid)
    if m["kind"] != "mass":
        raise ConceptError("%s is not a mass." % mid)
    return m


def faces(h: dict, mid: str) -> list:
    m = _mass(h, mid)
    ring = _ccw(m["outline"])
    out = [{"face": "top", "area_m2": round(abs(pyclipper.Area([(x * Q, y * Q) for x, y in ring])) / Q / Q / 1e6, 3)}]
    for i in range(len(ring)):
        a, b = ring[i], ring[(i + 1) % len(ring)]
        out.append({"face": i, "from": a, "to": b, "length": round(math.dist(a, b), 3)})
    return out


def push_pull(h: dict, mid: str, face, distance: float, start: float | None = None, end: float | None = None) -> dict:
    m = _mass(h, mid)
    d = float(distance)
    if face == "top":
        if m["height"] + d < 100.0:
            raise ConceptError("A mass keeps at least 100 mm of height.")
        return M.edit(h, mid, {"height": m["height"] + d})
    ring = _ccw([list(p) for p in m["outline"]])
    i = int(face)
    if not 0 <= i < len(ring):
        raise ConceptError("The mass has side faces 0 to %d." % (len(ring) - 1))
    a, b = ring[i], ring[(i + 1) % len(ring)]
    L = math.dist(a, b)
    ux, uy = (b[0] - a[0]) / L, (b[1] - a[1]) / L
    nx, ny = uy, -ux
    s0 = 0.0 if start is None else max(0.0, float(start))
    s1 = L if end is None else min(L, float(end))
    if s1 - s0 < 1.0:
        raise ConceptError("The pulled part of the face is at least 1 mm wide.")
    if abs(d) < 0.5:
        raise ConceptError("Push or pull by at least 0.5 mm.")
    p0 = (a[0] + ux * s0, a[1] + uy * s0)
    p1 = (a[0] + ux * s1, a[1] + uy * s1)
    rect = [p0, p1, (p1[0] + nx * d, p1[1] + ny * d), (p0[0] + nx * d, p0[1] + ny * d)]
    pc = pyclipper.Pyclipper()
    pc.AddPath([(round(x * Q), round(y * Q)) for x, y in ring], pyclipper.PT_SUBJECT, True)
    pc.AddPath([(round(x * Q), round(y * Q)) for x, y in rect], pyclipper.PT_CLIP, True)
    res = pc.Execute(pyclipper.CT_UNION if d > 0 else pyclipper.CT_DIFFERENCE, pyclipper.PFT_NONZERO, pyclipper.PFT_NONZERO)
    rings = [r for r in res if pyclipper.Orientation(r)]
    if len(rings) != 1 or len(res) != 1:
        raise ConceptError("That push would split the mass or leave a hole; push less or pick another face.")
    out = _clean([[x / Q, y / Q] for x, y in rings[0]])
    if len(out) < 3:
        raise ConceptError("That push would remove the mass.")
    return M.edit(h, mid, {"outline": out})


def make_building(h: dict, mid: str, wall: float = 300.0, slab: float = 250.0, roof: str = "flat") -> dict:
    from app.building import massing

    _mass(h, mid)
    return massing.to_building(h, mid, wall, slab, roof)
