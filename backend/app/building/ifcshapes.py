"""Bodies for an exported building that the engine writes itself: equal ones once, wherever they stand, and straight members by their section."""
import functools
from collections import Counter

import numpy as np

from app.building.spf import REF, num, text

STUB = {"type": "extrude", "outline": [[0.0, 0.0], [1.0, 0.0], [0.0, 1.0]], "z": 0.0, "depth": 1.0}
ONE = np.eye(4)


def matrix(x, y, z, at) -> np.ndarray:
    m = np.eye(4)
    m[:3, 0], m[:3, 1], m[:3, 2], m[:3, 3] = x, y, z, at
    return m


def arrays(s) -> tuple:
    if isinstance(s, tuple):
        return np.asarray(s[1], np.float64), np.asarray(s[2], np.int64)
    m = s.to_mesh64()
    return np.asarray(m.vert_properties, np.float64)[:, :3], np.asarray(m.tri_verts, np.int64)


def faces(verts: np.ndarray, tris: np.ndarray, at: np.ndarray = ONE) -> dict:
    """A closed body in the frame it is given. Its key is the same for every equal body, however its corners are numbered."""
    if not np.isfinite(verts).all():
        raise ValueError("its shape has a point that is not a number")
    if not len(tris):
        raise ValueError("it has no body")
    local = verts if at is ONE else (verts - at[:3, 3]) @ at[:3, :3]
    fine = np.round(local, 3) + 0.0
    rough = np.round(fine, 2) + 0.0
    order = np.lexsort(rough.T[::-1])
    back = np.empty(len(order), np.int64)
    back[order] = np.arange(len(order))
    t = back[tris]
    first = t.argmin(axis=1)
    t = np.stack([np.take_along_axis(t, ((first + k) % 3)[:, None], axis=1)[:, 0] for k in range(3)], axis=1)
    t = t[np.lexsort(t.T[::-1])]
    return {"key": ("faces", rough[order].tobytes(), t.tobytes()), "verts": fine[order], "tris": t}


def flat_faces(V: np.ndarray, T: np.ndarray) -> list:
    """The triangles joined to flat faces: [[outer ring, *holes]]. What does not join cleanly stays a triangle."""
    n = np.cross(V[T[:, 1]] - V[T[:, 0]], V[T[:, 2]] - V[T[:, 0]])
    size = np.linalg.norm(n, axis=1)
    n = n / np.maximum(size, 1e-12)[:, None]
    tris = T.tolist()
    across = {(t[k], t[(k + 1) % 3]): i for i, t in enumerate(tris) for k in range(3)}
    if len(across) != 3 * len(tris):
        return [[t] for t in tris]
    seen, out = [False] * len(tris), []
    for start in range(len(tris)):
        if seen[start]:
            continue
        seen[start] = True
        group, todo = [start], [start]
        level = float(n[start] @ V[tris[start][0]])
        while todo and size[start] > 1e-3:
            t = tris[todo.pop()]
            for k in range(3):
                j = across.get((t[(k + 1) % 3], t[k]))
                if j is not None and not seen[j] and size[j] > 1e-3 and float(n[j] @ n[start]) > 1.0 - 1e-8 and np.abs(V[tris[j]] @ n[start] - level).max() < 2e-3:
                    seen[j] = True
                    group.append(j)
                    todo.append(j)
        inner = {(tris[i][k], tris[i][(k + 1) % 3]) for i in group for k in range(3)}
        after: dict = {}
        clean = True
        for a, b in inner:
            if (b, a) not in inner:
                clean = clean and a not in after
                after[a] = b
        rings = []
        while clean and after:
            first, b = after.popitem()
            ring = [first]
            while b != first:
                ring.append(b)
                b = after.pop(b)
            rings.append(ring)
        if not clean or not rings:
            out += [[tris[i]] for i in group]
            continue
        spread = lambda r: float(np.cross(V[r], V[[*r[1:], r[0]]]).sum(axis=0) @ n[start])
        rings.sort(key=spread, reverse=True)
        if len(rings) > 1 and (spread(rings[0]) <= 0.0 or spread(rings[1]) >= 0.0):
            out += [[tris[i]] for i in group]
            continue
        out.append(rings)
    return out


def straight(profile: dict, depth: float) -> dict:
    p = {k: profile.get(k) for k in ("kind", "w", "d", "t", "tw", "tf", "name")}
    if not depth > 0.0:
        raise ValueError("it has no length")
    return {"key": ("straight", tuple(p.values()), round(float(depth), 3)), "profile": p, "depth": float(depth)}


def body(s, at: np.ndarray = ONE, loose: bool = False) -> dict:
    """A body as it is. Where openings are cut out of it later it stays loose triangles, which every reader cuts cleanly."""
    return {"at": at, "items": [({**faces(*arrays(s), at), "loose": loose}, None)]}


