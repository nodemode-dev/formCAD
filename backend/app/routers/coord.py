import os
import tempfile
import uuid
from typing import Optional

import numpy as np
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.bim import clash as engine
from app.bim import federation, links, store
from app.building import export, identity
from app.building import model as bmodel
from app.building import service as bservice
from app.doc import ids
from app.routers.bim import MAX_TOPICS, _author, _doc, _edit, _guard, _now, _read
from app.services import bim

router = APIRouter(tags=["coordination"])
MODES = ("intersection", "clearance", "collision")
WORDS = {"clearance": "Gap", "collision": "Touching", "touching": "Touching"}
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
        export.write({**export.payload(hb, path, "IFC4", "design", "", key=identity.of(doc.drawing)), "bounds": None})
        handle = bim.call("open", {"path": path})["model"]
        tmp.append((handle, d))
        return handle
    rec = store.model(h, mid)
    return links.handle(h, doc.id, rec)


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


def _run(doc_id: str, body) -> tuple:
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
    return res, names


@router.post("/docs/{doc_id}/bim/clash")
def clash(doc_id: str, body: ClashBody) -> dict:
    if body.mode not in MODES:
        raise HTTPException(400, "A clash mode is %s." % ", ".join(MODES))
    if not (0.0 <= body.tolerance <= 1000.0) or not (0.0 <= body.clearance <= 10000.0):
        raise HTTPException(400, "Tolerance is 0 to 1000 mm and clearance 0 to 10000 mm.")
    res, names = _run(doc_id, body)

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
                         "description": "%s, %.0f mm, found by a %s run of %s against %s." % (WORDS.get(c["type"], "Overlap"),c["distance"], body.mode, names.get(body.a, body.a), names.get(body.b or body.a, body.b or body.a)),
                         "status": "Open", "type": "Clash", "author": _author(doc_id), "created": _now(), "assigned": "", "model": body.a, "comments": [],
                         "viewpoints": [{"name": "clash", "camera": {k: cam[k] for k in ("position", "direction", "up", "fov")}, "selection": [c["a"], c["b"]], "clipping": []}]}
                    b["topics"].append(t)
                    rec["topic"] = t["guid"]
                    made += 1
            out.append(rec)
        h["clash"] = {"when": _now(), "a": body.a, "b": body.b, "mode": body.mode, "results": out[:2000]}
        return {"clashes": out, "count": len(out), "topics": made, "a": res["a"], "b": res["b"]}

    return _edit(doc_id, "BIMCLASH", run)


CLASH_STATUS = ("New", "Active", "Reviewed", "Approved", "Resolved")


class ClashSetBody(BaseModel):
    name: str
    a: str
    b: str = ""
    mode: str = "intersection"
    tolerance: float = 2.0
    clearance: float = 50.0
    a_classes: list[str] = []
    b_classes: list[str] = []
    group_by: str = "none"
    topics: bool = True
    ignore_pairs: list[list[str]] = []


class ClashItemBody(BaseModel):
    status: Optional[str] = None
    assignee: Optional[str] = None
    note: Optional[str] = None


def _sets(h: dict) -> dict:
    if not isinstance(h.get("clash_sets"), dict):
        h["clash_sets"] = {}
    return h["clash_sets"]


@router.get("/docs/{doc_id}/bim/clash/sets")
def clash_sets(doc_id: str) -> dict:
    return _read(doc_id, lambda h, d: {"sets": [{k: v for k, v in s.items() if k != "items"} | {"counts": _counts(s)} for s in (h.get("clash_sets") or {}).values()], "statuses": list(CLASH_STATUS)})


def _counts(s: dict) -> dict:
    out = {}
    for it in (s.get("items") or {}).values():
        out[it["status"]] = out.get(it["status"], 0) + 1
    return out


