import base64
import copy
import datetime
import os
import uuid
from typing import Any, Optional

import numpy as np
from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel

from app.bim import federation, ifctext, links, opening, store
from app.building import model as bmodel
from app.building import service as bservice
from app.bim.federation import FederationError
from app.bim.store import BimStoreError
from app.core import config, guard, reach
from app.core.outputs import OutputRefused, checked
from app.doc import container
from app.doc.document import CommandFailed
from app.doc.fastcopy import no_collect
from app.doc.service import DocumentFault, service
from app.services import bim, kernel

router = APIRouter(tags=["bim"])

FAILURES = (BimStoreError, FederationError, OutputRefused, ValueError, KeyError, CommandFailed, bmodel.BuildingError)
BCF_STATUS = ("Open", "In Progress", "Resolved", "Closed")
BCF_TYPES = ("Issue", "Clash", "Request", "Remark", "Fault", "Inquiry")
MAX_TOPICS = 2000
MAX_IDS = 200


class Body(BaseModel):
    model_config = {"extra": "allow"}


class PathBody(BaseModel):
    path: str = ""
    name: str = ""
    version: str = "3.0"
    steps: bool = False


class IdsBody(BaseModel):
    ids: list[Any] = []


class CheckBody(BaseModel):
    ids_path: str
    models: list[str] = []
    bcf_out: str = ""


class TopicBody(BaseModel):
    title: str
    description: str = ""
    type: str = "Issue"
    status: str = "Open"
    model: str = ""
    selection: list[str] = []
    camera: Optional[dict] = None
    comment: str = ""
    priority: str = ""
    labels: list[str] = []
    due: str = ""
    assigned: str = ""
    stage: str = ""
    links: list[str] = []
    hidden: list[str] = []
    isolate: bool = False
    colours: dict[str, list[str]] = {}
    clipping: list[dict] = []
    snapshot: str = ""


class TopicEdit(BaseModel):
    status: Optional[str] = None
    title: Optional[str] = None
    comment: str = ""
    description: Optional[str] = None
    priority: Optional[str] = None
    labels: Optional[list[str]] = None
    due: Optional[str] = None
    assigned: Optional[str] = None
    stage: Optional[str] = None
    type: Optional[str] = None
    links: Optional[list[str]] = None
    related: Optional[list[str]] = None
    reply_to: str = ""


def _doc(doc_id: str):
    try:
        return service.get(doc_id)
    except DocumentFault as err:
        raise HTTPException(err.status, err.message)


def _fail(err):
    if isinstance(err, bim.BimError):
        raise HTTPException(503, str(err))
    if isinstance(err, CommandFailed):
        raise HTTPException(409, str(err))
    if isinstance(err, KeyError):
        raise HTTPException(404, str(err.args[0]) if err.args else "Not found.")
    raise HTTPException(400, str(err))


def _edit(doc_id: str, label: str, fn, undoable: bool = True):
    doc = _doc(doc_id)
    with doc.lock:
        if doc.get_runner().run is not None:
            raise HTTPException(409, "A command is running; finish it first.")
        try:
            with doc.transaction(label, undoable):
                h = store.ensure(doc.drawing)
                result = fn(h, doc)
                store.save(doc.drawing, h)
        except (*FAILURES, bim.BimError) as err:
            _fail(err)
        return {"rev": doc.rev, "result": result}


def _read(doc_id: str, fn):
    doc = _doc(doc_id)
    with doc.lock:
        try:
            return fn(store.header(doc.drawing), doc)
        except (*FAILURES, bim.BimError) as err:
            _fail(err)


def _guard(*paths: str) -> None:
    for p in paths:
        if p:
            why = reach.refusal(p)
            if why:
                raise HTTPException(403, why)


def _author(doc_id: str) -> str:
    from app.team import live

    s = live.sessions.get(doc_id)
    caller = guard.CALLER.get()
    if s is not None and s.user:
        return "%s (agent)" % s.user if caller else s.user
    return "FormCAD agent" if caller else (os.environ.get("USER") or os.environ.get("USERNAME") or "FormCAD user")


def _summary(h: dict, doc) -> dict:
    models = []
    for mid in h["order"]:
        m = h["models"][mid]
        models.append({k: m[k] for k in ("id", "name", "path", "visible", "opacity")} | {"edits": len(m["journal"]), "exists": os.path.isfile(m["path"]), "reading": opening.reading(doc.id, mid), "damage": m.get("damage") or ""})
    hb =bmodel.header(doc.drawing)
    if bservice.has_geometry(hb):
        models.insert(0, {"id": bservice.MODEL_ID, "name": (hb.get("project") or {}).get("name") or "Building model", "path": "", "visible": hb.get("visible", True), "opacity": 1.0, "edits": 0, "exists": True, "native": True})
    from app.routers import site as rsite

    srec = rsite.native_summary(doc)
    if srec:
        models.insert(0, srec)
    from app.routers import concept as rconcept

    crec = rconcept.native_summary(doc)
    if crec:
        models.append(crec)
    from app.routers import systems as rsystems

    yrec = rsystems.native_summary(doc)
    if yrec:
        models.append(yrec)
    from app.routers import electrical as relectrical

    erec = relectrical.native_summary(doc)
    if erec:
        models.append(erec)
    from app.routers import structure as rstruct

    if rstruct.has_results(doc):
        models.append({"id": rstruct.MODEL_ID, "name": "Analysis results", "path": "", "visible": True, "opacity": 1.0, "edits": 0, "exists": True, "native": True, "analysis": True})
    return {"rev": doc.rev, "kind": doc.kind, "schema": h["schema"], "area": h["area"], "areas": list(store.AREAS), "origin": h["origin"], "models": models, "bcf": h["bcf"], "ids": h["ids"], "worker": _worker()}


