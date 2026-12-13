import os
import tempfile
import uuid

import numpy as np
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.bim import federation, store
from app.building import export
from app.building import model as bmodel
from app.building import service as bservice
from app.routers.bim import MAX_TOPICS, _author, _doc, _edit, _guard, _now, _read
from app.services import bim

router = APIRouter(tags=["coordination"])
MODES = ("intersection", "clearance", "collision")
LOOK = np.array([1.0, 1.0, -0.8]) / np.linalg.norm([1.0, 1.0, -0.8])


class ClashBody(BaseModel):
    a: str
    b: str = ""
    mode: str = "intersection"
    tolerance: float = 2.0
    clearance: float = 50.0
    a_classes: list[str] = []
    b_classes: list[str] = []
    topics: bool = True


class CompareBody(BaseModel):
    model: str
    path: str


class ChecksBody(BaseModel):
    model: str


def _handle(doc, h: dict, mid: str, tmp: list) -> str:
    if mid == bservice.MODEL_ID:
        hb = bmodel.header(doc.drawing)
        if not hb["elements"]:
            raise HTTPException(400, "The building has no elements.")
        d = tempfile.mkdtemp(prefix="fc-clash-")
        path = os.path.join(d, "building.ifc")
        bim.call("build_ifc", export.payload(hb, path, "IFC4", "design", "", key=doc.id), timeout=900.0)
        handle = bim.call("open", {"path": path})["model"]
        tmp.append((handle, d))
        return handle
    rec = store.model(h, mid)
    return federation.live(doc.id, rec)["handle"]


def _release(tmp: list) -> None:
    for handle, d in tmp:
        try:
            bim.call("close", {"model": handle})
        except bim.BimError:
            pass
        for f in os.listdir(d):
            os.remove(os.path.join(d, f))
        os.rmdir(d)


def camera_at(point: list, origin: list, dist: float = 4000.0) -> dict:
    p = np.asarray(point, float) - np.asarray(origin, float)
    pos = p - LOOK * dist
    return {"position": [float(x) for x in pos], "direction": [float(x) for x in LOOK], "up": [0.0, 0.0, 1.0], "fov": 60.0, "target": [float(x) for x in p]}


@router.post("/docs/{doc_id}/bim/clash")
def clash(doc_id: str, body: ClashBody) -> dict:
    if body.mode not in MODES:
        raise HTTPException(400, "A clash mode is %s." % ", ".join(MODES))
    if not (0.0 <= body.tolerance <= 1000.0) or not (0.0 <= body.clearance <= 10000.0):
        raise HTTPException(400, "Tolerance is 0 to 1000 mm and clearance 0 to 10000 mm.")
    doc = _doc(doc_id)
    tmp: list = []
    try:
        with doc.lock:
            h = store.header(doc.drawing)
            names = {body.a: body.a, body.b: body.b}
            handles = [_handle(doc, h, body.a, tmp)]
            if body.b and body.b != body.a:
                handles.append(_handle(doc, h, body.b, tmp))
            for mid in (body.a, body.b):
                if mid and mid != bservice.MODEL_ID:
                    names[mid] = store.model(h, mid)["name"]
        res = bim.call("clash", {"models": handles, "mode": body.mode, "tolerance": body.tolerance / 1000.0, "clearance": body.clearance / 1000.0, "a_classes": body.a_classes, "b_classes": body.b_classes}, timeout=1800.0)
    except (bim.BimError, KeyError, store.BimStoreError, federation.FederationError) as err:
        raise HTTPException(503 if isinstance(err, bim.BimError) else 400, str(err.args[0]) if isinstance(err, KeyError) and err.args else str(err))
    finally:
        _release(tmp)

    def run(h, d):
        origin = h.get("origin") or [0.0, 0.0, 0.0]
        made = 0
        out = []
        for c in res["clashes"]:
            cam = camera_at(c["point"], origin)
            rec = {**c, "camera": cam}
            if body.topics:
                b = h.get("bcf") or {"path": "", "version": "3.0", "topics": []}
                h["bcf"] = b
                if len(b["topics"]) < MAX_TOPICS:
                    t = {"guid": str(uuid.uuid4()), "title": "Clash: %s %s with %s %s" % (c["a_class"][3:], c["a_name"] or c["a"], c["b_class"][3:], c["b_name"] or c["b"]),
                         "description": "%s, %.0f mm, found by a %s run of %s against %s." % (c["type"], c["distance"], body.mode, names.get(body.a, body.a), names.get(body.b or body.a, body.b or body.a)),
                         "status": "Open", "type": "Clash", "author": _author(), "created": _now(), "assigned": "", "model": body.a, "comments": [],
                         "viewpoints": [{"name": "clash", "camera": {k: cam[k] for k in ("position", "direction", "up", "fov")}, "selection": [c["a"], c["b"]], "clipping": []}]}
                    b["topics"].append(t)
                    rec["topic"] = t["guid"]
                    made += 1
            out.append(rec)
        h["clash"] = {"when": _now(), "a": body.a, "b": body.b, "mode": body.mode, "results": out[:2000]}
        return {"clashes": out, "count": len(out), "topics": made, "a": res["a"], "b": res["b"]}

    return _edit(doc_id, "BIMCLASH", run)


@router.post("/docs/{doc_id}/bim/checks")
def checks(doc_id: str, body: ChecksBody) -> dict:
    if body.model == bservice.MODEL_ID:
        raise HTTPException(400, "Check the building with its own check; these checks read IFC models.")

    def run(h, doc):
        rec = store.model(h, body.model)
        cur = federation.live(doc.id, rec)
        return bim.call("checks", {"model": cur["handle"]}, timeout=900.0)

    return _read(doc_id, run)


@router.post("/docs/{doc_id}/bim/compare")
def compare(doc_id: str, body: CompareBody) -> dict:
    _guard(body.path)
    try:
        new = federation.readable(body.path)
    except federation.FederationError as err:
        raise HTTPException(400, str(err))

    doc = _doc(doc_id)
    with doc.lock:
        h = store.header(doc.drawing)
        try:
            rec = store.model(h, body.model)
        except (KeyError, store.BimStoreError) as err:
            raise HTTPException(404, str(err))
    try:
        res = bim.call("diff", {"old": rec["path"], "new": new}, timeout=1800.0)
    except bim.BimError as err:
        raise HTTPException(503, str(err))

    def run(h, d):
        h["compare"] = {"model": body.model, "path": new, "when": _now(), "added": res["added"][:20000], "deleted": res["deleted"][:20000], "changed": dict(list(res["changed"].items())[:20000])}
        return {"model": body.model, "added": len(res["added"]), "deleted": len(res["deleted"]), "changed": len(res["changed"])}

    return _edit(doc_id, "BIMCOMPARE", run, undoable=False)


@router.delete("/docs/{doc_id}/bim/compare")
def clear_compare(doc_id: str) -> dict:
    def run(h, d):
        h.pop("compare", None)
        return {}

    return _edit(doc_id, "BIMCOMPARE", run, undoable=False)


@router.get("/docs/{doc_id}/bim/state")
def state(doc_id: str) -> dict:
    def run(h, doc):
        links = []
        for mid in h["order"]:
            rec = h["models"][mid]
            links.append({"id": mid, "changed": federation.changed_on_disk(doc.id, rec), "exists": os.path.isfile(rec["path"])})
        cmp = h.get("compare")
        return {"links": links, "clash": h.get("clash"), "compare": cmp and {**{k: cmp[k] for k in ("model", "path", "when")}, "added": cmp["added"], "changed": list(cmp["changed"].keys()), "deleted": cmp["deleted"]}}

    return _read(doc_id, run)
