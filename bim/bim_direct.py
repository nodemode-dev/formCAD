"""Reads the plain bodies of a model without a geometry kernel: triangle and polygon sets, faceted solids, round bars, and
extruded outlines with their openings and flat cuts, placed directly or through a type. The kernel takes every element with
anything else in it (other sweeps, curved surfaces, unusual placements or styles), so a doubt here costs time and no shape."""

import math
import time

import numpy as np

import ifcopenshell.util.placement as up
import ifcopenshell.util.unit
from shapely.errors import ShapelyError
from shapely.geometry import MultiPoint, Polygon

import bim_disk
import bim_solids
from bim_solids import Prism, Unfit, arc, through

MAX_CORNERS = 100000
CLIP_CORNERS = 16
MOST_CLIPPED = 60
EAR_CORNERS = 12
MAX_CUTS = 20000
SQUARE = np.array([[0, 1, 2], [0, 2, 3]], np.int64)
UNSTYLED = ("IfcMaterialList", "IfcMaterialProfileSetUsageTapering")
FACETED = ("IfcFacetedBrep", "IfcShellBasedSurfaceModel", "IfcFaceBasedSurfaceModel")
SKINS = ("IfcFacetedBrep", "IfcTriangulatedFaceSet", "IfcPolygonalFaceSet")


class Kernel(Exception):
    """This element is for the geometry kernel."""


def _area2(p) -> float:
    x, y = p[:, 0], p[:, 1]
    return float(x[:-1] @ y[1:] - x[1:] @ y[:-1] + x[-1] * y[0] - x[0] * y[-1])


def _bridge(outer: list, hole: list, xy) -> list:
    start = max(range(len(hole)), key=lambda i: xy[hole[i]][0])
    m = xy[hole[start]]
    best, cut = None, None
    for i in range(len(outer)):
        a, b = xy[outer[i]], xy[outer[(i + 1) % len(outer)]]
        if (a[1] > m[1]) == (b[1] > m[1]) and not (a[1] == m[1] == b[1]):
            continue
        if a[1] == b[1]:
            continue
        x = a[0] + (m[1] - a[1]) * (b[0] - a[0]) / (b[1] - a[1])
        if x >= m[0] - 1e-12 and (best is None or x < best):
            best, cut = x, i
    if cut is None:
        raise Kernel("a hole outside its face")
    a, b = outer[cut], outer[(cut + 1) % len(outer)]
    far = a if xy[a][0] > xy[b][0] else b
    at = cut if far == a else (cut + 1) % len(outer)
    corner = (best, m[1])
    for i, v in enumerate(outer):
        p = xy[v]
        if v != far and p[0] >= m[0] and _inside(p, m, corner, xy[far]):
            if _steep(m, p) < _steep(m, xy[far]):
                far, at = v, i
    ring = hole[start:] + hole[:start] + [hole[start]]
    return outer[:at + 1] + ring + outer[at:]


def _steep(m, p) -> float:
    return abs(p[1] - m[1]) / max(p[0] - m[0], 1e-300)


def _cross(a, b, c) -> float:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _inside(p, a, b, c) -> bool:
    d = (_cross(a, b, p), _cross(b, c, p), _cross(c, a, p))
    return not (min(d) < 0 < max(d))


def polygon(xy, rings: list) -> list:
    """Triangles of a flat polygon with holes: corner numbers, turning as the first ring does."""
    whole = sum(abs(_area2(xy[r])) for r in rings[:1]) - sum(abs(_area2(xy[r])) for r in rings[1:])
    turn = _area2(xy[rings[0]])
    if whole <= 0:
        raise Kernel("a face without area")
    pts = [tuple(p) for p in xy.tolist()]
    outer = list(rings[0]) if turn > 0 else list(rings[0])[::-1]
    holes = [list(r) if _area2(xy[r]) < 0 else list(r)[::-1] for r in rings[1:]]
    for hole in sorted(holes, key=lambda h: -max(pts[i][0] for i in h)):
        outer = _bridge(outer, hole, pts)
    out, left, i, idle = [], outer, 0, 0
    while len(left) > 3:
        n = len(left)
        a, b, c = left[i - 1], left[i], left[(i + 1) % n]
        turned = _cross(pts[a], pts[b], pts[c])
        ear = turned > 0 and not any(v not in (a, b, c) and pts[v] not in (pts[a], pts[b], pts[c]) and _inside(pts[v], pts[a], pts[b], pts[c]) for v in left)
        if ear or (turned == 0 and idle > n):
            if ear:
                out.append((a, b, c))
            left = left[:i] + left[i + 1:]
            i, idle = i % (n - 1), 0
        else:
            i, idle = (i + 1) % n, idle + 1
            if idle > 2 * n + 2:
                raise Kernel("a face that crosses itself")
    out.append(tuple(left))
    tri = np.asarray(out)
    a, b, c = xy[tri[:, 0]], xy[tri[:, 1]], xy[tri[:, 2]]
    made = float(((b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])).sum())
    if abs(made - whole) > 1e-6 * whole:
        raise Kernel("a face that was not filled")
    return out if turn > 0 else [t[::-1] for t in out]