def _worker() -> dict:
    """The state of the BIM worker. One that is installed counts as ready before it runs: it starts with the first model."""
    state = bim.status()
    if state["available"] or state["installing"] or bim._failed_at or config.is_android():
        return state
    found = bim.resolve()
    if found is None:
        return state
    return {**state, "available": True, "path": found[1], "source": found[2], "message": "BIM worker ready. It starts with the first IFC model.", "newer": kernel.newer(bim.record(), bim.root(), found[2], "FORMCAD_BIM_RELEASE")}


@router.get("/bim/worker")
def worker_status(start: bool = False) -> dict:
    if start:
        bim.probe()
    return _worker()


@router.post("/bim/worker/refresh")
def worker_refresh() -> dict:
    return bim.refresh()


@router.post("/bim/worker/install")
def worker_install() -> dict:
    return bim.start_install()


@router.post("/bim/worker/install/cancel")
def worker_cancel() -> dict:
    return bim.cancel_install()


@router.post("/bim/worker/remove")
def worker_remove() -> dict:
    try:
        return bim.remove()
    except bim.BimError as err:
        raise HTTPException(409, str(err)) from err


@router.get("/docs/{doc_id}/bim")
def summary(doc_id: str) -> dict:
    return _read(doc_id, _summary)


@router.post("/docs/{doc_id}/bim/area")
def set_area(doc_id: str, body: Body) -> dict:
    return _edit(doc_id, "BIMAREA", lambda h, d: store.set_area(h, str((body.model_extra or {}).get("area", ""))), undoable=False)


@router.post("/docs/{doc_id}/bim/models")
def add_model(doc_id: str, body: PathBody) -> dict:
    if not body.path:
        raise HTTPException(400, "Give the path of an .ifc, .ifczip or .ifcxml file.")
    _guard(body.path)
    try:
        path = federation.readable(body.path)
    except FederationError as err:
        raise HTTPException(400, str(err))

    def run(h, doc):
        rec = store.add_model(h, path, (body.name or os.path.splitext(os.path.basename(path))[0])[:120])
        cur = opening.view(doc.id, rec, body.steps)
        federation.ensure_origin(h, federation.load_npz(cur["mesh"]))
        cur["summary"]["damage"] = cur["summary"].get("damage") or ifctext.cut_off(path)
        if cur["summary"]["damage"]:
            rec["damage"] = str(cur["summary"]["damage"])[:400]
        return {"model": rec, "summary": cur["summary"], "geometry": cur["info"], "reading": cur["reading"], "far_m": _far(h, doc, rec, cur["info"])}

    return _edit(doc_id, "BIMLINK", run)


def _far(h: dict, doc, rec: dict, info: dict) -> int:
    """Metres from a new model to the nearest other one when they lie more than a kilometre apart, else 0."""
    if info.get("empty"):
        return 0
    lo, hi = (np.asarray(v, np.float64) for v in info["bbox"])
    best = None
    for m in h["models"].values():
        cur = None if m["id"] == rec["id"] else federation.opened(doc.id, m["id"])
        if cur is None or not cur.get("mesh_info") or cur["mesh_info"].get("empty"):
            continue
        a, b = (np.asarray(v, np.float64) for v in cur["mesh_info"]["bbox"])
        M = links.matrix(links.position(h, doc.id, m))
        corners = np.array([[x, y, z] for x in (a[0], b[0]) for y in (a[1], b[1]) for z in (a[2], b[2])]) @ M[:3, :3].T + M[:3, 3]
        gap = np.maximum(np.maximum(corners.min(axis=0) - hi, lo - corners.max(axis=0)), 0.0)
        d = float(np.linalg.norm(gap)) / 1000.0
        best = d if best is None else min(best, d)
    return int(round(best)) if best is not None and best > 1000.0 else 0


def open_as_project(path: str) -> dict:
    _guard(path)
    try:
        full = federation.readable(path)
    except FederationError as err:
        raise HTTPException(400, str(err))
    doc = service.new(os.path.splitext(os.path.basename(full))[0][:60], "bim")
    try:
        made = add_model(doc.id, PathBody(path=full, steps=True))
    except HTTPException:
        service.close(doc, True)
        raise
    _edit(doc.id, "BIMAREA", lambda h, d: store.set_area(h, "coordinate"), undoable=False)
    damage = str(made["result"]["summary"].get("damage") or "")
    return {**doc.summary(), **({"notice": damage} if damage else {})}


@router.patch("/docs/{doc_id}/bim/models/{mid}")
def edit_model(doc_id: str, mid: str, body: Body) -> dict:
    def run(h, d):
        if mid == bservice.MODEL_ID:
            hb = bmodel.ensure(d.drawing)
            v = body.model_extra or {}
            if "visible" in v:
                hb["visible"] = bool(v["visible"])
            if v.get("name"):
                hb["project"]["name"] = str(v["name"])[:120]
            bmodel.save(d.drawing, hb)
            return {"id": mid, "visible": hb.get("visible", True)}
        if mid == "S":
            from app.site import store as sstore

            St = sstore.header(d.drawing)
            if "visible" in (body.model_extra or {}):
                St["visible"] = bool(body.model_extra["visible"])
            sstore.save(d.drawing, St)
            return {"id": mid, "visible": St.get("visible", True)}
        return store.set_model(h, mid, body.model_extra or {})

    return _edit(doc_id, "BIMMODEL", run)


@router.delete("/docs/{doc_id}/bim/models/{mid}")
def remove_model(doc_id: str, mid: str) -> dict:
    out = _edit(doc_id, "BIMUNLINK", lambda h, d: store.remove_model(h, mid))
    federation.forget(doc_id, mid)
    return out


