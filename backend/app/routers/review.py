import base64
import json
import math
import os
from typing import Any, Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel

from app.bim import store as bstore
from app.building import model as bmodel
from app.core import pdfwork, reach
from app.core.outputs import OutputRefused, checked
from app.core.pdfwork import PdfLocked
from app.doc.document import CommandFailed
from app.doc.service import DocumentFault, service as docs
from app.review import kept
from app.review import marks as M
from app.review import pages as P
from app.review import plansets as PS
from app.review import registration as RG
from app.review import revisions as RV
from app.review import setcompare as SC
from app.review import sheets as SH
from app.review import sheettext as ST
from app.review import shown
from app.review import snapping as SN
from app.review import store as S
from app.review import symbols as SY
from app.review import takeoff as T
from app.routers import review_pdf
from app.routers.bim import _author
from app.services import bim

router = APIRouter(tags=["review"])
FAILURES = (S.ReviewError, P.PageError, OutputRefused, ValueError, KeyError, CommandFailed)


class Body(BaseModel):
    model_config = {"extra": "allow"}


class SetBody(BaseModel):
    path: str
    name: str = ""
    password: str = ""


class PathBody(BaseModel):
    model_config = {"extra": "allow"}
    path: str
    filter: dict[str, Any] = {}
    view: str = ""
    version: str = "3.0"
    title: str = ""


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
    align: str = "auto"
    a_points: list[list[float]] = []
    b_points: list[list[float]] = []


class CountBody(BaseModel):
    set: str
    page: int
    box: list[float]
    name: str = "Symbol"
    threshold: float = 0.82
    pages: list[int] = []
    any_rotation: bool = False
    scales: list[float] = []
    finds: Optional[list[dict[str, Any]]] = None
    unit_cost: Optional[float] = None
    labour: Optional[float] = None
    waste: Optional[float] = None
    assembly: str = ""


class RecipeBody(BaseModel):
    name: str
    kind: str = "area"
    formulas: list[dict[str, Any]] = []


class CarryBody(BaseModel):
    a_set: str
    b_set: str
    pairs: list[dict[str, Any]] = []
    align: str = "auto"


class ToolsBody(BaseModel):
    tools: list[dict[str, Any]]


def _doc(doc_id: str):
    try:
        return docs.get(doc_id)
    except DocumentFault as err:
        raise HTTPException(err.status, err.message)


def _fail(err):
    if isinstance(err, PdfLocked):
        raise HTTPException(423, str(err))
    if isinstance(err, bim.BimError):
        raise HTTPException(503, str(err))
    if isinstance(err, CommandFailed):
        raise HTTPException(409, str(err))
    if isinstance(err, KeyError):
        raise HTTPException(404, str(err.args[0]) if err.args else "Not found.")
    raise HTTPException(400, str(err))


def _guard(path: str) -> None:
    why = reach.refusal(path)
    if why:
        raise HTTPException(403, why)


def edit(doc_id: str, label: str, fn, undoable: bool = True):
    doc = _doc(doc_id)
    with doc.lock:
        if doc.get_runner().run is not None:
            raise HTTPException(409, "A command is running; finish it first.")
        try:
            with reach.host(doc), doc.transaction(label, undoable):
                if not bstore.is_bim(doc.drawing):
                    bstore.ensure(doc.drawing)
                R = S.header(doc.drawing)
                out = fn(R, doc)
                M.measured_again(R)
                kept.stow(R, doc.drawing)
                S.save(doc.drawing, R)
        except (*FAILURES, bim.BimError) as err:
            _fail(err)
        return {"rev": doc.rev, "result": out}


def read(doc_id: str, fn):
    doc = _doc(doc_id)
    with doc.lock:
        try:
            with reach.host(doc):
                return fn(S.header(doc.drawing), doc)
        except (*FAILURES, bim.BimError) as err:
            _fail(err)


def _page_path(doc_id: str, sid: str, n: int) -> str:
    return _page_file(doc_id, sid, n)[0]


def _page_file(doc_id: str, sid: str, n: int) -> tuple:
    """The file of a sheet, and whether its own markups are drawn with it because the review did not read them."""
    def run(R, d):
        S.page_of(R, sid, n)
        return S.file_of(R, sid), not R["sets"][sid].get("marks_read") or n > R["sets"][sid].get("marks_to", 0), shown.wants(R, sid)

    path, marks, wants = read(doc_id, run)
    try:
        return shown.copy(path, *wants), marks
    except (P.PageError, PdfLocked) as err:
        _fail(err)


def _source(path: str) -> str:
    full = os.path.abspath(os.path.expanduser(path.strip()))
    _guard(full)
    if not os.path.isfile(full):
        raise HTTPException(400, "The file was not found.")
    return full


def calc(doc_id: str, fn):
    """Work on a copy of the review, outside the drawing's lock: Save and every other window go on meanwhile."""
    def copy(R, d):
        kept.lay_out(R, d.drawing)
        return R

    R = read(doc_id, copy)
    try:
        with reach.host(_doc(doc_id)):
            return fn(R)
    except (*FAILURES, bim.BimError) as err:
        _fail(err)


@router.get("/docs/{doc_id}/review")
def summary(doc_id: str) -> dict:
    def run(R, d):
        sets = [{**s, "here": S.here(s), "file": S.file_name(s), "stale": bool(s.get("stamp")) and S.here(s) and M.stamp(s["path"]) != s["stamp"]} for s in (R["sets"][sid] for sid in R["order"] if sid in R["sets"])]
        return {"rev": d.rev, "sets": sets, "marks": R["marks"], "punch": R["punch"], "voice": R["voice"], "takeoff": T.table(R), "assemblies": R["assemblies"],
                "stamps": list(S.STAMPS), "marks_kinds": list(S.MARKS), "punch_status": list(S.PUNCH_STATUS), "mark_status": list(S.MARK_STATUS), "priorities": list(S.PRIORITY),
                "punch_views": R.get("punch_views") or {}, "binders": R.get("binders") or []}

    return read(doc_id, run)


