from collections import OrderedDict
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.electrical import calc
from app.electrical import store as EL
from app.routers.building import edit, read
from app.systems import route
from app.systems import store as Y

router = APIRouter(tags=["electrical"])
MODEL_ID = "E"
MAKERS = {"panels": EL.panel, "devices": EL.device, "circuits": EL.circuit, "ways": EL.way, "tables": EL.table}
_cache: "OrderedDict[tuple, dict]" = OrderedDict()


class Body(BaseModel):
    model_config = {"extra": "allow"}


def _v(body) -> dict:
    return dict(body.model_extra or {})


def _change(doc_id: str, label: str, fn) -> dict:
    def run(h, d):
        E = EL.header(d.drawing)
        out = fn(E, h, d)
        EL.save(d.drawing, E)
        return out

    return edit(doc_id, label, run)


def summary_of(E: dict) -> dict:
    return {"panels": list(E["panels"].values()), "devices": list(E["devices"].values()), "circuits": list(E["circuits"].values()), "ways": list(E["ways"].values()), "tables": list(E["tables"].values()), "settings": {**E["settings"], "demand": E["demand"]},
            "report": calc.report(E), "kinds": list(EL.DEVICES), "heights": {k: v[3] for k, v in EL.DEVICES.items()}, "loads": {k: v[0] for k, v in EL.DEVICES.items()}, "sections": list(calc.SECTIONS)}


def arrays(doc) -> dict:
    key = (doc.id, doc.rev)
    hit = _cache.get(key)
    if hit is None:
        hit = EL.mesh(EL.header(doc.drawing))
        _cache[key] = hit
        while len(_cache) > 4:
            _cache.popitem(last=False)
    return hit


def native_summary(doc) -> Optional[dict]:
    if EL.HEADER not in doc.drawing.header:
        return None
    E = EL.header(doc.drawing)
    if not (E["panels"] or E["devices"] or E["ways"]):
        return None
    return {"id": MODEL_ID, "name": "Electrical", "path": "", "visible": True, "opacity": 1.0, "edits": 0, "exists": True, "native": True, "systems": True}


def props(doc, ident: str) -> dict:
    E = EL.header(doc.drawing)
    x = E["panels"].get(ident) or E["devices"].get(ident) or E["ways"].get(ident)
    if x is None:
        raise KeyError("No electrical element %s." % ident)
    rep = calc.report(E)
    more = next((r for r in rep["panels"] + rep["ways"] if r["id"] == ident), {})
    c = next((r for r in rep["circuits"] if ident in r["device_ids"]), None)
    flat = {k: v for k, v in {**x, **more}.items() if isinstance(v, (str, int, float))}
    return {"id": ident, "guid": ident, "class": EL.IFC_CLASS.get(x.get("kind", ""), "IfcElectricDistributionBoard" if ident in E["panels"] else "IfcCableCarrierSegment"), "attributes": {"Name": x.get("name") or ident}, "psets": {"Electrical": flat, **({"Circuit": {k: v for k, v in c.items() if isinstance(v, (str, int, float))}} if c else {})}, "qtos": {}, "type": None, "container": None}


@router.get("/docs/{doc_id}/electrical")
def summary(doc_id: str) -> dict:
    return read(doc_id, lambda h, d: {"rev": d.rev, **summary_of(EL.header(d.drawing))})


@router.post("/docs/{doc_id}/electrical/settings")
def settings(doc_id: str, body: Body) -> dict:
    return _change(doc_id, "ELSETTINGS", lambda E, h, d: EL.settings(E, _v(body)))


@router.post("/docs/{doc_id}/electrical/wire")
def wire(doc_id: str, body: Body) -> dict:
    v = _v(body)
    return _change(doc_id, "ELWIRE", lambda E, h, d: EL.wire(E, str(v.get("circuit") or ""), [str(i) for i in v.get("devices") or []]))