def _native(doc, h: dict, mode: str, storey: str, kinds: str, upto: int = 0):
    hb = bmodel.header(doc.drawing)
    key, arrays = bservice.arrays(doc.id, hb, mode if mode in ("material", "renovation") else "material", storey, [k for k in kinds.split(",") if k] if kinds else None, max(0, int(upto)))
    return key, arrays, h["origin"] or [0.0, 0.0, 0.0]


def _explode(arrays: dict, hb: dict, gap: float) -> dict:
    if gap <= 0 or not len(arrays["tris"]):
        return arrays
    order = {s["id"]: i for i, s in enumerate(sorted(hb["storeys"], key=lambda s: s["elevation"]))}
    v = arrays["verts"].astype(np.float64).copy()
    t0 = list(arrays["tstart"]) + [len(arrays["tris"])]
    for k, guid in enumerate(arrays["guids"]):
        e = hb["elements"].get(str(guid))
        lift = order.get(e["storey"], 0) * gap if e else 0.0
        if lift:
            v[np.unique(arrays["tris"][t0[k]:t0[k + 1]])] += (0.0, 0.0, lift)
    return {**arrays, "verts": v}


@router.get("/docs/{doc_id}/bim/models/{mid}/mesh")
def mesh(doc_id: str, mid: str, mode: str = "material", storey: str = "", kinds: str = "", upto: int = 0, explode: float = 0.0, steps: bool = False) -> Response:
    def run(h, doc):
        if mid == bservice.MODEL_ID:
            _key, arrays, origin = _native(doc, h, mode, storey, kinds, upto)
            return federation.encode(_explode(arrays, bmodel.header(doc.drawing), min(max(explode, 0.0), 1e5)), origin)
        if mid == "S":
            from app.routers import site as rsite

            return federation.encode(rsite.arrays(doc), h["origin"] or [0.0, 0.0, 0.0])
        if mid == "C":
            from app.routers import concept as rconcept

            return federation.encode(rconcept.arrays(doc), h["origin"] or [0.0, 0.0, 0.0])
        if mid == "Y":
            from app.routers import systems as rsystems

            return federation.encode(rsystems.arrays(doc), h["origin"] or [0.0, 0.0, 0.0])
        if mid == "E":
            from app.routers import electrical as relectrical

            return federation.encode(relectrical.arrays(doc), h["origin"] or [0.0, 0.0, 0.0])
        if mid == "A":
            from app.routers import structure as rstruct

            return federation.encode(rstruct.arrays(doc), h["origin"] or [0.0, 0.0, 0.0])
        rec = store.model(h, mid)
        cur = opening.view(doc.id, rec, steps)
        arrays, _mark = links.moved_arrays(h, doc.id, rec, federation.load_npz(cur["mesh"]))
        origin = h["origin"] or federation.ensure_origin(dict(h), arrays)
        return federation.encode(arrays, origin)

    return Response(content=_read(doc_id, run), media_type="application/octet-stream", headers={"Cache-Control": "no-store"})


@router.get("/docs/{doc_id}/bim/building/changes")
def changes(doc_id: str, have: str = "", mode: str = "material", storey: str = "", kinds: str = "", upto: int = 0, explode: float = 0.0) -> Response:
    def run(h, doc):
        with no_collect():
            return bservice.changes(doc.id, (doc.rev, id(doc.drawing)), lambda: bmodel.header(doc.drawing), mode if mode in ("material", "renovation") else "material", storey, [k for k in kinds.split(",") if k] if kinds else None, max(0, int(upto)),
                                    h["origin"] or [0.0, 0.0, 0.0], min(max(explode, 0.0), 1e5), have)

    return Response(content=_read(doc_id, run), media_type="application/octet-stream", headers={"Cache-Control": "no-store"})


@router.get("/docs/{doc_id}/bim/models/{mid}/elements")
def elements(doc_id: str, mid: str, mode: str = "material", storey: str = "", kinds: str = "", upto: int = 0, explode: float = 0.0, steps: bool = False) -> dict:
    def run(h, doc):
        if mid == bservice.MODEL_ID:
            key, arrays, origin = _native(doc, h, mode, storey, kinds, upto)
            gap = min(max(explode, 0.0), 1e5)
            if gap > 0:
                arrays = _explode(arrays, bmodel.header(doc.drawing), gap)
                key = "%s-x%g" % (key, gap)
            return {"model": mid, "key": key, "elements": federation.elements(arrays), "bbox": federation.bbox(arrays, origin)}
        if mid == "S":
            from app.routers import site as rsite

            arrays = rsite.arrays(doc)
            return {"model": mid, "key": "site-%s" % arrays["stamp"], "elements": federation.elements(arrays), "bbox": federation.bbox(arrays, h["origin"] or [0.0, 0.0, 0.0])}
        if mid == "C":
            from app.routers import concept as rconcept

            arrays = rconcept.arrays(doc)
            return {"model": mid, "key": "concept-%d" % doc.rev, "elements": federation.elements(arrays), "bbox": federation.bbox(arrays, h["origin"] or [0.0, 0.0, 0.0])}
        if mid == "Y":
            from app.routers import systems as rsystems

            arrays = rsystems.arrays(doc)
            return {"model": mid, "key": "systems-%d" % doc.rev, "elements": federation.elements(arrays), "bbox": federation.bbox(arrays, h["origin"] or [0.0, 0.0, 0.0])}
        if mid == "E":
            from app.routers import electrical as relectrical

            arrays = relectrical.arrays(doc)
            return {"model": mid, "key": "electrical-%d" % doc.rev, "elements": federation.elements(arrays), "bbox": federation.bbox(arrays, h["origin"] or [0.0, 0.0, 0.0])}
        if mid == "A":
            from app.routers import structure as rstruct

            arrays = rstruct.arrays(doc)
            return {"model": mid, "key": "analysis-%d" % doc.rev, "elements": federation.elements(arrays), "bbox": federation.bbox(arrays, h["origin"] or [0.0, 0.0, 0.0])}
        rec = store.model(h, mid)
        cur = opening.view(doc.id, rec, steps)
        arrays, mark = links.moved_arrays(h, doc.id, rec, federation.load_npz(cur["mesh"]))
        return {"model": mid, "key": cur["key"] + mark, "elements": federation.elements(arrays), "bbox": federation.bbox(arrays, h["origin"] or [0.0, 0.0, 0.0]), "reading": cur["reading"]}

    return _read(doc_id, run)


