import os
import time
from typing import Any, Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel

from app.bim import store as bstore
from app.building import designer, drawer
from app.building import drawings as D
from app.building import model as M
from app.building import sheets as SH
from app.building.model import BuildingError
from app.core.outputs import OutputRefused, checked
from app.doc.document import CommandFailed
from app.doc.service import DocumentFault, service as docs

router = APIRouter(tags=["sheets"])
FAILURES = (SH.SheetError, D.DrawingError, BuildingError, OutputRefused, ValueError, KeyError, CommandFailed)
_ASKED: dict = {}


class Body(BaseModel):
    model_config = {"extra": "allow"}


class PlaceBody(BaseModel):
    view: str
    at: Optional[list[float]] = None


class AutoBody(BaseModel):
    paper: str = "A1"
    replace: bool = False


class LayoutBody(BaseModel):
    views: list[str]
    paper: str = "A1"
    name: str = ""


class RulesBody(BaseModel):
    rules: list[dict[str, Any]]


class PublishBody(BaseModel):
    format: str = "pdf"
    path: str
    sheets: list[str] = []


def _doc(doc_id: str):
    try:
        return docs.get(doc_id)
    except DocumentFault as err:
        raise HTTPException(err.status, err.message)


def _fail(err):
    if isinstance(err, CommandFailed):
        raise HTTPException(409, str(err))
    if isinstance(err, KeyError):
        raise HTTPException(404, str(err.args[0]) if err.args else "Not found.")
    raise HTTPException(400, str(err))


def edit(doc_id: str, label: str, fn):
    doc = _doc(doc_id)
    with doc.lock:
        if doc.get_runner().run is not None:
            raise HTTPException(409, "A command is running; finish it first.")
        try:
            with doc.transaction(label):
                if not bstore.is_bim(doc.drawing):
                    bstore.ensure(doc.drawing)
                h = M.header(doc.drawing)
                S = SH.header(doc.drawing)
                designer.DOC.set(doc)
                result = fn(h, S)
                SH.save(doc.drawing, S)
        except FAILURES as err:
            _fail(err)
        return {"rev": doc.rev, "result": result}


def read(doc_id: str, fn):
    doc = _doc(doc_id)
    with doc.lock:
        try:
            designer.DOC.set(doc)
            return fn(M.header(doc.drawing), SH.header(doc.drawing), doc)
        except FAILURES as err:
            _fail(err)


def ahead(doc_id: str, fn) -> None:
    """Runs an edit on copies first, so that the views it needs are drawn while the document is free. What goes wrong here
    goes wrong again in the edit itself, which then says so."""
    try:
        fn(*read(doc_id, lambda h, S, d: (h, S)))
    except Exception:
        pass


def drawn(doc_id: str, pick, seconds: float | None = None, name: str = "") -> dict | None:
    """Has the views on the picked sheets drawn while the document is free. When the time is over first it says how far that
    is; the drawing goes on. With a name for what is picked, asking again does not read the whole building again."""
    end = None if seconds is None else time.monotonic() + seconds
    while True:
        asked, now = _ASKED.get(doc_id), _doc(doc_id).rev
        if name and asked and asked[:2] == (now, name) and any(drawer.busy(k) for k in asked[3]):
            of, keys = asked[2:]
        else:
            now, state, of, todo = read(doc_id, lambda h, S, d: (d.rev, *SH.to_draw(h, S, pick(S))))
            if not todo:
                _ASKED.pop(doc_id, None)
                return None
            drawer.want(doc_id, state, todo)
            keys = [k for k, _ in todo]
            _ASKED[doc_id] = (now, name, of, keys)
        if not drawer.wait(keys, 5.0 if end is None else end - time.monotonic()) and end is not None:
            left = sum(not drawer.known(k) for k in keys)
            return {"working": min(of, of - left + 1), "of": of, "part": round(drawer.part(keys), 2)}


def summary(S: dict) -> dict:
    return {"views": sorted(S["views"].values(), key=lambda v: int(v["id"][1:]) if v["id"][1:].isdigit() else 0), "sheets": S["sheets"], "rules": S["rules"], "titles": S["titles"], "templates": list(S["templates"].values()), "keynotes": S["keynotes"],
            "types": list(SH.TYPES), "scales": list(SH.SCALES), "details": list(SH.DETAILS), "renovation": list(D.RENOVATION), "sides": list(SH.SIDES), "schedules": list(D.SCHEDULES), "fields": list(SH.TITLE_FIELDS)}


@router.get("/docs/{doc_id}/sheets")
def get_sheets(doc_id: str) -> dict:
    return read(doc_id, lambda h, S, d: {"rev": d.rev, "building": D.signature(h) + SH.SITE.signature(d.drawing.header.get("SITE")), **summary(S)})


@router.post("/docs/{doc_id}/sheets/views")
def add_view(doc_id: str, body: Body) -> dict:
    return edit(doc_id, "BVIEW", lambda h, S: SH.add_view(h, S, body.model_extra or {}))


@router.patch("/docs/{doc_id}/sheets/views/{vid}")
def edit_view(doc_id: str, vid: str, body: Body) -> dict:
    return edit(doc_id, "BVIEW", lambda h, S: SH.edit_view(h, S, vid, body.model_extra or {}))


