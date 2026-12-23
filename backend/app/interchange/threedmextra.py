"""Puts what `threedmfile` found into the drawing: placed blocks, groups, subdivision cages, texts, dots, page layouts and
named views."""

import math

import numpy as np

from app.doc import groups as grouping
from app.doc.entities import Line, MText, Text
from app.doc.kinds.viewport import Viewport
from app.doc.model import layout_space
from app.interchange import threedmfile
from app.interchange.errors import InterchangeError
from app.solid import work
from app.solid.work import SolidError
from app.subd import store as subd_store
from app.subd.cage import Cage
from app.subd.cc import INF, SubdError

MAX_PLACED = 50000
MAX_DEPTH = 24
DOT_HEIGHT = 2.5
DEFINITION_MODE = 3
VIEW_PREFIX = "3D "
ROWS = {"instance": ("InstanceReference",), "subd": ("SubD",), "text": ("Text", "GeometryBase", "AnnotationBase"), "dot": ("TextDot", "GeometryBase"), "detail": ("DetailView", "Detail", "GeometryBase")}


def index(path: str, report) -> dict:
    try:
        return threedmfile.index(path)
    except (OSError, threedmfile.Cut) as err:
        report.warn("Blocks, groups, texts and layouts of the 3DM file could not be read: %s" % err)
        return {"objects": {}, "defs": {}, "groups": {}, "named": [], "views": [], "bad": []}


def rigid(M) -> bool:
    """Whether a placement keeps shapes (turn, move, mirror and one scale)."""
    G = M[:3, :3].T @ M[:3, :3]
    s = float(np.trace(G)) / 3.0
    return s > 1e-24 and float(np.abs(G - s * np.eye(3)).max()) <= 1e-7 * s


def moved(item: dict, M) -> dict:
    """The same item under a 4x4 placement in millimetres."""
    out = dict(item)

    def pts(rows):
        a = np.asarray(rows, dtype=float).reshape(-1, 3)
        return (a @ M[:3, :3].T + M[:3, 3]).tolist()

    kind = item["kind"]
    if kind == "curve":
        out["curve"] = {**item["curve"], "poles": pts(item["curve"]["poles"])}
    elif kind == "line":
        out["start"], out["end"] = pts([item["start"], item["end"]])
    elif kind == "polyline":
        out["points"] = pts(item["points"])
    elif kind == "point":
        out["position"] = pts([item["position"]])[0]
    elif kind == "solid":
        res = work.kcall("transform" if rigid(M) else "an_affine", {"id": item["id"], "matrix": [float(v) for v in M[:3].reshape(-1)]}, work.LONG)
        out["id"], out["summary"] = res["id"], res["summary"]
    elif kind in ("mesh", "points"):
        out["matrix"] = M
    return out