@router.post("/docs/{doc_id}/review/sets")
def add_set(doc_id: str, body: SetBody) -> dict:
    full = _source(body.path)
    if body.password:
        pdfwork.unlock(full, body.password)
    info, found, why, when = calc(doc_id, lambda R: _opened(full))
    PS.name_pages(full, info)

    def run(R, d):
        st = S.add_set(R, full, body.name, info)
        if found is not None:
            st["marks_found"] = M.sync(R, st["id"], found, when)["added"]
        if why:
            st["marks_note"] = why
        return R["sets"][st["id"]]

    return edit(doc_id, "REVIEWSET", run)


def _opened(full: str) -> tuple:
    """What a file holds. Markups that cannot be read stay in the picture of the page and do not keep the file from opening."""
    info, when = P.describe(full), M.stamp(full)
    if info["kind"] != "pdf":
        return info, None, "", when
    try:
        return info, P.apart("app.review.notes:read_all", full, S.MAX_MARKS, limit=60.0, doing="Reading the markups", heavy=True), "", when
    except P.PageError as err:
        return info, None, str(err), when


@router.post("/docs/{doc_id}/review/sets/{sid}/unlock")
def unlock_set(doc_id: str, sid: str, body: Body) -> dict:
    path = read(doc_id, lambda R, d: S.file_of(R, sid))
    old = pdfwork.source(path)[1]
    pdfwork.unlock(path, str((body.model_extra or {}).get("password") or ""))
    try:
        P.apart("app.review.pdfread:size", path, 1)
    except (P.PageError, PdfLocked) as err:
        pdfwork.unlock(path, old)
        _fail(err)
    return {"id": sid}


@router.post("/docs/{doc_id}/review/sets/{sid}/sync")
def sync_set(doc_id: str, sid: str) -> dict:
    def look(R):
        path = S.file_of(R, sid)
        info, found, why, when = _opened(path)
        if found is None:
            raise S.ReviewError(why or "Only a PDF holds markups of its own.")
        if len(info["pages"]) != len(R["sets"][sid]["pages"]):
            raise S.ReviewError("The file has %d sheets now and had %d when it was added. Add it as a new set and compare the two." % (len(info["pages"]), len(R["sets"][sid]["pages"])))
        return found, when

    found, when = calc(doc_id, look)
    return edit(doc_id, "REVIEWSYNC", lambda R, d: M.take(R, sid, found, when))


@router.post("/docs/{doc_id}/review/sets/{sid}/relink")
def relink_set(doc_id: str, sid: str, body: SetBody) -> dict:
    full = _source(body.path)
    if body.password:
        pdfwork.unlock(full, body.password)
    info = calc(doc_id, lambda R: P.describe(full))

    def run(R, d):
        s = S.get_set(R, sid)
        if info["kind"] != s["kind"] or len(info["pages"]) != len(s["pages"]):
            raise S.ReviewError("That file is not the same set: it has %d %s sheets, the set has %d %s sheets." % (len(info["pages"]), info["kind"].upper(), len(s["pages"]), s["kind"].upper()))
        s["path"] = full
        return {"id": sid, "path": full}

    return edit(doc_id, "REVIEWSET", run, undoable=False)


def _team(doc_id: str, fn):
    from app.team.wire import TeamError

    try:
        return fn(_doc(doc_id))
    except TeamError as err:
        raise HTTPException(err.status, str(err))


@router.post("/docs/{doc_id}/review/sets/{sid}/send")
def send_set(doc_id: str, sid: str) -> dict:
    from app.team import setfiles

    path = read(doc_id, lambda R, d: S.file_of(R, sid))
    sent = _team(doc_id, lambda doc: setfiles.send(doc, path))

    def run(R, d):
        S.get_set(R, sid).update(sent=sent, file=os.path.basename(path)[:200])
        return {"id": sid, **sent}

    return edit(doc_id, "REVIEWSET", run, undoable=False)


@router.post("/docs/{doc_id}/review/sets/{sid}/fetch")
def fetch_set(doc_id: str, sid: str) -> dict:
    from app.team import setfiles

    s = read(doc_id, lambda R, d: dict(S.get_set(R, sid)))
    if S.here(s):
        return {"result": {"id": sid, "path": s["path"]}}
    path = _team(doc_id, lambda doc: setfiles.fetch(doc, (s.get("sent") or {}).get("sha", ""), len(s["pages"])))
    return relink_set(doc_id, sid, SetBody(path=path))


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
    path, marks = _page_file(doc_id, sid, n)
    try:
        data = P.png(P.render(path, n, dpi, marks))
    except (P.PageError, PdfLocked) as err:
        _fail(err)
    return Response(data, media_type="image/png", headers={"Cache-Control": "no-store"})


@router.get("/docs/{doc_id}/review/sets/{sid}/pages/{n}/region.png")
def region_png(doc_id: str, sid: str, n: int, x0: float, y0: float, x1: float, y1: float, dpi: float = 200.0) -> Response:
    box = [min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)]
    if not all(math.isfinite(v) for v in box) or not 10.0 <= dpi <= 2400.0:
        raise HTTPException(400, "Give a box in sheet millimetres and a dpi of 10 to 2400.")
    path, marks = _page_file(doc_id, sid, n)
    try:
        data = P.png(P.region(path, n, box, dpi, marks))
    except (P.PageError, PdfLocked) as err:
        _fail(err)
    return Response(data, media_type="image/png", headers={"Cache-Control": "no-store"})


@router.get("/docs/{doc_id}/review/sets/{sid}/outline")
def outline(doc_id: str, sid: str) -> dict:
    return calc(doc_id, lambda R: {"items": P.apart("app.review.pdfread:names", S.file_of(R, sid))[2] if S.get_set(R, sid)["kind"] == "pdf" else []})


@router.get("/docs/{doc_id}/review/sets/{sid}/pages/{n}/links")
def page_links(doc_id: str, sid: str, n: int) -> dict:
    path = _page_path(doc_id, sid, n)
    return calc(doc_id, lambda R: {"links": P.apart("app.review.pdfread:links", path, n) if P.kind_of(path) == "pdf" else []})


