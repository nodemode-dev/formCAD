import os

import numpy as np

from app.interchange import compound
from app.interchange import safexml
from app.interchange.brep import model as B
from app.interchange.errors import InterchangeError
from app.interchange.solidworks import info
from app.interchange.solidworks.box import Box, sections
from app.interchange.xt import read as xt
from app.interchange.xt.parse import XtError

MAX_DEPTH = 16
MAX_INSTANCES = 20000
QUIET = {"Annotations", "Plane", "Origin", "Folder", "Design Binder", "Comments", "Surface Bodies", "Solid Bodies", "Exploded Views", "Equations", "Sensors", "SolidWorks Materials", "Lights, Cameras and Scene", "Ambient", "Directional", "Favorites", "History", "Selection Sets", "Tables", "Markups", "Notes", "Cameras", "Detail Cabinet", "Ink Markups"}


def solid(box, config, report):
    """The bodies stored for one configuration."""
    raw = box.read("Contents/Config-%d-Partition" % config)
    for data in sections(raw):
        if b"(partition)" in data[:80] or b"(deltas)" not in data[:80]:
            try:
                return xt.tree(data, report)[0]
            except XtError as err:
                raise InterchangeError("The solid model inside the file cannot be read: %s" % err, "damaged")
    return None


def choose(box, wanted):
    rows = info.configurations(box)
    if wanted not in (None, ""):
        hit = next((r for r in rows if r["name"].casefold() == str(wanted).casefold()), None) or next((r for r in rows if str(r["id"]) == str(wanted)), None)
        if hit is not None:
            return hit, rows
    stored = [r for r in rows if r["stored"]]
    return next((r for r in stored if r["current"]), stored[0] if stored else next((r for r in rows if r["current"]), rows[0] if rows else None)), rows


def part(box, wanted, name, report):
    """A part as one node, and what the file says about it."""
    row, rows = choose(box, wanted)
    if row is None or not row["stored"]:
        if row is not None and wanted not in (None, ""):
            other, _ = choose(box, None)
            if other is not None and other["stored"]:
                report.warn('%s: the file stores no solid for the configuration "%s"; "%s" is shown instead.' % (name, row["name"], other["name"]))
                row = other
        if row is None or not row["stored"]:
            return None, row, rows
    node = solid(box, row["id"], report)
    if node is None:
        return None, row, rows
    node.name = name
    many = len(node.bodies) > 1
    for i, b in enumerate(node.bodies):
        b.name = b.name or (name if not many else "%s %d" % (name, i + 1))
    return node, row, rows


