import base64
import json
import os
from typing import Any, Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel

from app.bim import store as bstore
from app.building import model as bmodel
from app.core.outputs import OutputRefused, checked
from app.doc.document import CommandFailed
from app.doc.service import DocumentFault, service as docs
from app.review import pages as P
from app.review import plansets as PS
from app.review import store as S
from app.review import takeoff as T
from app.services import bim

router = APIRouter(tags=["review"])
FAILURES = (S.ReviewError, P.PageError, OutputRefused, ValueError, KeyError, CommandFailed)


class Body(BaseModel):
    model_config = {"extra": "allow"}


class SetBody(BaseModel):
    path: str
    name: str = ""


class PathBody(BaseModel):
    path: str


class VoiceBody(BaseModel):
    set: str
    page: int = 1
    at: list[float] = [0.0, 0.0]
    mime: str = "audio/webm"
    seconds: float = 0.0
    data: str


class CompareBody(BaseModel):
    a_set: str
    a_page: int
    b_set: str
    b_page: int


class CountBody(BaseModel):
    set: str
    page: int
    box: list[float]
    name: str = "Symbol"
    threshold: float = 0.82
    pages: list[int] = []
    any_rotation: bool = False
    scales: list[float] = []


class ToolsBody(BaseModel):
    tools: list[dict[str, Any]]


def _doc(doc_id: str):
    try:
        return docs.get(doc_id)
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


def _author() -> str:
    from app.routers.bim import _author as a

    return a()


def _guard(path: str) -> None:
    from app.cmd import barred

    why = barred.path_refusal(path)
    if why:
        raise HTTPException(403, why)


def edit(doc_id: str, label: str, fn, undoable: bool = True):
    doc = _doc(doc_id)
    with doc.lock:
        if doc.get_runner().run is not None:
            raise HTTPException(409, "A command is running; finish it first.")
        try:
            with doc.transaction(label, undoable):
                if not bstore.is_bim(doc.drawing):
                    bstore.ensure(doc.drawing)
                R = S.header(doc.drawing)
                out = fn(R, doc)
                S.save(doc.drawing, R)
        except (*FAILURES, bim.BimError) as err:
            _fail(err)
        return {"rev": doc.rev, "result": out}


def read(doc_id: str, fn):
    doc = _doc(doc_id)
    with doc.lock:
        try:
            return fn(S.header(doc.drawing), doc)
        except (*FAILURES, bim.BimError) as err:
            _fail(err)


@router.get("/docs/{doc_id}/review")
def summary(doc_id: str) -> dict:
    def run(R, d):
        sets = [R["sets"][sid] for sid in R["order"] if sid in R["sets"]]
        return {"rev": d.rev, "sets": sets, "marks": R["marks"], "punch": R["punch"], "voice": R["voice"], "takeoff": T.table(R), "assemblies": R["assemblies"],
                "stamps": list(S.STAMPS), "marks_kinds": list(S.MARKS), "punch_status": list(S.PUNCH_STATUS)}

    return read(doc_id, run)


@router.post("/docs/{doc_id}/review/sets")
def add_set(doc_id: str, body: SetBody) -> dict:
    full = os.path.abspath(os.path.expanduser(body.path.strip()))
    _guard(full)
    if not os.path.isfile(full):
        raise HTTPException(400, "The file was not found.")
    return edit(doc_id, "REVIEWSET", lambda R, d: S.add_set(R, full, body.name))


@router.delete("/docs/{doc_id}/review/sets/{sid}")
def remove_set(doc_id: str, sid: str) -> dict:
    def run(R, d):
        S.get_set(R, sid)
        del R["sets"][sid]
        R["order"] = [x for x in R["order"] if x != sid]
        for key in ("marks", "punch", "voice"):
            R[key] = [x for x in R[key] if x.get("set") != sid]
        R["items"] = [x for x in R["items"] if x.get("set") != sid]
        return {"id": sid}

    return edit(doc_id, "REVIEWSET", run)