@router.get("/docs/{doc_id}/review/sets/{sid}/find")
def find_page(doc_id: str, sid: str, label: str) -> dict:
    return read(doc_id, lambda R, d: S.find_page(R, sid, label))


@router.post("/docs/{doc_id}/review/sets/{sid}/index")
def index_set(doc_id: str, sid: str) -> dict:
    def look(R):
        out = PS.index_set(R, sid)
        return out, {pg["n"]: {k: pg[k] for k in PS.INDEXED if pg.get(k) is not None} for pg in R["sets"][sid]["pages"]}

    out, sheets = calc(doc_id, look)

    def run(R, d):
        PS.take_index(R, sid, sheets)
        return out

    return edit(doc_id, "REVIEWINDEX", run)


@router.get("/docs/{doc_id}/review/search")
def search_sets(doc_id: str, q: str, sets: str = "") -> dict:
    only = [s for s in sets.split(",") if s]
    return calc(doc_id, lambda R: {"hits": PS.search(R, q, only), "unread": PS.unread(R, only), "partly": PS.partly(R, only)})


@router.post("/docs/{doc_id}/review/binders")
def add_binder(doc_id: str, body: Body) -> dict:
    v = body.model_extra or {}
    return edit(doc_id, "REVIEWBINDER", lambda R, d: PS.add_binder(R, str(v.get("name") or ""), list(v.get("sets") or [])))


@router.post("/docs/{doc_id}/review/sets/{sid}/pages/{n}/scale-region")
def scale_region(doc_id: str, sid: str, n: int, body: Body) -> dict:
    v = body.model_extra or {}
    return edit(doc_id, "TAKEOFFSCALE", lambda R, d: PS.calibrate_region(R, sid, n, v.get("box"), v))


@router.delete("/docs/{doc_id}/review/sets/{sid}/pages/{n}/scale-region/{i}")
def drop_scale_region(doc_id: str, sid: str, n: int, i: int) -> dict:
    def run(R, d):
        regs = S.page_of(R, sid, n).get("regions") or []
        if not 0 <= i < len(regs):
            raise KeyError("The sheet has no scale region %d." % i)
        regs.pop(i)
        return {"regions": len(regs)}

    return edit(doc_id, "TAKEOFFSCALE", run)


@router.get("/docs/{doc_id}/review/sets/{sid}/pages/{n}/text")
def page_words(doc_id: str, sid: str, n: int) -> dict:
    path = _page_path(doc_id, sid, n)
    try:
        return {"lines": ST.lines(path, n), "text": ST.nature(path, n)}
    except (P.PageError, PdfLocked) as err:
        _fail(err)


@router.get("/docs/{doc_id}/review/sets/{sid}/pages/{n}/snap")
def page_snap(doc_id: str, sid: str, n: int, x: float, y: float, r: float = 2.0) -> dict:
    path = _page_path(doc_id, sid, n)
    if not all(math.isfinite(v) for v in (x, y, r)) or not 0.01 <= r <= 50.0:
        raise HTTPException(400, "r is 0.01 to 50 sheet millimetres.")
    try:
        return {"snap": SN.nearest(path, n, x, y, r)}
    except (P.PageError, PdfLocked) as err:
        _fail(err)


@router.get("/docs/{doc_id}/review/marks/{mid}/image")
def mark_image(doc_id: str, mid: str) -> Response:
    from app.doc import underlays

    def run(R, d):
        m = next((x for x in R["marks"] if x["id"] == mid and x["kind"] == "image"), None)
        return m and {"image": kept.path_of(d.drawing, m)}

    m = read(doc_id, run)
    if m is None or reach.linked(m["image"], reach.home(_doc(doc_id))) or not os.path.isfile(m["image"] or ""):
        raise HTTPException(404, "The picture of that markup was not found.")
    kind = underlays.kind_of(m["image"])
    if kind not in ("png", "jpeg"):
        raise HTTPException(400, "A picture is a PNG or JPEG file.")
    with open(m["image"], "rb") as fh:
        return Response(fh.read(), media_type="image/" + kind, headers={"Cache-Control": "no-store"})


@router.delete("/docs/{doc_id}/review/binders/{bid}")
def drop_binder(doc_id: str, bid: str) -> dict:
    def run(R, d):
        keep = [b for b in R.get("binders") or [] if b["id"] != bid]
        if len(keep) == len(R.get("binders") or []):
            raise KeyError("No plan set %s." % bid)
        R["binders"] = keep
        return {"removed": bid}

    return edit(doc_id, "REVIEWBINDER", run)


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
    if (body.model_extra or {}).get("flatten"):
        return calc(doc_id, lambda R: _flat(R, sid, target))

    def run(R):
        path = S.file_of(R, sid)
        own = os.path.realpath(path) == os.path.realpath(target)
        rows = review_pdf.signed_guard(R, sid, target, bool((body.model_extra or {}).get("signed"))) if R["sets"][sid]["kind"] == "pdf" else []
        before = review_pdf.signed_part(rows, path)
        others = PS.current(R, sid)
        out = PS.annotate_pdf(R, sid, target)
        out.update(review_pdf.signed_after(rows, path, target, before))
        if others and any(others[0].values()):
            out["taken_over"] = others[0]
        waiting = sum(1 for m in R["marks"] if m["set"] == sid and review_pdf.is_removal(m))
        if waiting:
            out["warning"] = "%s only marked for removal. The words there can still be read in this file; redact takes them out." % ("1 place is" if waiting == 1 else "%d places are" % waiting)
        if not own:
            return out, None, "", None
        when = M.stamp(target)
        try:
            return out, P.apart("app.review.notes:read_all", target, S.MAX_MARKS, limit=60.0, doing="Reading the markups", heavy=True), when, others
        except P.PageError:
            return out, None, "", None

    own_uid(doc_id, sid)
    out, found, when, others = calc(doc_id, run)
    if found is not None:
        def note(R, d):
            if others:
                M.take(R, sid, *others[1:])
            M.saved(R, sid, found, when)
            M.sync(R, sid, found, when)
            S.get_set(R, sid).pop("form", None)

        try:
            edit(doc_id, "MARKUPSAVE", note, undoable=False)
        except HTTPException:
            pass
    return out