class Assembly:
    def __init__(self, path, report):
        self.dir = os.path.dirname(os.path.abspath(path))
        self.report = report
        self.parts = {}
        self.lost, self.hollow = {}, {}
        self.count = 0
        self.suppressed = 0
        self.missing = False
        self.files = {}

    def find(self, stored):
        """The file a component names, looked for only in the folder of the assembly and below it."""
        words = [w for w in stored.replace("\\", "/").split("/") if w not in ("", ".", "..")]
        for k in range(1, min(len(words), 6) + 1):
            here = os.path.join(self.dir, *words[-k:-1])
            if not os.path.isdir(here) or not os.path.realpath(here).startswith(os.path.realpath(self.dir)):
                continue
            want = words[-1].casefold()
            for n in os.listdir(here):
                if n.casefold() == want:
                    return os.path.join(here, n)
        return ""

    def open(self, key, data=None):
        if key not in self.files:
            self.files[key] = Box(data if data is not None else compound.load(key))
        return self.files[key]

    def tree(self, box, name, wanted, depth=0, trail=()):
        """The component list of one assembly file, begun at the model its configuration points to."""
        root = info.xml(box, info.TREE)
        if root is None:
            raise InterchangeError("The component list inside the assembly cannot be read.", "damaged")
        lists = {"swFile": {}, "swModel": {}}
        starts = {}
        for e in root.iter():
            kind = safexml.tag(e)
            if kind in lists and e.get("id"):
                lists[kind].setdefault(e.get("id"), e)
            elif kind == "swConfiguration":
                starts.setdefault(e.get("swID"), e.get("swModelRef"))
        files, models = lists["swFile"], lists["swModel"]
        row, _rows = choose(box, wanted)
        start = models.get(starts.get(str(row["id"]))) if row is not None else None
        if start is None:
            placed = {e.get("swModelRef") for e in safexml.each(root, "swReference")}
            start = next((m for key, m in models.items() if key not in placed and any(safexml.tag(c) == "swReference" for c in m)), None)
        if start is None:
            raise InterchangeError("The assembly does not say which components it has.", "damaged")
        outer = tuple(k for k in trail if not k.isdigit())
        return self.model(box, start, models, files, name, depth, outer + (start.get("id"),))

    def model(self, box, m, models, files, name, depth, trail):
        out = B.Node(name)
        for r in m:
            if safexml.tag(r) != "swReference":
                continue
            if r.get("swSuppressed") == "YES":
                self.suppressed += 1
                continue
            self.count += 1
            if self.count > MAX_INSTANCES:
                raise InterchangeError("The assembly places more than %d components." % MAX_INSTANCES, "toobig")
            ref = models.get(r.get("swModelRef"))
            f = files.get(ref.get("swFileRef")) if ref is not None else None
            label = "%s-%s" % (r.get("swName") or "Component", r.get("swReferenceNumber") or "1")
            self.missing = False
            try:
                got = self.component(box, r, ref, f, models, files, depth, trail)
            except (InterchangeError, OSError, RecursionError) as err:
                self.report.warn("%s: %s" % (label, err))
                got = None
            if got is None:
                stored = ((f.get("swPath") if f is not None else "") or label).replace("\\", "/").rsplit("/", 1)[-1]
                store = self.lost if self.missing else self.hollow
                store[stored] = store.get(stored, 0) + 1
                continue
            node = B.Node(label, got.bodies, got.children, place(r.get("swTransform")), got.key)
            node.hidden = r.get("swHidden") == "YES"
            node.file = getattr(got, "file", "")
            node.config = r.get("swConfigurationName") or ""
            out.children.append(node)
        return out

    def component(self, box, r, ref, f, models, files, depth, trail):
        if ref is None or depth > MAX_DEPTH:
            return None
        kind = (f.get("swDocType") if f is not None else "") or "PART"
        name, conf = r.get("swName") or ref.get("swName") or "Component", r.get("swConfigurationName") or ref.get("swConfigurationName")
        if kind == "ASSEMBLY" and any(safexml.tag(c) == "swReference" for c in ref) and ref.get("id") not in trail:
            return self.model(box, ref, models, files, name, depth + 1, trail + (ref.get("id"),))
        inner, key = None, ""
        self.missing = False
        if r.get("swIsVirtualComponent") == "YES":
            entry = "VirtualComp/%s" % name.split("^")[0]
            if box.has(entry):
                key = "%d:%s" % (id(box), entry)
                inner = self.open(key, box.read(entry))
        if inner is None and f is not None:
            key = self.find(f.get("swPath") or "")
            if not key:
                self.missing = True
                return None
            inner = self.open(key)
        if inner is None:
            return None
        if inner.has(info.TREE) and not any(n.endswith("-Partition") and "Ghost" not in n for n in inner.names()):
            if key in trail:
                return None
            return self.tree(inner, name, conf, depth + 1, trail + (key,))
        at = (key, conf)
        if at not in self.parts:
            node, _row, _rows = part(inner, conf, name, self.report)
            if node is not None and not node.bodies:
                node = None
            if node is not None:
                node.key = ("sw",) + at
                node.file = "" if ":" in key[2:] and not os.path.exists(key) else key
            self.parts[at] = node
        return self.parts[at]


def place(text):
    """A placement in millimetres from 16 numbers: the rows are the turned axes and the last row the move, in metres."""
    try:
        v = np.array([float(x) for x in (text or "").split()], dtype=float).reshape(4, 4)
    except ValueError:
        return None
    if not np.all(np.isfinite(v)):
        return None
    M = np.zeros((3, 4))
    M[:, :3] = v[:3, :3].T
    M[:, 3] = v[3, :3] * 1000.0
    return M