@router.get("/docs/{doc_id}/review/sets/{sid}/pages/{n}.png")
def page_png(doc_id: str, sid: str, n: int, dpi: float = 100.0) -> Response:
    if not 20.0 <= dpi <= 300.0:
        raise HTTPException(400, "dpi is 20 to 300.")
    path = read(doc_id, lambda R, d: (S.page_of(R, sid, n), S.get_set(R, sid)["path"])[1])
    try:
        data = P.png(P.render(path, n, dpi))
    except P.PageError as err:
        raise HTTPException(400, str(err))
    return Response(data, media_type="image/png", headers={"Cache-Control": "no-store"})


@router.get("/docs/{doc_id}/review/sets/{sid}/find")
def find_page(doc_id: str, sid: str, label: str) -> dict:
    return read(doc_id, lambda R, d: S.find_page(R, sid, label))


@router.post("/docs/{doc_id}/review/sets/{sid}/index")
def index_set(doc_id: str, sid: str) -> dict:
    return edit(doc_id, "REVIEWINDEX", lambda R, d: PS.index_set(R, sid))


@router.get("/docs/{doc_id}/review/search")
def search_sets(doc_id: str, q: str, sets: str = "") -> dict:
    return read(doc_id, lambda R, d: {"hits": PS.search(R, q, [s for s in sets.split(",") if s])})


@router.post("/docs/{doc_id}/review/binders")
def add_binder(doc_id: str, body: Body) -> dict:
    v = body.model_extra or {}
    return edit(doc_id, "REVIEWBINDER", lambda R, d: PS.add_binder(R, str(v.get("name") or ""), list(v.get("sets") or [])))


@router.post("/docs/{doc_id}/review/sets/{sid}/pages/{n}/scale-region")
def scale_region(doc_id: str, sid: str, n: int, body: Body) -> dict:
    v = body.model_extra or {}
    return edit(doc_id, "TAKEOFFSCALE", lambda R, d: PS.calibrate_region(R, sid, n, v.get("box"), v))


@router.post("/docs/{doc_id}/review/sets/{sid}/pages/{n}/verify-scale")
def verify_scale(doc_id: str, sid: str, n: int, body: Body) -> dict:
    v = body.model_extra or {}
    return read(doc_id, lambda R, d: PS.verify_scale(R, sid, n, v.get("points"), float(v.get("distance") or 0.0)))


@router.post("/docs/{doc_id}/review/sets/{sid}/annotated")
def annotated(doc_id: str, sid: str, body: PathBody) -> dict:
    try:
        target = checked(body.path, (".pdf",), ".pdf")
    except OutputRefused as err:
        raise HTTPException(400, str(err))
    _guard(target)
    return read(doc_id, lambda R, d: PS.annotate_pdf(R, sid, target))


@router.get("/docs/{doc_id}/review/takeoff/bid")
def bid_summary(doc_id: str, overhead: float = 10.0, profit: float = 8.0, tax: float = 0.0) -> dict:
    return read(doc_id, lambda R, d: T.bid(R, overhead, profit, tax))


@router.post("/docs/{doc_id}/review/sets/{sid}/pages/{n}/calibrate")
def calibrate(doc_id: str, sid: str, n: int, body: Body) -> dict:
    return edit(doc_id, "TAKEOFFSCALE", lambda R, d: S.calibrate(R, sid, n, body.model_extra or {}))


@router.post("/docs/{doc_id}/review/marks")
def add_mark(doc_id: str, body: Body) -> dict:
    return edit(doc_id, "MARKUP", lambda R, d: S.add_mark(R, body.model_extra or {}, _author()))


@router.delete("/docs/{doc_id}/review/marks/{mid}")
def remove_mark(doc_id: str, mid: str) -> dict:
    def run(R, d):
        before = len(R["marks"])
        R["marks"] = [m for m in R["marks"] if m["id"] != mid]
        if len(R["marks"]) == before:
            raise KeyError("No markup %s." % mid)
        return {"id": mid}

    return edit(doc_id, "MARKUP", run)