@router.post("/docs/{doc_id}/electrical/size")
def size(doc_id: str, body: Body) -> dict:
    v = _v(body)

    def run(E, h, d):
        ids = [str(i) for i in v.get("circuits") or list(E["circuits"])]
        if v.get("panel"):
            ids = [c["id"] for c in E["circuits"].values() if c["panel"] == v["panel"]]
        fault, seconds = EL.num(v.get("fault") or 0.0, "fault current", 0.0, 1e6), EL.num(v.get("seconds") or 0.1, "clearing time", 0.001, 5.0)
        out = []
        for i in ids:
            c = EL._get(E, "circuits", i)
            if v.get("table") is not None:
                c["cable"]["table"] = str(v["table"])
            if c["devices"]:
                out.append(calc.size_circuit(E, c, fault, seconds))
        if not out:
            raise EL.ElectricalError("Put devices on a circuit first.")
        return {"sized": out}

    return _change(doc_id, "ELSIZE", run)


@router.post("/docs/{doc_id}/electrical/balance")
def balance(doc_id: str, body: Body) -> dict:
    v = _v(body)

    def run(E, h, d):
        EL._get(E, "panels", str(v.get("panel") or ""))
        return calc.balance(E, str(v["panel"]))

    return _change(doc_id, "ELBALANCE", run)


@router.post("/docs/{doc_id}/electrical/move")
def move(doc_id: str, body: Body) -> dict:
    v = _v(body)
    return _change(doc_id, "ELMOVE", lambda E, h, d: EL.move(E, [str(i) for i in v.get("ids") or []], v.get("by") or [0, 0, 0]))


@router.post("/docs/{doc_id}/electrical/lay")
def lay(doc_id: str, body: Body) -> dict:
    v = _v(body)

    def run(E, h, d):
        cid = str(v.get("circuit") or "")
        c = EL._get(E, "circuits", cid)
        S = Y.header(d.drawing)
        dia = EL.num(v.get("d") or 20.0, "diameter", 5.0, 500.0)
        for w in [w for w in E["ways"].values() if w.get("laid") == cid]:
            del E["ways"][w["id"]]
        made, long = [], 0.0
        for a, b in calc.lay(E, cid):
            got = route.find(h, S, a, b, {"kind": "pipe", "d": dia, "dn": 20, "system": ""}, {"clearance": v.get("clearance", 0.0), "step": v.get("step", 250.0), "lift": v.get("lift", 1000.0), "reach": 1500.0, "bend": 500.0, "wall_cost": 500.0})
            w = EL.way(E, {"kind": "conduit", "path": got["path"], "d": dia, "circuits": [cid]})
            w["laid"] = cid
            made.append(w["id"])
            long += got["length_m"]
        if not made:
            raise EL.ElectricalError("Put devices on the circuit first.")
        c["length"] = round(long, 2)
        return {"circuit": cid, "ways": made, "length_m": round(long, 2)}

    return _change(doc_id, "ELLAY", run)


@router.post("/docs/{doc_id}/electrical/{coll}")
def add(doc_id: str, coll: str, body: Body) -> dict:
    if coll not in MAKERS:
        raise HTTPException(404, "No such collection.")
    return _change(doc_id, "ELADD", lambda E, h, d: MAKERS[coll](E, _v(body)))


@router.patch("/docs/{doc_id}/electrical/{coll}/{ident}")
def change(doc_id: str, coll: str, ident: str, body: Body) -> dict:
    if coll not in MAKERS:
        raise HTTPException(404, "No such collection.")
    return _change(doc_id, "ELEDIT", lambda E, h, d: MAKERS[coll](E, _v(body), ident))


@router.delete("/docs/{doc_id}/electrical/{coll}/{ident}")
def remove(doc_id: str, coll: str, ident: str) -> dict:
    return _change(doc_id, "ELDEL", lambda E, h, d: EL.remove(E, coll, ident))
