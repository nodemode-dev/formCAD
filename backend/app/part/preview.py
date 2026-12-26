import json
import urllib.parse

from app.part import rebuild, registry, store, tree
from app.part.registry import PartError
from app.services import kernel
from app.solid import scene as scene_mod


class Discard(list):
    def __init__(self, kept):
        super().__init__()
        self.kept = kept
        self.fresh = set()

    def append(self, item):
        if item and item not in self.kept:
            self.fresh.add(item)


def isolated_cache(doc):
    real = rebuild.sync_cache(doc)
    shadow = rebuild.Cache()
    shadow.entries = dict(real.entries)
    shadow.serial = real.serial
    shadow.applied = getattr(real, "applied", None)
    shadow.sides = dict(real.sides)
    shadow.posed = dict(getattr(real, "posed", None) or {})
    shadow.trash = Discard({w for e in real.entries.values() for w in e.owned()} | {got[0] for got in shadow.posed.values()})
    return real, shadow


def free_new(real, shadow):
    kept = getattr(real, "posed", None) or {}
    ids = [got[0] for key, got in shadow.posed.items() if key not in kept]
    for fid, e in shadow.entries.items():
        if real.entries.get(fid) is e:
            continue
        ids.extend(e.owned())
    ids = [w for w in {*ids, *shadow.trash.fresh} if w and w not in shadow.trash.kept]
    if ids:
        try:
            kernel.call("shape_free", {"ids": ids}, 10.0)
        except Exception:
            pass


def info_of(doc, fid):
    rec = store.get(doc.drawing, fid)
    st = (rec or {}).get("state") or {}
    return {"id": fid, "status": st.get("status", "stale"), "message": st.get("message", ""), "warnings": st.get("warnings", []), "failed": st.get("failed", {})}


def at(doc, fid, detail=1.0):
    tree.need(doc, fid)
    with doc.transaction("REBUILD"):
        rebuild.ensure_built(doc)
    real, shadow = isolated_cache(doc)
    doc.part_cache = shadow
    doc.begin("SCENEAT")
    try:
        tree.set_rollback(doc, fid)
        payload = scene_mod.build(doc, 0, detail)
    finally:
        doc.rollback()
        doc.part_cache = real
        free_new(real, shadow)
    return payload


def run(doc, type_name, fid, params, refs, after, detail=1.0, hold=None):
    if fid is None and not type_name:
        raise PartError("A preview needs a feature type or a feature id.")
    if fid is not None:
        tree.need(doc, fid)
    with doc.transaction("REBUILD"):
        rebuild.ensure_built(doc)
    real, shadow = isolated_cache(doc)
    doc.part_cache = shadow
    doc.begin("PREVIEW")
    try:
        if fid is not None:
            tree.edit_feature(doc, fid, None, params or None, refs or None, None)
            target = fid
        else:
            registry.get(type_name)
            made = tree.add_feature(doc, type_name, params or {}, refs or {}, None, after, False)
            target = made["id"]
        info = info_of(doc, target)
        if fid is None and type_name == "extrude_cut":
            info["flip"] = bool(store.get(doc.drawing, target)["params"].get("flip"))
        if hold:
            tree.need(doc, hold)
            tree.set_rollback(doc, hold)
        payload = scene_mod.build(doc, 0, detail)
    finally:
        doc.rollback()
        doc.part_cache = real
        free_new(real, shadow)
    return payload, info


class Few:
    def __init__(self, drawing, handles):
        self.real = drawing
        self.handles = handles

    def __getattr__(self, name):
        return getattr(self.real, name)

    def ordered_entities(self):
        return [e for e in self.real.ordered_entities() if e.handle in self.handles]


class Part:
    def __init__(self, doc, handles):
        self.lock = doc.lock
        self.rev = doc.rev
        self.drawing = Few(doc.drawing, handles)


def trial(doc, fn, detail=0.6):
    if store.has_part(doc.drawing):
        with doc.transaction("REBUILD"):
            rebuild.ensure_built(doc)
    real, shadow = isolated_cache(doc)
    doc.part_cache = shadow
    before = {e.handle: e.blob for e in doc.drawing.ents.values() if e.kind == "solidbody"}
    doc.begin("PREVIEW")
    try:
        fn(doc)
        now = {e.handle: e.blob for e in doc.drawing.ents.values() if e.kind == "solidbody"}
        changed = [h for h, b in now.items() if before.get(h) != b]
        payload = scene_mod.build(Part(doc, set(changed)), 0, detail)
    finally:
        doc.rollback()
        doc.part_cache = real
        free_new(real, shadow)
    return payload, {"changed": changed, "gone": [h for h in before if h not in now]}


def header(info) -> str:
    return urllib.parse.quote(json.dumps(info, separators=(",", ":")))
