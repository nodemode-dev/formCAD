"""The stock that no hole or pocket takes away: on top of the part, on faces around bosses, and outside its outline."""
import math

import numpy as np

from app.cam import geom, model
from app.cam.standing import disc, swept

TOP, AROUND, OUTSIDE = "top", "around", "outside"
LEVELS = 40
GROWN = 0.002
GRID = 110


def shadow(tris, z) -> list:
    """What stands above a height, seen from above."""
    n = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    rings = []
    for t in tris[(n[:, 2] > 1e-9) & (tris[:, :, 2].max(axis=1) > z)].tolist():
        ring = []
        for (ax, ay, az), (bx, by, bz) in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
            if az >= z:
                ring.append((ax, ay))
            if (az >= z) != (bz >= z):
                k = (z - az) / (bz - az)
                ring.append((ax + k * (bx - ax), ay + k * (by - ay)))
        if len(ring) >= 3 and geom.area(ring) > 1e-9:
            rings.append(ring)
    return geom.offset(geom.boolean("union", rings, [], geom.pyclipper.PFT_NONZERO), GROWN) if rings else []


def flat_faces(tris) -> dict:
    """The flat faces that look up, by height."""
    n = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    size = np.linalg.norm(n, axis=1)
    up = tris[(size > 1e-9) & (n[:, 2] > (1.0 - 1e-7) * size)]
    held: dict = {}
    for t in up.tolist():
        held.setdefault(round(t[0][2], 4), []).append([(p[0], p[1]) for p in t])
    return held


def pieces(rings) -> list:
    """The separate areas of a region, each as its outline and its own holes."""
    outers = sorted((r for r in rings if geom.is_ccw(r)), key=geom.area)
    out = [[r] for r in outers]
    for hole in (r for r in rings if not geom.is_ccw(r)):
        for k, r in enumerate(outers):
            if geom.area(r) > geom.area(hole) and geom.inside(hole[0], [r]):
                out[k].append(hole)
                break
    return out


def total(rings) -> float:
    return sum(geom.area(r) * (1.0 if geom.is_ccw(r) else -1.0) for r in rings)


def room(ledge, solid, block, grow, slack) -> list:
    """Where a cutter may run to clear a face: over it and out past the stock, clear of what stands."""
    free = geom.difference(geom.offset(block, grow), geom.offset(solid, slack))
    return [r for part in pieces(free) if geom.intersection(part, ledge) for r in part]