def _not_own(R: dict, target: str, why: str) -> None:
    for sid, st in R["sets"].items():
        if S.here(st) and os.path.realpath(st["path"]) == os.path.realpath(target):
            raise S.ReviewError("%s is the file of the set %s. %s" % (os.path.basename(target), st["name"], why))


def _flat(R: dict, sid: str, target: str) -> dict:
    _not_own(R, target, "Choose another file name: markups that are drawn into the page cannot be changed any more.")
    return {"path": target, "flattened": True, **SH.printed(R, sid, [], True, target)}


@router.post("/docs/{doc_id}/review/sets/{sid}/print")
def print_set(doc_id: str, sid: str, body: Body) -> dict:
    from app.output import printers

    v = body.model_extra or {}
    target = printers.find(v.get("printer"))
    if not target:
        raise HTTPException(400, "That printer is no longer on this computer.")

    def run(R):
        import tempfile

        st = S.get_set(R, sid)
        with tempfile.TemporaryDirectory(prefix="formcad-sheets-") as tmp:
            path = os.path.join(tmp, "sheets.pdf")
            SH.printed(R, sid, SH.ranges(v.get("pages"), len(st["pages"])), v.get("markups") is not False, path)
            count = len(P.describe(path)["pages"])
            with open(path, "rb") as fh:
                data = fh.read()
            try:
                said = printers.send(target, data, lambda: (P.png(P.render(path, n, 300.0, True)) for n in range(1, count + 1)), st["name"], v.get("copies") or 1)
            except printers.PrintError as err:
                raise S.ReviewError(str(err))
        return {"printed": target["name"][len(printers.PREFIX):], "message": said, "pages": count}

    return calc(doc_id, run)


@router.post("/docs/{doc_id}/review/sets/{sid}/arrange")
def arrange_set(doc_id: str, sid: str, body: Body) -> dict:
    v = body.model_extra or {}
    target = _pdf_target(v)
    use = bool(v.get("use"))

    def run(R):
        _not_own(R, target, "Choose another file name, so the old order can come back with Undo.")
        rows, others = v.get("pages"), PS.current(R, sid)
        if use:
            count = len(S.get_set(R, sid)["pages"])
            left = set(range(1, count + 1))
            for r in rows or []:
                r = {"page": r} if isinstance(r, int) else r
                if isinstance(r, dict) and not r.get("file") and not r.get("blank") and str(r.get("set") or sid) == sid:
                    left -= {int(r["page"])} if r.get("page") is not None else set(SH.ranges(r.get("pages"), count))
            n = SH.on_pages(R, sid, left)
            if n and not v.get("drop"):
                raise S.ReviewError("%d markups, notes or measurements lie on pages that would be left out. Say drop to leave them out too." % n)
        made = SH.arrange(R, sid, rows, target, _source)
        return (made, others, *(_opened(target) if use else (None, None, "", "")))

    def take(R, d):
        if others:
            M.sync(R, sid, *others[1:])
        return SH.take_over(R, sid, made, info, found, when)

    own_uid(doc_id, sid)
    made, others, info, found, _why, when = calc(doc_id, run)
    if use:
        edit(doc_id, "REVIEWPAGES", take)
    return _told(made)


def _told(made: dict) -> dict:
    """What a new file is; signatures counts those that a file made of other pages cannot keep."""
    return {**{k: made[k] for k in ("path", "pages", "unprotected")}, **({"signatures_lost": made["signatures"]} if made["signatures"] else {})}


@router.post("/docs/{doc_id}/review/combine")
def combine_sets(doc_id: str, body: Body) -> dict:
    v = body.model_extra or {}
    target = _pdf_target(v)

    def run(R):
        _not_own(R, target, "Choose another file name.")
        made = SH.arrange(R, "", v.get("items"), target, _source)
        return _told(made)

    return calc(doc_id, run)


@router.post("/docs/{doc_id}/review/sets/{sid}/split")
def split_set(doc_id: str, sid: str, body: Body) -> dict:
    v = body.model_extra or {}
    folder = os.path.abspath(os.path.expanduser(str(v.get("folder") or "").strip()))
    _guard(folder)
    if not v.get("folder") or not os.path.isdir(folder):
        raise HTTPException(400, "Choose a folder that exists for the new files.")

    def run(R):
        import tempfile

        tree = P.apart("app.review.pdfread:names", S.file_of(R, sid))[2] if v.get("by") == "bookmark" else []
        cut = SH.parts(R, sid, v.get("by"), tree)
        paths = [checked(p, (".pdf",), ".pdf") for p in SH.file_names(folder, str(v.get("name") or R["sets"][sid]["name"]), cut)]
        with tempfile.TemporaryDirectory(prefix="formcad-split-") as tmp:
            P.apart("app.review.pdfpages:split", SH.with_marks(R, sid, tmp), [[p, pages] for p, (_t, pages) in zip(paths, cut)], limit=pdfwork.LONG, doing="Splitting the PDF", heavy=True)
        return {"files": [{"path": p, "pages": pages} for p, (_t, pages) in zip(paths, cut)]}

    return calc(doc_id, run)


def _pdf_target(v: dict) -> str:
    try:
        target = checked(str(v.get("path") or ""), (".pdf",), ".pdf")
    except OutputRefused as err:
        raise HTTPException(400, str(err))
    _guard(target)
    return target


def own_uid(doc_id: str, sid: str) -> str:
    """The mark that tells this set's own markups in a file from those of others."""
    uid = read(doc_id, lambda R, d: S.get_set(R, sid).get("uid"))
    if uid:
        return uid

    def run(R, d):
        return S.get_set(R, sid).setdefault("uid", os.urandom(16).hex())

    return edit(doc_id, "REVIEWSET", run, undoable=False)["result"]


@router.get("/docs/{doc_id}/review/takeoff/bid")
def bid_summary(doc_id: str, overhead: Optional[float] = None, profit: Optional[float] = None, tax: Optional[float] = None) -> dict:
    return read(doc_id, lambda R, d: T.bid(R, overhead, profit, tax))