@router.post("/docs/{doc_id}/bim/models/{mid}/read")
def read_on(doc_id: str, mid: str) -> dict:
    """Works on the shapes that a large model still lacks, for a moment, and says how far it is."""
    return _read(doc_id, lambda h, doc: {"model": mid, "reading": opening.more(doc.id, store.model(h, mid))})


@router.get("/docs/{doc_id}/bim/models/{mid}/tree")
def tree(doc_id: str, mid: str) -> dict:
    def run(h, doc):
        if mid == bservice.MODEL_ID:
            hb = bmodel.header(doc.drawing)
            return {"model": mid, "summary": {"counts": bservice.summary(hb)["counts"]}, **bservice.tree(hb)}
        if mid in ("S", "C", "Y", "A", "E"):
            return {"model": mid, "summary": {"counts": {}}, "tree": [], "unplaced": [], "unplaced_count": 0}
        rec = store.model(h, mid)
        cur = federation.live(doc.id, rec)
        out = bim.call("tree", {"model": cur["handle"]})
        return {"model": mid, "summary": bim.call("summary", {"model": cur["handle"]}), "tree": out["tree"], "unplaced": out["unplaced"], "unplaced_count": out["unplaced_count"]}

    return _read(doc_id, run)


@router.post("/docs/{doc_id}/bim/models/{mid}/props")
def props(doc_id: str, mid: str, body: IdsBody) -> dict:
    if len(body.ids) > MAX_IDS:
        raise HTTPException(400, "Ask for at most %d elements at once." % MAX_IDS)

    def run(h, doc):
        if mid == bservice.MODEL_ID:
            hb = bmodel.header(doc.drawing)
            return {"model": mid, "elements": [bservice.props(hb, str(i)) for i in body.ids]}
        if mid in ("Y", "E"):
            from app.routers import electrical as relectrical
            from app.routers import systems as rsystems

            return {"model": mid, "elements": [(rsystems if mid == "Y" else relectrical).props(doc, str(i)) for i in body.ids]}
        cur = federation.live(doc.id, store.model(h, mid))
        return {"model": mid, "elements": bim.call("props", {"model": cur["handle"], "ids": body.ids})["elements"]}

    return _read(doc_id, run)


def _entry(handle: str, raw: dict) -> dict:
    op = raw.get("op")
    ident = raw.get("guid") or raw.get("id")
    if op in ("pset", "attr"):
        found = bim.call("props", {"model": handle, "ids": [ident]})["elements"]
        if not found:
            raise BimStoreError("The model has no element %s." % ident)
        el = found[0]
    if op == "pset":
        name = str(raw.get("pset") or "")
        values = raw.get("values")
        if not name or not isinstance(values, dict) or not values:
            raise BimStoreError("Give a property set name and at least one value.")
        if name.startswith("Qto_"):
            raise BimStoreError("Quantity sets are computed; edit the element instead.")
        for k, v in values.items():
            if not isinstance(k, str) or not k or (v is not None and not isinstance(v, (str, int, float, bool))):
                raise BimStoreError("A property value is text, a number, true or false, or empty to remove it.")
        current = el["psets"].get(name, {})
        return {"op": "pset", "id": el["id"], "guid": el["guid"], "pset": name, "values": values, "before": {k: current.get(k) for k in values}}
    if op == "attr":
        name = str(raw.get("name") or "")
        if name not in store.ATTRS:
            raise BimStoreError("Only %s are edited here." % ", ".join(store.ATTRS))
        value = raw.get("value")
        return {"op": "attr", "id": el["id"], "guid": el["guid"], "name": name, "value": None if value in (None, "") else str(value)[:1000], "before": el["attributes"].get(name)}
    if op == "delete":
        guids = [str(g) for g in (raw.get("guids") or [])][:5000]
        if not guids:
            raise BimStoreError("Name the elements to delete by their GlobalId.")
        return {"op": "delete", "guids": guids}
    if op == "georef":
        return {"op": "georef", "crs": raw.get("crs") or {}, "map_conversion": raw.get("map_conversion") or {}}
    if op == "place":
        return _placement(raw)
    raise BimStoreError("Unknown edit %s." % op)


def _placement(raw: dict) -> dict:
    from app.building import objects

    cls = str(raw.get("ifc_class") or "IfcFurniture")
    origin = raw.get("_origin") or [0.0, 0.0, 0.0]
    at = bmodel.pt(raw.get("at"), "at")
    tmp = bmodel.blank()
    tmp["storeys"][0]["elevation"] = float(raw.get("z", 0.0)) + origin[2]
    e = {"kind": "object", "definition": str(raw.get("object") or ""), "params": dict(raw.get("params") or {}), "at": [at[0] + origin[0], at[1] + origin[1]], "rotation": float(raw.get("rotation", 0.0)), "storey": "L0", "offset": 0.0}
    s = objects.solid(tmp, e)
    if s.is_empty():
        raise BimStoreError("The object %s made no solid." % e["definition"])
    m = s.to_mesh()
    import numpy as np

    return {"op": "place", "ifc_class": cls, "name": str(raw.get("name") or e["definition"].capitalize())[:120], "storey": raw.get("storey") or None,
            "mesh": {"verts": np.asarray(m.vert_properties, np.float64)[:, :3].round(3).tolist(), "tris": np.asarray(m.tri_verts, np.int64).tolist()}, "psets": {"FormCAD_Object": {"Definition": e["definition"]}}}


