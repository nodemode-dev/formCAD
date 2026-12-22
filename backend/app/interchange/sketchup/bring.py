"""A SketchUp scene as a FormCAD drawing: mesh bodies with their layer and colour, lines, texts and groups."""

import copy
import os

import numpy as np

from app.doc import groups as grouping
from app.doc import tables as T
from app.doc.entities import MText, Polyline3d
from app.interchange.acis import earcut
from app.interchange.errors import InterchangeError
from app.interchange.sketchup import read
from app.meshes import core
from app.meshes import store as mesh_store
from app.meshes.core import Mesh, MeshError
from app.param.units import INSUNITS_MM, mm_per_unit
from app.render import looks

INCH = 25.4
UNITS = {0: 1, 1: 2, 2: 4, 3: 5, 4: 6}
MAX_PLACES = 200000
MAX_DEPTH = 64
MAX_BODIES = 1000
MAX_TRIANGLES = 12_000_000
MAX_LINES = 20000
WHITE = (255, 255, 255)
SAID = {"CImage": "picture placed as an entity", "CConstructionLine": "guide line", "CConstructionPoint": "guide point", "CDimensionLinear": "dimension", "CDimensionRadial": "dimension", "CSectionPlane": "section plane"}


def frame(m) -> np.ndarray:
    """Thirteen numbers: three axes, the origin and the divisor."""
    M = np.eye(4)
    w = m[12] if m[12] else 1.0
    M[:3, 0], M[:3, 1], M[:3, 2], M[:3, 3] = m[0:3], m[3:6], m[6:9], np.asarray(m[9:12])
    M[:3] /= w
    return M


def flat(pts, rings):
    """The rings of one face in its own plane."""
    outer = pts[rings[0]]
    nxt = np.roll(outer, -1, axis=0)
    n = np.cross(outer - outer[0], nxt - outer[0]).sum(axis=0)
    size = float(np.linalg.norm(n))
    if size < 1e-14:
        return None
    n /= size
    axis = int(np.argmin(np.abs(n)))
    u = np.cross(n, np.eye(3)[axis])
    u /= np.linalg.norm(u)
    v = np.cross(n, u)
    return u, v


def cut_up(pts, rings):
    """Triangles of a flat face with holes, as numbers into `pts`; None when it cannot be cut."""
    def area(r):
        return sum(pts[a][0] * pts[b][1] - pts[b][0] * pts[a][1] for a, b in zip(r, r[1:] + r[:1]))

    turned = [r if (area(r) > 0) == (i == 0) else r[::-1] for i, r in enumerate(rings)]
    if len(rings) == 1 and len(rings[0]) == 4:
        r = turned[0]
        turn = [(pts[b][0] - pts[a][0]) * (pts[c][1] - pts[b][1]) - (pts[b][1] - pts[a][1]) * (pts[c][0] - pts[b][0]) for a, b, c in zip(r, r[1:] + r[:1], r[2:] + r[:2])]
        if min(turn) > 0:
            return [[r[0], r[1], r[2]], [r[0], r[2], r[3]]]
    order = [i for r in turned for i in r]
    want = sum(area(r) for r in turned)
    try:
        import manifold3d

        got = manifold3d.triangulate([np.asarray([pts[i] for i in r], dtype=np.float64) for r in turned])
        out = [[order[i] for i in t] for t in got.tolist()]
        if out and abs(sum(area(t) for t in out) - want) <= 1e-6 * abs(want):
            return out
    except (ImportError, ValueError, RuntimeError, TypeError):
        pass
    if len(order) > 2000:
        return None
    try:
        return [list(t) for t in earcut(pts, rings[0], rings[1:])]
    except (ValueError, IndexError, RuntimeError, RecursionError):
        return None


def triangles(part, report_bad) -> dict:
    """Triangles of a part by material and layer; hidden faces stay out."""
    pts = np.asarray(part.points, dtype=np.float64).reshape(-1, 3)
    out = {}
    for f in part.faces:
        if f.hidden:
            continue
        rows = out.setdefault((f.material, f.layer), [])
        rings = [r for r in f.rings if len(r) >= 3]
        if not rings:
            continue
        if len(rings) == 1 and len(rings[0]) == 3:
            rows.append(rings[0])
            continue
        axes = flat(pts, rings)
        if axes is None:
            continue
        flat_pts, local, back = [], [], []
        for r in rings:
            q = pts[r]
            at = len(flat_pts)
            flat_pts.extend(zip((q @ axes[0]).tolist(), (q @ axes[1]).tolist()))
            back.extend(r)
            local.append(list(range(at, at + len(r))))
        cut = cut_up(flat_pts, local)
        if cut is None:
            report_bad()
            continue
        rows.extend([back[i] for i in t] for t in cut)
    return {k: np.asarray(v, dtype=np.int64).reshape(-1, 3) for k, v in out.items() if v}