@router.post("/docs/{doc_id}/review/sets/{sid}/pages/{n}/calibrate")
def calibrate(doc_id: str, sid: str, n: int, body: Body) -> dict:
    return edit(doc_id, "TAKEOFFSCALE", lambda R, d: S.calibrate(R, sid, n, body.model_extra or {}))


@router.post("/docs/{doc_id}/review/marks")
def add_mark(doc_id: str, body: Body) -> dict:
    return edit(doc_id, "MARKUP", lambda R, d: S.add_mark(R, body.model_extra or {}, _author(doc_id)))


@router.patch("/docs/{doc_id}/review/marks/{mid}")
def change_mark(doc_id: str, mid: str, body: Body) -> dict:
    return edit(doc_id, "MARKUP", lambda R, d: S.edit_mark(R, mid, body.model_extra or {}, _author(doc_id)))


@router.get("/docs/{doc_id}/review/marks")
def list_marks(doc_id: str, set: str = "", page: int = 0, kind: str = "", status: str = "", author: str = "", text: str = "") -> dict:
    f = {k: v for k, v in (("set", set), ("page", page), ("kind", kind), ("status", status), ("author", author), ("text", text)) if v}
    return read(doc_id, lambda R, d: {"marks": S.mark_filter(R, f), "filter": f, "statuses": list(S.MARK_STATUS)})


@router.delete("/docs/{doc_id}/review/marks/{mid}")
def remove_mark(doc_id: str, mid: str) -> dict:
    return edit(doc_id, "MARKUP", lambda R, d: M.remove(R, mid))


@router.post("/docs/{doc_id}/review/marks/batch")
def batch_marks(doc_id: str, body: Body) -> dict:
    return edit(doc_id, "MARKUP", lambda R, d: M.batch(R, (body.model_extra or {}).get("ops"), _author(doc_id)))


@router.post("/docs/{doc_id}/review/marks/export")
def export_marks(doc_id: str, body: PathBody) -> dict:
    try:
        target = checked(body.path, (".csv", ".xlsx", ".pdf"), ".csv")
    except OutputRefused as err:
        raise HTTPException(400, str(err))
    _guard(target)

    def run(R):
        items = S.mark_filter(R, body.filter)
        if target.lower().endswith(".pdf"):
            return PS.marks_report(R, items, target, body.title or "Markup list", body.filter)
        rows = M.rows(R, items)
        S.write_rows(target, M.plain(rows) if target.lower().endswith(".csv") else rows, "Markups")
        return {"path": target, "markups": len(items)}

    return calc(doc_id, run)


def _file_mark(doc_id: str, mid: str) -> tuple:
    def run(R, d):
        m = next((x for x in R["marks"] if x["id"] == mid), None)
        if m is None:
            raise KeyError("No markup %s." % mid)
        if m.get("kept") and m["kind"] == "attachment":
            return {**m, "file": kept.path_of(d.drawing, m), "src": None}, ""
        return m, S.file_of(R, m["set"]) if m.get("src") else ""

    return read(doc_id, run)


@router.get("/docs/{doc_id}/review/marks/{mid}/look.png")
def mark_look(doc_id: str, mid: str, dpi: float = 150.0) -> Response:
    m, path = _file_mark(doc_id, mid)
    if not m.get("look") or not path:
        raise HTTPException(404, "That markup has no picture of its own.")
    try:
        px = P.apart("app.review.notes:look", path, m["page"], m["src"]["key"], min(600.0, max(20.0, dpi)))
    except (P.PageError, PdfLocked) as err:
        _fail(err)
    from app.output import pngwrite

    return Response(pngwrite.encode(px, level=4), media_type="image/png", headers={"Cache-Control": "no-store"})