def _native_edit(doc, raw: dict) -> dict:
    hb = bmodel.ensure(doc.drawing)
    op = raw.get("op")
    eid = str(raw.get("guid") or raw.get("id") or "")
    if op == "pset":
        if str(raw.get("pset") or "") == "FormCAD_Parameters":
            out = bmodel.edit(hb, eid, dict(raw.get("values") or {}))
        else:
            out = bmodel.set_pset(hb, eid, str(raw.get("pset") or ""), raw.get("values") or {})
    elif op == "attr":
        if raw.get("name") != "Name":
            raise BimStoreError("The building model keeps Name; other attributes are written on export.")
        out = bmodel.edit(hb, eid, {"name": raw.get("value") or ""})
    elif op == "delete":
        out = {"deleted": bmodel.remove(hb, [str(g) for g in raw.get("guids") or []])}
    else:
        raise BimStoreError("Unknown edit %s." % op)
    bmodel.save(doc.drawing, hb)
    return {"op": op, "native": True, "result": out}


@router.post("/docs/{doc_id}/bim/models/{mid}/edit")
def edit(doc_id: str, mid: str, body: Body) -> dict:
    raw = body.model_extra or {}

    def run(h, doc):
        if mid == bservice.MODEL_ID:
            return _native_edit(doc, raw)
        rec = store.model(h, mid)
        cur = federation.live(doc.id, rec)
        entry = store.push(h, mid, _entry(cur["handle"], {**raw, "_origin": h.get("origin") or [0.0, 0.0, 0.0]}))
        federation.live(doc.id, rec)
        return entry

    return _edit(doc_id, "BIMEDIT", run)


@router.post("/docs/{doc_id}/bim/models/{mid}/discard")
def discard(doc_id: str, mid: str) -> dict:
    def run(h, doc):
        rec = store.model(h, mid)
        n = len(rec["journal"])
        rec["journal"] = []
        federation.live(doc.id, rec)
        return {"discarded": n}

    return _edit(doc_id, "BIMDISCARD", run)


# Files whose original was kept as .bak while this engine runs; a second save must not write over it.
KEPT: set = set()


@router.post("/docs/{doc_id}/bim/models/{mid}/save")
def save_model(doc_id: str, mid: str, body: PathBody) -> dict:
    _guard(body.path)

    def run(h, doc):
        rec = store.model(h, mid)
        target = checked(body.path, (".ifc", ".ifczip"), ".ifc") if body.path else rec["path"]
        _guard(target)
        if not target.lower().endswith((".ifc", ".ifczip")):
            raise BimStoreError("FormCAD saves .ifc and .ifczip files; give a new path for this .ifcxml model.")
        cur = federation.live(doc.id, rec)
        full = os.path.realpath(target)
        if not opening.can_step() and (doc.id, full) not in KEPT:
            container.keep_original(full)
            KEPT.add((doc.id, full))
        if os.path.realpath(rec["path"]) == full and (why := ifctext.cut_off(full)):
            raise BimStoreError("%s Saving over it would lose them for good. Save the model under a new name and compare the two." % why)
        nested = ifctext.nested(rec["path"])
        out = bim.call("save", {"model": cur["handle"], "path": target})
        if ifctext.mend(target, nested):
            out["bytes"] = os.path.getsize(target)
        saved = len(rec["journal"])
        rec["journal"] = []
        rec["path"] = target
        federation.mark_saved(doc.id, mid, target)
        return {"path": out["path"], "bytes": out["bytes"], "edits": saved, "warning": out.get("warning") or ""}

    return _edit(doc_id, "BIMSAVE", run)


@router.get("/docs/{doc_id}/bim/models/{mid}/georef")
def georef(doc_id: str, mid: str) -> dict:
    def run(h, doc):
        if mid in ("B", "S", "C", "Y", "A"):
            return {"model": mid, "native": True}
        cur = federation.live(doc.id, store.model(h, mid))
        return bim.call("georef_read", {"model": cur["handle"]})

    return _read(doc_id, run)


@router.get("/docs/{doc_id}/bim/own-ids")
def own_ids(doc_id: str) -> dict:
    """The GlobalIds that the project's own building has in IFC files and clash results, each with its element."""
    return _read(doc_id, lambda h, doc: {"ids": {g: e for e, g in _own_ids(doc).items()}})


def _own_ids(doc) -> dict:
    """The lasting GlobalId of every element that was made in this project, by its id here."""
    from app.building import identity
    from app.routers import electrical as relectrical
    from app.routers import systems as rsystems

    hb = bmodel.header(doc.drawing)
    key, came = identity.of(doc.drawing), identity.own(hb)
    out = {str(g): store.lasting_guid(key, "item:%s" % g) for r in (rsystems, relectrical) if r.native_summary(doc) for g in r.arrays(doc)["guids"]}
    out.update({e: came.get(e) or store.lasting_guid(key, e) for e in hb["elements"]})
    return out


def _named(vp: dict, doc, known: dict) -> None:
    """Elements of the project itself go into an issue under their GlobalId, as in the exported IFC file."""
    C = vp.get("components") or {}
    rows = [c for part in (C.get("selection") or [], C.get("exceptions") or [], *(g["components"] for g in C.get("coloring") or [])) for c in part]
    if all(len(str(g)) == 22 for g in [*(vp.get("selection") or []), *(c.get("ifc") or "-" * 22 for c in rows)]):
        return
    if not known:
        known.update(_own_ids(doc))
    for c in rows:
        c["ifc"] = known.get(c.get("ifc"), c.get("ifc"))
    vp["selection"] = [known.get(g, g) for g in vp.get("selection") or []]


