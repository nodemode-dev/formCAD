"""The scene of a JT file: nodes, what hangs on them (place, material), and their properties."""

import numpy as np

from app.interchange.jt.box import END, JtError

BASE = "2ac8-11d1-9b6b-0080c7bb5997"
NODES = {
    "10dd1035-" + BASE: "node", "10dd103e-" + BASE: "partition", "10dd101b-" + BASE: "group", "10dd102a-" + BASE: "instance",
    "ce357244-38fb-11d1-a506-006097bdc6e1": "part", "ce357245-38fb-11d1-a506-006097bdc6e1": "assembly", "10dd102c-" + BASE: "levels", "10dd104c-" + BASE: "levels",
    "10dd10f3-" + BASE: "switch", "10dd1059-" + BASE: "shape", "10dd107f-" + BASE: "shape", "10dd1077-" + BASE: "shape", "10dd1046-" + BASE: "shape",
    "98134716-0010-0818-1998-080009835d5a": "shape", "10dd1048-" + BASE: "shape", "d239e7b6-dd77-4289-a07d-b0ee79f79494": "empty", "e40373c1-1ad9-11d3-9daf-00a0c9c7ddc2": "primitives",
}
GROUPS = ("partition", "group", "part", "assembly", "levels", "switch")
MATERIAL, PLACE = "10dd1030-" + BASE, "10dd1083-" + BASE
TEXT, WHOLE, REAL = "10dd106e-" + BASE, "10dd102b-" + BASE, "10dd1019-" + BASE
DATE, LATE, LINK = "ce357246-38fb-11d1-a506-006097bdc6e1", "e0b05be5-fbbd-11d1-a3a7-00aa00d10954", "10dd1004-" + BASE
MAX_OBJECTS = 1_500_000


class Node:
    __slots__ = ("id", "kind", "flags", "attrs", "children", "props", "late", "box", "area", "polygons", "file", "chosen")

    def __init__(self, ident, kind):
        self.id, self.kind = ident, kind
        self.flags = 0
        self.attrs, self.children = (), ()
        self.props, self.late = {}, []
        self.box, self.area, self.polygons = None, None, None
        self.file, self.chosen = "", None

    @property
    def ignored(self):
        return bool(self.flags & 1)


class Late:
    """A property whose value lies in a segment of its own."""

    __slots__ = ("segment", "kind")

    def __init__(self, segment, kind):
        self.segment, self.kind = segment, kind


def number(x):
    return float("%.7g" % x)


def base_node(c, kind):
    n = Node(c.i32(), kind)
    c.version()
    n.flags = c.u32()
    n.attrs = c.many("i", c.count(4))
    return n


def node(c, kind, major):
    n = base_node(c, kind)
    if kind in GROUPS:
        c.version()
        n.children = c.many("i", c.count(4))
    elif kind == "instance":
        c.version()
        n.children = (c.i32(),)
    if kind == "partition":
        if major >= 10:
            c.u8()
        flags = c.i32()
        n.file = c.text()
        n.box = c.many("f", 6)
        n.area = c.f32()
        c.many("i", 4)
        n.polygons = c.many("i", 2)
        if flags & 1 and c.left() >= 24:
            n.box = c.many("f", 6)
    elif kind == "switch":
        c.version()
        n.chosen = c.i32()
    elif kind in ("shape", "empty", "primitives"):
        c.version()
        n.box = c.many("f", 6)
        if major < 10:
            n.box = c.many("f", 6)
        n.area = c.f32()
        c.many("i", 4)
        n.polygons = c.many("i", 2)
    return n


def base_attr(c, major):
    ident = c.i32()
    c.version()
    state = c.u8()
    inhibit = c.u32()
    final = c.u32() if major >= 10 else 0
    return ident, state, inhibit, final


class Material:
    __slots__ = ("state", "inhibit", "final", "rgb", "alpha", "ambient", "specular", "emission", "shine", "props", "late")

    def __init__(self, state, inhibit, final):
        self.state, self.inhibit, self.final = state, inhibit, final
        self.props, self.late = {}, []