class _Writer:
    def __init__(self, f, named) -> None:
        self.f, self.named = f, named
        self.styled = {int(f.args(i)[0][1:]): i for i in f.every("IFCSTYLEDITEM") if f.args(i)[0].startswith("#")}
        self.maps: dict = {}
        self.sections: dict = {}
        self.worlds: dict = {}
        self.same: dict = {}
        self.looks: dict = {}

    def once(self, kind: str, *args) -> str:
        """Directions, corners and frames that many bodies share."""
        k = (kind, *args)
        if k not in self.same:
            self.same[k] = self.f.add(kind, *args)
        return self.same[k]

    def way(self, v) -> str:
        return self.once("IFCDIRECTION", "(%s)" % ",".join(num(c) for c in np.round(v, 9) + 0.0))

    def point(self, v) -> str:
        return self.once("IFCCARTESIANPOINT", "(%s)" % ",".join(num(c) for c in np.round(v, 4) + 0.0))

    def seat(self, m: np.ndarray) -> str:
        plain = np.allclose(m[:3, :3], np.eye(3), atol=1e-9)
        return self.once("IFCAXIS2PLACEMENT3D", self.point(m[:3, 3]), *(("$", "$") if plain else (self.way(m[:3, 2]), self.way(m[:3, 0]))))

    def solid(self, s: dict) -> tuple:
        f = self.f
        if "profile" in s:
            kind, values = self.named(s["profile"], f.old)
            name = text(s["profile"]["name"]) if s["profile"].get("name") else "$"
            flat = self.once("IFCAXIS2PLACEMENT2D", self.once("IFCCARTESIANPOINT", "(0.,0.)"), "$")
            section = self.once(kind, ".AREA.", name, flat, *values)
            return f.add("IFCEXTRUDEDAREASOLID", section, self.seat(ONE), self.way((0.0, 0.0, 1.0)), num(s["depth"])), "SweptSolid"
        rows = [",".join(num(c) for c in p) for p in s["verts"].tolist()]
        if not f.old:
            points = f.add("IFCCARTESIANPOINTLIST3D", "(%s)" % ",".join("(%s)" % r for r in rows), *(["$"] if f.newest else []))
            return f.add("IFCTRIANGULATEDFACESET", points, "$", ".T.", "(%s)" % ",".join("(%d,%d,%d)" % (a + 1, b + 1, c + 1) for a, b, c in s["tris"].tolist()), "$"), "Tessellation"
        at = [f.add("IFCCARTESIANPOINT", "(%s)" % r) for r in rows]
        loop = lambda ring: f.add("IFCPOLYLOOP", "(%s)" % ",".join(at[n] for n in ring))
        shell = [f.add("IFCFACE", "(%s)" % ",".join(f.add("IFCFACEBOUND" if n else "IFCFACEOUTERBOUND", loop(ring), ".T.") for n, ring in enumerate(face))) for face in ([[t] for t in s["tris"].tolist()] if s.get("loose") else flat_faces(s["verts"], s["tris"]))]
        return f.add("IFCFACETEDBREP", f.add("IFCCLOSEDSHELL", "(%s)" % ",".join(shell))), "Brep"

    def colour(self, look: tuple) -> tuple:
        """In IFC2X3 every body has a style assignment of its own; equal ones become one."""
        if look and self.f.old:
            n = int(look[0][2:-1])
            if self.f.kind(n) == "IFCPRESENTATIONSTYLEASSIGNMENT":
                return self.looks.setdefault((self.f.args(n)[0], look[1]), look)
        return look

    def mapped(self, s: dict, look: tuple, context: str) -> str:
        k = (s["key"], look)
        if k not in self.maps:
            item, kind = self.solid(s)
            self.paint(item, look)
            rep = self.f.add("IFCSHAPEREPRESENTATION", context, "'Body'", "'%s'" % kind, "(%s)" % item)
            self.maps[k] = self.f.add("IFCREPRESENTATIONMAP", self.seat(ONE), rep)
        return self.maps[k]

    def paint(self, item: str, look: tuple) -> None:
        if look:
            self.f.add("IFCSTYLEDITEM", item, *look)

    def world(self, row: str) -> np.ndarray:
        """Where a placement of the file lies, through all it stands on."""
        if row == "$":
            return ONE
        i = int(row[1:])
        if i not in self.worlds:
            up, seat = self.f.args(i)[:2]
            at, z, x = self.f.args(int(seat[1:]))
            read = lambda r, plain: np.array([float(c) for c in self.f.args(int(r[1:]))[0][1:-1].split(",")]) if r != "$" else np.array(plain, float)
            zv = read(z, (0, 0, 1))
            xv = read(x, (1, 0, 0))
            zv = zv / np.linalg.norm(zv)
            xv = xv - zv * float(xv @ zv)
            xv = xv / np.linalg.norm(xv)
            self.worlds[i] = self.world(up) @ matrix(xv, np.cross(zv, xv), zv, read(at, (0, 0, 0)))
        return self.worlds[i]