@router.post("/docs/{doc_id}/review/punch")
def add_punch(doc_id: str, body: Body) -> dict:
    return edit(doc_id, "PUNCH", lambda R, d: S.add_punch(R, body.model_extra or {}, _author()))


@router.patch("/docs/{doc_id}/review/punch/{pid}")
def edit_punch(doc_id: str, pid: str, body: Body) -> dict:
    return edit(doc_id, "PUNCH", lambda R, d: S.edit_punch(R, pid, body.model_extra or {}))


@router.post("/docs/{doc_id}/review/punch/export")
def export_punch(doc_id: str, body: PathBody) -> dict:
    try:
        target = checked(body.path, (".csv", ".xlsx"), ".xlsx")
    except OutputRefused as err:
        raise HTTPException(400, str(err))
    _guard(target)

    def run(R, d):
        rows = S.punch_rows(R)
        S.write_rows(target, rows, "Punch list")
        return {"path": target, "items": len(rows) - 1}

    return read(doc_id, run)


@router.post("/docs/{doc_id}/review/punch/bcf")
def punch_bcf(doc_id: str, body: PathBody) -> dict:
    try:
        target = checked(body.path, (".bcf", ".bcfzip"), ".bcf")
    except OutputRefused as err:
        raise HTTPException(400, str(err))
    _guard(target)
    return read(doc_id, lambda R, d: bim.call("bcf_write", {"path": target, "version": "3.0", "project": "FormCAD punch list", "topics": S.punch_topics(R), "author": _author()}))


@router.post("/docs/{doc_id}/review/voice")
def add_voice(doc_id: str, body: VoiceBody) -> dict:
    try:
        data = base64.b64decode(body.data, validate=True)
    except ValueError:
        raise HTTPException(400, "The recording is not valid base64.")
    return edit(doc_id, "VOICENOTE", lambda R, d: S.add_voice(R, d.id, body.model_dump(exclude={"data"}), data, _author()))


@router.get("/docs/{doc_id}/review/voice/{vid}")
def get_voice(doc_id: str, vid: str) -> Response:
    def run(R, d):
        v = next((x for x in R["voice"] if x["id"] == vid), None)
        if v is None:
            raise KeyError("No voice note %s." % vid)
        path = os.path.join(S.voice_dir(d.id), os.path.basename(v["file"]))
        with open(path, "rb") as fh:
            return fh.read(), v["mime"]

    data, mime = read(doc_id, run)
    return Response(data, media_type=mime, headers={"Cache-Control": "no-store"})


@router.post("/docs/{doc_id}/review/compare")
def compare(doc_id: str, body: CompareBody) -> dict:
    def run(R, d):
        pa, pb = S.page_of(R, body.a_set, body.a_page), S.page_of(R, body.b_set, body.b_page)
        a, b = S.get_set(R, body.a_set)["path"], S.get_set(R, body.b_set)["path"]
        _img, regions = P.compare(a, body.a_page, b, body.b_page)
        words = P.describe_changes(regions, P.page_text(a, body.a_page), P.page_text(b, body.b_page), max(pa["w"], pb["w"]), max(pa["h"], pb["h"]))
        return {"regions": regions[:60], "description": words, "added": sum(1 for r in regions if r["what"] == "added"), "removed": sum(1 for r in regions if r["what"] == "removed")}

    return read(doc_id, run)


@router.get("/docs/{doc_id}/review/compare.png")
def compare_png(doc_id: str, a_set: str, a_page: int, b_set: str, b_page: int) -> Response:
    def run(R, d):
        S.page_of(R, a_set, a_page)
        S.page_of(R, b_set, b_page)
        img, _ = P.compare(S.get_set(R, a_set)["path"], a_page, S.get_set(R, b_set)["path"], b_page)
        return P.png(img)

    return Response(read(doc_id, run), media_type="image/png", headers={"Cache-Control": "no-store"})


