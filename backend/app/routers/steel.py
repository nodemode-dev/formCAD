import json
import os
import re
from typing import Any, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.building import model as M
from app.building import steel as S
from app.core.outputs import OutputRefused, checked
from app.routers.building import FAILURES, _fail, edit, read

router = APIRouter(tags=["steel"])


class Body(BaseModel):
    model_config = {"extra": "allow"}


class RuleBody(BaseModel):
    template: Optional[dict[str, Any]] = None
    like: str = ""
    column_profile: str = ""
    beam_profile: str = ""


class MeshBody(BaseModel):
    slab: str
    spacing: float = 200.0
    diameter: float = 12.0
    cover: float = 30.0
    layer: str = "bottom"


class PathBody(BaseModel):
    path: str


class Nc1Body(BaseModel):
    folder: str
    ids: list[str] = []


class TableBody(BaseModel):
    table: str


class ExportBody(BaseModel):
    path: str
    table: str = ""


def _guard(path: str) -> None:
    from app.cmd import barred

    why = barred.path_refusal(path)
    if why:
        raise HTTPException(403, why)


@router.get("/steel/profiles")
def profiles() -> dict:
    cat = S.catalogue()
    return {"profiles": [{"name": k, **{x: v[x] for x in ("kind", "d", "w", "mass") if x in v}} for k, v in sorted(cat.items())]}


@router.post("/docs/{doc_id}/building/steel/connections")
def add_connection(doc_id: str, body: Body) -> dict:
    return edit(doc_id, "BCONNECT", lambda h, d: M.add(h, {**(body.model_extra or {}), "kind": "connection"}))


@router.post("/docs/{doc_id}/building/steel/rule")
def rule(doc_id: str, body: RuleBody) -> dict:
    def run(h, d):
        tpl = dict(body.template or {})
        if body.like:
            src = M.get(h, body.like)
            if src["kind"] != "connection":
                raise S.SteelError("Copy from a connection.")
            tpl = {"type": src["type"], "bolts": src["bolts"], "plate": src["plate"], "weld": src["weld"]}
        if not tpl:
            raise S.SteelError("Give a template connection, or the id of one to copy to similar joints.")
        tpl["when"] = {"column_profile": body.column_profile, "beam_profile": body.beam_profile}
        made = S.apply_rule(h, tpl)
        return {"made": [m["id"] for m in made], "joints": len(S.joints(h))}

    return edit(doc_id, "BCONNECTRULE", run)


@router.post("/docs/{doc_id}/building/steel/mesh")
def mesh(doc_id: str, body: MeshBody) -> dict:
    if body.layer not in ("bottom", "top"):
        raise HTTPException(400, "A mesh layer is bottom or top.")
    return edit(doc_id, "BREBAR", lambda h, d: [e["id"] for e in S.mesh_for(h, body.slab, body.spacing, body.diameter, body.cover, body.layer)])


@router.get("/rebar/shape-tables")
def shape_tables() -> dict:
    return {"default": S.DEFAULT_TABLE, "classes": list(S.SHAPE_CLASSES),
            "tables": [{k: t.get(k) for k in ("id", "name", "status", "note", "source", "classes")} for t in S.shape_tables().values()]}


@router.post("/rebar/shape-tables/import")
def shape_table_import(body: PathBody) -> dict:
    _guard(body.path)
    try:
        return S.import_shape_table(body.path)
    except S.SteelError as err:
        raise HTTPException(400, str(err))


@router.delete("/rebar/shape-tables/{tid}")
def shape_table_remove(tid: str) -> dict:
    try:
        S.remove_shape_table(tid)
    except S.SteelError as err:
        raise HTTPException(404, str(err))
    return {"removed": tid}


@router.post("/docs/{doc_id}/building/steel/shape-codes")
def set_shape_codes(doc_id: str, body: TableBody) -> dict:
    if body.table not in S.shape_tables():
        raise HTTPException(404, "No shape code table %s." % body.table)

    def run(h, d):
        h["project"]["shape_codes"] = body.table
        return body.table

    return edit(doc_id, "BPROJECT", run)