def _flat(P, rings: list) -> list:
    """Triangles of one face in space; its first ring gives the side it looks to."""
    if len(rings) == 1 and len(rings[0]) == 3:
        return [tuple(rings[0])]
    total = sum(len(r) for r in rings)
    if total > MAX_CORNERS or any(len(r) < 3 for r in rings):
        raise Kernel("a face with many corners")
    flat = [i for r in rings for i in r]
    q = P[flat] - P[flat[0]]
    x, y, z = (q[:len(rings[0])].T).tolist()
    nx = ny = nz = 0.0
    for i in range(1, len(x) - 1):
        a, b, c, d, e, f = x[i], y[i], z[i], x[i + 1], y[i + 1], z[i + 1]
        nx += b * f - c * e
        ny += c * d - a * f
        nz += a * e - b * d
    size = math.sqrt(nx * nx + ny * ny + nz * nz)
    if size < 1e-14:
        raise Kernel("a face without area")
    nx, ny, nz = nx / size, ny / size, nz / size
    ux, uy, uz = (ny, -nx, 0.0) if abs(nz) < 0.9 else (0.0, nz, -ny)
    size = math.sqrt(ux * ux + uy * uy + uz * uz)
    ux, uy, uz = ux / size, uy / size, uz / size
    seen = q @ np.array([[ux, ny * uz - nz * uy, nx], [uy, nz * ux - nx * uz, ny], [uz, nx * uy - ny * ux, nz]])
    if float(np.abs(seen[:, 2]).max()) > 1e-3 * max(1e-9, float(np.abs(q).max())):
        raise Kernel("a face that is not flat")
    xy = seen[:, :2]
    at, split = 0, []
    for r in rings:
        split.append(list(range(at, at + len(r))))
        at += len(r)
    small = len(flat) <= CLIP_CORNERS
    try:
        found = (polygon if small else _meshed)(xy, split)
    except Kernel:
        if len(flat) > MOST_CLIPPED:
            raise
        found = (_meshed if small else polygon)(xy, split)
    return [(flat[a], flat[b], flat[c]) for a, b, c in found]


def _filled(P, faces: list):
    """The triangles of many faces. Those with four corners that bulge nowhere are done together."""
    out = [f[0] for f in faces if len(f) == 1 and len(f[0]) == 3]
    quads = [f[0] for f in faces if len(f) == 1 and len(f[0]) == 4]
    many = [np.asarray(out, np.int64).reshape(-1, 3)]
    odd = [f for f in faces if len(f) > 1 or len(f[0]) not in (3, 4)]
    if quads:
        R = np.asarray(quads, np.int64)
        p = P[R]
        side = p[:, [1, 2, 3, 0]] - p
        turn = np.cross(side, side[:, [1, 2, 3, 0]])
        n = np.cross(p[:, 2] - p[:, 0], p[:, 3] - p[:, 1])
        good = (np.einsum("ijk,ik->ij", turn, n) > 0).all(axis=1) & (np.linalg.norm(n, axis=1) > 1e-14)
        many += [R[good][:, [0, 1, 2]], R[good][:, [0, 2, 3]]]
        odd += [[r] for r in R[~good].tolist()]
    rest = [t for f in odd for t in _flat(P, f)]
    return np.concatenate([*many, np.asarray(rest, np.int64).reshape(-1, 3)])


def _meshed(xy, rings: list) -> list:
    """The triangles of a flat face with many corners, on its own corners only."""
    shape = Polygon(xy[rings[0]], [xy[r] for r in rings[1:]])
    if not shape.is_valid:
        raise Kernel("a face that crosses itself")
    number = {c: i for i, c in enumerate(map(tuple, xy.tolist()))}
    try:
        out = [tuple(number[tuple(c)] for c in t) for t in bim_solids.triangles(shape).tolist()]
    except KeyError:
        raise Kernel("a face that was not filled") from None
    return out if _area2(xy[rings[0]]) > 0 else [t[::-1] for t in out]


def _weld(V, T):
    size = max(1e-9, float(np.abs(V).max()) if len(V) else 1.0)
    _, first, inv = np.unique(np.round(V / (size * 1e-9)).astype(np.int64), axis=0, return_index=True, return_inverse=True)
    T = inv.reshape(-1)[T]
    keep = (T[:, 0] != T[:, 1]) & (T[:, 1] != T[:, 2]) & (T[:, 2] != T[:, 0])
    return V[first], T[keep]


def volume(V, T) -> float:
    if not len(T):
        return 0.0
    m = V.mean(axis=0)
    a, b, c = V[T[:, 0]] - m, V[T[:, 1]] - m, V[T[:, 2]] - m
    return float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum()) / 6.0


def outward(V, T):
    """A closed skin with every face to the outside; one that is open or branches keeps the order of the file."""
    n = len(V)
    a = np.concatenate([T[:, 0], T[:, 1], T[:, 2]]).astype(np.int64)
    b = np.concatenate([T[:, 1], T[:, 2], T[:, 0]]).astype(np.int64)
    key, back = a * n + b, b * n + a
    same = np.sort(key)
    if (same[1:] != same[:-1]).all() and np.array_equal(same, np.sort(back)):
        return T if volume(V, T) >= 0 else T[:, ::-1]
    low = np.minimum(key, back)
    order = np.argsort(low, kind="stable")
    rows = low[order]
    if len(rows) % 2 or not (rows[::2] == rows[1::2]).all() or (rows[2::2] == rows[1:-1:2]).any():
        return T
    m = len(T)
    one, two = order[::2], order[1::2]
    agree = key[one] != key[two]
    near: list = [[] for _ in range(m)]
    for i, j, ok in zip((one % m).tolist(), (two % m).tolist(), agree.tolist()):
        near[i].append((j, ok))
        near[j].append((i, ok))
    side = np.zeros(m, np.int8)
    out = T.copy()
    for seed in range(m):
        if side[seed]:
            continue
        side[seed] = 1
        part, k = [seed], 0
        while k < len(part):
            i = part[k]
            k += 1
            for j, ok in near[i]:
                want = side[i] if ok else -side[i]
                if not side[j]:
                    side[j] = want
                    part.append(j)
                elif side[j] != want:
                    return T
        part = np.asarray(part)
        rows = np.where(side[part, None] > 0, T[part], T[part][:, ::-1])
        out[part] = rows if volume(V, rows) >= 0 else rows[:, ::-1]
    return out