def chains(lines) -> list:
    """Loose edges joined end to end, by layer."""
    out = []
    by = {}
    for a, b, layer in lines:
        by.setdefault(layer, []).append((a, b))
    for layer, rows in by.items():
        near = {}
        for i, (a, b) in enumerate(rows):
            near.setdefault(a, []).append(i)
            near.setdefault(b, []).append(i)
        used = [False] * len(rows)

        def walk(i, at):
            path = [at]
            while i is not None:
                used[i] = True
                at = rows[i][1] if rows[i][0] == at else rows[i][0]
                path.append(at)
                step = near[at]
                i = next((j for j in step if not used[j]), None) if len(step) == 2 else None
            return path

        for ends in (True, False):
            for i, (a, b) in enumerate(rows):
                if used[i]:
                    continue
                if ends:
                    start = a if len(near[a]) != 2 else b if len(near[b]) != 2 else None
                    if start is None:
                        continue
                else:
                    start = a
                out.append((walk(i, start), layer))
    return out


class Tree:
    def __init__(self, scene, report):
        self.scene = scene
        self.report = report
        self.rows = []
        self.deep = 0
        self.hidden = 0
        self.missing = 0

    def walk(self, part, M, names, slots, mat, layer, seen) -> None:
        self.rows.append((names, slots, M, part, mat, layer))
        for i, p in enumerate(part.places):
            if p.hidden or not self.shown(p.layer):
                self.hidden += 1
                continue
            sub = self.scene.parts.get(p.part)
            if sub is None:
                self.missing += 1
                continue
            if p.part in seen or len(seen) >= MAX_DEPTH or len(self.rows) >= MAX_PLACES:
                self.deep += 1
                continue
            self.walk(sub, M @ frame(p.matrix), names + (p.name or sub.name or "Component",), slots + (i,), p.material or mat, p.layer or layer, seen | {p.part})

    def shown(self, layer) -> bool:
        return self.scene.layers.get(layer, ("", True))[1]


def drawing(path: str, report, target=None, options=None):
    from app.doc.model import Drawing

    scene = read.load(path)
    if target is not None:
        code = int(target.header.get("INSUNITS", 0) or 0)
        code = code if code in INSUNITS_MM else (4 if target.metric else 1)
    else:
        code = UNITS.get(scene.unit, 1)
    d = Drawing(code not in (1, 2, 3, 10))
    d.header["INSUNITS"] = code
    names = {}
    for key, (nm, on) in scene.layers.items():
        names[key] = clean = "".join(c for c in nm if c.isprintable() and c not in '<>/\\":;?*|,=`').strip() or "Layer0"
        if not d.tables["layers"].has(clean):
            d.table_set("layers", T.new_layer(clean, on=bool(on)))
    tree = Tree(scene, report)
    tree.walk(scene.root, np.eye(4), (), (), None, None, frozenset())
    Fill(d, scene, tree, names, os.path.splitext(os.path.basename(path))[0], report).run()
    if not list(d.entities("model")):
        raise InterchangeError("The SketchUp file holds no faces, lines or texts that can be shown.", "empty")
    report.note("SketchUp file saved by version %s." % (scene.version or "unknown"))
    report.note("Faces come in as triangle meshes; groups and components are placed one by one and kept as groups.")
    if report.counts.get("pictures"):
        report.note("Pictures come in at their true size; how a picture was moved or turned on a face is not read.")
    bare = scene.textures - len(scene.pictures)
    if bare > 0:
        report.note("%d material%s a picture that is not read; its average colour is used." % (bare, " has" if bare == 1 else "s have"))
    for cls, n in scene.other.items():
        report.drop(SAID.get(cls, "SketchUp object of an unknown kind"), n)
    if tree.hidden:
        report.drop("hidden group or component", tree.hidden)
    if tree.missing:
        report.drop("component whose definition is missing", tree.missing)
    if tree.deep:
        report.warn("%d components were left out: too many or placed inside themselves." % tree.deep)
    if scene.cut:
        report.warn("The file was read up to an object that is not known; what comes after it is missing (%s)." % scene.cut)
    return d