@router.post("/docs/{doc_id}/bim/clash/sets")
def save_clash_set(doc_id: str, body: ClashSetBody) -> dict:
    if body.mode not in MODES:
        raise HTTPException(400, "A clash mode is %s." % ", ".join(MODES))
    if body.group_by not in ("none", "a", "b", "class", "storey"):
        raise HTTPException(400, "Group by none, a, b, class or storey.")
    if not (0.0 <= body.tolerance <= 1000.0) or not (0.0 <= body.clearance <= 10000.0):
        raise HTTPException(400, "Tolerance is 0 to 1000 mm and clearance 0 to 10000 mm.")

    def run(h, d):
        sets = _sets(h)
        if len(sets) >= 100:
            raise store.BimStoreError("A project keeps at most 100 clash sets.")
        sid = next((k for k, s in sets.items() if s["name"] == body.name.strip()), "") or ids.free("CS", sets, ids.base_of(h))
        while sid in sets and sets[sid]["name"] != body.name.strip():
            sid = "CS" + uuid.uuid4().hex[:4]
        old = sets.get(sid) or {}
        sets[sid] = {**body.model_dump(), "id": sid, "name": body.name.strip()[:80] or sid, "items": old.get("items") or {}, "runs": old.get("runs") or []}
        return {k: v for k, v in sets[sid].items() if k != "items"}

    return _edit(doc_id, "CLASHSET", run)


@router.delete("/docs/{doc_id}/bim/clash/sets/{sid}")
def drop_clash_set(doc_id: str, sid: str) -> dict:
    def run(h, d):
        if sid not in _sets(h):
            raise KeyError("No clash set %s." % sid)
        del h["clash_sets"][sid]
        return {"removed": sid}

    return _edit(doc_id, "CLASHSET", run)


def _group(c: dict, by: str) -> str:
    if by == "a":
        return "%s %s" % (c["a_class"][3:], c.get("a_name") or c["a"])
    if by == "b":
        return "%s %s" % (c["b_class"][3:], c.get("b_name") or c["b"])
    if by == "class":
        return "%s with %s" % (c["a_class"][3:], c["b_class"][3:])
    if by == "storey":
        return c.get("a_storey") or c.get("storey") or "No storey"
    return ""


