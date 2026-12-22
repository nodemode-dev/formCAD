"""A JT file as a FormCAD drawing: solids where the file has exact geometry, meshes elsewhere, curves, and what is written beside them."""

import os
import tempfile

import numpy as np

from app.doc import tables as T
from app.doc.entities import Polyline3d
from app.doc.kinds.nurbscurve import NurbsCurve
from app.interchange.brep import assemble, bring, stepout
from app.interchange.brep import model as B
from app.interchange.errors import InterchangeError
from app.interchange.jt import exact
from app.interchange.jt.box import JT_BREP, JtError
from app.interchange.jt.tree import Tree
from app.interchange.sketchup.bring import Fill as Scene3d
from app.interchange.solidworks.bring import carry_properties
from app.interchange.xt import read as xt
from app.meshes import core
from app.meshes import store as mesh_store
from app.meshes.core import Mesh, MeshError
from app.param.units import mm_per_unit

DOCUMENT = {"millimeters": "mm", "centimeters": "cm", "meters": "m", "inches": "in", "feet": "ft", "kilometers": "km", "mils": "mil"}
MAX_BODIES = 4000
MAX_TRIANGLES = 12_000_000
MAX_LINES = 20_000
MAX_SAID = 500
GREY = (0.7, 0.7, 0.7)
FAULTS = xt.FAULTS + (JtError,)


def rigid(M):
    R = M[:3, :3]
    return np.abs(R.T @ R - np.eye(3)).max() < 1e-6 and np.linalg.det(R) > 0


def many(n, one, more=None):
    return "%d %s" % (n, one if n == 1 else more or one + "s")


class Solids:
    """The exact bodies of each part, read once."""

    def __init__(self, report):
        self.report = report
        self.made, self.data = {}, {}
        self.bad = 0

    def shared(self, file, segment):
        key = (file.key, segment)
        if key not in self.data:
            held = exact.Xt(file.box.segment(segment))
            bodies = []
            if held.data is not None:
                root, _ = xt.tree(held.data, self.report)
                bodies = [b for _, M, node, _ in assemble.leaves(root) for b in node.bodies if np.allclose(M, np.eye(4))]
            self.data[key] = (held.bodies, bodies)
        return self.data[key]

    def of(self, part):
        if part.key not in self.made:
            try:
                got = self.read(part)
                if got and not self.fits(part, got):
                    self.report.warn('The solid of "%s" and its triangles do not have the same size; the triangles were taken.' % (part.props.get("part_name") or "a part"))
                    got = []
            except FAULTS:
                self.bad += 1
                got = []
            self.made[part.key] = got
        return self.made[part.key]

    def read(self, part):
        file, whole, wanted = part.file, [], None
        for segment in part.exact_segments():
            if file.box.toc.get(segment, (0, 0, 0))[2] == JT_BREP:
                whole += exact.boundary(file.box.segment(segment), part.unit)
                continue
            names, bodies = self.shared(file, segment)
            if bodies:
                whole += bodies
                held = names
            else:
                wanted = names
        if wanted and whole and len(held) == len(whole) and set(wanted) < set(held):
            whole = [b for name, b in zip(held, whole) if name in set(wanted)]
        return whole

    @staticmethod
    def fits(part, bodies):
        """Solid and triangles of one part must be of one size, or their units were not understood."""
        boxes = [d.node.box for d in part.draws if d.node.box is not None and d.look.unit]
        pts = [e.v0.p for b in bodies for f in b.faces() for lp in f.loops for e, _ in lp.edges]
        if not boxes or len(pts) < 3:
            return True
        a = np.array(boxes, dtype=float).reshape(-1, 2, 3) * part.unit
        want = float(np.linalg.norm(a[:, 1].max(axis=0) - a[:, 0].min(axis=0)))
        p = np.array(pts)
        have = float(np.linalg.norm(p.max(axis=0) - p.min(axis=0)))
        return want < 1e-9 or 0.4 < have / want < 1.6


