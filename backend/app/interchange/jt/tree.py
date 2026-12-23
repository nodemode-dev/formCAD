"""From the scene of a JT file to its placed parts: names, places, units, colours, layers and properties."""

import os
import re

import numpy as np

from app.interchange.jt import exact, pmi, scene, shapes
from app.interchange.jt.box import JT_BREP, META, PMI, WIRE, XT_BREP, XT_MULTI, Box, JtError

MM = {
    "millimeters": 1.0, "centimeters": 10.0, "meters": 1000.0, "inches": 25.4, "feet": 304.8, "yards": 914.4, "micrometers": 1e-3, "decimeters": 100.0,
    "kilometers": 1e6, "mils": 0.0254, "miles": 1609344.0,
}
MAX_PLACES = 200_000
MAX_DEPTH = 256
MAX_FILES = 5000
IGNORE, FORCE, FINAL = 4, 2, 1
DIFFUSE = 1 << 6
OWN = re.compile(r"^(JT_|__|PMI|LAYERFILTER|_nTris|LODLabel|BSphere|AdvCompress|Default|MATERIAL_HATCH|LAYER$|SUBNODE$|Chordal$|Angular$|SegLength$|TOOLKIT_|PartitionType$|Translat|Length$|REFSET|CAD_MASS_UNITS$)")
LABELS = {"CAD_MATERIAL": "material", "CAD_PARTNAME": "part_name", "CAD_PART_NAME": "part_name", "Name": "part_name", "CAD_SURFACE_AREA": "surface_area", "CAD_CENTER_OF_GRAVITY": "center_of_gravity"}


def plain(v):
    return str(v).replace("\0", " ").strip()


def title(props):
    """The name before the version and the number of the placement."""
    v = plain(props.get("JT_PROP_NAME", ""))
    m = re.match(r"^(.*?)(\.(?:asm|part))?;[^;:]*;[^;:]*:?$", v, re.S)
    if m:
        v = m.group(1)
    return re.sub(r"[\r\n\t]+", " ", v).strip()


def user_props(*sources):
    """The properties somebody may want to read, without those that steer programs."""
    out = {}
    for props in sources:
        for k, v in props.items():
            k = plain(k).rstrip(":").strip()
            v = plain(v)
            if not k or not v or OWN.match(k):
                continue
            k = LABELS.get(k, k[4:] if k.startswith("CAD_") else k)
            out[re.sub(r"\W+", "_", k).strip("_").lower()] = v
    return out


class Look:
    """What a part inherits on the way down."""

    __slots__ = ("rgb", "alpha", "final", "layer", "unit", "material", "notes")

    def __init__(self, rgb=None, alpha=1.0, final=False, layer="", unit=1.0, material="", notes=()):
        self.rgb, self.alpha, self.final, self.layer, self.unit, self.material, self.notes = rgb, alpha, final, layer, unit, material, notes

    def copy(self):
        return Look(self.rgb, self.alpha, self.final, self.layer, self.unit, self.material, self.notes)


class File:
    """One JT file, read as far as asked."""

    def __init__(self, path, report):
        self.path, self.report = path, report
        self.box = Box(path)
        self.scene = scene.Scene(self.box)
        self.key = os.path.normcase(os.path.realpath(path))
        self.kept, self.meta, self.solid = {}, {}, {}
        self.bad = {}

    def fail(self, what):
        self.bad[what] = self.bad.get(what, 0) + 1

    def shape(self, node):
        """The shape a node leads to, in the units of the file."""
        if node.id in self.kept:
            return self.kept[node.id]
        got = None
        for _, late in node.late:
            if 6 <= late.kind <= 16:
                got = shapes.read(self.box, late.segment)
                break
        self.kept[node.id] = got
        return got

    def about(self, node):
        """The properties of a node with those in its metadata segments, and its annotations."""
        got = self.meta.get(node.id)
        if got is None:
            props, notes = {}, None
            for _, late in node.late:
                if late.kind not in (META, PMI):
                    continue
                try:
                    c = self.box.segment(late.segment)
                    kind = exact.head(c)
                    if kind.startswith("ce357247"):
                        scene.pairs(c, props)
                    elif kind.startswith("ce357249"):
                        notes = pmi.read(c)
                        if notes.partly:
                            self.fail("annotations that could only be read in part")
                except JtError:
                    self.fail("properties or annotations that could not be read")
            got = self.meta[node.id] = (user_props(node.props, props), notes, plain({**props, **node.props}.get("LAYER::", "")))
        return got

    def late(self, node, *kinds):
        return [late.segment for _, late in node.late if late.kind in kinds]


