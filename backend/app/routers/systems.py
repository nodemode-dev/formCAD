import os
from collections import OrderedDict
from typing import Optional

import numpy as np
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.core.outputs import OutputRefused, checked
from app.routers.building import edit, read
from app.services import bim
from app.systems import sizing
from app.systems import store as Y

router = APIRouter(tags=["systems"])
MODEL_ID = "Y"
_cache: "OrderedDict[tuple, dict]" = OrderedDict()


class Body(BaseModel):
    model_config = {"extra": "allow"}


class SizeBody(BaseModel):
    rate: float = 1.0
    aspect: float = 2.0
    vmax: float = 1.5


class CalcBody(BaseModel):
    kind: str = "round"
    flow: float
    rate: float = 1.0
    aspect: float = 2.0
    vmax: float = 1.5


class IfcBody(BaseModel):
    path: str
    link: bool = True


def _change(fn):
    def run(h, d):
        S = Y.header(d.drawing)
        out = fn(S)
        Y.save(d.drawing, S)
        return out

    return run


def summary_of(S: dict) -> dict:
    return {"schema": S["schema"], "systems": Y.browser(S), "types": list(Y.TYPES), "equipment_kinds": list(Y.EQUIPMENT), "runs": list(S["runs"].values()), "equipment": list(S["equipment"].values())}


def has_systems(doc) -> bool:
    S = Y.header(doc.drawing)
    return bool(S["runs"] or S["equipment"])


def arrays(doc) -> dict:
    key = (doc.id, doc.rev)
    hit = _cache.get(key)
    if hit is None:
        hit = Y.mesh(Y.header(doc.drawing))
        _cache[key] = hit
        while len(_cache) > 4:
            _cache.popitem(last=False)
    return hit


def native_summary(doc) -> Optional[dict]:
    if not has_systems(doc):
        return None
    return {"id": MODEL_ID, "name": "Systems", "path": "", "visible": True, "opacity": 1.0, "edits": 0, "exists": True, "native": True, "systems": True}


@router.get("/docs/{doc_id}/systems")
def systems_summary(doc_id: str) -> dict:
    return read(doc_id, lambda h, d: summary_of(Y.header(d.drawing)))


@router.post("/docs/{doc_id}/systems/systems")
def add_system(doc_id: str, body: Body) -> dict:
    return edit(doc_id, "SYSTEM", _change(lambda S: Y.add_system(S, body.model_extra or {})))


@router.post("/docs/{doc_id}/systems/runs")
def add_run(doc_id: str, body: Body) -> dict:
    return edit(doc_id, "SYSRUN", _change(lambda S: Y.add_run(S, body.model_extra or {})))


@router.post("/docs/{doc_id}/systems/runs/{rid}/size")
def size_run(doc_id: str, rid: str, body: SizeBody) -> dict:
    return edit(doc_id, "SYSSIZE", _change(lambda S: Y.size(S, rid, body.rate, body.aspect, body.vmax)))


@router.post("/docs/{doc_id}/systems/equipment")
def add_equipment(doc_id: str, body: Body) -> dict:
    return edit(doc_id, "SYSEQUIP", _change(lambda S: Y.add_equipment(S, body.model_extra or {})))


@router.delete("/docs/{doc_id}/systems/{kind}/{oid}")
def remove(doc_id: str, kind: str, oid: str) -> dict:
    if kind not in ("runs", "equipment", "systems"):
        raise HTTPException(404, "No such collection.")

    def run(S):
        if oid not in S[kind]:
            raise KeyError("No %s %s." % (kind.rstrip("s"), oid))
        if kind == "systems" and any(x["system"] == oid for x in list(S["runs"].values()) + list(S["equipment"].values())):
            raise Y.SystemsError("Remove the system's runs and equipment first.")
        del S[kind][oid]
        return {"removed": oid}

    return edit(doc_id, "SYSDEL", _change(run))


@router.post("/systems/size")
def calc(body: CalcBody) -> dict:
    try:
        if body.kind == "round":
            return sizing.round_duct(body.flow, body.rate)
        if body.kind == "rect":
            return sizing.rect_duct(body.flow, body.rate, body.aspect)
        if body.kind == "pipe":
            return sizing.pipe(body.flow, body.vmax)
    except ValueError as err:
        raise HTTPException(400, str(err))
    raise HTTPException(400, "kind is round, rect or pipe.")


@router.post("/docs/{doc_id}/systems/ifc")
def export_ifc(doc_id: str, body: IfcBody) -> dict:
    from app.routers.bim import _guard

    _guard(body.path)

    def payload(h, d):
        S = Y.header(d.drawing)
        a = arrays(d)
        t0 = list(a["tstart"]) + [len(a["tris"])]
        names = {**{r["id"]: (r["system"], r["id"]) for r in S["runs"].values()}, **{e["id"]: (e["system"], e["name"]) for e in S["equipment"].values()}}
        items = []
        for i, g in enumerate(a["guids"]):
            sub = a["tris"][t0[i]:t0[i + 1]]
            used, inv = np.unique(sub, return_inverse=True)
            sys_id, name = names.get(str(g), ("", str(g)))
            items.append({"id": str(g), "class": str(a["classes"][i]), "system": sys_id, "name": name, "verts": a["verts"][used].round(2).tolist(), "tris": inv.reshape(-1, 3).tolist()})
        if not items:
            raise Y.SystemsError("Add runs or equipment before exporting.")
        return {"key": d.id, "systems": list(S["systems"].values()), "items": items}

    params = read(doc_id, payload)
    try:
        target = checked(body.path, (".ifc", ".ifczip"), ".ifc")
        out = bim.call("services_ifc", {**params, "out": target})
    except OutputRefused as err:
        raise HTTPException(400, str(err))
    except bim.BimError as err:
        raise HTTPException(503, str(err))
    if body.link:
        from app.routers.bim import PathBody as BimPath
        from app.routers.bim import add_model

        add_model(doc_id, BimPath(path=target, name=os.path.splitext(os.path.basename(target))[0]))
    return out
