import json
import os
from typing import Any, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.building import data, query
from app.building import model as M
from app.core.outputs import OutputRefused, checked
from app.doc import ids
from app.routers.building import FAILURES, _fail, edit, read

router = APIRouter(tags=["bimdata"])
BSDD = "https://api.bsdd.buildingsmart.org/api/Class/Search/v1"


class FindBody(BaseModel):
    text: str


class CellBody(BaseModel):
    id: str
    key: str
    value: Any = None


class ExprBody(BaseModel):
    id: str
    name: str
    formula: str = ""


class ValueBody(BaseModel):
    id: str
    prop: str
    value: Any = None
    source: str = "typed"


class PathBody(BaseModel):
    path: str


class DefsBody(BaseModel):
    definitions: list[dict[str, Any]]


class BsddBody(BaseModel):
    enabled: bool


def _guard(path: str) -> None:
    from app.core import reach

    why = reach.refusal(path)
    if why:
        raise HTTPException(403, why)


@router.post("/docs/{doc_id}/building/find")
def find(doc_id: str, body: FindBody) -> dict:
    return read(doc_id, lambda h, d: query.run(h, body.text))


@router.get("/docs/{doc_id}/building/schedules/{kind}")
def schedule(doc_id: str, kind: str) -> dict:
    return read(doc_id, lambda h, d: data.schedule(h, kind))


@router.patch("/docs/{doc_id}/building/schedules/{kind}")
def schedule_cell(doc_id: str, kind: str, body: CellBody) -> dict:
    return edit(doc_id, "BSCHEDULE", lambda h, d: data.edit_cell(h, kind, body.id, body.key, body.value))


@router.post("/docs/{doc_id}/building/schedules/{kind}/export")
def schedule_export(doc_id: str, kind: str, body: PathBody) -> dict:
    try:
        target = checked(body.path, (".csv", ".xlsx"), ".xlsx")
    except OutputRefused as err:
        raise HTTPException(400, str(err))
    _guard(target)
    return read(doc_id, lambda h, d: data.export_schedule(h, kind, target))


class DesignBody(BaseModel):
    model_config = {"extra": "allow"}


def _design(h: dict, sid: str) -> dict:
    from app.building import designer as DS

    d = (h.get("schedules") or {}).get(sid)
    if d is None:
        raise KeyError("No schedule %s." % sid)
    return d


@router.get("/docs/{doc_id}/building/designer")
def designer_list(doc_id: str) -> dict:
    from app.building import designer as DS

    return read(doc_id, lambda h, d: {"schedules": list((h.get("schedules") or {}).values()), "sources": list(DS.SOURCES), "ops": list(DS.OPS), "totals": list(DS.TOTALS)})


@router.post("/docs/{doc_id}/building/designer")
def designer_save(doc_id: str, body: DesignBody) -> dict:
    from app.building import designer as DS

    def run(h, d):
        defn = DS.check(body.model_extra or {})
        S = h.setdefault("schedules", {})
        if not defn["id"]:
            if len(S) >= DS.MAX_SCHEDULES:
                raise DS.DesignerError("A project keeps at most %d schedules." % DS.MAX_SCHEDULES)
            defn["id"] = ids.free("SC", S, ids.base_of(h))
        S[defn["id"]] = defn
        return defn

    try:
        return edit(doc_id, "BDESIGN", run)
    except DS.DesignerError as err:
        raise HTTPException(400, str(err))


@router.delete("/docs/{doc_id}/building/designer/{sid}")
def designer_drop(doc_id: str, sid: str) -> dict:
    def run(h, d):
        _design(h, sid)
        del h["schedules"][sid]
        return {"removed": sid}

    return edit(doc_id, "BDESIGN", run)


@router.get("/docs/{doc_id}/building/designer/{sid}")
def designer_eval(doc_id: str, sid: str) -> dict:
    from app.building import designer as DS

    try:
        return read(doc_id, lambda h, d: DS.evaluate(d, h, _design(h, sid)))
    except DS.DesignerError as err:
        raise HTTPException(400, str(err))


@router.post("/docs/{doc_id}/building/designer/preview")
def designer_preview(doc_id: str, body: DesignBody) -> dict:
    from app.building import designer as DS

    try:
        return read(doc_id, lambda h, d: DS.evaluate(d, h, body.model_extra or {}))
    except DS.DesignerError as err:
        raise HTTPException(400, str(err))


@router.patch("/docs/{doc_id}/building/designer/{sid}")
def designer_cell(doc_id: str, sid: str, body: CellBody) -> dict:
    from app.building import designer as DS

    try:
        return edit(doc_id, "BSCHEDULE", lambda h, d: DS.edit_cell(h, _design(h, sid), body.id, body.key, body.value))
    except DS.DesignerError as err:
        raise HTTPException(400, str(err))


@router.post("/docs/{doc_id}/building/designer/{sid}/export")
def designer_export(doc_id: str, sid: str, body: PathBody) -> dict:
    from app.building import designer as DS

    try:
        target = checked(body.path, (".csv", ".xlsx"), ".xlsx")
    except OutputRefused as err:
        raise HTTPException(400, str(err))
    _guard(target)
    try:
        return read(doc_id, lambda h, d: DS.export(d, h, _design(h, sid), target))
    except DS.DesignerError as err:
        raise HTTPException(400, str(err))