def _keep_id(doc_id: str) -> None:
    """A project with services and no building holds no lasting id until one is written into it."""
    from app.building import identity
    from app.routers import electrical as relectrical
    from app.routers import systems as rsystems

    doc = _doc(doc_id)
    if rsystems.native_summary(doc) or relectrical.native_summary(doc):
        identity.lasting(doc)


@router.get("/docs/{doc_id}/bim/compare")
def compared(doc_id: str) -> dict:
    """The last compare of two versions, element by element, with what changed in words."""
    from app.bim import versions

    def find(h, doc):
        c = h.get("compare")
        if not c:
            raise KeyError("No versions have been compared yet.")
        _guard(c["path"])
        rec = store.model(h, c["model"])
        return c, rec["path"], rec["name"]

    c, old, name = _read(doc_id, find)
    got = versions.report(bim.scratch(), old, c["path"])
    if got is None:
        try:
            bim.call("diff", {"old": old, "new": c["path"]})
        except bim.BimError as err:
            _fail(err)
        got = versions.report(bim.scratch(), old, c["path"]) or {"rows": [], "twins": 0, "same": 0}
    return {"model": c["model"], "name": name, "path": c["path"], "when": c["when"], **got}


def _ids_path(path: str) -> str:
    full = os.path.abspath(os.path.expanduser(str(path or "").strip()))
    if not full.lower().endswith((".ids", ".xml")) or not os.path.isfile(full):
        raise BimStoreError("Give the path of an .ids file.")
    return full


@router.post("/docs/{doc_id}/bim/ids/check")
def ids_check(doc_id: str, body: CheckBody) -> dict:
    _guard(body.ids_path, body.bcf_out)
    try:
        ids_path = _ids_path(body.ids_path)
    except BimStoreError as err:
        raise HTTPException(400, str(err))
    bcf_out = checked(body.bcf_out, (".bcf", ".bcfzip"), ".bcf") if body.bcf_out else ""

    def run(h, doc):
        mids = body.models or list(h["order"])
        reports = []
        for mid in mids:
            rec = store.model(h, mid)
            cur = federation.live(doc.id, rec)
            out = (bcf_out[:-4] + "-" + mid + bcf_out[-4:]) if bcf_out and len(mids) > 1 else bcf_out
            _guard(out)
            rep = bim.call("ids_check", {"model": cur["handle"], "ids_path": ids_path, "bcf_out": out, "author": _author(doc_id)}, timeout=900.0)
            reports.append({**rep, "model": mid, "name": rec["name"]})
        stamp = {"path": ids_path, "when": datetime.datetime.now().astimezone().isoformat(timespec="seconds"), "passed": all(r["passed"] for r in reports), "models": [{"model": r["model"], "passed": r["passed"], "failed_elements": r["failed_elements"]} for r in reports]}
        h["ids"] = [stamp] + [s for s in h["ids"] if s["path"] != ids_path][:9]
        return {"reports": reports, "stamp": stamp}

    return _edit(doc_id, "BIMIDS", run, undoable=False)


def _now() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


@router.post("/docs/{doc_id}/bim/bcf/open")
def bcf_open(doc_id: str, body: PathBody) -> dict:
    _guard(body.path)
    full =os.path.abspath(os.path.expanduser(body.path.strip()))
    if not full.lower().endswith((".bcf", ".bcfzip")) or not os.path.isfile(full):
        raise HTTPException(400, "Give the path of a .bcf or .bcfzip file.")
    from app.review import bcf as BX

    had = _read(doc_id, lambda h, d: h.get("bcf") or {})
    key = had.get("store") or uuid.uuid4().hex
    try:
        data = BX.read(full, _bcf_dir(key))
    except (BX.BcfError, ValueError) as err:
        raise HTTPException(400, str(err))

    def run(h, doc):
        o = h.get("origin") or [0.0, 0.0, 0.0]
        for t in data["topics"]:
            for vp in t.get("viewpoints") or []:
                _vp_frame(vp, o, True)
            t.setdefault("model", "")
        b = h.get("bcf") or {}
        topics, told = BX.join(b.get("topics") or [], data["topics"])
        h["bcf"] = {**{k: b[k] for k in ("server",) if k in b}, "path": full, "version": data["version"], "project": data["project"], "files": sorted({*(b.get("files") or []), *data["files"]}), "store": key, "topics": topics[:MAX_TOPICS]}
        return {"topics": len(h["bcf"]["topics"]), "version": data["version"], **told}

    return _edit(doc_id, "BCFOPEN", run)


def _bcf_dir(key: str) -> str:
    from app.core import config

    d = os.path.join(str(config.data_dir()), "bcf", "".join(c for c in key if c.isalnum())[:40] or "none")
    os.makedirs(d, exist_ok=True)
    return d


def _vp_frame(vp: dict, o: list, inward: bool) -> None:
    from app.review import bcf as BX

    BX.frame(vp, o, inward)


def _bcf(h: dict) -> dict:
    if not h.get("bcf"):
        h["bcf"] = {"path": "", "version": "3.0", "topics": []}
    b = h["bcf"]
    if not b.get("store"):
        b["store"] = uuid.uuid4().hex
    return b