@router.delete("/docs/{doc_id}/sheets/views/{vid}")
def remove_view(doc_id: str, vid: str) -> dict:
    return edit(doc_id, "BVIEW", lambda h, S: SH.remove_view(S, vid))


@router.post("/docs/{doc_id}/sheets/sheets")
def add_sheet(doc_id: str, body: Body) -> dict:
    return edit(doc_id, "BSHEET", lambda h, S: SH.add_sheet(S, body.model_extra or {}))


@router.patch("/docs/{doc_id}/sheets/sheets/{sid}")
def edit_sheet(doc_id: str, sid: str, body: Body) -> dict:
    return edit(doc_id, "BSHEET", lambda h, S: SH.edit_sheet(S, sid, body.model_extra or {}))


@router.delete("/docs/{doc_id}/sheets/sheets/{sid}")
def remove_sheet(doc_id: str, sid: str) -> dict:
    return edit(doc_id, "BSHEET", lambda h, S: SH.remove_sheet(S, sid))


@router.post("/docs/{doc_id}/sheets/sheets/{sid}/place")
def place(doc_id: str, sid: str, body: PlaceBody) -> dict:
    def run(h, S):
        return SH.anchor(h, S, SH.place(S, sid, body.view, body.at))

    ahead(doc_id, run)
    return edit(doc_id, "BSHEET", run)


@router.post("/docs/{doc_id}/sheets/sheets/{sid}/unplace")
def unplace(doc_id: str, sid: str, body: PlaceBody) -> dict:
    def run(h, S):
        s = SH.sheet_of(S, sid)
        before = len(s["views"])
        s["views"] = [p for p in s["views"] if p["view"] != body.view]
        if len(s["views"]) == before:
            raise SH.SheetError("View %s is not on sheet %s." % (body.view, s["number"]))
        return s

    return edit(doc_id, "BSHEET", run)


@router.post("/docs/{doc_id}/sheets/auto")
def auto(doc_id: str, body: AutoBody) -> dict:
    def run(h, S):
        if not body.replace and any(v["type"] not in SH.SITE.TYPES for v in S["views"].values()):
            raise SH.SheetError("The project already has views or sheets; pass replace to start the set again.")
        if body.replace:
            SH.clear_set(S)
        return SH.default_set(h, S, body.paper)

    ahead(doc_id, run)
    return edit(doc_id, "BSHEETSET", run)


@router.post("/docs/{doc_id}/sheets/layout")
def layout(doc_id: str, body: LayoutBody) -> dict:
    def run(h, S):
        return SH.layout_views(h, S, body.views, body.paper, body.name)

    ahead(doc_id, run)
    return edit(doc_id, "BSHEET", run)


@router.put("/docs/{doc_id}/sheets/rules")
def rules(doc_id: str, body: RulesBody) -> dict:
    return edit(doc_id, "BVIEWRULES", lambda h, S: SH.set_rules(S, body.rules))


@router.put("/docs/{doc_id}/sheets/titles")
def titles(doc_id: str, body: Body) -> dict:
    def run(h, S):
        for k, v in (body.model_extra or {}).items():
            if k not in SH.TITLE_FIELDS:
                raise SH.SheetError("Title fields are %s." % ", ".join(SH.TITLE_FIELDS))
            S["titles"][k] = str(v or "")[:120]
        return S["titles"]

    return edit(doc_id, "BTITLES", run)


@router.get("/docs/{doc_id}/sheets/sheets/{sid}/preview.svg")
def preview(doc_id: str, sid: str, progress: bool = False) -> Response:
    data = None
    while data is None:
        far = drawn(doc_id, lambda S: [SH.sheet_of(S, sid)], 0.7 if progress else None, sid)
        if far:
            return JSONResponse(far, status_code=202, headers={"Cache-Control": "no-store"})
        data = read(doc_id, lambda h, S, d: None if SH.to_draw(h, S, [SH.sheet_of(S, sid)])[2] else SH.preview_svg(h, S, sid))
    return Response(data, media_type="image/svg+xml", headers={"Cache-Control": "no-store"})


@router.post("/docs/{doc_id}/sheets/publish")
def publish(doc_id: str, body: PublishBody) -> dict:
    from app.cmd import barred
    from app.core import reach

    fmt = body.format.lower()
    try:
        if fmt == "pdf":
            target = checked(body.path, (".pdf",), ".pdf")
        else:
            target = os.path.abspath(os.path.expanduser(body.path.strip()))
            reach.need(target, OutputRefused)
            if not body.path.strip() or not os.path.isdir(os.path.dirname(target) or "/"):
                raise OutputRefused("Publish %s files into a folder whose parent exists." % fmt.upper())
    except OutputRefused as err:
        raise HTTPException(400, str(err))
    why = barred.path_refusal(target)
    if why:
        raise HTTPException(403, why)
    drawn(doc_id, lambda S: [s for s in S["sheets"] if not body.sheets or s["id"] in body.sheets or s["number"] in body.sheets])
    return read(doc_id, lambda h, S, d: SH.publish(h, S, fmt, target, body.sheets or None))