@router.get("/docs/{doc_id}/review/marks/{mid}/attachment")
def mark_file(doc_id: str, mid: str) -> Response:
    m, path = _file_mark(doc_id, mid)
    if m["kind"] != "attachment":
        raise HTTPException(404, "That markup holds no file.")
    try:
        if m.get("src"):
            told, data = P.apart("app.review.notes:attached", path, m["page"], m["src"]["key"])
        else:
            _guard(m["file"])
            with open(m["file"], "rb") as fh:
                told, data = m["name"], fh.read()
    except (P.PageError, PdfLocked, OSError) as err:
        _fail(err)
    from urllib.parse import quote

    return Response(data, media_type="application/octet-stream", headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Content-Disposition": "attachment; filename*=UTF-8''%s" % quote(told)})


@router.post("/docs/{doc_id}/review/punch")
def add_punch(doc_id: str, body: Body) -> dict:
    return edit(doc_id, "PUNCH", lambda R, d: S.add_punch(R, body.model_extra or {}, _author(doc_id)))


@router.patch("/docs/{doc_id}/review/punch/{pid}")
def edit_punch(doc_id: str, pid: str, body: Body) -> dict:
    return edit(doc_id, "PUNCH", lambda R, d: S.edit_punch(R, pid, {**(body.model_extra or {}), "_who": _author(doc_id)}))


@router.delete("/docs/{doc_id}/review/punch/{pid}")
def remove_punch(doc_id: str, pid: str) -> dict:
    def run(R, d):
        n = len(R["punch"])
        R["punch"] = [p for p in R["punch"] if p["id"] != pid]
        if len(R["punch"]) == n:
            raise KeyError("No punch item %s." % pid)
        return {"removed": pid}

    return edit(doc_id, "PUNCHDEL", run)


def _punch_items(R: dict, body) -> tuple:
    f = dict(body.filter or {})
    if body.view:
        v = (R.get("punch_views") or {}).get(body.view)
        if v is None:
            raise KeyError("No saved punch view %s." % body.view)
        f = {**v, **f}
    return S.punch_filter(R, f), f


@router.get("/docs/{doc_id}/review/punch")
def list_punch(doc_id: str, status: str = "", priority: str = "", assignee: str = "", trade: str = "", set: str = "", due_before: str = "", text: str = "", view: str = "") -> dict:
    f = {k: v for k, v in (("status", status), ("priority", priority), ("assignee", assignee), ("trade", trade), ("set", set), ("due_before", due_before), ("text", text)) if v}

    def run(R, d):
        if view:
            f.update({k: v for k, v in ((R.get("punch_views") or {}).get(view) or {}).items() if k not in f})
        items = S.punch_filter(R, f)
        return {"items": items, "filter": f, "views": R.get("punch_views") or {}}

    return read(doc_id, run)


@router.put("/docs/{doc_id}/review/punch/views/{name}")
def save_punch_view(doc_id: str, name: str, body: Body) -> dict:
    return edit(doc_id, "PUNCHVIEW", lambda R, d: S.save_view(R, name, body.model_extra or {}))


@router.delete("/docs/{doc_id}/review/punch/views/{name}")
def drop_punch_view(doc_id: str, name: str) -> dict:
    def run(R, d):
        if name not in (R.get("punch_views") or {}):
            raise KeyError("No saved punch view %s." % name)
        del R["punch_views"][name]
        return {"removed": name}

    return edit(doc_id, "PUNCHVIEW", run)


@router.post("/docs/{doc_id}/review/punch/export")
def export_punch(doc_id: str, body: PathBody) -> dict:
    try:
        target = checked(body.path, (".csv", ".xlsx", ".pdf"), ".xlsx")
    except OutputRefused as err:
        raise HTTPException(400, str(err))
    _guard(target)

    def run(R, d):
        items, f = _punch_items(R, body)
        if target.lower().endswith(".pdf"):
            from app.review import report

            return report.punch_pdf(R, items, target, body.title or "Punch list", f, lambda p: S.sheet_label(R, p))
        rows = S.punch_rows(R, items)
        S.write_rows(target, rows, "Punch list")
        return {"path": target, "items": len(rows) - 1}

    return calc(doc_id, lambda R: run(R, None))


@router.post("/docs/{doc_id}/review/punch/bcf")
def punch_bcf(doc_id: str, body: PathBody) -> dict:
    from app.review import bcf as BX

    try:
        target = checked(body.path, (".bcf", ".bcfzip"), ".bcf")
    except OutputRefused as err:
        raise HTTPException(400, str(err))
    _guard(target)

    def run(R, d):
        items, _f = _punch_items(R, body)
        o = (bstore.header(d.drawing).get("origin") if bstore.is_bim(d.drawing) else None) or [0.0, 0.0, 0.0]
        topics = S.punch_topics(R, items)
        for t in topics:
            for vp in t["viewpoints"]:
                BX.frame(vp, o, False)
        try:
            return BX.write(target, topics, body.version if body.version in BX.VERSIONS else "3.0", {"name": "FormCAD punch list"})
        except BX.BcfError as err:
            raise S.ReviewError(str(err))

    return read(doc_id, run)


@router.post("/docs/{doc_id}/review/punch/issues")
def punch_to_issues(doc_id: str, body: Body) -> dict:
    from app.routers import bim as B

    v = body.model_extra or {}

    def run(R, d):
        flt = PathBody(path="x", filter=v.get("filter") or {}, view=str(v.get("view") or ""))
        items, _f = _punch_items(R, flt)
        topics = S.punch_topics(R, items)
        h = bstore.ensure(d.drawing)
        b = B._bcf(h)
        have = {t["guid"]: t for t in b["topics"]}
        added = updated = 0
        for t in topics:
            if t["guid"] in have:
                keep = have[t["guid"]]
                for k in ("title", "description", "status", "priority", "assigned", "due", "stage", "labels"):
                    keep[k] = t[k]
                keep["comments"] = t["comments"] + [c for c in keep.get("comments") or [] if not str(c.get("text", "")).startswith("Status: ")]
                updated += 1
            else:
                if len(b["topics"]) >= B.MAX_TOPICS:
                    raise S.ReviewError("The project already holds %d issues." % B.MAX_TOPICS)
                b["topics"].append(t)
                added += 1
        bstore.save(d.drawing, h)
        return {"added": added, "updated": updated}

    return edit(doc_id, "PUNCHISSUES", run)


@router.post("/docs/{doc_id}/review/voice")
def add_voice(doc_id: str, body: VoiceBody) -> dict:
    try:
        data = base64.b64decode(body.data, validate=True)
    except ValueError:
        raise HTTPException(400, "The recording is not valid base64.")
    return edit(doc_id, "VOICENOTE", lambda R, d: S.add_voice(R, d.drawing, body.model_dump(exclude={"data"}), data, _author(doc_id)))


@router.get("/docs/{doc_id}/review/voice/{vid}")
def get_voice(doc_id: str, vid: str) -> Response:
    def run(R, d):
        v = next((x for x in R["voice"] if x["id"] == vid), None)
        if v is None:
            raise KeyError("No voice note %s." % vid)
        data = d.drawing.blobs.get(v.get("kept") or "") or kept.old_voice(v)
        if data is None:
            raise KeyError("The recording of voice note %s is not on this computer. It was made with an earlier version, which did not keep it in the project." % vid)
        return data, v["mime"]

    data, mime = read(doc_id, run)
    return Response(data, media_type=mime, headers={"Cache-Control": "no-store"})


@router.post("/docs/{doc_id}/review/compare")
def compare(doc_id: str, body: CompareBody) -> dict:
    def run(R):
        pa, _pb = S.page_of(R, body.a_set, body.a_page), S.page_of(R, body.b_set, body.b_page)
        a, b = S.file_of(R, body.a_set), S.file_of(R, body.b_set)
        fit = RV._matrix(R, (body.a_set, body.a_page), (body.b_set, body.b_page), body.model_dump())
        _img, regions = P.compare(a, body.a_page, b, body.b_page, m=tuple(fit["matrix"]))
        if P._scanned(a, body.a_page) or P._scanned(b, body.b_page):
            told = SC.said(a, body.a_page, b, body.b_page, tuple(fit["matrix"]))
            regions = SC.without(regions, told)
            words = [*("%s, was %s." % (r["now"], r["was"]) for r in told["changed"][:12]), *("Text added: %s." % r["text"] for r in told["added"][:12]), *("Text removed: %s." % r["text"] for r in told["removed"][:12]),
                     *("Not sure: %s." % " / ".join(x for x in (r["was"], r["now"]) if x) for r in told["unsure"][:6]), *(x for x in P.describe_changes(regions, "", "", pa["w"], pa["h"]) if regions or not sum(told["counts"][:3])), told["note"]]
            regions = [{"what": "added", "box": r["box"], "ink": 0, "text": r["now"], "was": r["was"]} for r in told["changed"]] + regions
        else:
            regions = P.with_words(regions, ST.lines(a, body.a_page, False), ST.lines(b, body.b_page, False), tuple(fit["matrix"]))
            words = P.describe_changes(regions, ST.text(a, body.a_page), ST.text(b, body.b_page), pa["w"], pa["h"])
        return {"regions": regions[:200], "description": words, "added": sum(1 for r in regions if r["what"] == "added"), "removed": sum(1 for r in regions if r["what"] == "removed"), "fit": fit}

    return calc(doc_id, run)


@router.get("/docs/{doc_id}/review/compare.png")
def compare_png(doc_id: str, a_set: str, a_page: int, b_set: str, b_page: int, m: str = "") -> Response:
    try:
        fit = tuple(float(v) for v in m.split(",")) if m else None
    except ValueError:
        fit = ()
    if fit is not None and (len(fit) != 6 or not all(math.isfinite(v) for v in fit) or not 0.02 <= RG.scale_of(fit) <= 50.0):
        raise HTTPException(400, "m is the six numbers of the fit that compare returned.")

    def run(R):
        S.page_of(R, a_set, a_page)
        S.page_of(R, b_set, b_page)
        img, _ = P.compare(S.file_of(R, a_set), a_page, S.file_of(R, b_set), b_page, m=fit)
        return P.png(img)

    return Response(calc(doc_id, run), media_type="image/png", headers={"Cache-Control": "no-store"})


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
    scales = _scales(body)

    def look(R):
        s = S.get_set(R, body.set)
        S.page_of(R, body.set, body.page)
        pages = body.pages or [p["n"] for p in s["pages"]]
        return pages, SY.find(S.file_of(R, body.set), pages, body.page, body.box, body.any_rotation, scales, max(0.5, min(body.threshold, 0.99)))

    ready = calc(doc_id, look) if body.finds is None else None

    def run(R, d):
        S.page_of(R, body.set, body.page)
        if ready is not None:
            pages, got = ready
            hits, checked = [f for f in got["finds"] if f["sure"]], got["check"]
        else:
            hits, checked = [{"page": int(f["page"]), "at": f["at"]} for f in body.finds], 0
            pages = sorted({h["page"] for h in hits})
        prices = {k: getattr(body, k) for k in ("unit_cost", "labour", "waste") if getattr(body, k) is not None}
        made = []
        for pn in pages:
            pts = [h["at"] for h in hits if h["page"] == pn]
            if pts:
                made.append(T.add_item(R, {"kind": "count", "name": body.name, "set": body.set, "page": pn, "pts": pts, "assembly": body.assembly, **prices,
                                           "symbol": {"page": body.page, "box": body.box, "any_rotation": body.any_rotation, "scales": list(scales)}}))
        return {"count": len(hits), "pages": {str(m["page"]): len(m["pts"]) for m in made}, "items": [m["id"] for m in made], "unsure": checked}

    return edit(doc_id, "TAKEOFFCOUNT", run)


def _scales(body: CountBody) -> tuple:
    return tuple(min(2.0, max(0.5, float(x))) for x in (body.scales or [1.0]))[:5]


@router.post("/docs/{doc_id}/review/takeoff/find")
def find_symbol(doc_id: str, body: CountBody) -> dict:
    def run(R):
        s = S.get_set(R, body.set)
        S.page_of(R, body.set, body.page)
        return SY.find(S.file_of(R, body.set), body.pages or [p["n"] for p in s["pages"]], body.page, body.box, body.any_rotation, _scales(body), max(0.5, min(body.threshold, 0.99)))

    return calc(doc_id, run)


@router.get("/review/takeoff/recipes")
def get_recipes() -> dict:
    return {"recipes": T.recipes()}


@router.put("/review/takeoff/recipes")
def put_recipe(body: RecipeBody) -> dict:
    try:
        return {"recipe": T.save_recipe(body.name, body.kind, body.formulas), "recipes": T.recipes()}
    except (S.ReviewError, ValueError, TypeError) as err:
        raise HTTPException(400, str(err))


@router.delete("/review/takeoff/recipes/{name}")
def delete_recipe(name: str) -> dict:
    try:
        T.drop_recipe(name)
    except KeyError as err:
        raise HTTPException(404, str(err.args[0]))
    return {"recipes": T.recipes()}


@router.put("/docs/{doc_id}/review/takeoff/bid")
def set_bid(doc_id: str, body: Body) -> dict:
    def run(R, d):
        R["bid"] = T.rates(R, body.model_extra or {})
        return T.bid(R)

    return edit(doc_id, "TAKEOFFBID", run)


@router.get("/docs/{doc_id}/review/takeoff/revision/pairs")
def revision_pairs(doc_id: str, a_set: str, b_set: str) -> dict:
    return calc(doc_id, lambda R: RV.pairs(R, a_set, b_set))


@router.post("/docs/{doc_id}/review/takeoff/revision")
def revision_sheet(doc_id: str, body: CompareBody) -> dict:
    def run(R):
        got = RV.sheet(R, body.a_set, body.a_page, body.b_set, body.b_page, body.model_dump())
        return {**got, "summary": RV.summary(got["rows"])}

    return calc(doc_id, run)


@router.post("/docs/{doc_id}/review/takeoff/revision/carry")
def revision_carry(doc_id: str, body: CarryBody) -> dict:
    todo, ready = calc(doc_id, lambda R: RV.prepare(R, body.a_set, body.b_set, body.pairs or None, {"align": body.align}))
    return edit(doc_id, "TAKEOFFREVISION", lambda R, d: RV.carry(R, body.a_set, body.b_set, todo, ready))


@router.post("/docs/{doc_id}/review/takeoff/model")
def from_model(doc_id: str) -> dict:
    return edit(doc_id, "TAKEOFFMODEL", lambda R, d: T.from_model(R, bmodel.header(d.drawing)))


@router.post("/docs/{doc_id}/review/takeoff/export")
def export_takeoff(doc_id: str, body: PathBody) -> dict:
    try:
        target = checked(body.path, (".csv", ".xlsx", ".pdf"), ".xlsx")
    except OutputRefused as err:
        raise HTTPException(400, str(err))
    _guard(target)
    from app.review import takeoffbook

    def run(R):
        if not target.lower().endswith(".pdf"):
            return takeoffbook.export(R, target)
        for sid in {x["set"] for x in R["items"] if x.get("set") in R["sets"]}:
            S.file_of(R, sid)
        return P.apart_many("app.review.takeoffsheets:write", R, target, limit=pdfwork.LONG, doing="Drawing the takeoff sheets", heavy=True)

    return calc(doc_id, run)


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
    out = _clean_tools(body.tools)
    with open(_tools_path(), "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=1)
    return {"tools": out}


def _clean_tools(rows: list) -> list:
    out = []
    for t in rows[:100]:
        kind = str(t.get("kind") or "")
        if kind not in S.MARKS:
            raise HTTPException(400, "A tool's kind is one of %s." % ", ".join(S.MARKS))
        look: dict = {}
        try:
            M.style(look, {k: t[k] for k in ("width", "opacity", "fill", "font_size", "dash") if t.get(k) not in (None, "")})
        except S.ReviewError as err:
            raise HTTPException(400, str(err))
        out.append({"name": str(t.get("name") or kind)[:60], "kind": kind, "colour": str(t.get("colour") or "red")[:20], "text": str(t.get("text") or "")[:500], "subject": str(t.get("subject") or "")[:120], **look})
    return out


def _library_dirs() -> list:
    from app.core import config

    own = os.path.join(str(config.data_dir()), "markup-tool-sets")
    os.makedirs(own, exist_ok=True)
    out = [("own", own)]
    try:
        with open(os.path.join(str(config.data_dir()), "markup-tool-library.txt"), encoding="utf-8") as fh:
            shared = fh.read().strip()
        if shared and os.path.isdir(shared):
            out.append(("shared", shared))
    except OSError:
        pass
    return out


def _read_set(path: str) -> list:
    if reach.linked(path, os.path.dirname(path)):
        raise HTTPException(403, reach.refusal(path))
    with open(path, encoding="utf-8") as fh:
        raw = json.load(fh)
    rows = raw.get("tools") if isinstance(raw, dict) else raw
    if not isinstance(rows, list):
        raise HTTPException(400, "A tool set file holds a list of tools.")
    return _clean_tools(rows)


class ToolSetBody(BaseModel):
    path: str = ""
    name: str = ""
    library: str = ""


@router.get("/review/toolsets")
def tool_sets() -> dict:
    out = []
    for where, d in _library_dirs():
        for f in sorted(os.listdir(d))[:500]:
            if f.lower().endswith(".json"):
                try:
                    n = len(_read_set(os.path.join(d, f)))
                except (OSError, ValueError, HTTPException):
                    continue
                out.append({"name": f[:-5], "library": where, "tools": n})
    shared = next((d for w, d in _library_dirs() if w == "shared"), "")
    return {"sets": out, "shared_folder": shared}


@router.post("/review/toolsets/{action}")
def tool_set_action(action: str, body: ToolSetBody) -> dict:
    from app.core import config

    name = "".join(c for c in body.name if c.isalnum() or c in " -_")[:60].strip()
    dirs = dict(_library_dirs())
    if action == "library":
        p = body.path.strip()
        _guard(p)
        if p and not os.path.isdir(p):
            raise HTTPException(400, "The shared tool library is a folder that exists.")
        with open(os.path.join(str(config.data_dir()), "markup-tool-library.txt"), "w", encoding="utf-8") as fh:
            fh.write(p)
        return {"shared_folder": p}
    if action in ("save", "use", "delete") and not name:
        raise HTTPException(400, "Give the tool set a name of letters, digits, spaces, dashes or underscores.")
    where = dirs.get(body.library or "own") or dirs["own"]
    if action == "save":
        cur = get_tools()["tools"]
        with open(os.path.join(where, name + ".json"), "w", encoding="utf-8") as fh:
            json.dump({"format": "formcad-markup-tools", "version": 1, "tools": cur}, fh, indent=1)
        return {"saved": name, "library": body.library or "own", "tools": len(cur)}
    if action == "use":
        path = os.path.join(where, name + ".json")
        if not os.path.isfile(path):
            raise HTTPException(404, "No tool set %s in that library." % name)
        return put_tools(ToolsBody(tools=_read_set(path)))
    if action == "delete":
        path = os.path.join(dirs["own"], name + ".json")
        if not os.path.isfile(path):
            raise HTTPException(404, "No tool set %s in your own library." % name)
        os.remove(path)
        return {"removed": name}
    if action == "export":
        try:
            target = checked(body.path, (".json",), ".json")
        except OutputRefused as err:
            raise HTTPException(400, str(err))
        _guard(target)
        cur = get_tools()["tools"]
        with open(target, "w", encoding="utf-8") as fh:
            json.dump({"format": "formcad-markup-tools", "version": 1, "tools": cur}, fh, indent=1)
        return {"path": target, "tools": len(cur)}
    if action == "import":
        _guard(body.path)
        if not os.path.isfile(body.path):
            raise HTTPException(400, "The tool set file was not found.")
        try:
            rows = _read_set(body.path)
        except (OSError, ValueError) as err:
            raise HTTPException(400, "The tool set file cannot be read: %s" % err)
        cur = get_tools()["tools"]
        have = {(t["name"], t["kind"]) for t in cur}
        merged = cur + [t for t in rows if (t["name"], t["kind"]) not in have]
        return put_tools(ToolsBody(tools=merged[:100]))
    raise HTTPException(404, "A tool set action is save, use, delete, export, import or library.")


router.include_router(review_pdf.router)