def write(f, elements: list, named) -> None:
    """Puts the real bodies in place of the stubs the worker was given."""
    todo = [(f.of(e["id"]), e["shape"]) for e in elements if e.get("shape")]
    todo = [(i, s) for i, s in todo if i is not None]
    if not todo:
        return
    w = _Writer(f, named)
    used = Counter(s["key"] for _i, b in todo for s, _frames in b["items"])
    gone = []
    for i, b in todo:
        a = f.args(i)
        place = int(a[5][1:])
        if b["at"] is not ONE:
            up = f.args(place)[0]
            f.set(place, "IFCLOCALPLACEMENT", [up, w.seat(np.linalg.inv(w.world(up)) @ b["at"])])
        for r in (int(n) for n in REF.findall(f.args(int(a[6][1:]))[2])):
            rep = f.args(r)
            if rep[1] != "'Body'":
                continue
            old = [int(n) for n in REF.findall(rep[3])]
            look = next((tuple(f.args(w.styled[n])[1:]) for n in old if n in w.styled), ())
            look = w.colour(look)
            items, kinds = [], set()
            for s, frames in b["items"]:
                if frames is None and used[s["key"]] == 1:
                    item, kind = w.solid(s)
                    w.paint(item, look)
                    items.append(item)
                    kinds.add(kind)
                    continue
                source = w.mapped(s, look, rep[0])
                for m in frames if frames is not None else [ONE]:
                    axes = [w.way(m[:3, k]) for k in range(3)]
                    items.append(f.add("IFCMAPPEDITEM", source, w.once("IFCCARTESIANTRANSFORMATIONOPERATOR3D", axes[0], axes[1], w.point(m[:3, 3]), "1.", axes[2])))
                kinds.add("MappedRepresentation")
            f.set(r, "IFCSHAPEREPRESENTATION", [rep[0], rep[1], "'%s'" % (kinds.pop() if len(kinds) == 1 else "SolidModel"), "(%s)" % ",".join(items)])
            gone += old
    f.drop(gone)


def member(h: dict, e: dict, sh) -> dict:
    """A column or a beam along its own axis: its section when nothing is cut from it, else its faces."""
    from app.building import detailing, steel

    a, b = detailing.cut_axis(h, e)
    _a, t, side, up = steel.frame(h, e)
    at = matrix(side, up, t, a)
    if e.get("cuts") or sh.drilled.get(e["id"]):
        return body(sh.solid(e), at)
    return {"at": at, "items": [(straight(e["profile"], float(np.linalg.norm(b - a))), None)]}


def joint(h: dict, e: dict, parts: dict) -> dict:
    """The plates and angles of a joint, in the frame of the first of them."""
    from app.building import detailing

    at = ONE
    if parts["plates"]:
        p = parts["plates"][0]
        p = p["fold"]["legs"][0] if p.get("fold") else p
        at = matrix(p["u"], p["v"], p["n"], p["c"])
    elif parts["angles"]:
        p = parts["angles"][0]
        at = matrix(p["a"], p["b"], p["up"], p["heel"])
    if np.abs(at[:3, :3].T @ at[:3, :3] - np.eye(3)).max() > 1e-9 or np.linalg.det(at[:3, :3]) < 0.0:
        at = ONE
    return body(detailing.solid(h, e, bolts=False), at)


@functools.lru_cache(maxsize=512)
def _bolt(d: float, length: float, grip: float) -> dict:
    import manifold3d as mf

    return faces(*arrays(mf.Manifold.cylinder(length, d * 0.475, d * 0.475, 16, False) + mf.Manifold.cylinder(d * 0.65, d * 0.9, d * 0.9, 6, False).translate([0.0, 0.0, -d * 0.65]) + mf.Manifold.cylinder(d * 0.8, d * 0.9, d * 0.9, 6, False).translate([0.0, 0.0, grip])))


def bolts(g: dict) -> dict:
    """One bolt with head and nut, and the places of all of them. The sizes are those of the bolts in the 3D view."""
    n = np.asarray(g["n"], float)
    x = np.array([1.0, 0.0, 0.0])
    if abs(float(n[2])) < 0.99:
        x = np.cross([0.0, 0.0, 1.0], n)
        x /= np.linalg.norm(x)
    at = matrix(x, np.cross(n, x), n, g["pts"][0])
    return {"at": at, "items": [(_bolt(float(g["d"]), float(g["length"]), float(g["grip"])), [matrix(*np.eye(3), (np.asarray(p, float) - at[:3, 3]) @ at[:3, :3]) for p in g["pts"]])]}