class Extra:
    def __init__(self, d, path, res, names, s, stem, counts, report, put):
        self.d, self.res, self.names, self.s, self.stem, self.counts, self.report, self.put = d, res, names, s, stem, counts, report, put
        self.found = index(path, report)
        self.mm = float(res["unit"].get("mm") or 1.0)
        self.items = {it.get("uuid"): it for it in res["items"]}
        self.handles = {}
        self.done = {}
        self.placed = 0
        self.stretched = self.deep = self.lost = 0
        self.unheld = {}

    def member(self, item) -> bool:
        rec = self.found["objects"].get(item.get("uuid"))
        return bool(rec and rec["mode"] == DEFINITION_MODE)

    def note(self, ident, h) -> None:
        if h:
            self.handles.setdefault(ident, []).append(h)

    def count(self, key) -> None:
        self.counts[key] = self.counts.get(key, 0) + 1

    def layer(self, rec) -> str:
        nm = self.names.get(rec["layer"], "0")
        return nm if self.d.tables["layers"].has(nm) else "0"

    def add(self, ent, rec):
        ent.layer = self.layer(rec)
        try:
            self.d.add_entity(ent, "model")
        except ValueError:
            return 0
        return ent.handle

    def run(self) -> None:
        serial = {}
        for ident, rec in self.found["objects"].items():
            if rec["mode"] == DEFINITION_MODE or not rec["what"] or rec["what"] == "detail":
                continue
            if rec["error"]:
                self.report.warn("A 3DM %s was not read: %s." % (rec["what"], rec["error"]))
                continue
            if rec["what"] == "instance":
                hs = []
                self.instance(rec, np.eye(4), hs, ())
                if hs:
                    self.handles[ident] = hs
                    self.finish(rec)
                    self.count("block placements")
                    name = self.found["defs"][rec["data"]["def"]]["name"] or "Block"
                    self.group(hs, name, serial)
            else:
                h = self.make(rec, np.eye(4))
                if h:
                    self.note(ident, h)
                    self.finish(rec)
        self.groups()
        self.layouts()
        self.named()
        if self.stretched:
            self.report.convert("solid stretched by its block placement, now with free-form faces", self.stretched)
        for name, n in self.unheld.items():
            if name:
                self.report.warn("The block %s is empty or linked from another file; its %d placements were left out." % (name, n))
            else:
                self.report.warn("%d block placements name a block that is not in the file; they were left out." % n)
        if self.lost:
            self.report.drop("object of a block that could not be placed", self.lost)
        if self.deep:
            self.report.warn("%d block placements were left out: too many or too deeply nested." % self.deep)

    def finish(self, rec) -> None:
        self.done[rec["what"]] = self.done.get(rec["what"], 0) + 1

    def matrix(self, rows):
        M = np.eye(4)
        M[:3] = rows
        M[:3, 3] *= self.mm
        return M

    def instance(self, rec, outer, hs, trail) -> None:
        key = rec["data"]["def"]
        block = self.found["defs"].get(key)
        if block is None or not block["members"]:
            name = block["name"] if block else ""
            self.unheld[name] = self.unheld.get(name, 0) + 1
            return
        if key in trail or len(trail) >= MAX_DEPTH:
            self.deep += 1
            return
        M = outer @ self.matrix(rec["data"]["matrix"])
        for ident in block["members"]:
            if self.placed >= MAX_PLACED:
                self.deep += 1
                return
            sub = self.found["objects"].get(ident)
            item = self.items.get(ident)
            if item is not None:
                try:
                    h = self.put(moved(item, M))
                except (SolidError, InterchangeError):
                    h = 0
                if h and item["kind"] == "solid" and not rigid(M):
                    self.stretched += 1
            elif sub is None or sub["error"] or not sub["what"]:
                h = 0
            elif sub["what"] == "instance":
                self.instance(sub, M, hs, trail + (key,))
                continue
            else:
                h = self.make(sub, M)
            self.placed += 1
            if h:
                hs.append(h)
            else:
                self.lost += 1

    def make(self, rec, M):
        return {"subd": self.subd, "text": self.text, "dot": self.dot}[rec["what"]](rec, M) if rec["what"] in ("subd", "text", "dot") else 0

    def at(self, p, M):
        q = M[:3, :3] @ (np.asarray(p, dtype=float) * self.mm) + M[:3, 3]
        return [float(c) / self.s for c in q]

    def subd(self, rec, M):
        data = rec["data"]
        v = [self.at(p, M) for p in data["v"]]
        faces = data["f"]
        if np.linalg.det(M[:3, :3]) < 0:
            faces = [f[::-1] for f in faces]
        crease = {(a, b): (INF if math.isinf(w) else w) for a, b, w in data["crease"]}
        try:
            ent = subd_store.new_entity(self.d, Cage(v, faces, crease), rec["name"] or "%s subdivision %d" % (self.stem, self.counts.get("subdivision bodies", 0) + 1), {"op": "import", "format": "3dm"})
        except SubdError as err:
            self.report.warn("A subdivision object was not read: %s" % err)
            return 0
        self.count("subdivision bodies")
        return self.add(ent, rec)

    def text(self, rec, M):
        t = rec["data"]
        o = self.at(t["origin"], M)
        x, y = M[:3, :3] @ np.asarray(t["x"]), M[:3, :3] @ np.asarray(t["y"])
        size = float(np.linalg.norm(y)) * self.mm / self.s
        n = np.cross(x, y)
        if abs(n[2]) < 0.999 * np.linalg.norm(n):
            self.report.warn("A text stands off the XY plane; it is laid flat at its own place.")
        if t["height"] is None:
            self.report.warn("The height of a text could not be read; 2.5 units are used.")
        turn = math.atan2(x[1], x[0]) if abs(x[0]) + abs(x[1]) > 1e-9 else 0.0
        height = max((t["height"] or 2.5) * size, 1e-6)
        if not t["text"].strip():
            return 0
        self.count("texts")
        if "\n" in t["text"]:
            words = t["text"].replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}")
            return self.add(MText(position=o, height=height, attachment=7, rotation=turn, contents=words), rec)
        return self.add(Text(position=o, height=height, rotation=turn, text=t["text"]), rec)

    def dot(self, rec, M):
        t = rec["data"]
        if not t["text"].strip():
            return 0
        self.count("text dots")
        words = " ".join(t["text"].split())
        return self.add(Text(position=self.at(t["point"], M), height=DOT_HEIGHT, text=words, halign=1, valign=2, align_point=self.at(t["point"], M)), rec)

    def group(self, hs, name, serial) -> None:
        if len(hs) < 2:
            return
        base = name if grouping.valid_name(name) else "Block"
        serial[base] = n = serial.get(base, 0) + 1
        nm = base if n == 1 else "%s (%d)" % (base, n)
        while self.d.tables[grouping.TABLE].has(nm):
            serial[base] = n = n + 1
            nm = "%s (%d)" % (base, n)
        grouping.create(self.d, hs, nm, "A placed block of the 3DM file")

    def groups(self) -> None:
        by = {}
        for ident, rec in self.found["objects"].items():
            for g in rec["groups"][:1000]:
                by.setdefault(g, []).extend(self.handles.get(ident, []))
        names = {i: nm for i, nm in self.found["groups"].values()}
        for g, hs in sorted(by.items()):
            if not hs:
                continue
            nm = names.get(g) or None
            if nm is not None and (not grouping.valid_name(nm) or self.d.tables[grouping.TABLE].has(nm)):
                nm = None
            grouping.create(self.d, hs, nm)
            self.count("groups")

    def layouts(self) -> None:
        pages = {v["cam"]["id"]: v for v in self.found["views"] if v["page"] and v["cam"]}
        if not pages:
            return
        names, side = {}, 0
        for ident, v in pages.items():
            nm = "".join(c for c in v["name"] if c.isprintable() and c not in '<>/\\":;?*|,=`').strip() or "Page"
            base, n = nm, 1
            while self.d.tables["layouts"].has(nm):
                n += 1
                nm = "%s (%d)" % (base, n)
            rec = self.d.define_layout(nm)
            ps = rec["page_setup"]
            ps["width"], ps["height"], ps["landscape"] = v["page"][0], v["page"][1], v["page"][0] >= v["page"][1]
            names[ident] = nm
            self.count("layouts")
        for rec in self.found["objects"].values():
            if rec["what"] != "detail" or rec["viewport"] not in names:
                continue
            self.done["detail"] = self.done.get("detail", 0) + 1
            if rec["error"]:
                side += 1
                continue
            cam, box = rec["data"]["cam"], rec["data"]["box"]
            if cam["persp"] or cam["look"][2] > -0.99999 or abs(cam["up"][0]) > 1e-5 or cam["up"][1] <= 0 or box[2] <= box[0]:
                side += 1
                continue
            fr = cam["frustum"]
            k = self.mm / self.s
            c = [(cam["eye"][0] + (fr[0] + fr[1]) / 2.0) * k, (cam["eye"][1] + (fr[2] + fr[3]) / 2.0) * k, 0.0]
            p = 1.0 if self.d.metric else 1.0 / 25.4
            box = [c * p for c in box]
            vp = Viewport(center=[(box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0, 0.0], width=box[2] - box[0], height=box[3] - box[1], view_center=c, scale=(fr[3] - fr[2]) * k / (box[3] - box[1]))
            space = layout_space(names[rec["viewport"]])
            vp.vp_id = 2 + sum(1 for e in self.d.entities(space) if e.kind == "viewport")
            self.d.add_entity(vp, space)
        if side:
            self.report.drop("page window that shows a side or 3D view (a layout viewport shows the plan)", side)

    def named(self) -> None:
        k = self.mm / self.s
        box = self.d.extents("model")
        for v in self.found["named"][:500]:
            cam, nm = v["cam"], VIEW_PREFIX + v["name"].strip()
            if not cam or not v["name"].strip() or self.d.tables["views"].has(nm) or not nm.isprintable() or any(c in nm for c in '<>/\\":;?*|,=`'):
                continue
            fr = cam["frustum"]
            eye = [c * k for c in cam["eye"]]
            mid = [(box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0, 0.0] if box else [0.0, 0.0, 0.0]
            far = max(sum((m - e) * w for m, e, w in zip(mid, eye, cam["look"])), 1e-3)
            tall = (fr[3] - fr[2]) * k
            fov = 45.0
            if cam["persp"] and fr[4] > 0:
                fov = math.degrees(math.atan2(fr[3], fr[4]) - math.atan2(fr[2], fr[4]))
                tall = tall / (fr[4] * k) * far
            target = [e + w * far for e, w in zip(eye, cam["look"])]
            wide = tall * (fr[1] - fr[0]) / (fr[3] - fr[2])
            rec = {"name": nm, "layout": "", "center": target[:2], "width": wide, "height": tall, "twist": 0.0, "layer_state": ""}
            rec["camera3d"] = {"position": eye, "target": target, "up": cam["up"], "height": tall, "fov": fov, "projection": "perspective" if cam["persp"] else "parallel"}
            self.d.table_set("views", rec)
            self.count("named views")

    def rows(self) -> list:
        """The worker's list of objects without the ones that were brought in here."""
        left = dict(self.done)
        out = []
        for r in self.res["report"]:
            if r["status"] == "skipped":
                k = next((k for k, n in left.items() if n and r["type"] in ROWS[k]), None)
                if k is not None:
                    left[k] -= 1
                    continue
            out.append(r)
        return out