class Reader:
    def __init__(self, f) -> None:
        self.f = f
        self.scale = float(ifcopenshell.util.unit.calculate_unit_scale(f)) * 1000.0
        self.items: dict = {}
        self.places: dict = {}
        self.styles: dict = {}
        self.solids: dict = {}
        self.cuts: dict = {}
        self.maps: dict = {}
        self.shapes: dict = {}
        self.materials: dict = {}
        self.angle = float(ifcopenshell.util.unit.calculate_unit_scale(f, "PLANEANGLEUNIT"))
        self.usable = all(self._plain_context(c) for c in f.by_type("IfcGeometricRepresentationContext", include_subtypes=False))

    def _plain_context(self, c) -> bool:
        w = c.WorldCoordinateSystem
        return w is None or (w.is_a().startswith("IfcAxis2Placement") and np.allclose(up.get_axis2placement(w), np.eye(4), atol=1e-12))

    def place(self, p):
        if p is None:
            return np.eye(4)
        key = p.id()
        if key not in self.places:
            if not p.is_a("IfcLocalPlacement") or p.RelativePlacement.is_a() != "IfcAxis2Placement3D":
                raise Kernel("a placement on a grid or an alignment")
            self.places[key] = self.place(p.PlacementRelTo) @ self.axes(p.RelativePlacement)
        return self.places[key]

    @staticmethod
    def axes(a):
        """The matrix of an IfcAxis2Placement3D."""
        M = np.eye(4)
        M[:3, 3] = a.Location.Coordinates
        axis, ref = a.Axis, a.RefDirection
        if axis is None and ref is None:
            return M
        zx, zy, zz = axis.DirectionRatios if axis is not None else (0.0, 0.0, 1.0)
        xx, xy, xz = ref.DirectionRatios if ref is not None else (1.0, 0.0, 0.0)
        size = math.sqrt(zx * zx + zy * zy + zz * zz)
        zx, zy, zz = zx / size, zy / size, zz / size
        d = xx * zx + xy * zy + xz * zz
        xx, xy, xz = xx - d * zx, xy - d * zy, xz - d * zz
        size = math.sqrt(xx * xx + xy * xy + xz * xz)
        if size < 1e-9:
            raise Kernel("a placement without a direction")
        xx, xy, xz = xx / size, xy / size, xz / size
        M[:3, 0] = xx, xy, xz
        M[:3, 1] = zy * xz - zz * xy, zz * xx - zx * xz, zx * xy - zy * xx
        M[:3, 2] = zx, zy, zz
        return M

    def body(self, product):
        shape = product.Representation
        if shape is None or not shape.is_a("IfcProductDefinitionShape"):
            raise Kernel("no shape")
        body = None
        for r in shape.Representations:
            if r.RepresentationIdentifier == "Body":
                body = body or r
            elif r.RepresentationIdentifier not in ("Axis", "FootPrint", "Box", "Annotation", "Plan"):
                raise Kernel("another shape")
        if body is None:
            raise Kernel("no body")
        where = body.ContextOfItems
        if not where.is_a("IfcGeometricRepresentationSubContext"):
            if where.is_a() != "IfcGeometricRepresentationContext" or where.ContextType != "Model" or where.CoordinateSpaceDimension != 3:
                raise Kernel("a body without a context")
        elif where.TargetView != "MODEL_VIEW":
            raise Kernel("a body for another view")
        return body

    def leaves(self, items, depth: int = 0):
        """Every shape item with its placement inside the product."""
        for item in items:
            if item.is_a("IfcMappedItem"):
                if depth > 4 or item.StyledByItem:
                    raise Kernel("a styled or deep mapping")
                key = item.MappingSource.id(), item.MappingTarget.id()
                M = self.maps.get(key)
                if M is None:
                    M = up.get_mappeditem_transformation(item)
                    if M is None or not np.isfinite(M).all():
                        raise Kernel("a flat mapping")
                    self.maps[key] = M
                for sub, m in self.leaves(item.MappingSource.MappedRepresentation.Items, depth + 1):
                    yield sub, M @ m
            else:
                yield item, np.eye(4)

    def mesh(self, item):
        key = item.id()
        if key not in self.items:
            try:
                self.items[key] = self._mesh(item)
            except Kernel as err:
                self.items[key] = str(err)
            except WRONG:
                self.items[key] = "not read"
        found = self.items[key]
        if isinstance(found, str):
            raise Kernel(found)
        return found

    def _mesh(self, item):
        kind = item.is_a()
        if kind in FACETED:
            V, T = self._faces(item, kind)
        elif kind == "IfcTriangulatedFaceSet":
            V, T = self._triangles(item)
        elif kind == "IfcPolygonalFaceSet":
            V, T = self._polygons(item)
        elif kind == "IfcExtrudedAreaSolid":
            return self._extrusion(self.solid(item))
        elif kind == "IfcSweptDiskSolid":
            return self._bar(item)
        elif kind in ("IfcBooleanClippingResult", "IfcBooleanResult"):
            return self._cut(item, [], np.eye(4))
        else:
            raise Kernel(kind)
        if not len(T) or not np.isfinite(V).all():
            raise Kernel("an empty shape")
        V, T = _weld(V, T)
        used, inv = np.unique(T, return_inverse=True)
        V, T = V[used], inv.reshape(-1, 3)
        return V, outward(V, T)

    def _bar(self, item):
        """A round bar. Its path has to be meant whole: a line counts one in the parameters of a path, an arc its angle."""
        radius = float(item.Radius)
        if item.InnerRadius or radius <= 0:
            raise Kernel("a bar that is hollow")
        pieces, length = self._path(item.Directrix, radius)
        if item.StartParam or item.EndParam is not None and abs(item.EndParam - length) > 1e-4 * max(1.0, length):
            raise Kernel("a part of a path")
        return bim_disk.sweep(pieces, radius, self.scale)

    def _path(self, curve, bar: float) -> tuple:
        """The pieces of a path in space and its length in the parameters of the file."""
        if curve.is_a("IfcPolyline"):
            pieces = bim_disk.straight([p.Coordinates for p in curve.Points])
            return pieces, float(len(curve.Points) - 1)
        if curve.is_a() == "IfcCompositeCurve":
            pieces, length = [], 0.0
            for s in curve.Segments:
                if not s.is_a("IfcCompositeCurveSegment"):
                    raise Kernel("a curved path")
                got, more = self._path(s.ParentCurve, bar)
                pieces += got if s.SameSense else [bim_disk.turned(p) for p in reversed(got)]
                length += more
            return pieces, length
        if curve.is_a("IfcTrimmedCurve") and curve.BasisCurve.is_a("IfcCircle") and curve.BasisCurve.Position.is_a("IfcAxis2Placement3D"):
            ends = [[float(t.wrappedValue) * self.angle for t in trim if t.is_a("IfcParameterValue")] for trim in (curve.Trim1, curve.Trim2)]
            if not ends[0] or not ends[1]:
                raise Kernel("an arc without its angles")
            a, b = ends[0][0], ends[1][0]
            turn = (b - a) % (2.0 * math.pi) if curve.SenseAgreement else -((a - b) % (2.0 * math.pi))
            if abs(turn) < 1e-9:
                raise Kernel("an empty arc")
            return [bim_disk.bend(self.axes(curve.BasisCurve.Position), float(curve.BasisCurve.Radius), a, turn, bar, self.scale)], abs(turn) / self.angle
        raise Kernel("a curved path")

    def _faces(self, item, kind):
        if kind == "IfcFacetedBrep":
            sets = [item.Outer]
        elif kind == "IfcFaceBasedSurfaceModel":
            sets = item.FbsmFaces
        else:
            sets = item.SbsmBoundary
        number: dict = {}
        coords: list = []
        faces: list = []
        for shell in sets:
            for face in shell.CfsFaces:
                if face.is_a() != "IfcFace":
                    raise Kernel("a face on a surface")
                rings = []
                for bound in face.Bounds:
                    loop = bound.Bound
                    if not loop.is_a("IfcPolyLoop"):
                        raise Kernel("a face with curved edges")
                    ring = []
                    for p in loop.Polygon:
                        i = number.get(p.id())
                        if i is None:
                            i = number[p.id()] = len(coords)
                            coords.append(p.Coordinates)
                        ring.append(i)
                    if len(ring) > 3 and ring[0] == ring[-1]:
                        ring.pop()
                    if not bound.Orientation:
                        ring.reverse()
                    if bound.is_a("IfcFaceOuterBound"):
                        rings.insert(0, ring)
                    else:
                        rings.append(ring)
                faces.append(rings)
        V = np.asarray(coords, np.float64).reshape(-1, 3)
        if any(len(r) > 1 for r in faces) and not all(self._first_is_outer(V, r) for r in faces if len(r) > 1):
            raise Kernel("a face whose outline is not named")
        return V, _filled(V, faces)

    @staticmethod
    def _first_is_outer(V, rings) -> bool:
        size = [float(np.ptp(V[r], axis=0).max()) for r in rings]
        return size[0] >= max(size)

    def _triangles(self, item):
        V = np.asarray(item.Coordinates.CoordList, np.float64).reshape(-1, 3)
        T = np.asarray(item.CoordIndex, np.int64).reshape(-1, 3) - 1
        pn = getattr(item, "PnIndex", None)
        if pn:
            T = np.asarray(pn, np.int64)[T] - 1
        if len(T) and (T.min() < 0 or T.max() >= len(V)):
            raise Kernel("a corner that is not there")
        return V, T

    def _polygons(self, item):
        V = np.asarray(item.Coordinates.CoordList, np.float64).reshape(-1, 3)
        pn = getattr(item, "PnIndex", None)
        fix = (lambda r: [pn[i - 1] - 1 for i in r]) if pn else (lambda r: [i - 1 for i in r])
        out = []
        for face in item.Faces:
            rings = [fix(face.CoordIndex)]
            if face.is_a("IfcIndexedPolygonalFaceWithVoids"):
                rings += [fix(r) for r in face.InnerCoordIndices]
            if any(i < 0 or i >= len(V) for r in rings for i in r):
                raise Kernel("a corner that is not there")
            out.append(rings)
        return V, _filled(V, out)

    def _outline(self, profile):
        """The rings of a profile, the outer one first and turning left, and the arcs among their corners."""
        key = profile.id()
        if key not in self.shapes:
            try:
                rings, bends = self._profile(profile)
                rings = [self._tidy(r) for r in rings]
                rings = [r if (_area2(r) > 0) == (i == 0) else r[::-1] for i, r in enumerate(rings)]
                self.shapes[key] = rings, bends
            except Kernel as err:
                self.shapes[key] = str(err)
            except Unfit as err:
                self.shapes[key] = str(err)
        found = self.shapes[key]
        if isinstance(found, str):
            raise Kernel(found)
        return found

    @staticmethod
    def _tidy(p):
        step = np.linalg.norm(p - np.roll(p, 1, axis=0), axis=1)
        p = p[step > 1e-9 * max(1e-9, float(np.abs(p).max()))]
        if len(p) < 3:
            raise Kernel("an empty profile")
        return p

    def _profile(self, profile):
        kind = profile.is_a()
        if kind in ("IfcArbitraryClosedProfileDef", "IfcArbitraryProfileDefWithVoids"):
            made = [self._curve(c) for c in (profile.OuterCurve, *(profile.InnerCurves if kind.endswith("Voids") else ()))]
            return [p for p, _b in made], [b for _p, bends in made for b in bends]
        if kind not in SECTIONS:
            raise Kernel(kind)
        rings, bends = SECTIONS[kind](self, profile)
        if profile.Position is not None:
            M = up.get_axis2placement(profile.Position)
            rings, bends = ([p @ M[:2, :2].T + M[:2, 3] for p in part] for part in (rings, bends))
        return rings, bends

    def _curve(self, curve):
        kind = curve.is_a()
        if kind == "IfcPolyline":
            return np.asarray([q.Coordinates[:2] for q in curve.Points], np.float64), []
        if kind == "IfcCircle":
            return self._round(curve)
        if kind == "IfcIndexedPolyCurve":
            points = np.asarray(curve.Points.CoordList, np.float64)[:, :2]
            if not curve.Segments:
                return points, []
            parts, bends = [], []
            for s in curve.Segments:
                at = points[np.asarray(s.wrappedValue, np.int64) - 1]
                if s.is_a("IfcArcIndex"):
                    at = through(*at, self.scale)
                    bends.append(at)
                parts.append(at)
            return self._joined(parts), bends
        if kind == "IfcCompositeCurve":
            parts, bends = [], []
            for s in curve.Segments:
                if not s.is_a("IfcCompositeCurveSegment"):
                    raise Kernel("a curved profile")
                part = s.ParentCurve
                if part.is_a("IfcPolyline"):
                    at = np.asarray([q.Coordinates[:2] for q in part.Points], np.float64)
                elif part.is_a("IfcTrimmedCurve"):
                    at = self._trimmed(part)
                    bends.append(at)
                else:
                    raise Kernel("a curved profile")
                parts.append(at if s.SameSense else at[::-1])
            return self._joined(parts), bends
        raise Kernel("a curved profile")

    @staticmethod
    def _joined(parts):
        size = max(float(np.abs(p).max()) for p in parts)
        for a, b in zip(parts, [*parts[1:], parts[0]]):
            if np.abs(a[-1] - b[0]).max() > 1e-6 * size:
                raise Kernel("an outline with a gap")
        return np.concatenate([p[:-1] for p in parts])

    def _round(self, circle):
        if not circle.is_a("IfcCircle"):
            raise Kernel("a curved profile")
        M = up.get_axis2placement(circle.Position)
        ring = arc(float(circle.Radius), 0.0, 2.0 * math.pi, self.scale) @ M[:2, :2].T + M[:2, 3]
        return ring[:-1], [ring]

    def _trimmed(self, curve):
        circle = curve.BasisCurve
        if not circle.is_a("IfcCircle"):
            raise Kernel("a curved profile")
        M = up.get_axis2placement(circle.Position)
        r = float(circle.Radius)

        def angle(trims) -> float:
            for t in trims:
                if t.is_a("IfcCartesianPoint") and curve.MasterRepresentation != "PARAMETER":
                    q = (np.asarray(t.Coordinates[:2], np.float64) - M[:2, 3]) @ M[:2, :2]
                    if abs(math.hypot(*q) - r) > 1e-4 * r:
                        raise Kernel("an arc off its circle")
                    return math.atan2(q[1], q[0])
            for t in trims:
                if t.is_a("IfcParameterValue"):
                    return float(t.wrappedValue) * self.angle
            raise Kernel("an arc without its ends")

        a, b = angle(curve.Trim1), angle(curve.Trim2)
        sweep = (b - a) % (2.0 * math.pi) if curve.SenseAgreement else -((a - b) % (2.0 * math.pi))
        if abs(sweep) < 1e-9:
            raise Kernel("an empty arc")
        return arc(r, a, sweep, self.scale) @ M[:2, :2].T + M[:2, 3]

    def _corners(self, corners):
        """A ring from corners given as (x, y) or, for a rounded one, (x, y, radius)."""
        ring, bends = [], []
        n = len(corners)
        for i, c in enumerate(corners):
            p = np.asarray(c[:2], np.float64)
            r = float(c[2]) if len(c) > 2 and c[2] else 0.0
            if r <= 0:
                ring.append(p[None])
                continue
            a, b = (np.asarray(corners[k][:2], np.float64) - p for k in ((i - 1) % n, (i + 1) % n))
            a, b = a / np.linalg.norm(a), b / np.linalg.norm(b)
            mid = p + r * (a + b)
            first, last = p + r * a - mid, p + r * b - mid
            turn = math.copysign(math.pi / 2.0, first[0] * last[1] - first[1] * last[0])
            at = arc(r, math.atan2(first[1], first[0]), turn, self.scale) + mid
            ring.append(at)
            bends.append(at)
        return np.concatenate(ring), bends

    def _rectangle(self, s):
        x, y = float(s.XDim) / 2.0, float(s.YDim) / 2.0
        if x <= 0 or y <= 0:
            raise Kernel("an empty profile")
        return [np.array([[-x, -y], [x, -y], [x, y], [-x, y]])], []

    def _tube(self, s):
        x, y, t = float(s.XDim) / 2.0, float(s.YDim) / 2.0, float(s.WallThickness)
        if not 0 < t < min(x, y):
            raise Kernel("an empty profile")
        made = [self._corners([(-a, -b, r), (a, -b, r), (a, b, r), (-a, b, r)]) for a, b, r in ((x, y, s.OuterFilletRadius or 0.0), (x - t, y - t, s.InnerFilletRadius or 0.0))]
        return [p for p, _b in made], [b for _p, bends in made for b in bends]

    def _disc(self, s):
        ring = arc(float(s.Radius), 0.0, 2.0 * math.pi, self.scale)
        return [ring[:-1]], [ring]

    def _pipe(self, s):
        r, t = float(s.Radius), float(s.WallThickness)
        if not 0 < t < r:
            raise Kernel("an empty profile")
        made = [arc(q, 0.0, 2.0 * math.pi, self.scale) for q in (r, r - t)]
        return [m[:-1] for m in made], made

    @staticmethod
    def _plain(s, *names) -> None:
        if any(getattr(s, n, None) for n in names):
            raise Kernel("a rolled section with slopes")

    def _i(self, s):
        self._plain(s, "FlangeEdgeRadius", "FlangeSlope")
        x, y, w, t, r = float(s.OverallWidth) / 2.0, float(s.OverallDepth) / 2.0, float(s.WebThickness) / 2.0, float(s.FlangeThickness), float(s.FilletRadius or 0.0)
        if not (0 < w < x and 0 < t < y and w + r <= x and t + r <= y):
            raise Kernel("an empty profile")
        ring, bends = self._corners([(-x, -y), (x, -y), (x, t - y), (w, t - y, r), (w, y - t, r), (x, y - t), (x, y), (-x, y), (-x, y - t), (-w, y - t, r), (-w, t - y, r), (-x, t - y)])
        return [ring], bends

    def _u(self, s):
        self._plain(s, "FilletRadius", "EdgeRadius", "FlangeSlope", "CentreOfGravityInX")
        x, y, w, t = float(s.FlangeWidth) / 2.0, float(s.Depth) / 2.0, float(s.WebThickness), float(s.FlangeThickness)
        if not (0 < w < 2 * x and 0 < t < y):
            raise Kernel("an empty profile")
        return [np.array([[-x, -y], [x, -y], [x, t - y], [w - x, t - y], [w - x, y - t], [x, y - t], [x, y], [-x, y]])], []

    def _l(self, s):
        self._plain(s, "FilletRadius", "EdgeRadius", "LegSlope", "CentreOfGravityInX", "CentreOfGravityInY")
        y, t = float(s.Depth) / 2.0, float(s.Thickness)
        x = float(s.Width) / 2.0 if s.Width else y
        if not 0 < t < 2 * min(x, y):
            raise Kernel("an empty profile")
        return [np.array([[-x, -y], [x, -y], [x, t - y], [t - x, t - y], [t - x, y], [-x, y]])], []

    def _t(self, s):
        self._plain(s, "FilletRadius", "FlangeEdgeRadius", "WebEdgeRadius", "WebSlope", "FlangeSlope", "CentreOfGravityInY")
        x, y, w, t = float(s.FlangeWidth) / 2.0, float(s.Depth) / 2.0, float(s.WebThickness) / 2.0, float(s.FlangeThickness)
        if not (0 < w < x and 0 < t < 2 * y):
            raise Kernel("an empty profile")
        return [np.array([[-w, -y], [w, -y], [w, y - t], [x, y - t], [x, y], [-x, y], [-x, y - t], [-w, y - t]])], []

    def solid(self, item) -> Prism:
        """An IfcExtrudedAreaSolid as an outline and the way it is pushed."""
        key = item.id()
        if key not in self.solids:
            if item.is_a() != "IfcExtrudedAreaSolid":
                raise Kernel(item.is_a())
            rings, bends = self._outline(item.SweptArea)
            d = np.asarray(item.ExtrudedDirection.DirectionRatios, np.float64)
            d = d / np.linalg.norm(d) * float(item.Depth)
            if abs(d[2]) < 1e-12:
                raise Kernel("a flat extrusion")
            self.solids[key] = Prism(rings, self.axes(item.Position) if item.Position is not None else np.eye(4), d, bends)
        return self.solids[key]

    def skin(self, item) -> Prism:
        """A closed skin that is a straight extrusion, as one."""
        key = item.id()
        if key not in self.solids:
            self.solids[key] = bim_solids.prism_of(*self.mesh(item), self.scale)
        return self.solids[key]

    @staticmethod
    def _convex(p) -> bool:
        a, b, c, d = p.tolist()
        return min(_cross(a, b, c), _cross(b, c, d), _cross(c, d, a), _cross(d, a, b)) > 0

    def _extrusion(self, body: Prism):
        rings, d, M = body.rings, body.push, body.frame
        p = np.concatenate(rings)
        n = len(p)
        if len(rings) == 1 and n <= EAR_CORNERS:
            caps = SQUARE if n == 4 and self._convex(p) else np.asarray(polygon(p, [list(range(n))]), np.int64)
        else:
            flat =Polygon(rings[0], rings[1:])
            if not flat.is_valid:
                raise Kernel("an outline that crosses itself")
            number = {c: i for i, c in enumerate(map(tuple, p.tolist()))}
            caps = np.asarray([[number[tuple(c)] for c in t] for t in bim_solids.triangles(flat).tolist()], np.int64)
        i = np.arange(n)
        j = np.concatenate([np.roll(np.arange(len(r)), -1) + at for r, at in zip(rings, np.cumsum([0, *(len(r) for r in rings[:-1])]))])
        base = np.concatenate([p, np.zeros((n, 1))], axis=1)
        V = np.concatenate([base, base + d])
        T = np.concatenate([caps[:, ::-1], caps + n, np.stack([i, j, j + n], axis=1), np.stack([i, j + n, i + n], axis=1)])
        if d[2] < 0:
            T = T[:, ::-1]
        return V @ M[:3, :3].T + M[:3, 3], T

    def _operands(self, item):
        """A body with cuts as its extrusion, the extrusions taken off, and the planes that end it as (point, way off)."""
        tools, planes = [], []
        while item.is_a("IfcBooleanResult"):
            if item.Operator != "DIFFERENCE":
                raise Kernel("a joined body")
            tool = item.SecondOperand
            if tool.is_a("IfcExtrudedAreaSolid"):
                tools.append(self.solid(tool))
            elif tool.is_a() in ("IfcHalfSpaceSolid", "IfcPolygonalBoundedHalfSpace") and tool.BaseSurface.is_a("IfcPlane"):
                P = self.axes(tool.BaseSurface.Position)
                edge = None
                if tool.is_a("IfcPolygonalBoundedHalfSpace"):
                    edge = Polygon(self._curve(tool.PolygonalBoundary)[0]), self.axes(tool.Position)
                planes.append((P[:3, 3], P[:3, 2] * (-1.0 if tool.AgreementFlag else 1.0), edge))
            else:
                raise Kernel("an unusual cut")
            item = item.FirstOperand
        if item.is_a() in SKINS:
            return self.skin(item), tools, planes
        if not item.is_a("IfcExtrudedAreaSolid"):
            raise Kernel(item.is_a())
        return self.solid(item), tools, planes

    def _cut(self, item, openings: list, m):
        """The corners and triangles of an item, placed in its product, less the openings of the product."""
        body, tools, planes = self._operands(item)
        body = body.moved(m)
        tools = [*(t.moved(m) for t in tools), *openings]
        key = (body.key(self.scale), *sorted(t.key(self.scale) for t in tools), *((m @ [*at, 1.0]).tobytes() + (m[:3, :3] @ n).tobytes() for at, n, _e in planes), *(id(e) for _a, _n, e in planes if e))
        found = self.cuts.get(key)
        if found is None:
            if len(self.cuts) > MAX_CUTS:
                self.cuts.clear()
            try:
                found = self._worked(body, tools, planes, m)
            except Unfit as err:
                found = str(err)
            self.cuts[key] = found
        if isinstance(found, str):
            raise Kernel(found)
        return found

    def _worked(self, body, tools, planes, m):
        V, T = (bim_solids.cut(body, tools, self.scale) if tools else None) or self._extrusion(body)
        if planes and np.abs(m[:3, :3].T @ m[:3, :3] - np.eye(3)).max() > 1e-6:
            raise Unfit("a stretched cut")
        for at, n, edge in planes:
            if edge is not None:
                limit, B = edge[0], m @ edge[1]
                spread = MultiPoint((V - B[:3, 3]) @ B[:3, :2]).convex_hull
                if not limit.is_valid or not limit.buffer(bim_solids.TOUCH / self.scale).covers(spread):
                    raise Unfit("a cut that ends inside the body")
            at, n = (m @ [*at, 1.0])[:3], m[:3, :3] @ n
            for part in (body, *tools):
                for b in part.bends:
                    ends = np.concatenate([b, np.zeros((len(b), 1))], axis=1)
                    h = (np.concatenate([ends, ends + part.push]) @ part.frame[:3, :3].T + part.frame[:3, 3] - at) @ n
                    if h.min() < 0 < h.max():
                        raise Unfit("a cut across an arc")
            got = bim_solids.beneath(V, T, at, n, self.scale)
            if got is None:
                raise Unfit("nothing is left")
            V, T = got
        return V, T

    def openings(self, product, P) -> list:
        """What the openings of a product take off it, placed in the product."""
        out = []
        back = None
        for rel in product.HasOpenings:
            o = rel.RelatedOpeningElement
            if o is None or o.Representation is None:
                continue
            if back is None:
                back = np.linalg.inv(P)
            M = back @ self.place(o.ObjectPlacement)
            for item, m in self.leaves(self.body(o).Items):
                if item.is_a() in SKINS:
                    out.append(self.skin(item).moved(M @ m))
                elif item.is_a("IfcExtrudedAreaSolid"):
                    out.append(self.solid(item).moved(M @ m))
                else:
                    raise Kernel("an opening that is no extrusion")
        return out

    def style(self, item):
        """The colour the item names itself, or None. A style that says more than one plain colour is for the kernel.
        A body with cuts and no style of its own has that of the body it is cut from."""
        while not item.StyledByItem and item.is_a("IfcBooleanResult"):
            item = item.FirstOperand
        if not item.StyledByItem:
            return None
        key = item.StyledByItem[0].id()
        if key not in self.styles:
            self.styles[key] = self._style(item.StyledByItem)
        if self.styles[key] is None:
            raise Kernel("an unusual style")
        return self.styles[key]

    def _style(self, styled):
        if len(styled) != 1 or len(styled[0].Styles) != 1:
            return None
        s = styled[0].Styles[0]
        if s.is_a("IfcPresentationStyleAssignment"):
            if len(s.Styles) != 1:
                return None
            s = s.Styles[0]
        if not s.is_a("IfcSurfaceStyle") or len(s.Styles) != 1 or s.Styles[0].is_a() not in ("IfcSurfaceStyleRendering", "IfcSurfaceStyleShading"):
            return None
        look = s.Styles[0]
        rgb = [float(look.SurfaceColour.Red), float(look.SurfaceColour.Green), float(look.SurfaceColour.Blue)]
        other = getattr(look, "DiffuseColour", None)
        if other is not None:
            if other.is_a("IfcColourRgb"):
                rgb = [float(other.Red), float(other.Green), float(other.Blue)]
            elif other.is_a("IfcNormalisedRatioMeasure"):
                rgb = [v * float(other.wrappedValue) for v in rgb]
            else:
                return None
        alpha = 1.0 - float(getattr(look, "Transparency", None) or 0.0)
        return [*rgb, max(0.05, min(alpha, 1.0))]

    def material(self, product):
        """The colour of the one material of an element, its own or that of its type, or None when that says nothing."""
        for owner in (product, self._type(product)):
            if owner is None:
                continue
            found = [r.RelatingMaterial for r in owner.HasAssociations if r.is_a("IfcRelAssociatesMaterial")]
            if len(found) > 1:
                raise Kernel("several materials")
            if found:
                key = found[0].id()
                if key not in self.materials:
                    self.materials[key] = self._material(found[0])
                if self.materials[key] == "":
                    raise Kernel("an unusual material")
                return self.materials[key]
        return None

    @staticmethod
    def _type(product):
        for rel in getattr(product, "IsTypedBy", None) or product.IsDefinedBy or ():
            if rel.is_a("IfcRelDefinesByType"):
                return rel.RelatingType
        return None

    def _material(self, m):
        kind = m.is_a()
        if kind in UNSTYLED:
            return None
        if kind.endswith("Usage"):
            m = m.ForLayerSet if kind == "IfcMaterialLayerSetUsage" else m.ForProfileSet
            kind = m.is_a()
        parts = {"IfcMaterialLayerSet": "MaterialLayers", "IfcMaterialProfileSet": "MaterialProfiles", "IfcMaterialConstituentSet": "MaterialConstituents"}.get(kind)
        if parts:
            held = getattr(m, parts) or ()
            if len(held) != 1:
                return None
            m = held[0].Material
            if m is None:
                return None
        if not m.is_a("IfcMaterial"):
            return ""
        looks = [i for d in m.HasRepresentation for r in d.Representations for i in r.Items]
        if not looks:
            return None
        return (self._style(looks) if looks[0].is_a("IfcStyledItem") else None) or ""

    def element(self, product):
        """Corners in millimetres, triangles, and the colour of an element, or None for the colour of its class."""
        body = self.body(product)
        P = self.place(product.ObjectPlacement)
        openings = self.openings(product, P) if getattr(product, "HasOpenings", None) else []
        verts, tris, at, colour, first = [], [], 0, None, True
        for item, m in self.leaves(body.Items):
            if first:
                colour, first = self.style(item), False
            if openings:
                V, T = self._cut(item, openings, m)
                M = P
            else:
                V, T = self.mesh(item)
                M = P @ m
            det = float(np.linalg.det(M[:3, :3]))
            if not math.isfinite(det) or abs(det) < 1e-12:
                raise Kernel("a flat placement")
            verts.append((V @ M[:3, :3].T + M[:3, 3]) * self.scale)
            tris.append((T if det > 0 else T[:, ::-1]) + at)
            at += len(V)
        if first:
            raise Kernel("an empty body")
        if colour is None and hasattr(product, "HasAssociations"):
            colour = self.material(product)
        return (np.concatenate(verts), np.concatenate(tris), colour) if len(verts) > 1 else (verts[0], tris[0], colour)


