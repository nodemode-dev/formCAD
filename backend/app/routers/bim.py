import datetime
import os
import uuid
from typing import Any, Optional

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel

from app.bim import federation, store
from app.building import model as bmodel
from app.building import service as bservice
from app.bim.federation import FederationError
from app.bim.store import BimStoreError
from app.core import guard
from app.core.outputs import OutputRefused, checked
from app.doc.document import CommandFailed
from app.doc.service import DocumentFault, service
from app.services import bim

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


class TopicEdit(BaseModel):
    status: Optional[str] = None
    title: Optional[str] = None
    comment: str = ""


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
    from app.cmd import barred

    for p in paths:
        if p:
            why = barred.path_refusal(p)
            if why:
                raise HTTPException(403, why)


def _author() -> str:
    caller = guard.CALLER.get()
    return "FormCAD agent" if caller else (os.environ.get("USER") or os.environ.get("USERNAME") or "FormCAD user")


def _summary(h: dict, doc) -> dict:
    models = []
    for mid in h["order"]:
        m = h["models"][mid]
        models.append({k: m[k] for k in ("id", "name", "path", "visible", "opacity")} | {"edits": len(m["journal"]), "exists": os.path.isfile(m["path"])})
    hb = bmodel.header(doc.drawing)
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
    return {"rev": doc.rev, "kind": doc.kind, "schema": h["schema"], "area": h["area"], "areas": list(store.AREAS), "origin": h["origin"], "models": models, "bcf": h["bcf"], "ids": h["ids"], "worker": bim.status()}


@router.get("/bim/worker")
def worker_status() -> dict:
    bim.probe()
    return bim.status()


@router.post("/bim/worker/refresh")
def worker_refresh() -> dict:
    return bim.refresh()


@router.post("/bim/worker/install")
def worker_install() -> dict:
    return bim.start_install()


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
        cur = federation.geometry(doc.id, rec)
        arrays = federation.load_npz(cur["mesh"])
        federation.ensure_origin(h, arrays)
        return {"model": rec, "summary": cur["summary"], "geometry": cur["mesh_info"]}

    return _edit(doc_id, "BIMLINK", run)


def open_as_project(path: str) -> dict:
    _guard(path)
    try:
        full = federation.readable(path)
    except FederationError as err:
        raise HTTPException(400, str(err))
    doc = service.new(os.path.splitext(os.path.basename(full))[0][:60], "bim")
    add_model(doc.id, PathBody(path=full))
    return doc.summary()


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


@router.get("/docs/{doc_id}/bim/models/{mid}/mesh")
def mesh(doc_id: str, mid: str, mode: str = "material", storey: str = "", kinds: str = "", upto: int = 0) -> Response:
    def run(h, doc):
        if mid == bservice.MODEL_ID:
            _key, arrays, origin = _native(doc, h, mode, storey, kinds, upto)
            return federation.encode(arrays, origin)
        if mid == "S":
            from app.routers import site as rsite

            return federation.encode(rsite.arrays(doc), h["origin"] or [0.0, 0.0, 0.0])
        if mid == "C":
            from app.routers import concept as rconcept

            return federation.encode(rconcept.arrays(doc), h["origin"] or [0.0, 0.0, 0.0])
        if mid == "Y":
            from app.routers import systems as rsystems

            return federation.encode(rsystems.arrays(doc), h["origin"] or [0.0, 0.0, 0.0])
        rec = store.model(h, mid)
        cur = federation.geometry(doc.id, rec)
        arrays = federation.load_npz(cur["mesh"])
        origin = h["origin"] or federation.ensure_origin(dict(h), arrays)
        return federation.encode(arrays, origin)

    return Response(content=_read(doc_id, run), media_type="application/octet-stream", headers={"Cache-Control": "no-store"})


@router.get("/docs/{doc_id}/bim/models/{mid}/elements")
def elements(doc_id: str, mid: str, mode: str = "material", storey: str = "", kinds: str = "", upto: int = 0) -> dict:
    def run(h, doc):
        if mid == bservice.MODEL_ID:
            key, arrays, origin = _native(doc, h, mode, storey, kinds, upto)
            return {"model": mid, "key": key, "elements": federation.elements(arrays), "bbox": federation.bbox(arrays, origin)}
        if mid == "S":
            from app.routers import site as rsite

            arrays = rsite.arrays(doc)
            return {"model": mid, "key": "site-%d" % doc.rev, "elements": federation.elements(arrays), "bbox": federation.bbox(arrays, h["origin"] or [0.0, 0.0, 0.0])}
        if mid == "C":
            from app.routers import concept as rconcept

            arrays = rconcept.arrays(doc)
            return {"model": mid, "key": "concept-%d" % doc.rev, "elements": federation.elements(arrays), "bbox": federation.bbox(arrays, h["origin"] or [0.0, 0.0, 0.0])}
        if mid == "Y":
            from app.routers import systems as rsystems

            arrays = rsystems.arrays(doc)
            return {"model": mid, "key": "systems-%d" % doc.rev, "elements": federation.elements(arrays), "bbox": federation.bbox(arrays, h["origin"] or [0.0, 0.0, 0.0])}
        rec = store.model(h, mid)
        cur = federation.geometry(doc.id, rec)
        arrays = federation.load_npz(cur["mesh"])
        return {"model": mid, "key": cur["mesh_key"], "elements": federation.elements(arrays), "bbox": federation.bbox(arrays, h["origin"] or [0.0, 0.0, 0.0])}

    return _read(doc_id, run)