@router.post("/docs/{doc_id}/bim/bcf/topics")
def bcf_add(doc_id: str, body: TopicBody) -> dict:
    if body.type not in BCF_TYPES or body.status not in BCF_STATUS:
        raise HTTPException(400, "A topic type is one of %s and a status one of %s." % (", ".join(BCF_TYPES), ", ".join(BCF_STATUS)))
    title = body.title.strip()
    if not title or len(title) > 200:
        raise HTTPException(400, "A topic title has 1 to 200 characters.")
    _keep_id(doc_id)

    def run(h, doc):
        b = _bcf(h)
        if len(b["topics"]) >= MAX_TOPICS:
            raise BimStoreError("A project holds at most %d topics." % MAX_TOPICS)
        who = _author(doc_id)
        topic = {"guid": str(uuid.uuid4()), "title": title, "description": body.description[:4000], "status": body.status, "type": body.type, "author": who, "created": _now(),
                 "assigned": body.assigned[:120], "priority": body.priority[:40], "labels": [x[:60] for x in body.labels[:40] if x.strip()], "due": body.due[:40], "stage": body.stage[:60],
                 "links": [x[:500] for x in body.links[:20] if x.strip()], "related": [], "docs": [], "model": body.model, "comments": [], "viewpoints": []}
        if body.camera or body.selection or body.hidden or body.snapshot:
            topic["viewpoints"].append(_new_viewpoint(b, topic["guid"], body))
            _named(topic["viewpoints"][0], doc, {})
        if body.comment.strip():
            topic["comments"].append({"guid": str(uuid.uuid4()), "author": who, "date": _now(), "text": body.comment[:4000], "viewpoint": topic["viewpoints"][0]["guid"] if topic["viewpoints"] else ""})
        b["topics"].append(topic)
        return topic

    return _edit(doc_id, "BCFTOPIC", run)


@router.patch("/docs/{doc_id}/bim/bcf/topics/{guid}")
def bcf_edit(doc_id: str, guid: str, body: TopicEdit) -> dict:
    def run(h, doc):
        b = _bcf(h)
        topic = next((t for t in b["topics"] if t["guid"] == guid), None)
        if topic is None:
            raise KeyError("No topic %s." % guid)
        if body.status is not None:
            known = set(BCF_STATUS) | {t.get("status") for t in b["topics"] if t.get("status")}
            if body.status not in known:
                raise BimStoreError("A topic status is one of %s." % ", ".join(sorted(known)))
            topic["status"] = body.status
        if body.title is not None and body.title.strip():
            topic["title"] = body.title.strip()[:200]
        for k, n in (("description", 4000), ("priority", 40), ("due", 40), ("assigned", 120), ("stage", 60), ("type", 40)):
            v = getattr(body, k)
            if v is not None:
                topic[k] = v.strip()[:n]
        if body.labels is not None:
            topic["labels"] = [x.strip()[:60] for x in body.labels[:40] if x.strip()]
        if body.links is not None:
            topic["links"] = [x.strip()[:500] for x in body.links[:20] if x.strip()]
        if body.related is not None:
            mine = {t["guid"] for t in b["topics"]}
            topic["related"] = [g for g in body.related[:50] if g in mine and g != guid]
        if body.comment.strip():
            c = {"guid": str(uuid.uuid4()), "author": _author(doc_id),"date": _now(), "text": body.comment.strip()[:4000], "viewpoint": ""}
            if body.reply_to:
                c["reply_to"] = body.reply_to[:40]
            topic.setdefault("comments", []).append(c)
        topic["modified"], topic["modified_author"] = _now(), _author(doc_id)
        return topic

    return _edit(doc_id, "BCFEDIT", run)


@router.post("/docs/{doc_id}/bim/bcf/save")
def bcf_save(doc_id: str, body: PathBody) -> dict:
    _keep_id(doc_id)

    def run(h, doc):
        b = _bcf(h)
        from app.review import bcf as BX

        target = checked(body.path or b.get("path") or "", (".bcf", ".bcfzip"), ".bcf")
        _guard(target)
        o = h.get("origin") or [0.0, 0.0, 0.0]
        topics, known = [], {}
        files = [{"filename": os.path.basename(m["path"]), "external": True} for m in h["models"].values() if m.get("path")]
        for t in copy.deepcopy(b["topics"]):
            t["header_files"] = t.get("header_files") or files
            for vp in t.get("viewpoints") or []:
                _vp_frame(vp, o, False)
                _named(vp, doc, known)
            topics.append(t)
        try:
            out = BX.write(target, topics, body.version or "3.0", b.get("project") or {"name": "FormCAD"}, _bcf_dir(b["store"]), b.get("files") or [])
        except BX.BcfError as err:
            raise BimStoreError(str(err))
        b["path"] = target
        return out

    return _edit(doc_id, "BCFSAVE", run, undoable=False)


def _new_viewpoint(b: dict, tguid: str, body) -> dict:
    vg = str(uuid.uuid4())
    comp = lambda g: {"ifc": str(g)[:40], "system": "FormCAD"}
    sel = [comp(g) for g in (body.selection or [])[:500]]
    C = {"selection": sel, "exceptions": [], "default_visibility": None, "hints": None, "coloring": [], "extra": []}
    if getattr(body, "isolate", False) and sel:
        C["default_visibility"], C["exceptions"] = False, [comp(g) for g in body.selection[:5000]]
    elif getattr(body, "hidden", None):
        C["default_visibility"], C["exceptions"] = True, [comp(g) for g in body.hidden[:5000]]
    for colour, guids in (getattr(body, "colours", None) or {}).items():
        c = str(colour).lstrip("#").upper()
        if len(c) not in (6, 8) or any(ch not in "0123456789ABCDEF" for ch in c):
            raise BimStoreError("A colour is six or eight hexadecimal digits (RRGGBB or AARRGGBB).")
        C["coloring"].append({"color": c, "components": [comp(g) for g in guids[:5000]]})
    cam = dict(body.camera) if body.camera else None
    if cam:
        cam.setdefault("kind", "perspective")
    vp = {"guid": vg, "camera": cam, "components": C, "selection": [c["ifc"] for c in sel], "lines": [], "bitmaps": [], "extra": [],
          "clipping": [{"location": [float(x) for x in c["location"]], "direction": [float(x) for x in c["direction"]]} for c in (getattr(body, "clipping", None) or [])[:6]]}
    snap = getattr(body, "snapshot", "") or ""
    if snap:
        raw = snap.split(",", 1)[1] if snap.startswith("data:") else snap
        try:
            png = base64.b64decode(raw, validate=True)
        except ValueError:
            raise BimStoreError("A snapshot is a base64 PNG image.")
        if not png.startswith(b"\x89PNG") or len(png) > 10 * 1024 * 1024:
            raise BimStoreError("A snapshot is a PNG image of at most 10 MB.")
        name = "snapshot-%s.png" % vg
        folder = os.path.join(_bcf_dir(b["store"]), tguid)
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, name), "wb") as fh:
            fh.write(png)
        b.setdefault("files", []).append(tguid + "/" + name)
        vp["snapshot"] = name
    return vp


