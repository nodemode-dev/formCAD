import os
from collections import OrderedDict
from typing import Optional

import numpy as np
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.core.outputs import OutputRefused, checked
from app.routers.building import edit, read
from app.services import bim
from app.systems import losses, network, sizing
from app.systems import route as router_of
from app.systems import store as Y

router = APIRouter(tags=["systems"])
MODEL_ID = "Y"
OLDER = {"IfcDuctFitting": "IfcDuctSegment", "IfcPipeFitting": "IfcPipeSegment", "IfcCableCarrierSegment": "IfcPipeSegment", "IfcSanitaryTerminal": "IfcAirTerminal", "IfcFireSuppressionTerminal": "IfcAirTerminal"}
KNOWN = ("IfcDuctSegment", "IfcPipeSegment", "IfcUnitaryEquipment", "IfcFan", "IfcPump", "IfcBoiler", "IfcChiller", "IfcAirTerminal", "IfcTank")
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
    rows = Y.browser(S)
    for r in rows:
        a = network.analyse(S, r["id"])
        r.update({k: a[k] for k in ("needed_pa", "total_flow", "problems", "heat_w")}, critical=(a["critical"] or {}).get("name", ""))
    return {"schema": S["schema"], "systems": rows, "types": list(Y.TYPES), "equipment_kinds": list(Y.EQUIPMENT), "fixtures": list(losses.FIXTURES), "materials": Y.MATERIALS, "runs": list(S["runs"].values()), "equipment": list(S["equipment"].values())}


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
    v = body.model_extra or {}
    return edit(doc_id, "SYSRUN", _change(lambda S: Y.add_run(S, {**v, "path": Y.meet(S, str(v.get("system") or ""), v.get("path") or [])} if v.get("meet") else v)))


@router.post("/docs/{doc_id}/systems/runs/{rid}/size")
def size_run(doc_id: str, rid: str, body: SizeBody) -> dict:
    return edit(doc_id, "SYSSIZE", _change(lambda S: Y.size(S, rid, body.rate, body.aspect, body.vmax)))


@router.post("/docs/{doc_id}/systems/equipment")
def add_equipment(doc_id: str, body: Body) -> dict:
    return edit(doc_id, "SYSEQUIP", _change(lambda S: Y.add_equipment(S, body.model_extra or {})))


@router.get("/docs/{doc_id}/systems/network/{sid}")
def network_of(doc_id: str, sid: str) -> dict:
    def run(h, d):
        S = Y.header(d.drawing)
        if sid not in S["systems"]:
            raise KeyError("No system %s." % sid)
        return network.analyse(S, sid)

    return read(doc_id, run)


@router.post("/docs/{doc_id}/systems/network/{sid}/size")
def size_network(doc_id: str, sid: str, body: SizeBody) -> dict:
    return edit(doc_id, "SYSSIZE", _change(lambda S: Y.size_all(S, sid, body.rate, body.aspect, body.vmax)))


@router.post("/docs/{doc_id}/systems/network/{sid}/fall")
def fall(doc_id: str, sid: str, body: Body) -> dict:
    return edit(doc_id, "SYSFALL", _change(lambda S: Y.fall(S, sid, (body.model_extra or {}).get("slope", 1.0))))


@router.post("/docs/{doc_id}/systems/move")
def move(doc_id: str, body: Body) -> dict:
    v = body.model_extra or {}
    return edit(doc_id, "SYSMOVE", _change(lambda S: Y.move(S, [str(i) for i in v.get("ids") or []], v.get("by") or [0, 0, 0])))


def _ends(S: dict, v: dict) -> tuple:
    out = []
    for k in ("from", "to"):
        e = S["equipment"].get(v[k]) if isinstance(v.get(k), str) else None
        if isinstance(v.get(k), str) and e is None:
            raise KeyError("No equipment %s." % v[k])
        out.append([e["at"][0], e["at"][1], e["at"][2] + e["size"][2] / 2.0] if e else [Y.number(c, "position", -1e9, 1e9) for c in [*(v.get(k) or []), 0.0, 0.0][:3]])
    return out[0], out[1]