class Part:
    """A part once, however often it is placed."""

    def __init__(self, file, node, unit):
        self.file, self.node, self.unit = file, node, unit
        self.key = (file.key, node.id)
        self.draws = []
        self.props, self.notes, self.layer = file.about(node)

    def exact_segments(self):
        return self.file.late(self.node, XT_BREP, XT_MULTI, JT_BREP)

    def wire_segments(self):
        return self.file.late(self.node, WIRE)


class Placed:
    __slots__ = ("names", "slots", "matrix", "part", "look", "draws")

    def __init__(self, names, slots, matrix, part, look):
        self.names, self.slots, self.matrix, self.part, self.look = names, slots, matrix, part, look
        self.draws = []


class Draw:
    """A shape of a placed part: its node, its place inside the part and its look."""

    __slots__ = ("file", "node", "matrix", "look", "backup")

    def __init__(self, file, node, matrix, look, backup):
        self.file, self.node, self.matrix, self.look, self.backup = file, node, matrix, look, backup


class Tree:
    def __init__(self, path, report):
        self.report = report
        self.folder = os.path.dirname(os.path.realpath(path))
        self.files, self.parts = {}, {}
        self.main = self.open(path)
        self.placed = []
        self.steps = 0
        self.lost, self.hidden, self.deep = {}, 0, 0
        self.unit_name = ""
        root = self.main.scene.root
        self.root_name = title(root.props) or os.path.splitext(os.path.basename(path))[0]
        self.assembly = next((n for n in self.first_levels(root) if n.kind == "assembly"), root)
        self.walk(self.main, root, np.eye(4), Look(), (), (), None, 0, frozenset())

    def first_levels(self, node):
        yield node
        for i in node.children[:1]:
            sub = self.main.scene.nodes.get(i)
            if sub is not None and sub is not node:
                yield sub

    def open(self, path):
        key = os.path.normcase(os.path.realpath(path))
        if key not in self.files:
            if len(self.files) >= MAX_FILES:
                raise JtError("The assembly refers to too many files.")
            self.files[key] = File(path, self.report)
        return self.files[key]

    def beside(self, file, name):
        """A part file named by an assembly: at the place it names, or by its name in the folder of the assembly."""
        name = name.replace("\\", "/").strip("\0 ")
        base = os.path.dirname(file.path)
        for at in (os.path.join(base, name), os.path.join(base, os.path.basename(name)), os.path.join(self.folder, os.path.basename(name))):
            full = os.path.realpath(at)
            if full.startswith(self.folder + os.sep) and full.lower().endswith(".jt") and os.path.isfile(full):
                return full
        return None

    def dress(self, file, node, M, look):
        """Place and look after the attributes of a node."""
        named = plain(node.props.get("JT_PROP_MEASUREMENT_UNITS", "")).lower()
        if named in MM:
            look.unit = MM[named]
            self.unit_name = self.unit_name or named
        layer = plain(node.props.get("LAYER::", node.props.get("LAYER", "")))
        if layer:
            look.layer = layer
        for a in node.attrs:
            p = file.scene.places.get(a)
            if p is not None:
                if not p.state & IGNORE:
                    A = p.matrix.T.copy()
                    if abs(A[3, 3] - 1.0) > 1e-9 and abs(A[3, 3]) > 1e-12:
                        A = A / A[3, 3]
                    A[:3, 3] *= look.unit
                    M = M @ A
                continue
            m = file.scene.materials.get(a)
            if m is None or m.state & IGNORE or m.inhibit & DIFFUSE or (look.final and not m.state & FORCE):
                continue
            look.rgb, look.alpha = m.rgb, m.alpha
            name = plain(m.props.get("JT_PROP_NAME", ""))
            look.material = name.split(";")[0] or look.material
            if m.final & DIFFUSE or (file.box.major < 10 and m.state & FINAL):
                look.final = True
        return M, look

    def walk(self, file, node, M, look, names, slots, here, depth, above, named=False):
        self.steps += 1
        if node.ignored:
            self.hidden += 1
            return
        if depth > MAX_DEPTH or self.steps > 20 * MAX_PLACES or len(self.placed) >= MAX_PLACES or (file.key, node.id) in above:
            self.deep += 1
            return
        above = above | {(file.key, node.id)}
        M, look = self.dress(file, node, M, look.copy())
        if node.kind == "partition" and depth and not node.children and node.file:
            found = self.beside(file, node.file)
            if found is None:
                name = plain(node.file)
                self.lost[name] = self.lost.get(name, 0) + 1
                return
            try:
                sub = self.open(found)
            except (JtError, OSError) as err:
                self.report.warn("%s could not be read: %s" % (os.path.basename(found), err))
                return
            self.walk(sub, sub.scene.root, M, look, names, slots, here, depth + 1, above)
            return
        if node.kind == "shape":
            if here is None:
                here = self.place(file, node, names or (self.root_name,), slots, M, look)
            here.draws.append(Draw(file, node, np.linalg.solve(here.matrix, M) if here.matrix is not M else np.eye(4), look, []))
            return
        if node.kind in ("empty", "primitives", "node"):
            if node.kind == "primitives":
                file.fail("shapes given as simple bodies (boxes, cylinders) without triangles")
            return
        if node is not self.assembly and file.late(node, PMI, META):
            said = self.said(file, node)
            if said:
                look.notes = said
        own = title(node.props)
        if not named and not own and node.kind in ("assembly", "part"):
            own = file.about(node)[0].get("part_name", "")
        if own and not named and names[-1:] != (own,):
            names = names + (own,)
        named = bool(own) and node.kind == "instance"
        if node.kind == "part" or file.late(node, XT_BREP, XT_MULTI, JT_BREP, WIRE):
            here = self.place(file, node, names or (self.root_name,), slots, M, look)
        nodes = file.scene.nodes
        kids = [nodes[i] for i in node.children if i in nodes]
        if node.kind == "levels":
            kids = kids[:1] if here is None else self.levels(file, kids, M, look, names, slots, here, depth, above)
        elif node.kind == "switch":
            kids = [nodes[node.children[node.chosen]]] if node.chosen is not None and 0 <= node.chosen < len(node.children) and node.children[node.chosen] in nodes else []
        many = len(node.children) > 1
        for i, kid in enumerate(kids):
            self.walk(file, kid, M, look, names, slots + ((i,) if many and node.kind != "levels" else ()), here, depth + 1, above, named)

    def said(self, file, node):
        """The annotations of a node in words."""
        notes = file.about(node)[1]
        return tuple(t for t in map(pmi.phrase, notes.notes) if t) if notes is not None else ()

    def levels(self, file, kids, M, look, names, slots, here, depth, above):
        """The finest level is taken; the others stand by in case it cannot be read."""
        if not kids:
            return []
        before = len(here.draws)
        self.walk(file, kids[0], M, look, names, slots, here, depth + 1, above)
        made = here.draws[before:]
        if len(kids) > 1 and made:
            for kid in kids[1:]:
                at = len(here.draws)
                self.walk(file, kid, M, look, names, slots, here, depth + 1, above)
                made[0].backup.append(here.draws[at:])
                del here.draws[at:]
        return []

    def place(self, file, node, names, slots, M, look):
        key = (file.key, node.id)
        part = self.parts.get(key)
        if part is None:
            part = self.parts[key] = Part(file, node, look.unit)
        if part.layer and not look.layer:
            look.layer = part.layer
        it = Placed(names, slots, M, part, look)
        self.placed.append(it)
        return it