@router.post("/docs/{doc_id}/bim/clash/sets/{sid}/run")
def run_clash_set(doc_id: str, sid: str) -> dict:
    s0 = _read(doc_id, lambda h, d: dict((h.get("clash_sets") or {}).get(sid) or {}))
    if not s0:
        raise HTTPException(404, "No clash set %s." % sid)
    body = ClashSetBody(**{k: s0[k] for k in ClashSetBody.model_fields if k in s0})
    res, names = _run(doc_id, body)

    def run(h, d):
        s = _sets(h).get(sid)
        if s is None:
            raise KeyError("No clash set %s." % sid)
        origin = h.get("origin") or [0.0, 0.0, 0.0]
        items = s.setdefault("items", {})
        engine.carry(items, res["clashes"])
        seen = set()
        new = again = 0
        b = h.get("bcf") or {"path": "", "version": "3.0", "topics": []}
        h["bcf"] = b
        topics = {t["guid"]: t for t in b["topics"]}
        norm = lambda x: x if x.startswith("Ifc") else "Ifc" + x
        skip = {frozenset((norm(p[0]), norm(p[1]))) for p in s.get("ignore_pairs") or [] if len(p) == 2}
        ignored = 0
        for c in res["clashes"]:
            if frozenset((c["a_class"], c["b_class"])) in skip:
                ignored += 1
                continue
            key = "%s|%s|%s" % (*sorted((c["a"], c["b"])), c["type"])
            seen.add(key)
            cam = camera_at(c["point"], origin)
            it = items.get(key)
            if it is None:
                it = {"key": key, "status": "New", "assignee": "", "note": "", "found": _now(), "topic": ""}
                new += 1
            else:
                again += 1
                if it["status"] == "Resolved":
                    it["status"] = "Active"
                elif it["status"] == "New":
                    it["status"] = "Active"
            it.update({k: c[k] for k in ("a", "b", "a_class", "b_class", "a_name", "b_name", "type", "distance", "point") if k in c})
            it["group"] = _group(c, s.get("group_by") or "none")
            it["camera"] = cam
            it["last"] = _now()
            if s.get("topics", True):
                t = topics.get(it.get("topic") or "")
                if t is None and len(b["topics"]) < MAX_TOPICS:
                    t = {"guid": str(uuid.uuid4()), "title": "Clash: %s %s with %s %s" % (c["a_class"][3:], c["a_name"] or c["a"], c["b_class"][3:], c["b_name"] or c["b"]),
                         "description": "%s, %.0f mm, from clash set %s." % (WORDS.get(c["type"], "Overlap"),c["distance"], s["name"]), "status": "Open", "type": "Clash", "author": _author(doc_id), "created": _now(),
                         "assigned": it.get("assignee", ""), "model": s["a"], "comments": [], "labels": ["clash", s["name"]],
                         "viewpoints": [{"name": "clash", "camera": {k: cam[k] for k in ("position", "direction", "up", "fov")}, "selection": [c["a"], c["b"]], "clipping": []}]}
                    b["topics"].append(t)
                    topics[t["guid"]] = t
                    it["topic"] = t["guid"]
                elif t is not None and t.get("status") in ("Resolved", "Closed"):
                    t["status"] = "Open"
            items[key] = it
        gone = 0
        for key, it in items.items():
            if key not in seen and it["status"] != "Resolved":
                it["status"] = "Resolved"
                it["resolved"] = _now()
                gone += 1
                t = topics.get(it.get("topic") or "")
                if t is not None and t.get("status") not in ("Closed",):
                    t["status"] = "Resolved"
        run_rec = {"when": _now(), "found": len(res["clashes"]) - ignored, "ignored": ignored, "new": new, "again": again, "resolved": gone}
        s["runs"] = (s.get("runs") or [])[-19:] + [run_rec]
        return {**run_rec, "set": sid, "counts": _counts(s)}

    return _edit(doc_id, "CLASHRUN", run)


@router.get("/docs/{doc_id}/bim/clash/sets/{sid}/items")
def clash_items(doc_id: str, sid: str, status: str = "", group: str = "") -> dict:
    def run(h, d):
        s = (h.get("clash_sets") or {}).get(sid)
        if s is None:
            raise KeyError("No clash set %s." % sid)
        rows = [it for it in (s.get("items") or {}).values() if (not status or it["status"] == status) and (not group or it.get("group") == group)]
        groups = {}
        for it in rows:
            groups[it.get("group") or ""] = groups.get(it.get("group") or "", 0) + 1
        return {"set": sid, "items": sorted(rows, key=lambda x: (x.get("group") or "", -float(x.get("distance") or 0))), "groups": groups}

    return _read(doc_id, run)


@router.patch("/docs/{doc_id}/bim/clash/sets/{sid}/items/{key:path}")
def clash_item(doc_id: str, sid: str, key: str, body: ClashItemBody) -> dict:
    if body.status is not None and body.status not in CLASH_STATUS:
        raise HTTPException(400, "A clash status is %s." % ", ".join(CLASH_STATUS))

    def run(h, d):
        s = (h.get("clash_sets") or {}).get(sid)
        it = (s or {}).get("items", {}).get(key)
        if it is None:
            raise KeyError("No clash %s in set %s." % (key, sid))
        for k in ("status", "assignee", "note"):
            v = getattr(body, k)
            if v is not None:
                it[k] = v[:400]
        t = next((x for x in (h.get("bcf") or {}).get("topics") or [] if x["guid"] == it.get("topic")), None)
        if t is not None:
            if body.assignee is not None:
                t["assigned"] = body.assignee[:120]
            if body.status is not None:
                t["status"] = {"New": "Open", "Active": "Open", "Reviewed": "In Progress", "Approved": "Closed", "Resolved": "Resolved"}[body.status]
        return it

    return _edit(doc_id, "CLASHITEM", run)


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