SECTIONS = {"IfcRectangleProfileDef": Reader._rectangle, "IfcRectangleHollowProfileDef": Reader._tube, "IfcCircleProfileDef": Reader._disc, "IfcCircleHollowProfileDef": Reader._pipe,
            "IfcIShapeProfileDef": Reader._i, "IfcUShapeProfileDef": Reader._u, "IfcLShapeProfileDef": Reader._l, "IfcTShapeProfileDef": Reader._t}
WRONG = (Kernel, Unfit, ShapelyError,ArithmeticError, AttributeError, IndexError, KeyError, RuntimeError, TypeError, ValueError)


def split(reader: Reader, products, until: float = math.inf) -> tuple:
    """What this module read, as (product, corners, triangles, colour), the products left for the kernel, and those the
    kernel gets for the colour of their class only: the plainest element of a class without a colour. It ends early at
    the clock time `until`; the last value is the number of products looked at."""
    read, rest, plainest, seen = [], [], {}, 0
    for p in products:
        if not seen % 64 and seen and time.monotonic() > until:
            break
        seen += 1
        try:
            if not reader.usable:
                raise Kernel("a moved origin")
            V, T, colour = reader.element(p)
        except WRONG:
            rest.append(p)
            continue
        if colour is None and len(T) < plainest.get(p.is_a(), (math.inf, None))[0]:
            plainest[p.is_a()] = (len(T), p)
        read.append((p, V, T, colour))
    return read, rest, [p for _n, p in plainest.values()], seen
