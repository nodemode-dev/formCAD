"""A Revit model as a FormCAD drawing: one mesh body for every placed element and material, on a layer for its category."""

import base64
import os

import numpy as np

from app.doc import groups as grouping
from app.doc import tables as T
from app.interchange.errors import InterchangeError
from app.interchange.revit import read
from app.interchange.revit.bim import BORDER, LIGHT_SOURCE, MASSES
from app.interchange.revit.names import CATEGORIES, KINDS
from app.interchange.revit.store import Store
from app.meshes import core
from app.meshes import store as mesh_store
from app.meshes.core import Mesh, MeshError
from app.param.units import INSUNITS_MM, mm_per_unit

FOOT = 304.8
MAX_BODIES = 3000
MAX_TRIANGLES = 12_000_000
MAX_DEPTH = 24
WELD = 1e-4
WHITE = (200, 200, 200)
PROJECT = {"name": "Project name", "number": "Project number", "client": "Client", "address": "Address", "status": "Status", "date": "Issue date", "author": "Author", "building": "Building", "organization": "Organization"}


class Fill:
    def __init__(self, d, model, report, stem):
        self.d, self.m, self.report, self.stem = d, model, report, stem
        self.s = mm_per_unit(d)
        self.total = 0
        self.lost = self.deep = self.failed = 0
        self.seen = set()

    def category(self, num: int, kind: str) -> str:
        style = self.m.styles.get(num)
        num = style[1] if style else num
        for _ in range(10):
            if num in CATEGORIES:
                return CATEGORIES[num]
            c = self.m.categories.get(num)
            if c is None:
                break
            if c[1] == -1:
                return c[0] or "Other"
            num = c[1]
        return KINDS.get(kind, "Other")

    def is_mass(self, e) -> bool:
        for num in [x[1] for x in e.parts.meshes] + [x[2] for x in e.parts.places]:
            style = self.m.styles.get(num)
            if (style[1] if style else num) in MASSES:
                return True
        return False

    def colour(self, mat) -> tuple:
        """Key and colour of the material that a face names, directly or through its style."""
        num = mat[1]
        if num in self.m.styles:
            num = self.m.styles[num][0]
        got = self.m.materials.get(num)
        return (num, got[1]) if got else (-1, WHITE)

    def gather(self, parts, M, cat, rows, trail) -> None:
        self.failed += parts.failed if id(parts) not in self.seen else 0
        self.seen.add(id(parts))
        flip = np.linalg.det(M[:3, :3]) < 0
        for mat, own, v, t in parts.meshes:
            if self.m.styles.get(own, (0, own))[1] in (LIGHT_SOURCE, BORDER):
                continue
            self.total += len(t)
            if self.total > MAX_TRIANGLES:
                raise InterchangeError("The model holds more than %d million triangles." % (MAX_TRIANGLES // 1_000_000), "too_large")
            rows.append((mat, own if own != -1 else cat, v @ M[:3, :3].T + M[:3, 3], t[:, ::-1] if flip else t))
        for num, at, own in parts.places:
            sub = self.m.symbols.get(num)
            if sub is None:
                self.lost += 1
            elif num in trail or len(trail) >= MAX_DEPTH:
                self.deep += 1
            else:
                self.gather(sub, M @ at, own if own != -1 else cat, rows, trail + (num,))

    def layer(self, name: str) -> str:
        if not self.d.tables["layers"].has(name):
            self.d.table_set("layers", T.new_layer(name))
        return name

    def title(self, e) -> str:
        kind, family = self.m.names.get(e.type, ("", -1))
        fam = self.m.names.get(family, ("", -1))[0]
        words = [w for w in (fam, kind) if w]
        return " ".join(dict.fromkeys(words)) or e.kind

    def run(self) -> None:
        jobs, late = [], {"demolished element": 0, "element of a design option": 0, "construction part (its wall, floor or roof is read instead)": 0, "mass study": 0}
        main = {-1, None, *self.m.main_options}
        for e in self.m.elements.values():
            if e.demolished:
                late["demolished element"] += 1
            elif e.option not in main:
                late["element of a design option"] += 1
            elif e.kind == "DPart":
                late["construction part (its wall, floor or roof is read instead)"] += 1
            elif self.is_mass(e):
                late["mass study"] += 1
            else:
                rows = []
                self.gather(e.parts, np.eye(4), -1, rows, ())
                if rows:
                    jobs.append((e, rows))
        for what, n in late.items():
            if n:
                self.report.drop(what, n)
        many = sum(len({self.colour(r[0])[0] for r in rows}) for _e, rows in jobs) > MAX_BODIES
        bags = {}
        for e, rows in jobs:
            cat = self.category(next((r[1] for r in rows if r[1] != -1), -1), e.kind)
            level = self.m.levels.get(e.level, ("", 0.0))[0]
            for mat, _cat, v, t in rows:
                key, rgb = self.colour(mat)
                where = (cat, level, key) if many else (e.id, key)
                bags.setdefault(where, (cat, level, rgb, e, []))[4].append((v, t))
        made = {}
        for where, (cat, level, rgb, e, rows) in bags.items():
            h = self.body(("%s %s" % (cat, level)).strip() if many else "%s [%d]" % (self.title(e), e.id), cat, level, rgb, e, rows, many)
            if h and not many:
                made.setdefault(e.id, (e, []))[1].append(h)
        for e, hs in made.values():
            if len(hs) > 1:
                nm = "%s %d" % ("".join(c for c in self.title(e) if c.isprintable() and c not in '<>/\\":;?*|,=`').strip()[:200] or "Element", e.id)
                grouping.create(self.d, hs, nm if grouping.valid_name(nm) and not self.d.tables[grouping.TABLE].has(nm) else None)
        if many:
            self.report.note("The model holds many elements, so those of one category, level and material are joined into one mesh.")
        self.report.count("elements", len(jobs))
        if self.lost:
            self.report.drop("placed symbol without a stored shape", self.lost)
        if self.deep:
            self.report.drop("symbol placed inside itself", self.deep)
        if self.failed:
            self.report.drop("face that could not be drawn", self.failed)

    def body(self, name, cat, level, rgb, e, rows, many) -> int:
        at, vs, ts = 0, [], []
        for v, t in rows:
            vs.append(v)
            ts.append(t + at)
            at += len(v)
        try:
            m = Mesh(np.concatenate(vs) * FOOT, np.concatenate(ts))
            m, _gone = core.weld(m, WELD)
            m, _gone = core.remove_degenerate(m)
            if not len(m.t):
                return 0
            if core.orientation_conflicts(m):
                m, _gone = core.unify(m)
            source = {"op": "import", "format": "rvt", "category": cat, "level": level}
            if not many:
                source["element"] = e.id
                source["type"] = self.title(e)
            ent = mesh_store.new_body(self.d, m, name, source, self.s)
        except (MeshError, ValueError) as err:
            self.report.warn("An element was left out: %s" % err)
            return 0
        ent.rgb = [c / 255.0 for c in rgb]
        ent.layer = self.layer(cat)
        self.d.add_entity(ent, "model")
        self.report.count("meshes")
        return ent.handle


def project(d, reader, report, stem: str) -> None:
    """The building model of a project in the drawing's own BIM store, and what became of everything in the report."""
    from app.bim import store as bim_store
    from app.building import model as M
    from app.doc import templates
    from app.interchange.revit import facts, views
    from app.interchange.revit.bim import Build

    f = facts.Facts(reader)
    b = Build(d, f, report)
    done = b.run()
    v = views.Views(d, b, report)
    seen = v.run()
    b.h["project"]["name"] = b.h["project"]["name"] or stem[:120]
    M.save(d, b.h)
    bim_store.ensure(d)
    templates.apply(d, templates.TEMPLATES["bim"])
    report.extra["document"] = "bim"
    rows = [{"category": k, "editable": n[0], "shape": n[1], "missing": n[2]} for k, n in sorted(done["count"].items())]
    for r in rows:
        report.note("%s: %s." % (r["category"], ", ".join(w % r[k] for k, w in (("editable", "%d editable"), ("shape", "%d as shapes with their data"), ("missing", "%d not brought over")) if r[k])))
    for what, n in b.late.items():
        report.drop(what, n)
    for what, n in v.left.items():
        report.drop(what, n)
    if b.lost:
        report.drop("placed symbol without a stored shape", b.lost)
    if b.failed:
        report.drop("face that could not be drawn", b.failed)
    report.count("editable elements", sum(r["editable"] for r in rows))
    report.count("elements kept as shapes", sum(r["shape"] for r in rows))
    for k, n in {**seen, "levels": len(b.h["storeys"]), "grid lines": done["grids"], "types": len(b.h["types"]), "parameter values": f.read}.items():
        if n:
            report.count(k, n)
    if f.unnamed:
        report.note("%d built-in parameters have only a number in the file; FormCAD does not know their names or units and leaves them out." % len(f.unnamed))
    if any(r["shape"] for r in rows):
        report.note("An element is editable when FormCAD's own wall, floor, column or the like has the stored shape within 3 mm; two that meet may share the corner in another way. Every other element keeps its stored shape and its data.")
    report.extra["revit"] = {"elements": rows}
    if not b.h["elements"]:
        report.warn("No element of this file holds a 3D shape that can be shown.")


def drawing(path: str, report, target=None, options=None):
    from app.doc.model import Drawing

    store = Store(path)
    about = read.file_info(store)
    reader = read.Reader(store)
    model = reader.run()
    whole = target is None and os.path.splitext(path)[1].lower() in (".rvt", ".rte")
    if target is not None:
        code = int(target.header.get("INSUNITS", 0) or 0)
        code = code if code in INSUNITS_MM else (4 if target.metric else 1)
    else:
        code = 4
    d = Drawing(code not in (1, 2, 3, 10))
    d.header["INSUNITS"] = code
    stem = os.path.splitext(os.path.basename(path))[0]
    if whole:
        project(d, reader, report, stem)
    else:
        Fill(d, model, report, stem).run()
    told = {PROJECT[k]: v for k, v in model.project.items() if k in PROJECT}
    levels = sorted(((n, round(z * FOOT, 4)) for n, z in model.levels.values()), key=lambda r: r[1])
    pic = read.preview(store)
    report.extra["revit"] = {**report.extra.get("revit", {}), "version": about.get("version", ""), "build": about.get("build", ""), "title": model.project.get("title", ""), "project": told,
                             "levels": [{"name": n, "elevation_mm": z} for n, z in levels], "links": model.links, "preview": base64.b64encode(pic).decode("ascii") if 0 < len(pic) < 400000 else ""}
    report.note("Revit file of version %s, build %s." % (about.get("version") or "unknown", about.get("build") or "unknown"))
    if told:
        report.note("Project: %s." % "; ".join("%s %s" % (k.lower(), " ".join(v.split())) for k, v in told.items()))
    if levels:
        report.note("%d levels: %s." % (len(levels), ", ".join("%s at %g mm" % r for r in levels[:30])))
    for name in model.links[:50]:
        report.drop("linked file %s" % name)
    if model.bad:
        report.note("%d records of the file could not be read." % model.bad)
    if whole:
        return d
    report.note("Elements come in as meshes of their stored 3D shape. Open the project by itself to get its building model with types, parameters, rooms, views and sheets.")
    if not list(d.entities("model")):
        report.warn("No element of this file holds a 3D shape that can be shown.")
    return d