@router.get("/docs/{doc_id}/building/steel/schedule")
def schedule(doc_id: str, table: str = "") -> dict:
    return read(doc_id, lambda h, d: {**S.bending_schedule(h, table), "model_total_m": round(S.model_rebar_length(h), 3), "cover": S.cover_check(h), "congestion": S.congestion(h)})


@router.post("/docs/{doc_id}/building/steel/schedule/export")
def schedule_export(doc_id: str, body: ExportBody) -> dict:
    try:
        target = checked(body.path, (".csv", ".xlsx"), ".xlsx")
    except OutputRefused as err:
        raise HTTPException(400, str(err))
    _guard(target)

    def run(h, d):
        from app.review import store as RS

        s = S.bending_schedule(h, body.table)
        head =["Member", "Bar mark", "Type and size", "Number", "Length m", "Shape code", "Total m", "Mass kg", "Laps"]
        rows = [head] + [[r["member"], r["mark"], "%s%d" % (r["type"], r["size"]), r["number"], r["length_m"], r["shape"], r["total_m"], r["mass_kg"], r["laps"]] for r in s["rows"]]
        rows.append(["", "Total", "", "", "", "", s["total_m"], s["mass_kg"], ""])
        RS.write_rows(target, rows, "Bending schedule")
        return {"path": target, "rows": len(s["rows"]), "total_m": s["total_m"]}

    return read(doc_id, run)


@router.post("/docs/{doc_id}/building/steel/nc1")
def nc1(doc_id: str, body: Nc1Body) -> dict:
    folder = os.path.abspath(os.path.expanduser(body.folder.strip()))
    if not body.folder.strip() or not os.path.isdir(os.path.dirname(folder) or "/"):
        raise HTTPException(400, "Give a folder whose parent exists.")
    _guard(folder)

    def run(h, d):
        os.makedirs(folder, exist_ok=True)
        files = []
        for e in sorted(h["elements"].values(), key=lambda x: x["id"]):
            if body.ids and e["id"] not in body.ids:
                continue
            if e["kind"] in ("column", "beam") and e["profile"].get("name"):
                txt = S.nc1(h, e, h["project"].get("name") or "FormCAD")
            elif e["kind"] == "connection":
                txt = S.nc1_plate(h, e, h["project"].get("name") or "FormCAD")
            else:
                continue
            name = re.sub(r"[^A-Za-z0-9._-]", "_", e["id"]) + ".nc1"
            path = checked(os.path.join(folder, name), (".nc1",))
            with open(path, "w", encoding="ascii", errors="replace") as fh:
                fh.write(txt)
            files.append(path)
        if not files:
            raise S.SteelError("No catalogue steel members or connections to write.")
        return {"folder": folder, "files": files}

    return read(doc_id, run)


@router.post("/docs/{doc_id}/building/steel/sequence")
def sequence(doc_id: str) -> dict:
    return edit(doc_id, "BSEQUENCE", lambda h, d: {"steps": S.sequence(h)})


@router.get("/docs/{doc_id}/building/steel/analytical")
def analytical(doc_id: str) -> dict:
    return read(doc_id, lambda h, d: S.analytical(h))


@router.post("/docs/{doc_id}/building/steel/analytical/export")
def analytical_export(doc_id: str, body: PathBody) -> dict:
    try:
        target = checked(body.path, (".json",), ".json")
    except OutputRefused as err:
        raise HTTPException(400, str(err))
    _guard(target)

    def run(h, d):
        a = S.analytical(h)
        with open(target, "w", encoding="utf-8") as fh:
            json.dump({"format": "formcad-analytical", "version": 1, **a}, fh, indent=1)
        return {"path": target, "nodes": len(a["nodes"]), "members": len(a["members"])}

    return read(doc_id, run)