@router.post("/docs/{doc_id}/review/takeoff/items")
def add_item(doc_id: str, body: Body) -> dict:
    return edit(doc_id, "TAKEOFF", lambda R, d: T.add_item(R, body.model_extra or {}))


@router.patch("/docs/{doc_id}/review/takeoff/items/{iid}")
def edit_item(doc_id: str, iid: str, body: Body) -> dict:
    return edit(doc_id, "TAKEOFF", lambda R, d: T.edit_item(R, iid, body.model_extra or {}))


@router.delete("/docs/{doc_id}/review/takeoff/items/{iid}")
def remove_item(doc_id: str, iid: str) -> dict:
    def run(R, d):
        before = len(R["items"])
        R["items"] = [x for x in R["items"] if x["id"] != iid]
        if len(R["items"]) == before:
            raise KeyError("No takeoff item %s." % iid)
        return {"id": iid}

    return edit(doc_id, "TAKEOFF", run)


@router.post("/docs/{doc_id}/review/takeoff/count")
def count_symbol(doc_id: str, body: CountBody) -> dict:
    def run(R, d):
        s = S.get_set(R, body.set)
        S.page_of(R, body.set, body.page)
        pages = body.pages or [p["n"] for p in s["pages"]]
        thr = max(0.5, min(body.threshold, 0.99))
        if body.any_rotation or body.scales:
            scales = tuple(min(2.0, max(0.5, float(x))) for x in (body.scales or [1.0]))[:5]
            hits = PS.count_any(s["path"], pages, body.page, body.box, thr, scales=scales)
        else:
            hits = P.count_symbol(s["path"], pages, body.page, body.box, thr)
        made = []
        for pn in pages:
            pts = [h["at"] for h in hits if h["page"] == pn]
            if pts:
                made.append(T.add_item(R, {"kind": "count", "name": body.name, "set": body.set, "page": pn, "pts": pts}))
        return {"count": len(hits), "pages": {str(m["page"]): len(m["pts"]) for m in made}, "items": [m["id"] for m in made]}

    return edit(doc_id, "TAKEOFFCOUNT", run)


@router.post("/docs/{doc_id}/review/takeoff/model")
def from_model(doc_id: str) -> dict:
    return edit(doc_id, "TAKEOFFMODEL", lambda R, d: T.from_model(R, bmodel.header(d.drawing)))


@router.post("/docs/{doc_id}/review/takeoff/export")
def export_takeoff(doc_id: str, body: PathBody) -> dict:
    try:
        target = checked(body.path, (".csv", ".xlsx"), ".xlsx")
    except OutputRefused as err:
        raise HTTPException(400, str(err))
    _guard(target)

    def run(R, d):
        rows = T.export_rows(R)
        S.write_rows(target, rows, "Takeoff")
        return {"path": target, "items": len(rows) - 2, "total": T.table(R)["total"]}

    return read(doc_id, run)


def _tools_path() -> str:
    from app.core import config

    return os.path.join(str(config.data_dir()), "markup-tools.json")


@router.get("/review/tools")
def get_tools() -> dict:
    try:
        with open(_tools_path(), encoding="utf-8") as fh:
            raw = json.load(fh)
        return {"tools": raw if isinstance(raw, list) else []}
    except (OSError, ValueError):
        return {"tools": [{"name": "Revision cloud", "kind": "cloud", "colour": "red", "text": ""}, {"name": "Approved", "kind": "stamp", "colour": "green", "text": "Approved"}, {"name": "Note", "kind": "text", "colour": "blue", "text": ""}]}


@router.put("/review/tools")
def put_tools(body: ToolsBody) -> dict:
    out = []
    for t in body.tools[:100]:
        kind = str(t.get("kind") or "")
        if kind not in S.MARKS:
            raise HTTPException(400, "A tool's kind is one of %s." % ", ".join(S.MARKS))
        out.append({"name": str(t.get("name") or kind)[:60], "kind": kind, "colour": str(t.get("colour") or "red")[:20], "text": str(t.get("text") or "")[:200]})
    with open(_tools_path(), "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=1)
    return {"tools": out}
