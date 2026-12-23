"""Reads the plain bodies of a model without a geometry kernel: triangle and polygon sets, faceted solids, and extruded
rectangles and polygons, placed directly or through a type. The kernel takes every element with anything else in it
(openings, clipping, arcs, sweeps, unusual placements or styles), so a doubt here costs time and no shape."""

import math

import numpy as np

import ifcopenshell.util.placement as up
import ifcopenshell.util.unit

MAX_CORNERS = 400
FACETED = ("IfcFacetedBrep", "IfcShellBasedSurfaceModel", "IfcFaceBasedSurfaceModel")


class Kernel(Exception):
    """This element is for the geometry kernel."""


def _area2(p) -> float:
    q = np.roll(p, -1, axis=0)
    return float((p[:, 0] * q[:, 1] - q[:, 0] * p[:, 1]).sum())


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
    p = P[rings[0]]
    n = np.cross(p - p[0], np.roll(p, -1, axis=0) - p[0]).sum(axis=0)
    size = float(np.linalg.norm(n))
    if size < 1e-14:
        raise Kernel("a face without area")
    n = n / size
    if len(rings) == 1 and len(p) == 4:
        s = np.cross(np.roll(p, -1, axis=0) - p, np.roll(p, -2, axis=0) - np.roll(p, -1, axis=0)) @ n
        if (s > 0).all():
            r = rings[0]
            return [(r[0], r[1], r[2]), (r[0], r[2], r[3])]
    u = np.cross(n, (0.0, 0.0, 1.0) if abs(n[2]) < 0.9 else (1.0, 0.0, 0.0))
    u /= np.linalg.norm(u)
    flat = [i for r in rings for i in r]
    q = P[flat] - p[0]
    if float(np.abs(q @ n).max()) > 1e-3 * max(1e-9, float(np.abs(q).max())):
        raise Kernel("a face that is not flat")
    xy = np.stack([q @ u, q @ np.cross(n, u)], axis=1)
    at, split = 0, []
    for r in rings:
        split.append(list(range(at, at + len(r))))
        at += len(r)
    return [(flat[a], flat[b], flat[c]) for a, b, c in polygon(xy, split)]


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
        self.contexts: dict = {}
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
            self.places[key] = self.place(p.PlacementRelTo) @ up.get_axis2placement(p.RelativePlacement)
        return self.places[key]

    def body(self, product):
        shape = product.Representation
        if shape is None or not shape.is_a("IfcProductDefinitionShape"):
            raise Kernel("no shape")
        body = None
        for r in shape.Representations:
            if r.RepresentationIdentifier == "Body":
                if body is not None:
                    raise Kernel("two bodies")
                body = r
            elif r.RepresentationIdentifier not in ("Axis", "FootPrint", "Box", "Annotation"):
                raise Kernel("another shape")
        if body is None or not body.ContextOfItems.is_a("IfcGeometricRepresentationSubContext"):
            raise Kernel("no body")
        if body.ContextOfItems.TargetView != "MODEL_VIEW":
            raise Kernel("a body for another view")
        return body

    def leaves(self, items, depth: int = 0):
        """Every shape item with its placement inside the product."""
        for item in items:
            if item.is_a("IfcMappedItem"):
                if depth > 4 or item.StyledByItem:
                    raise Kernel("a styled or deep mapping")
                M = up.get_mappeditem_transformation(item)
                if M is None or not np.isfinite(M).all():
                    raise Kernel("a flat mapping")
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
            except (ArithmeticError, AttributeError, IndexError, TypeError, ValueError):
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
            return self._extrusion(item)
        else:
            raise Kernel(kind)
        if not len(T) or not np.isfinite(V).all():
            raise Kernel("an empty shape")
        V, T = _weld(V, T)
        used, inv = np.unique(T, return_inverse=True)
        V, T = V[used], inv.reshape(-1, 3)
        return V, outward(V, T)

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
        return V, np.asarray([t for r in faces for t in _flat(V, r)], np.int64).reshape(-1, 3)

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
            out.extend(_flat(V, rings))
        return V, np.asarray(out, np.int64).reshape(-1, 3)

    def _outline(self, profile):
        kind = profile.is_a()
        if kind == "IfcRectangleProfileDef":
            x, y = float(profile.XDim) / 2.0, float(profile.YDim) / 2.0
            if x <= 0 or y <= 0:
                raise Kernel("an empty profile")
            p = np.array([[-x, -y], [x, -y], [x, y], [-x, y]])
            if profile.Position is not None:
                M = up.get_axis2placement(profile.Position)
                p = p @ M[:2, :2].T + M[:2, 3]
            return p
        if kind != "IfcArbitraryClosedProfileDef":
            raise Kernel(kind)
        curve = profile.OuterCurve
        if curve.is_a("IfcPolyline"):
            p = np.asarray([q.Coordinates[:2] for q in curve.Points], np.float64)
        elif curve.is_a("IfcIndexedPolyCurve") and not curve.Segments:
            p = np.asarray(curve.Points.CoordList, np.float64)[:, :2]
        else:
            raise Kernel("a curved profile")
        step = np.linalg.norm(p - np.roll(p, 1, axis=0), axis=1)
        p = p[step > 1e-9 * max(1e-9, float(np.abs(p).max()))]
        if len(p) < 3:
            raise Kernel("an empty profile")
        return p

    def _extrusion(self, item):
        p = self._outline(item.SweptArea)
        n = len(p)
        if n > MAX_CORNERS:
            raise Kernel("a profile with many corners")
        if _area2(p) < 0:
            p = p[::-1]
        d = np.asarray(item.ExtrudedDirection.DirectionRatios, np.float64)
        d = d / np.linalg.norm(d) * float(item.Depth)
        if abs(d[2]) < 1e-12:
            raise Kernel("a flat extrusion")
        caps = np.asarray(polygon(p, [list(range(n))]), np.int64)
        base = np.concatenate([p, np.zeros((n, 1))], axis=1)
        V = np.concatenate([base, base + d])
        i = np.arange(n)
        j = (i + 1) % n
        T = np.concatenate([caps[:, ::-1], caps + n, np.stack([i, j, j + n], axis=1), np.stack([i, j + n, i + n], axis=1)])
        if d[2] < 0:
            T = T[:, ::-1]
        if item.Position is not None:
            M = up.get_axis2placement(item.Position)
            V = V @ M[:3, :3].T + M[:3, 3]
        return V, T

    def style(self, item):
        """The colour the item names itself, or None. A style that says more than one plain colour is for the kernel."""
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
            if not other.is_a("IfcColourRgb"):
                return None
            rgb = [float(other.Red), float(other.Green), float(other.Blue)]
        alpha = 1.0 - float(getattr(look, "Transparency", None) or 0.0)
        return [*rgb, max(0.05, min(alpha, 1.0))]

    def element(self, product):
        """Corners in millimetres, triangles, and the colour of an element, or None for the colour of its class."""
        if product.is_a("IfcFeatureElement") or not product.is_a("IfcElement") or product.HasOpenings:
            raise Kernel("openings")
        body = self.body(product)
        P = self.place(product.ObjectPlacement)
        verts, tris, at, colour, first = [], [], 0, None, True
        for item, m in self.leaves(body.Items):
            V, T = self.mesh(item)
            look = self.style(item)
            if first:
                colour, first = look, False
            elif (look is None) != (colour is None):
                raise Kernel("a style on some shapes only")
            M = P @ m
            det = float(np.linalg.det(M[:3, :3]))
            if not math.isfinite(det) or abs(det) < 1e-12:
                raise Kernel("a flat placement")
            verts.append((V @ M[:3, :3].T + M[:3, 3]) * self.scale)
            tris.append((T if det > 0 else T[:, ::-1]) + at)
            at += len(V)
        if first:
            raise Kernel("an empty body")
        if colour is None and any(r.is_a("IfcRelAssociatesMaterial") for r in product.HasAssociations):
            raise Kernel("the colour of a material")
        return np.concatenate(verts), np.concatenate(tris), colour


def split(f, products) -> tuple:
    """What this module read, as (product, corners, triangles, colour), the products left for the kernel, and the ids of
    those the kernel gets for the colour of their class only: the plainest element of a class without a colour."""
    reader = Reader(f)
    read, rest, plainest = [], [], {}
    for p in products:
        try:
            if not reader.usable:
                raise Kernel("a moved origin")
            V, T, colour = reader.element(p)
        except Kernel:
            rest.append(p)
            continue
        except (ArithmeticError, AttributeError, IndexError, TypeError, ValueError):
            rest.append(p)
            continue
        if colour is None and len(T) < plainest.get(p.is_a(), (math.inf, None))[0]:
            plainest[p.is_a()] = (len(T), p)
        read.append((p, V, T, colour))
    samples = [p for _n, p in plainest.values()]
    return read, rest + samples, {p.id() for p in samples}