def material(c, major):
    ident, state, inhibit, final = base_attr(c, major)
    c.version()
    flags = c.u16()
    short = major < 9 and flags & 1
    m = Material(state, inhibit, final)

    def colour(bit):
        if short and flags & bit:
            v = c.f32()
            return (v, v, v, 1.0)
        return c.many("f", 4)

    m.ambient = colour(2)
    m.rgb = c.many("f", 4)
    m.alpha = min(1.0, max(0.0, m.rgb[3]))
    m.rgb = tuple(min(1.0, max(0.0, x)) if x == x else 0.5 for x in m.rgb[:3])
    m.specular = colour(4)
    m.emission = colour(8)
    m.shine = c.f32()
    return ident, m


class Place:
    __slots__ = ("state", "matrix", "props", "late")

    def __init__(self, state, matrix):
        self.state, self.matrix = state, matrix
        self.props, self.late = {}, []


def place(c, major):
    """Four rows by which a point, written as a row, is multiplied."""
    ident, state, _, _ = base_attr(c, major)
    c.version()
    mask = c.u16()
    M = np.eye(4)
    n = mask.bit_count()
    if n:
        code = "d" if c.left() >= 8 * n else "f"
        v = iter(c.many(code, n))
        for k in range(16):
            if mask & (0x8000 >> k):
                M[k // 4, k % 4] = next(v)
    if not np.all(np.isfinite(M)):
        raise JtError("The place of a part is damaged.")
    return ident, Place(state, M)


def atom(g, c):
    """A property's name or value."""
    ident = c.i32()
    c.version()
    c.u32()
    if g == LATE:
        c.version()
        return ident, Late(c.guid(), c.i32())
    if g == DATE:
        c.version()
        y, mo, d, h, mi, s = c.many("h", 6)
        return ident, "%04d-%02d-%02d %02d:%02d:%02d" % (y, mo + 1, d, h, mi, s)
    if g not in (TEXT, WHOLE, REAL, LINK):
        return ident, None
    c.version()
    if g == TEXT:
        return ident, c.text()
    return ident, number(c.f32()) if g == REAL else c.i32()


class Scene:
    def __init__(self, box):
        self.box = box
        self.nodes, self.materials, self.places = {}, {}, {}
        self.root = None
        self.other = {}
        self.read(box.segment(box.root))

    def read(self, c):
        major, n = self.box.major, 0
        for g, e in self.box.elements(c):
            n += 1
            if n > MAX_OBJECTS:
                raise JtError("The scene has too many objects.")
            e.u8()
            kind = NODES.get(g)
            if kind:
                it = node(e, kind, major)
                self.nodes[it.id] = it
                if self.root is None:
                    self.root = it
            elif g == MATERIAL:
                ident, m = material(e, major)
                self.materials[ident] = m
            elif g == PLACE:
                ident, p = place(e, major)
                self.places[ident] = p
            else:
                self.other[g] = self.other.get(g, 0) + 1
        if self.root is None:
            raise JtError("The scene is empty.")
        atoms = {}
        for g, e in self.box.elements(c):
            if g == END:
                break
            e.u8()
            ident, v = atom(g, e)
            atoms[ident] = v
        c.i16()
        for _ in range(c.count(4)):
            owner = self.owner(c.i32())
            while True:
                k = c.i32()
                if k == 0:
                    break
                key, value = atoms.get(k), atoms.get(c.i32())
                if owner is None or value is None:
                    continue
                if isinstance(value, Late):
                    owner.late.append((str(key or ""), value))
                elif key:
                    owner.props[str(key).rstrip("\0")] = value

    def owner(self, ident):
        return self.nodes.get(ident) or self.materials.get(ident) or self.places.get(ident)


def pairs(c, out):
    """The list of properties of a metadata segment."""
    c.version()
    while c.left() >= 4:
        key = c.text()
        if not key:
            break
        kind = c.u8()
        if kind == 1:
            out[key] = c.text()
        elif kind == 2:
            out[key] = c.i32()
        elif kind == 3:
            out[key] = number(c.f32())
        elif kind == 4:
            y, mo, d, h, mi, s = c.many("h", 6)
            out[key] = "%04d-%02d-%02d %02d:%02d:%02d" % (y, mo + 1, d, h, mi, s)
        elif kind != 0:
            break
    return out
