"""What a printer will find hard about the parts on a plate: overhangs that need support, thin walls, room on the bed."""

import math
import struct

import numpy as np
from scipy.spatial import cKDTree

from app.additive import arrange, orient, placement, slicing
from app.additive import regions as rg
from app.additive.jobs import QUIET, AdditiveError
from app.meshes import closed

FINE, ON_BED, NEEDS_SUPPORT, THIN = 0, 1, 2, 3
NAMES = ("fine", "on_bed", "needs_support", "thin")
MAGIC = b"FPV1"
VIEW_TRIANGLES = 240_000
RAYS = 60_000
BED_GAP = 0.05
START = 1e-4


def finer(v: np.ndarray, t: np.ndarray, longest: float, cap: int) -> np.ndarray:
    """The triangles as corners, cut in halves until no side is longer than wanted. Areas and planes stay as they are."""
    tri = v[t].astype(np.float64)
    while len(tri) < cap:
        side = np.linalg.norm(tri - np.roll(tri, -1, axis=1), axis=2)
        k = side.argmax(axis=1)
        long = np.flatnonzero(side[np.arange(len(tri)), k] > longest)
        if not len(long):
            break
        if len(tri) + len(long) > cap:
            long = long[np.argsort(-side[long, k[long]])[: cap - len(tri)]]
        a = tri[long, k[long]]
        b = tri[long, (k[long] + 1) % 3]
        c = tri[long, (k[long] + 2) % 3]
        mid = (a + b) / 2.0
        tri[long] = np.stack([a, mid, c], axis=1)
        tri = np.concatenate([tri, np.stack([mid, b, c], axis=1)])
    return tri


def facing(tri: np.ndarray) -> tuple:
    cross = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    twice = np.linalg.norm(cross, axis=1)
    return cross / np.maximum(twice, 1e-30)[:, None], twice / 2.0


def thickness(v: np.ndarray, t: np.ndarray, tri: np.ndarray, n: np.ndarray, area: np.ndarray, reach: float, act=QUIET):
    """Straight through the material behind each triangle, as far as reach. None when the mesh is not closed."""
    solid = closed.solid(v, t)
    if solid is None or solid.volume() <= 0:
        return None, None
    ask = np.flatnonzero(area > 1e-9)
    if len(ask) > RAYS:
        ask = np.random.default_rng(12).choice(ask, RAYS, replace=False)
    out = np.full(len(tri), np.inf)
    mid = tri.mean(axis=1)
    for at, k in enumerate(ask.tolist()):
        if at % 4000 == 0:
            act.check()
        d = -n[k]
        for hit in solid.ray_cast((mid[k] + d * START).tolist(), (mid[k] + d * reach).tolist()):
            if float(np.dot(hit.normal, d)) > 0.5:
                out[k] = START + float(hit.distance) * (reach - START) if hit.distance <= 1.0 + 1e-9 else float(hit.distance)
                break
    left = np.setdiff1d(np.flatnonzero(area > 1e-9), ask)
    if len(left):
        # The rest take the wall of the nearest measured neighbour that faces the same way.
        reachy = float(np.linalg.norm(np.ptp(v, axis=0))) * 0.05
        near = cKDTree(np.hstack([mid[ask], n[ask] * reachy])).query(np.hstack([mid[left], n[left] * reachy]), workers=-1)[1]
        out[left] = out[ask[near]]
    return out, ask


def room(v: np.ndarray, turn, bed) -> tuple:
    """Whether the part fits the bed in some turn about the vertical, and its smallest rectangle there."""
    pts = placement.footprint(v, turn)
    h = placement.hull(pts)
    best = None
    for deg in range(0, 180, 1):
        a = math.radians(deg)
        x = h[:, 0] * math.cos(a) - h[:, 1] * math.sin(a)
        y = h[:, 0] * math.sin(a) + h[:, 1] * math.cos(a)
        w, d = float(np.ptp(x)), float(np.ptp(y))
        over = max(w - (bed[0] - 2 * arrange.MARGIN), d - (bed[1] - 2 * arrange.MARGIN))
        if best is None or over < best[0] - 1e-9:
            best = (over, w, d)
    return best[0] <= 1e-6, best[1], best[2]