@router.post("/docs/{doc_id}/building/expressions")
def expression(doc_id: str, body: ExprBody) -> dict:
    return edit(doc_id, "BEXPR", lambda h, d: data.set_expression(h, body.id, body.name, body.formula))


@router.post("/docs/{doc_id}/building/values")
def value(doc_id: str, body: ValueBody) -> dict:
    return edit(doc_id, "BVALUE", lambda h, d: data.edit_value(h, body.id, body.prop[:120], body.value, body.source))


@router.get("/docs/{doc_id}/building/elements/{eid}/history")
def history(doc_id: str, eid: str) -> dict:
    return read(doc_id, lambda h, d: {"id": eid, "history": list(M.get(h, eid).get("history") or [])})


@router.get("/attributes")
def get_defs() -> dict:
    return {"definitions": data.definitions(), "types": list(data.TYPES), "kinds": list(M.KINDS)}


@router.put("/attributes")
def put_defs(body: DefsBody) -> dict:
    try:
        return {"definitions": data.set_definitions(body.definitions)}
    except FAILURES as err:
        _fail(err)


@router.post("/docs/{doc_id}/building/attributes/apply")
def apply_defs(doc_id: str) -> dict:
    return edit(doc_id, "BATTRIBUTES", lambda h, d: data.apply_definitions(h))


@router.post("/docs/{doc_id}/building/cobie")
def cobie(doc_id: str, body: PathBody) -> dict:
    try:
        target = checked(body.path, (".xlsx",), ".xlsx")
    except OutputRefused as err:
        raise HTTPException(400, str(err))
    _guard(target)
    from app.routers.bim import _author

    return read(doc_id, lambda h, d: data.cobie(h, target, _author(doc_id), d.drawing))


class RequireBody(BaseModel):
    ids_path: str
    schema_name: str = "IFC4"
    mapping: str = ""
    bcf_out: str = ""


@router.post("/docs/{doc_id}/building/ids-check")
def ids_check(doc_id: str, body: RequireBody) -> dict:
    """The project's own building against an IDS file, as its IFC export would be."""
    from app.bim import requirements
    from app.bim.store import BimStoreError
    from app.building import identity
    from app.routers.bim import _author, _ids_path

    try:
        ids_path = _ids_path(body.ids_path)
        bcf = checked(body.bcf_out, (".bcf", ".bcfzip"), ".bcf") if body.bcf_out else ""
    except (BimStoreError, OutputRefused) as err:
        raise HTTPException(400, str(err))
    for p in (ids_path, bcf):
        if p:
            _guard(p)
    return read(doc_id, lambda h, d: requirements.check(h, identity.of(d.drawing), ids_path, body.schema_name, bcf, _author(doc_id), body.mapping))


def _bsdd_path() -> str:
    from app.core import config

    return os.path.join(str(config.data_dir()), "bsdd.json")


def _bsdd_on() -> bool:
    try:
        with open(_bsdd_path(), encoding="utf-8") as fh:
            return bool(json.load(fh).get("enabled"))
    except (OSError, ValueError, AttributeError):
        return False


@router.get("/bsdd")
def bsdd_state() -> dict:
    return {"enabled": _bsdd_on(), "service": BSDD}


@router.put("/bsdd")
def bsdd_set(body: BsddBody) -> dict:
    from app.core import guard

    if guard.CALLER.get():
        raise HTTPException(403, "Only the person at the FormCAD window turns online lookups on or off.")
    with open(_bsdd_path(), "w", encoding="utf-8") as fh:
        json.dump({"enabled": bool(body.enabled)}, fh)
    return {"enabled": bool(body.enabled)}


@router.get("/bsdd/search")
def bsdd_search(q: str, ifc: Optional[str] = None) -> dict:
    if not _bsdd_on():
        raise HTTPException(403, "bSDD lookups are off. Turn them on in the Data panel; they send the search text to buildingSMART.")
    text = (q or "").strip()
    if not 1 <= len(text) <= 120:
        raise HTTPException(400, "Search for 1 to 120 characters.")
    import httpx

    params: dict = {"SearchText": text, "limit": 25}
    if ifc:
        params["RelatedIfcEntities"] = [ifc[:60]]
    try:
        r = httpx.get(BSDD, params=params, timeout=15.0, headers={"accept": "application/json"})
        r.raise_for_status()
        raw = r.json()
    except (httpx.HTTPError, ValueError) as err:
        raise HTTPException(502, "bSDD did not answer: %s" % err)
    rows = [{"name": c.get("name", ""), "code": c.get("referenceCode", ""), "dictionary": c.get("dictionaryName", ""), "uri": c.get("uri", ""), "ifc": c.get("relatedIfcEntityNames") or []} for c in (raw.get("classes") or [])[:25]]
    return {"total": raw.get("totalCount", len(rows)), "classes": rows}