class Work:
    def __init__(self, tree, path, report, target, options):
        self.tree, self.path, self.report, self.target, self.options = tree, path, report, target, options
        self.stem = os.path.splitext(os.path.basename(path))[0]
        self.unit = DOCUMENT.get(tree.unit_name, "mm")
        self.solids = Solids(report)
        self.failed = self.coarse = self.bent = 0
        self.local, self.made = {}, {}

    def run(self):
        for p in self.tree.placed:
            p.part.draws = p.part.draws or p.draws
        solid, rest = [], []
        for p in self.tree.placed:
            if self.solids.of(p.part):
                if rigid(p.matrix):
                    solid.append(p)
                    continue
                self.bent += 1
            rest.append(p)
        d = None
        for again in (True, False):
            if not solid:
                break
            meshed = any(q.node.polygons and not p.part.wire_segments() for p in rest for q in p.draws)
            try:
                d = self.exact(solid, self.target is None and not meshed and len(solid) > 1)
                break
            except InterchangeError as err:
                unfit = self.unfit(solid) if again else set()
                if not unfit:
                    self.report.warn("The solids could not be built (%s), so their triangles were taken." % err.message.rstrip("."))
                    rest = self.tree.placed
                    break
                self.solids.bad += len(unfit)
                rest += [p for p in solid if p.part.key in unfit]
                solid = [p for p in solid if p.part.key not in unfit]
        if d is None:
            d = bring.blank(self.target, self.unit)
        self.d, self.scale = d, mm_per_unit(d)
        self.fill(rest)
        self.curves()
        return d

    def unfit(self, placed):
        """The parts whose solid cannot be handed on, so that one of them does not cost all the others."""
        out, seen = set(), set()
        with tempfile.TemporaryDirectory(prefix="fcjt_") as tmp:
            for p in placed:
                if p.part.key in seen:
                    continue
                seen.add(p.part.key)
                try:
                    stepout.write(os.path.join(tmp, "part.step"), B.Node("part", self.solids.of(p.part)), 1e-5, "mm")
                except FAULTS:
                    out.add(p.part.key)
        return out

    def exact(self, placed, assembly):
        kids = [B.Node(" / ".join(p.names[1:]) or p.names[0], self.dressed(p), [], p.matrix[:3], ("jt",) + p.part.key) for p in placed]
        root = B.Node(self.tree.root_name, [], kids)
        if not assembly:
            for k, p in zip(kids, placed):
                k.bodies = [self.named(b, k.name if len(k.bodies) == 1 else "") for b in k.bodies]
                k.key = None
            if len(kids) == 1 and np.allclose(placed[0].matrix, np.eye(4)):
                root = B.Node(kids[0].name, kids[0].bodies)
            d = bring.drawing(root, self.path, "jt", self.report, self.target, self.options, self.unit)
            if len(placed) == 1:
                for e in d.entities("model"):
                    self.mark(d, e, placed[0])
            return d
        d = assemble.assembly(root, self.path, "jt", self.report, self.options, self.unit)
        from app.assembly import props as aprops
        from app.assembly import store

        for rec in store.components(d):
            p = placed[int(rec["n"]) - 1]
            props = {}
            for key, v in {**p.part.props, **({"annotations": "; ".join(p.look.notes)} if p.look.notes else {}), **({"layer": p.look.layer} if p.look.layer else {})}.items():
                try:
                    props[aprops.key_of(key)] = aprops.clean_value(v[:MAX_SAID])
                except aprops.PropError:
                    continue
            store.put(d, {**rec, "props": {**(rec.get("props") or {}), **props}})
            for h in list(d.spaces.get(rec["embedded"]["space"], [])):
                self.mark(d, d.ents[h], p)
        return d

    def mark(self, d, e, p):
        rgb = self.colour(p)
        if rgb is not None and not (e.rgb and len(self.solids.of(p.part)) > 1):
            e.rgb = list(rgb)
        self.layer(d, e, p.look.layer)
        e.source = {**e.source, **self.about(p)}

    @staticmethod
    def named(body, name):
        if not name:
            return body
        out = B.Body(name, body.lumps, body.sheets, body.wires, body.rgb, body.layer)
        out.extra = body.extra
        return out

    def dressed(self, p):
        """The bodies of a part. When it has one shape for each body, each body takes the colour of its shape."""
        bodies = self.solids.of(p.part)
        looks = [q.look.rgb for q in p.draws if q.node.polygons]
        out = []
        for i, b in enumerate(bodies):
            c = B.Body(b.name or p.names[-1] + (" %d" % (i + 1) if len(bodies) > 1 else ""), b.lumps, b.sheets, b.wires, b.rgb, b.layer)
            c.extra = b.extra
            if len(looks) == len(bodies) and looks[i] is not None:
                c.rgb = looks[i]
            out.append(c)
        return out

    @staticmethod
    def colour(p):
        seen = [(q.node.polygons[1] if q.node.polygons else 0, q.look.rgb) for q in p.draws if q.look.rgb is not None]
        return max(seen)[1] if seen else p.look.rgb

    def about(self, p):
        out = {"path": [n[:200] for n in p.names]}
        if p.part.props:
            out["properties"] = {k: v[:MAX_SAID] for k, v in list(p.part.props.items())[:60]}
        if p.look.notes:
            out["annotations"] = [t[:MAX_SAID] for t in p.look.notes[:200]]
        material = p.part.props.get("material") or p.look.material
        if material:
            out["material"] = material[:120]
        return out

    def layer(self, d, e, name):
        clean = "".join(c for c in name if c.isprintable() and c not in '<>/\\":;?*|,=`').strip()[:200]
        if not clean:
            e.layer = "0"
            return
        if not d.tables["layers"].has(clean):
            d.table_set("layers", T.new_layer(clean))
        e.layer = clean

    def shape(self, draw):
        """Points in millimetres of the file's part and triangles, tied together where the file repeats a point."""
        key = (draw.file.key, draw.node.id)
        if key in self.local:
            return self.local[key]
        try:
            s = draw.file.shape(draw.node)
        except JtError:
            s = None
        if s is not None and s.kind == "mesh" and len(s.triangles):
            v, back = np.unique(s.points * draw.look.unit, axis=0, return_inverse=True)
            t = back.reshape(-1)[s.triangles]
            t = t[(t[:, 0] != t[:, 1]) & (t[:, 1] != t[:, 2]) & (t[:, 0] != t[:, 2])]
            got = ("mesh", v, t, None)
        elif s is not None and len(s.points):
            got = (s.kind, s.points * draw.look.unit, None, s.runs)
        else:
            got = None
        self.local[key] = got
        return got

    def draws(self, p):
        """What can be drawn of a placed part; a coarser level where the finest cannot be read."""
        for q in p.draws:
            got = self.shape(q)
            if got is not None:
                yield q, got
                continue
            for level in q.backup:
                row = [(r, self.shape(r)) for r in level]
                if row and all(g is not None for _, g in row):
                    self.coarse += 1
                    yield from row
                    break
            else:
                self.failed += 1

    def depth(self, placed):
        top = max((len(p.slots) for p in placed), default=0)
        for depth in range(top, 0, -1):
            if len({p.slots[:depth] for p in placed}) <= MAX_BODIES:
                return depth
        return 0

    def fill(self, placed):
        merge = self.depth(placed) if len(placed) > MAX_BODIES else None
        bags, total = {}, 0
        for n, p in enumerate(placed):
            exact_lines = bool(p.part.wire_segments())
            for q, (kind, v, t, runs) in self.draws(p):
                M = p.matrix @ q.matrix
                world = v @ M[:3, :3].T + M[:3, 3]
                look = (q.look.rgb, round(q.look.alpha, 2), q.look.layer)
                if kind == "mesh":
                    total += len(t)
                    if total > MAX_TRIANGLES:
                        raise InterchangeError("The model holds more than %d million triangles once its parts are placed." % (MAX_TRIANGLES // 1_000_000), "too_large")
                    key = (n if merge is None else p.slots[:merge], look)
                    bags.setdefault(key, (p, []))[1].append((world, t[:, ::-1] if np.linalg.det(M[:3, :3]) < 0 else t))
                elif kind == "lines" and not exact_lines:
                    self.lines(p, world, runs, look)
                elif kind == "points":
                    self.points(p, world, look)
        for (_, look), (p, rows) in bags.items():
            self.body(p, rows, look, merge)
        self.groups()

    def body(self, p, rows, look, merge):
        at, vs, ts = 0, [], []
        for v, t in rows:
            vs.append(v)
            ts.append(t + at)
            at += len(v)
        names = p.names if merge is None else p.names[:merge + 1]
        self.keep(p, core.compact(Mesh(np.concatenate(vs), np.concatenate(ts))), names, look, False)

    def points(self, p, world, look):
        self.keep(p, Mesh(world, np.zeros((0, 3), dtype=np.int64)), p.names, look, True)

    def keep(self, p, mesh, names, look, points):
        source = {"op": "import", "format": "jt", "file": self.stem, **self.about(p), "place": [round(float(x), 12) for x in p.matrix[:3].ravel()]}
        try:
            e = mesh_store.new_body(self.d, mesh, " / ".join(names[1:]) or names[0], source, self.scale, points)
        except (MeshError, ValueError) as err:
            self.report.warn("A mesh was left out: %s" % err)
            return
        rgb, alpha, layer = look
        e.rgb = list(rgb or GREY)
        if alpha < 1.0:
            e.transparency = min(90, int(round(100 * (1.0 - alpha))))
        self.layer(self.d, e, layer)
        self.d.add_entity(e, "model")
        self.made.setdefault(p.slots, (p.names, []))[1].append(e.handle)
        self.report.count("point clouds" if points else "meshes")

    def lines(self, p, world, runs, look):
        for run in runs:
            if self.report.counts.get("lines", 0) >= MAX_LINES:
                self.report.drop("line beyond the first %d" % MAX_LINES)
                continue
            pts = (world[run] / self.scale).tolist()
            closed = len(pts) > 3 and pts[0] == pts[-1]
            e = Polyline3d(points=pts[:-1] if closed else pts, closed=closed)
            self.add(e, p, look, "lines")

    def add(self, e, p, look, what):
        self.layer(self.d, e, look[2])
        if look[0] is not None:
            e.color = "#%02X%02X%02X" % tuple(int(round(255 * c)) for c in look[0])
        try:
            self.d.add_entity(e, "model")
        except ValueError:
            self.report.drop("line without size")
            return
        self.report.count(what)

    def curves(self):
        """Wireframes: the exact curves of parts that have them."""
        kept = {}
        for p in self.tree.placed:
            for segment in p.part.wire_segments():
                key = (p.part.file.key, segment)
                if key not in kept:
                    try:
                        kept[key] = exact.wires(p.part.file.box.segment(segment), p.part.unit)
                    except FAULTS:
                        kept[key] = []
                        self.report.warn('The curves of "%s" could not be read.' % (p.names[-1] if p.names else "a part"))
                look = (self.colour(p), 1.0, p.look.layer)
                for g in kept[key]:
                    if self.report.counts.get("curves", 0) >= MAX_LINES:
                        self.report.drop("curve beyond the first %d" % MAX_LINES)
                        continue
                    poles = (np.asarray(g["poles"]) @ p.matrix[:3, :3].T + p.matrix[:3, 3]) / self.scale
                    e = NurbsCurve(name=p.names[-1] if p.names else "")
                    e.set_record({"degree": g["deg"], "poles": poles.tolist(), "weights": [] if g["weights"] is None else np.asarray(g["weights"]).tolist(), "knots": g["knots"], "mults": g["mults"]})
                    e.source = {"op": "import", "format": "jt"}
                    self.add(e, p, look, "curves")

    def groups(self):
        """Bodies that belong to one entry of the tree stay together as a group."""
        if len(self.made) < 2:
            return
        top = 0
        while len({s[:top + 1] for s in self.made}) == 1 and top < 64:
            top += 1
        made = {}
        for slots, (names, handles) in self.made.items():
            row = made.setdefault(slots[top:] or (0,), ((names[top + 1:top + 2] or names[-1:]), []))
            row[1].extend(handles)
        self.made = made
        Scene3d.groups(self)


def drawing(path, report, target=None, options=None):
    try:
        tree = Tree(path, report)
    except JtError as err:
        raise InterchangeError("The JT file cannot be read: %s" % err, "damaged")
    work = Work(tree, path, report, target, options)
    d = work.run()
    if tree.lost:
        for name, n in tree.lost.items():
            report.drop("component " + name, n)
        report.warn("%s could not be found in the folder of the assembly: %s." % (many(len(tree.lost), "part file"), ", ".join(sorted(tree.lost)[:12])))
    from app.assembly import store

    if not list(d.entities("model")) and not store.components(d):
        if tree.lost:
            raise InterchangeError("None of the parts of this assembly were found. Put the part files in the same folder as the assembly, and open it again. It needs: %s." % ", ".join(sorted(tree.lost)[:12]), "missing")
        if work.failed or any(f.bad for f in tree.files.values()):
            raise InterchangeError("The shapes in the JT file could not be read. It is damaged, or it uses a coding that FormCAD does not know.", "damaged")
        raise InterchangeError("The JT file holds no solids, triangles or curves that can be shown.", "empty")
    tell(d, tree, work, report, target)
    return d


def tell(d, tree, work, report, target):
    main = tree.main
    report.notes = [t for t in report.notes if " a colour." not in t]
    writer = " ".join(main.box.writer.removeprefix("JT").split())
    report.note("JT file of version %s%s." % (main.box.version, ", written by " + writer if writer else ""))
    if report.counts.get("meshes"):
        report.note("%s in %s; parts without exact geometry come in as triangle meshes at the finest level the file has." % (many(len(tree.parts), "part"), many(len(tree.placed), "place")))
    if work.solids.bad:
        report.warn("The solid of %s could not be read; the triangles were taken." % many(work.solids.bad, "part"))
    if work.bent:
        report.note("%s mirrored or stretched; it comes in as triangles." % ("One placed part is" if work.bent == 1 else "%d placed parts are" % work.bent))
    if work.coarse:
        report.warn("%s could be read only at a coarser level." % many(work.coarse, "shape"))
    if work.failed:
        report.drop("shape that could not be read", work.failed)
    if tree.hidden:
        report.drop("entry that the file marks as not shown", tree.hidden)
    if tree.deep:
        report.warn("%s left out: too many, too deep, or placed inside themselves." % many(tree.deep, "entry was", "entries were"))
    for f in tree.files.values():
        for what, n in f.bad.items():
            report.drop(what, n)
    props, notes, _ = main.about(tree.assembly)
    said, views, seen = [], [], 0
    for f in tree.files.values():
        for (_, own, _), node in [(f.about(n), n) for n in f.scene.nodes.values() if n.late and n.kind in ("assembly", "part")]:
            if own is None:
                continue
            phrases = tree.said(f, node)
            seen += len(phrases)
            if phrases and len(said) < 400:
                said.append({"part": f.about(node)[0].get("part_name", ""), "texts": list(phrases[:200])})
            views += [v.strip('"') for v, _ in own.views if v]
    single = len({p.part.key for p in tree.placed}) == 1
    if single:
        props = {**tree.placed[0].part.props, **props}
    own = [t for t in (tree.said(main, tree.assembly) if notes is not None else ())]
    if single:
        own += [t for t in tree.placed[0].look.notes if t not in own]
    if seen:
        report.count("annotations", seen)
        report.note("%s read as text and kept with the parts; they are not drawn." % many(seen, "annotation"))
    if target is None:
        if own:
            props = {**props, "annotations": "; ".join(own)}
        carry_properties(d, {k: v[:MAX_SAID] for k, v in list(props.items())[:90]}, report)
    report.extra["jt"] = {"version": main.box.version, "writer": writer, "unit": tree.unit_name or "millimeters", "parts": len(tree.parts), "places": len(tree.placed), "files": len(tree.files), "annotations": said, "views": sorted(set(views))[:100]}
    if not tree.unit_name:
        report.note("The file does not name its unit; millimetres were taken.")