@router.post("/docs/{doc_id}/systems/route")
def auto_route(doc_id: str, body: Body) -> dict:
    v = body.model_extra or {}

    def plan(h, S):
        kind = str(v.get("kind") or "duct")
        shape = Y.shaped({"kind": kind, "system": str(v.get("system") or "")}, v)
        a, b = _ends(S, v)
        skip = []
        for i, p in enumerate((a, b)):
            hit = None if isinstance(v.get(("from", "to")[i]), str) else Y.nearest_run(S, str(v.get("system") or ""), p)
            if hit and hit[0] <= 200.0:
                p[:] = hit[1]
                skip.append(hit[2])
        return router_of.find(h, S, a, b, shape, {**v, "skip": skip})

    if v.get("preview"):
        return read(doc_id, lambda h, d: plan(h, Y.header(d.drawing)))

    def run(h, d):
        S = Y.header(d.drawing)
        got = plan(h, S)
        r = Y.add_run(S, {**v, "path": got["path"]})
        Y.save(d.drawing, S)
        return {**got, "id": r["id"]}

    return edit(doc_id, "SYSROUTE", run)


@router.post("/docs/{doc_id}/systems/connect")
def connect(doc_id: str, body: Body) -> dict:
    v = body.model_extra or {}

    def run(h, d):
        S = Y.header(d.drawing)
        made = []
        for i in v.get("ids") or []:
            e = S["equipment"].get(str(i))
            if e is None:
                raise KeyError("No equipment %s." % i)
            c = [e["at"][0], e["at"][1], e["at"][2] + e["size"][2] / 2.0]
            hit = Y.nearest_run(S, e["system"], c)
            if hit is None:
                raise Y.SystemsError("%s has no run to join yet; draw one first." % S["systems"][e["system"]]["name"])
            r = S["runs"][hit[2]]
            shape = Y.shaped({"kind": r["kind"], "system": e["system"]}, {**{k: x for k, x in r.items() if k in ("shape", "d", "w", "h", "dn", "insulation")}, **v})
            if not any(k in v for k in ("d", "w", "h", "dn")) and e["flow"] > 0 and r["kind"] == "duct" and r["shape"] == "round":
                shape["d"] = float(sizing.round_duct(e["flow"], 1.0)["diameter_mm"])
            got = router_of.find(h, S, hit[1], c, shape, {"clearance": 25.0, **v, "skip": [hit[2]]})
            made.append(Y.add_run(S, {**shape, "path": got["path"]})["id"])
        Y.save(d.drawing, S)
        return {"runs": made}

    return edit(doc_id, "SYSCONNECT", run)


@router.get("/docs/{doc_id}/systems/clashes")
def clash_list(doc_id: str, system: str = "") -> dict:
    return read(doc_id, lambda h, d: router_of.clashes(h, Y.header(d.drawing), system))


@router.post("/docs/{doc_id}/systems/holes")
def holes(doc_id: str, body: Body) -> dict:
    v = body.model_extra or {}
    return edit(doc_id, "SYSHOLES", lambda h, d: {"openings": router_of.holes(h, Y.header(d.drawing), str(v.get("system") or ""), Y.number(v.get("clearance", 50.0), "clearance", 0.0, 1000.0))})


@router.patch("/docs/{doc_id}/systems/{kind}/{oid}")
def change(doc_id: str, kind: str, oid: str, body: Body) -> dict:
    makers = {"runs": Y.edit_run, "equipment": Y.edit_equipment, "systems": Y.edit_system}
    if kind not in makers:
        raise HTTPException(404, "No such collection.")
    return edit(doc_id, "SYSEDIT", _change(lambda S: makers[kind](S, oid, body.model_extra or {})))