def study(body, item: dict, s: dict, bed, wall: float, act=QUIET, view: bool = False) -> dict:
    v, _m = placement.transform(body.v, item)
    nv, nt = slicing.weld(v, body.t)
    if not len(nt):
        raise AdditiveError("%s has no triangles." % body.name)
    lo, hi = nv.min(axis=0), nv.max(axis=0)
    size = hi - lo
    tri = finer(nv, nt, max(float(np.linalg.norm(size)) / 60.0, 1.0), VIEW_TRIANGLES)
    n, area = facing(tri)
    z = tri[:, :, 2]
    kind = np.zeros(len(tri), dtype=np.uint8)
    # A surface exactly at the angle still prints, and rounding must not decide it.
    lean = math.sin(math.radians(float(s["support_angle"]))) + 1e-6
    on_bed = (n[:, 2] < -0.999) & (z.max(axis=1) <= BED_GAP)
    hangs = (n[:, 2] < -lean) & ~on_bed & (z.max(axis=1) > BED_GAP)
    kind[hangs] = NEEDS_SUPPORT
    kind[on_bed] = ON_BED
    thick, asked = thickness(nv, nt, tri, n, area, max(3.0 * wall, 1.0), act)
    thin_area, thinnest = None, None
    if thick is not None:
        low = thick[asked].min() if len(asked) else np.inf
        thinnest = round(float(low), 3) if np.isfinite(low) else None
        thin = thick < wall - 1e-3
        kind[thin] = THIN
        thin_area = round(float(area[thin].sum()), 2)
    terms = orient.evaluate(n, tri.mean(axis=1), area, (float(lo[2]), float(hi[2])), np.eye(3), float(s["support_angle"]), float(s["layer_height"]))
    fits, w, d = room(body.v, item.get("orient"), bed)
    tall = float(size[2]) > float(s["max_height"]) + 1e-6
    inside = bool(lo[0] >= -1e-6 and lo[1] >= -1e-6 and hi[0] <= bed[0] + 1e-6 and hi[1] <= bed[1] + 1e-6)
    out = {"body": body.handle, "name": body.name, "size": [round(float(x), 3) for x in size], "fits": bool(fits and not tall), "on_plate": inside and not tall,
           "smallest_rectangle": [round(w, 3), round(d, 3)],
           "overhang_area_mm2": round(float(area[hangs].sum()), 2), "support_volume_mm3": round(terms["support_volume_mm3"], 1), "bed_contact_mm2": round(float(area[on_bed].sum()), 2),
           "thin_area_mm2": thin_area, "thinnest_mm": thinnest, "closed": thick is not None, "volume_mm3": round(slicing.signed_volume(nv, nt), 2)}
    if view:
        out["tri"], out["kind"] = tri, kind
    return out


def overlaps(parts: list, items: list) -> list:
    shapes = []
    for body, item in zip(parts, items):
        v, _m = placement.transform(body.v, item)
        shapes.append([rg.ints(placement.hull(v[:, :2]))])
    out = []
    for i in range(len(shapes)):
        for j in range(i + 1, len(shapes)):
            if abs(rg.area(rg.inter(shapes[i], shapes[j]))) > 0.05:
                out.append([i, j])
    return out


def report(parts: list, items: list, s: dict, bed, wall: float = 0.0, act=QUIET, view: bool = False) -> dict:
    wall = float(wall) or 2.0 * float(s["outer_width"])
    if not 0.05 <= wall <= 50.0:
        raise AdditiveError("The thinnest wall is between 0.05 and 50 mm.")
    rows = []
    for k, (body, item) in enumerate(zip(parts, items)):
        act.step("look", (k + 0.5) / len(items))
        rows.append(study(body, item, s, bed, wall, act, view))
    hit = overlaps(parts, items)
    thin = [r["thin_area_mm2"] for r in rows if r["thin_area_mm2"] is not None]
    return {"wall_mm": round(wall, 3), "angle_deg": s["support_angle"], "items": rows, "overlaps": hit,
            "overhang_area_mm2": round(sum(r["overhang_area_mm2"] for r in rows), 2), "support_volume_mm3": round(sum(r["support_volume_mm3"] for r in rows), 1),
            "thin_area_mm2": round(sum(thin), 2) if thin else None, "fits": all(r["fits"] for r in rows), "on_plate": all(r["on_plate"] for r in rows)}


def pack(rep: dict, bed) -> bytes:
    """The parts as they lie on the plate, one kind per triangle, for the 3D view."""
    tris = [r.pop("tri") for r in rep["items"]]
    kinds = [r.pop("kind") for r in rep["items"]]
    pos = np.concatenate(tris).astype("<f4")
    kind = np.concatenate(kinds).astype("<u1")
    return MAGIC + struct.pack("<Iff", len(pos), float(bed[0]), float(bed[1])) + pos.tobytes() + kind.tobytes()