@router.get("/docs/{doc_id}/bim/models/{mid}/tree")
def tree(doc_id: str, mid: str) -> dict:
    def run(h, doc):
        if mid == bservice.MODEL_ID:
            hb = bmodel.header(doc.drawing)
            return {"model": mid, "summary": {"counts": bservice.summary(hb)["counts"]}, **bservice.tree(hb)}
        if mid in ("S", "C", "Y"):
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
        out = bim.call("save", {"model": cur["handle"], "path": target})
        saved = len(rec["journal"])
        rec["journal"] = []
        rec["path"] = target
        federation.mark_saved(doc.id, mid, target)
        return {"path": out["path"], "bytes": out["bytes"], "edits": saved}

    return _edit(doc_id, "BIMSAVE", run)


@router.get("/docs/{doc_id}/bim/models/{mid}/georef")
def georef(doc_id: str, mid: str) -> dict:
    def run(h, doc):
        if mid in ("B", "S", "C", "Y"):
            return {"model": mid, "native": True}
        cur = federation.live(doc.id, store.model(h, mid))
        return bim.call("georef_read", {"model": cur["handle"]})

    return _read(doc_id, run)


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
            rep = bim.call("ids_check", {"model": cur["handle"], "ids_path": ids_path, "bcf_out": out, "author": _author()}, timeout=900.0)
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
    try:
        data = bim.call("bcf_read", {"path": full})
    except bim.BimError as err:
        raise HTTPException(503, str(err))

    def run(h, doc):
        o = h.get("origin") or [0.0, 0.0, 0.0]
        for t in data["topics"]:
            for vp in t.get("viewpoints") or []:
                cam = vp.get("camera")
                if cam and cam.get("position"):
                    cam["position"] = [cam["position"][i] * 1000.0 - o[i] for i in range(3)]
            t.setdefault("model", "")
        h["bcf"] = {"path": full, "version": data["version"], "topics": data["topics"][:MAX_TOPICS]}
        return {"topics": len(h["bcf"]["topics"]), "version": data["version"]}

    return _edit(doc_id, "BCFOPEN", run)


def _bcf(h: dict) -> dict:
    if not h.get("bcf"):
        h["bcf"] = {"path": "", "version": "3.0", "topics": []}
    return h["bcf"]


@router.post("/docs/{doc_id}/bim/bcf/topics")
def bcf_add(doc_id: str, body: TopicBody) -> dict:
    if body.type not in BCF_TYPES or body.status not in BCF_STATUS:
        raise HTTPException(400, "A topic type is one of %s and a status one of %s." % (", ".join(BCF_TYPES), ", ".join(BCF_STATUS)))
    title = body.title.strip()
    if not title or len(title) > 200:
        raise HTTPException(400, "A topic title has 1 to 200 characters.")

    def run(h, doc):
        b = _bcf(h)
        if len(b["topics"]) >= MAX_TOPICS:
            raise BimStoreError("A project holds at most %d topics." % MAX_TOPICS)
        who = _author()
        cam = body.camera or None
        topic = {"guid": str(uuid.uuid4()), "title": title, "description": body.description[:4000], "status": body.status, "type": body.type, "author": who, "created": _now(), "assigned": "",
                 "model": body.model, "comments": [{"author": who, "date": _now(), "text": body.comment[:4000]}] if body.comment.strip() else [],
                 "viewpoints": [{"name": "viewpoint", "camera": cam, "selection": body.selection[:500], "clipping": []}] if (cam or body.selection) else []}
        b["topics"].append(topic)
        return topic

    return _edit(doc_id, "BCFTOPIC", run)


@router.patch("/docs/{doc_id}/bim/bcf/topics/{guid}")
def bcf_edit(doc_id: str, guid: str, body: TopicEdit) -> dict:
    if body.status is not None and body.status not in BCF_STATUS:
        raise HTTPException(400, "A topic status is one of %s." % ", ".join(BCF_STATUS))

    def run(h, doc):
        topic = next((t for t in _bcf(h)["topics"] if t["guid"] == guid), None)
        if topic is None:
            raise KeyError("No topic %s." % guid)
        if body.status is not None:
            topic["status"] = body.status
        if body.title is not None and body.title.strip():
            topic["title"] = body.title.strip()[:200]
        if body.comment.strip():
            topic["comments"].append({"author": _author(), "date": _now(), "text": body.comment.strip()[:4000]})
        return topic

    return _edit(doc_id, "BCFEDIT", run)


@router.post("/docs/{doc_id}/bim/bcf/save")
def bcf_save(doc_id: str, body: PathBody) -> dict:
    def run(h, doc):
        b = _bcf(h)
        target = checked(body.path or b.get("path") or "", (".bcf", ".bcfzip"), ".bcf")
        _guard(target)
        topics = []
        for t in b["topics"]:
            vp = (t.get("viewpoints") or [{}])[0] if t.get("viewpoints") else {}
            cam = dict(vp.get("camera") or {})
            if cam.get("position") and h.get("origin"):
                o = h["origin"]
                cam["position"] = [(cam["position"][i] + o[i]) / 1000.0 for i in range(3)]
            elif cam.get("position"):
                cam["position"] = [v / 1000.0 for v in cam["position"]]
            topics.append({"title": t["title"], "description": t.get("description", ""), "type": t.get("type") or "Issue", "status": t.get("status") or "Open", "author": t.get("author") or _author(),
                           "comments": [{"author": c.get("author"), "text": c.get("text")} for c in t.get("comments", [])], "selection": vp.get("selection") or [], "camera": cam or None})
        out = bim.call("bcf_write", {"path": target, "version": body.version or "3.0", "project": "FormCAD", "topics": topics, "author": _author()})
        b["path"] = target
        return out

    return _edit(doc_id, "BCFSAVE", run, undoable=False)