class Outer:
    def __init__(self, doc, setup, holes, pockets):
        self.tris = model.setup_triangles(doc, setup)
        clamps = model.fixture_triangles(doc, setup)
        self.clamps = clamps
        self.all = self.tris if clamps is None else np.concatenate([self.tris, clamps])
        self.block = model.stock_polygon(doc, setup)
        self.stock_top = float(model.stock_box(doc, setup)["max"][2])
        self.top = float(self.tris[:, :, 2].max())
        self.low = float(self.tris[:, :, 2].min())
        self.slack = 0.02 + min(0.0008 * float(np.linalg.norm(np.ptp(self.tris.reshape(-1, 3), axis=0))), 0.2)
        self.holes, self.pockets = holes, pockets

    def rows(self) -> tuple:
        rows, notes = [], []
        over = self.stock_top - self.top
        if over > 0.01:
            blocked = self.clamps is not None and float(self.clamps[:, :, 2].max()) > self.top
            rows.append({"kind": TOP, "top": self.stock_top, "bottom": self.top, "extra": blocked,
                         "note": "%.4g mm of stock lies on top of the part. " % over + ("A clamp stands higher than the part, so face it off by hand or in another setup." if blocked else "A facing operation takes it off.")})
        levels = {z: t for z, t in flat_faces(self.tris).items() if z < self.top - 0.01 and self.stock_top - z > 0.01}
        if len(levels) > LEVELS:
            notes.append("The part has more than %d flat levels; stock on the smaller ones is not named." % LEVELS)
            levels = dict(sorted(levels.items(), key=lambda kv: -sum(geom.area(r) for r in kv[1]))[:LEVELS])
        for z, faces in sorted(levels.items(), reverse=True):
            solid = shadow(self.all, z + 0.02)
            left = geom.difference(geom.boolean("union", faces, [], geom.pyclipper.PFT_NONZERO), geom.offset(solid, 0.01))
            left = geom.difference(left, geom.offset(self.taken(z), 0.1)) if self.taken(z) else left
            left = geom.offset(geom.offset(left, -0.25), 0.25)
            for ledge in pieces(left):
                rows.append({"kind": AROUND, "top": self.top, "bottom": z, "extra": False, "outline": ledge,
                             "note": "%.4g mm of stock stands on the open face at Z%.4g, around what rises from it. A pocket operation that runs out past the edge takes it off." % (self.stock_top - z, z)})
        body = [r for r in shadow(self.tris, self.low - 1.0) if geom.is_ccw(r)]
        beyond = geom.offset(geom.difference(self.block, geom.offset(body, 0.05)), -0.02)
        if beyond:
            wide = GROWN + max(min(gap(r, q) for r in body) for ring in self.block for q in ring)
            rows.append({"kind": OUTSIDE, "top": self.top, "bottom": self.low, "extra": True, "outline": body, "width": round(wide, 3),
                         "note": "Up to %.4g mm of stock stands outside the outline of the part. Choose this row to cut it away; the clamps must leave the way round the part free." % wide})
        lost = self.not_flat(rows, body)
        if lost:
            notes.append(lost)
        return rows, notes

    def taken(self, z) -> list:
        out = []
        for p in self.pockets:
            if abs(p["bottom"] - z) < 0.01:
                out = geom.union(out, p["outline"])
        for h in self.holes:
            for size, low in [(h["diameter"], h["bottom"])] + [(s["diameter"], s["bottom"]) for s in h["steps"]]:
                if abs(low - z) < 0.01:
                    out = geom.union(out, [disc(h["x"], h["y"], size)])
        return out

    def not_flat(self, rows, body) -> str:
        """A look at the whole part on a grid: what would still stand after everything that is offered."""
        from scipy import ndimage

        from app.cam3d import dropcutter
        from app.cam3d.paths3d import POINT
        from app.cam3d.simulate import ring_mask
        from app.cam3d.surface import Surface

        x0, y0, x1, y1 = geom.bounds(self.block)
        cell = max(x1 - x0, y1 - y0) / GRID
        X, Y = np.meshgrid(np.arange(x0 + cell / 2, x1, cell), np.arange(y0 + cell / 2, y1, cell), indexing="ij")
        part = dropcutter.drop(Surface(self.tris), POINT, np.stack([X, Y], axis=-1).reshape(-1, 2), None).reshape(X.shape)
        left = np.full(X.shape, self.top)
        for rings, low in [(p["outline"], p["bottom"]) for p in self.pockets] + [(r["outline"], r["bottom"]) for r in rows if r["kind"] == AROUND]:
            left = np.where(ring_mask(rings, X, Y), np.minimum(left, low), left)
        for h in self.holes:
            for size, low in [(h["diameter"], h["bottom"])] + [(s["diameter"], s["bottom"]) for s in h["steps"]]:
                left = np.where(np.hypot(X - h["x"], Y - h["y"]) <= size / 2.0, np.minimum(left, low), left)
        over = np.where(ring_mask(body, X, Y) & np.isfinite(part), left - part, 0.0)
        over = np.where(ndimage.binary_erosion(over > max(0.3, 0.004 * (self.top - self.low)), iterations=2), over, 0.0)
        if not over.any():
            return ""
        i = np.unravel_index(int(np.argmax(over)), over.shape)
        return "Up to %.3g mm of material stays on slanted or round faces, or in places these operations do not reach, for example near X%.4g Y%.4g. A 3D roughing and a finishing operation take it off." % (over[i], X[i], Y[i])


def gap(ring, p) -> float:
    a = np.asarray(ring, dtype=float)
    d = np.roll(a, -1, axis=0) - a
    q = np.asarray(p, dtype=float) - a
    t = np.clip((q * d).sum(axis=1) / np.maximum((d * d).sum(axis=1), 1e-18), 0.0, 1.0)
    return float(np.hypot(*(q - d * t[:, None]).T).min())


def clearing(row, solid, block, slack, sizes, share=0.01) -> tuple:
    """The widest cutter that clears a face but for its corners, and the area it may run in: (size, area of what stays)."""
    whole, best = total(row["outline"]), None
    for size in sizes:
        way = room(row["outline"], solid, block, 1.05 * size, slack)
        rest = geom.offset(geom.difference(row["outline"], geom.offset(swept(way, size), 0.05)), -0.1)
        stays = max(total(rest), 0.0)
        if best is None or stays < best[1] - 0.1 * share * whole:
            best = (size, stays)
        if stays <= share * whole:
            break
    return best


def side_passes(width, size) -> int:
    return max(1, int(math.ceil(width / (0.5 * size) - 1e-9)))