def props(doc, ident: str) -> dict:
    S = Y.header(doc.drawing)
    x = S["runs"].get(ident) or S["equipment"].get(ident)
    if x is not None:
        name = S["systems"][x["system"]]["name"]
        flat = {k: v for k, v in x.items() if isinstance(v, (str, int, float))}
        flat["system"] = name
        psets = {"Services": flat}
        if x.get("insulation"):
            psets["Insulation"] = x["insulation"]
        if ident in S["runs"]:
            flat["length_m"] = round(Y.length(x) / 1000.0, 3)
            here = [s for s in network.analyse(S, x["system"])["sections"] if s["run"] == ident]
            if here:
                psets["Flow"] = {"flow": max(s["flow"] for s in here), "velocity_ms": max(s.get("velocity_ms", 0.0) for s in here), "loss_pa": round(sum(s["pa"] for s in here), 2), "heat_w": round(network.heat(S, x), 1)}
        cls = Y.IFC_CLASS[x["kind"]] if ident in S["equipment"] else "IfcDuctSegment" if x["kind"] == "duct" else "IfcPipeSegment"
        return {"id": ident, "guid": ident, "class": cls, "attributes": {"Name": x.get("name") or ident}, "psets": psets, "qtos": {}, "type": None, "container": None}
    f = next((f for f in network.fittings(S) if f["id"] == ident), None)
    if f is None:
        raise KeyError("No systems element %s." % ident)
    here = [g for s in network.analyse(S, f["system"])["sections"] for g in s["fittings"] if g["id"] == ident]
    return {"id": ident, "guid": ident, "class": "IfcDuctFitting" if f["run_kind"] == "duct" else "IfcPipeFitting", "attributes": {"Name": ident}, "psets": {"Fitting": {"kind": f["kind"], "size": f["size"], "angle": f["angle"], **{"loss_%d" % (i + 1): "k %.3f, %.2f Pa" % (g["k"], g["pa"]) for i, g in enumerate(here)}}}, "qtos": {}, "type": None, "container": None}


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
        flat = {x["id"]: {k: v for k, v in x.items() if isinstance(v, (int, float)) or k in ("shape", "fixture")} for x in [*S["runs"].values(), *S["equipment"].values()]}
        for it in items:
            if flat.get(it["id"]):
                it["psets"] = {"FormCAD_Services": flat[it["id"]]}
        from app.electrical import calc
        from app.electrical import store as EL
        from app.routers import electrical as rel

        E = EL.header(d.drawing)
        circuits = [{"id": c["id"], "name": "%s %s" % (E["panels"][c["panel"]]["name"], c["name"])} for c in E["circuits"].values()]
        on = {i: c["id"] for c in E["circuits"].values() for i in [*c["devices"], *[w["id"] for w in E["ways"].values() if c["id"] in w["circuits"]]]}
        ea = rel.arrays(d)
        e0 = list(ea["tstart"]) + [len(ea["tris"])]
        for i, g in enumerate(ea["guids"]):
            sub = ea["tris"][e0[i]:e0[i + 1]]
            used, inv = np.unique(sub, return_inverse=True)
            x = E["panels"].get(str(g)) or E["devices"].get(str(g)) or E["ways"][str(g)]
            items.append({"id": str(g), "class": str(ea["classes"][i]), "system": on.get(str(g), ""), "name": x.get("name") or str(g), "verts": ea["verts"][used].round(2).tolist(), "tris": inv.reshape(-1, 3).tolist(), "psets": {"FormCAD_Electrical": {k: v for k, v in x.items() if isinstance(v, (int, float))}}})
        if not items:
            raise Y.SystemsError("Add runs or equipment before exporting.")
        from app.building import identity

        return {"key": identity.lasting(d), "systems": [*({"id": s["id"], "name": s["name"], "type": s["type"]} for s in S["systems"].values()), *({**c, "type": "electrical"} for c in circuits)], "items": items}

    params = read(doc_id, payload)
    try:
        target = checked(body.path, (".ifc", ".ifczip"), ".ifc")
        _guard(target)
        try:
            out = bim.call("services_ifc", {**params, "out": target}, timeout=600.0)
        except bim.BimError as err:
            if "is not a services class" not in str(err):
                raise
            for it in params["items"]:
                it["class"] = OLDER.get(it["class"], it["class"] if it["class"] in KNOWN else "IfcUnitaryEquipment")
            out = {**bim.call("services_ifc", {**params, "out": target}, timeout=600.0), "note": "This BIM worker is older than the app: fittings and devices were written under a plainer class. Update the worker to name them exactly."}
    except OutputRefused as err:
        raise HTTPException(400, str(err))
    except bim.BimError as err:
        raise HTTPException(503, str(err))
    if body.link:
        from app.routers.bim import PathBody as BimPath
        from app.routers.bim import add_model

        add_model(doc_id, BimPath(path=target, name=os.path.splitext(os.path.basename(target))[0]))
    return out