class ViewpointBody(BaseModel):
    selection: list[str] = []
    camera: Optional[dict] = None
    hidden: list[str] = []
    isolate: bool = False
    colours: dict[str, list[str]] = {}
    clipping: list[dict] = []
    snapshot: str = ""
    comment: str = ""
    onto: bool = False


@router.post("/docs/{doc_id}/bim/bcf/topics/{guid}/viewpoints")
def bcf_viewpoint(doc_id: str, guid: str, body: ViewpointBody) -> dict:
    _keep_id(doc_id)

    def run(h, doc):
        b = _bcf(h)
        topic = next((t for t in b["topics"] if t["guid"] == guid), None)
        if topic is None:
            raise KeyError("No topic %s." % guid)
        if len(topic.get("viewpoints") or []) >= 50:
            raise BimStoreError("A topic holds at most 50 viewpoints.")
        vp = _new_viewpoint(b, topic.get("folder") or guid, body)
        _named(vp, doc, {})
        bare = next((v for v in topic.get("viewpoints") or [] if not v.get("snapshot")), None) if body.onto and vp.get("snapshot") else None
        if bare is not None:
            bare.update(snapshot=vp["snapshot"], camera=vp["camera"] or bare.get("camera"))
            return bare
        topic.setdefault("viewpoints", []).append(vp)
        if body.comment.strip():
            topic.setdefault("comments", []).append({"guid": str(uuid.uuid4()), "author": _author(doc_id),"date": _now(), "text": body.comment.strip()[:4000], "viewpoint": vp["guid"]})
        topic["modified"], topic["modified_author"] = _now(), _author(doc_id)
        return vp

    return _edit(doc_id, "BCFVIEW", run)


@router.get("/docs/{doc_id}/bim/bcf/topics/{guid}/snapshot")
def bcf_snapshot(doc_id: str, guid: str, viewpoint: str = "") -> Response:
    def run(h, doc):
        b = h.get("bcf") or {}
        topic = next((t for t in b.get("topics") or [] if t["guid"] == guid), None)
        if topic is None:
            raise KeyError("No topic %s." % guid)
        vps = [v for v in topic.get("viewpoints") or [] if v.get("snapshot") and (not viewpoint or v.get("guid") == viewpoint)]
        if not vps or not b.get("store"):
            raise KeyError("This topic has no snapshot.")
        path = os.path.join(_bcf_dir(b["store"]), topic.get("folder") or guid, os.path.basename(vps[0]["snapshot"]))
        if not os.path.isfile(path):
            raise KeyError("The snapshot file is missing.")
        with open(path, "rb") as fh:
            return fh.read()

    data = _read(doc_id, run)
    return Response(data, media_type="image/png" if data[:4] == b"\x89PNG" else "image/jpeg", headers={"Cache-Control": "no-store"})


class BcfServerBody(BaseModel):
    url: str
    project: str = ""
    token: str = ""


def _api(fn):
    from app.review import bcfapi as API

    try:
        return fn()
    except API.ApiError as err:
        raise HTTPException(err.status if err.status in (400, 401, 404) else 502, str(err))


@router.post("/bim/bcf/server/projects")
def bcf_server_projects(body: BcfServerBody) -> dict:
    from app.review import bcfapi as API

    if not body.token.strip():
        raise HTTPException(400, "Give the access token the BCF server gave you.")
    return _api(lambda: {"projects": API.projects(body.url.strip(), body.token.strip())})


@router.post("/docs/{doc_id}/bim/bcf/server/connect")
def bcf_server_connect(doc_id: str, body: BcfServerBody) -> dict:
    from app.review import bcfapi as API

    if not body.token.strip() or not body.project.strip():
        raise HTTPException(400, "Give the project id and the access token the BCF server gave you.")
    return _api(lambda: _edit(doc_id, "BCFSERVER", lambda h, doc: API.connect(_bcf(h), body.url.strip(), body.project.strip(), body.token.strip()), undoable=False))


@router.post("/docs/{doc_id}/bim/bcf/server/{action}")
def bcf_server_sync(doc_id: str, action: str) -> dict:
    from app.review import bcfapi as API

    if action not in ("pull", "push", "disconnect"):
        raise HTTPException(404, "A BCF server action is pull, push or disconnect.")

    def run(h, doc):
        b = _bcf(h)
        if action == "disconnect":
            b.pop("server", None)
            return {"connected": False}
        o = h.get("origin") or [0.0, 0.0, 0.0]
        return (API.pull if action == "pull" else API.push)(b, o, _bcf_dir(b["store"]))

    return _api(lambda: _edit(doc_id, "BCFSYNC", run, undoable=False))


@router.delete("/docs/{doc_id}/bim/bcf/topics/{guid}")
def bcf_delete(doc_id: str, guid: str) -> dict:
    def run(h, doc):
        b = _bcf(h)
        n = len(b["topics"])
        b["topics"] = [t for t in b["topics"] if t["guid"] != guid]
        if len(b["topics"]) == n:
            raise KeyError("No topic %s." % guid)
        for t in b["topics"]:
            if guid in (t.get("related") or []):
                t["related"] = [g for g in t["related"] if g != guid]
        return {"removed": guid}

    return _edit(doc_id, "BCFDEL", run)