class Fill:
    def __init__(self, d, scene, tree, names, stem, report):
        self.d, self.scene, self.tree, self.names, self.stem, self.report = d, scene, tree, names, stem, report
        self.s = mm_per_unit(d)
        self.bad = 0
        self.made = {}
        self.skins = {}

    def note_bad(self) -> None:
        self.bad += 1

    def layer(self, key, fallback) -> str:
        nm = self.names.get(key)
        if nm in (None, "Layer0") and fallback is not None:
            nm = self.names.get(fallback, nm)
        return nm if nm and self.d.tables["layers"].has(nm) else "0"

    def depth(self) -> int:
        rows = [slots for _n, slots, _M, part, _m, _l in self.tree.rows if part.faces]
        top = max((len(s) for s in rows), default=0)
        for depth in range(top, 0, -1):
            if len({s[:depth] for s in rows}) <= MAX_BODIES:
                return depth
        return 1 if len({s[:1] for s in rows}) <= 4 * MAX_BODIES else 0

    def run(self) -> None:
        depth = self.depth()
        cache, bags, total = {}, {}, 0
        for names, slots, M, part, mat, layer in self.tree.rows:
            if not part.points:
                self.texts(part, M, layer, slots)
                continue
            if id(part) not in cache:
                cache[id(part)] = (np.asarray(part.points, dtype=np.float64).reshape(-1, 3), triangles(part, self.note_bad), chains([x for x in part.lines if self.tree.shown(x[2])]))
            pts, tris, runs = cache[id(part)]
            world = (pts @ M[:3, :3].T + M[:3, 3]) * INCH
            flip = np.linalg.det(M[:3, :3]) < 0
            for (fm, fl), t in tris.items():
                if not self.tree.shown(fl):
                    continue
                total += len(t)
                if total > MAX_TRIANGLES:
                    raise InterchangeError("The model holds more than %d million triangles once its components are placed." % (MAX_TRIANGLES // 1_000_000), "too_large")
                key = (slots[:depth], fm or mat, self.layer(fl, layer))
                bags.setdefault(key, (names[:depth], []))[1].append((world, t[:, ::-1] if flip else t))
            self.lines(runs, world, layer, slots)
            self.texts(part, M, layer, slots)
        for (slots, mat, layer), (names, rows) in bags.items():
            self.body(slots, mat, layer, names, rows)
        self.groups()
        if self.bad:
            self.report.drop("face that could not be cut into triangles", self.bad)

    def body(self, slots, mat, layer, names, rows) -> None:
        at, vs, ts = 0, [], []
        for v, t in rows:
            vs.append(v)
            ts.append(t + at)
            at += len(v)
        try:
            m = core.compact(Mesh(np.concatenate(vs), np.concatenate(ts)))
            ent = mesh_store.new_body(self.d, m, " / ".join(names) or self.stem, {"op": "import", "format": "skp"}, self.s)
        except (MeshError, ValueError) as err:
            self.report.warn("A mesh was left out: %s" % err)
            return
        rgb = (self.scene.materials.get(mat) or (None, None))[1] or WHITE
        ent.rgb = [c / 255.0 for c in rgb]
        ent.skin = self.skin(mat, rgb)
        ent.layer = layer
        self.d.add_entity(ent, "model")
        self.made.setdefault(slots, (names, []))[1].append(ent.handle)
        self.report.count("meshes")

    def skin(self, mat, rgb) -> dict:
        """See-through materials and pictures of the file as the look of a whole body."""
        if mat not in self.skins:
            name, _rgb, see = self.scene.materials.get(mat) or ("", WHITE, 1.0)
            held = self.scene.pictures.get(mat)
            look = {}
            if held:
                data, size, title = held
                try:
                    p = looks.put_picture(self.d, data, title)
                    look["picture"] = {**p, "size": [float(v) * INCH / self.s for v in size]}
                    self.report.count("pictures")
                except (looks.LookError, ValueError) as err:
                    self.report.warn("A picture was left out: %s" % err)
            if look or see < 1.0:
                base = "#ffffff" if look else "#%02x%02x%02x" % tuple(rgb)
                look["material"] = {"name": looks.clean_name(name).lstrip("@ ").strip() or "Material", "base_color": base, "opacity": see, "roughness": 0.6}
            try:
                self.skins[mat] = {looks.WHOLE: looks.clean(look)} if look else {}
            except (looks.LookError, ValueError) as err:
                self.report.warn("A material was left out: %s" % err)
                self.skins[mat] = {}
        return copy.deepcopy(self.skins[mat])

    def lines(self, runs, world, layer, slots) -> None:
        for path, own in runs:
            if self.report.counts.get("lines", 0) >= MAX_LINES:
                self.report.drop("loose line beyond the first %d" % MAX_LINES)
                continue
            pts = (world[path] / self.s).tolist()
            closed = len(pts) > 3 and path[0] == path[-1]
            e = Polyline3d(points=pts[:-1] if closed else pts, closed=closed)
            e.layer = self.layer(own, layer)
            try:
                self.d.add_entity(e, "model")
            except ValueError:
                continue
            self.report.count("lines")

    def texts(self, part, M, layer, slots) -> None:
        for p, words, own in part.texts:
            if not words.strip():
                continue
            q = (M[:3, :3] @ np.asarray(p) + M[:3, 3]) * INCH / self.s
            words = words.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}").replace("\r\n", "\n").replace("\r", "\n")
            e = MText(position=q.tolist(), height=0.35 * INCH / self.s, contents=words)
            e.layer = self.layer(own, layer)
            self.d.add_entity(e, "model")
            self.report.count("texts")

    def groups(self) -> None:
        by = {}
        for slots, (names, hs) in self.made.items():
            if slots:
                by.setdefault(slots[:1], (names[0], []))[1].extend(hs)
        serial = {}
        for _slot, (name, hs) in by.items():
            if len(hs) < 2:
                continue
            base = name if grouping.valid_name(name) else "Component"
            n = serial[base] = serial.get(base, 0) + 1
            nm = base if n == 1 else "%s (%d)" % (base, n)
            while self.d.tables[grouping.TABLE].has(nm):
                n = serial[base] = n + 1
                nm = "%s (%d)" % (base, n)
            grouping.create(self.d, hs, nm)
            self.report.count("groups")
