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
        from app.team import client as team

        try:
            before = team.review_snapshot(doc.drawing)
            with doc.transaction(label, undoable):
                if not bstore.is_bim(doc.drawing):
                    bstore.ensure(doc.drawing)
                R = S.header(doc.drawing)
                out = fn(R, doc)
                S.save(doc.drawing, R)
                team.review_after(doc.drawing, before, label)
        except (*FAILURES, bim.BimError) as err:
            _fail(err)
        except team.TeamError as err:
            raise HTTPException(err.status, "The change was not made because the team server refused it: %s" % err)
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
                "stamps": list(S.STAMPS), "marks_kinds": list(S.MARKS), "punch_status": list(S.PUNCH_STATUS), "mark_status": list(S.MARK_STATUS), "priorities": list(S.PRIORITY),
                "punch_views": R.get("punch_views") or {}}

    return read(doc_id, run)


@router.post("/docs/{doc_id}/review/sets")
def add_set(doc_id: str, body: SetBody) -> dict:
    full = os.path.abspath(os.path.expanduser(body.path.strip()))
    _guard(full)
    if not os.path.isfile(full):
        raise HTTPException(400, "The file was not found.")
    return edit(doc_id, "REVIEWSET", lambda R, d: S.add_set(R, full, body.name))


@router.post("/docs/{doc_id}/review/sets/{sid}/relink")
def relink_set(doc_id: str, sid: str, body: SetBody) -> dict:
    full = os.path.abspath(os.path.expanduser(body.path.strip()))
    _guard(full)
    if not os.path.isfile(full):
        raise HTTPException(400, "The file was not found.")

    def run(R, d):
        s = S.get_set(R, sid)
        info = P.describe(full)
        if info["kind"] != s["kind"] or len(info["pages"]) != len(s["pages"]):
            raise S.ReviewError("That file is not the same set: it has %d %s sheets, the set has %d %s sheets." % (len(info["pages"]), info["kind"].upper(), len(s["pages"]), s["kind"].upper()))
        s["path"] = full
        return {"id": sid, "path": full}

    return edit(doc_id, "REVIEWSET", run, undoable=False)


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


@router.patch("/docs/{doc_id}/review/marks/{mid}")
def change_mark(doc_id: str, mid: str, body: Body) -> dict:
    return edit(doc_id, "MARKUP", lambda R, d: S.edit_mark(R, mid, body.model_extra or {}, _author()))


@router.get("/docs/{doc_id}/review/marks")
def list_marks(doc_id: str, set: str = "", page: int = 0, kind: str = "", status: str = "", author: str = "", text: str = "") -> dict:
    f = {k: v for k, v in (("set", set), ("page", page), ("kind", kind), ("status", status), ("author", author), ("text", text)) if v}
    return read(doc_id, lambda R, d: {"marks": S.mark_filter(R, f), "filter": f, "statuses": list(S.MARK_STATUS)})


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
    return edit(doc_id, "PUNCH", lambda R, d: S.edit_punch(R, pid, {**(body.model_extra or {}), "_who": _author()}))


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

    return read(doc_id, run)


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
        out.append({"name": str(t.get("name") or kind)[:60], "kind": kind, "colour": str(t.get("colour") or "red")[:20], "text": str(t.get("text") or "")[:200], "subject": str(t.get("subject") or "")[:120]})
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
