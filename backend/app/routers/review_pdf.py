"""Work on whole PDF sets: signatures, layers, forms, removal, links, comparing issues and taking markups over."""

import hashlib
import os
import re
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.core import guard, pdfwork
from app.review import carrymarks as CM
from app.review import marks as M
from app.review import pages as P
from app.review import setcompare as SC
from app.review import sheetlinks as SL
from app.review import sheets as SH
from app.review import shown, signed
from app.review import plansets as PS
from app.review import store as S

router = APIRouter(tags=["review"])
SUBJECT = "Remove for good"


class Body(BaseModel):
    model_config = {"extra": "allow"}

    def all(self) -> dict:
        return self.model_extra or {}


def _r():
    from app.routers import review

    return review


def _pdf(R: dict, sid: str) -> dict:
    st = S.get_set(R, sid)
    if st["kind"] != "pdf":
        raise S.ReviewError("Only a PDF set has this.")
    return st


def signatures(path: str) -> list:
    return P.apart("app.review.signed:read", path)


@router.get("/docs/{doc_id}/review/sets/{sid}/signatures")
def get_signatures(doc_id: str, sid: str) -> dict:
    def run(R):
        st = S.get_set(R, sid)
        rows = signatures(S.file_of(R, sid)) if st["kind"] == "pdf" else []
        how = {w: signed.verdict(rows, w) for w in ("markups", "fields")}
        return {"signatures": [{k: v for k, v in r.items() if k != "end"} for r in rows], "saving": how, "words": signed.words(rows, how["markups"]) if rows else ""}

    return _r().calc(doc_id, run)


def signed_guard(R: dict, sid: str, target: str, agreed: bool) -> list:
    """Stops writing into a signed file until somebody has agreed to it. A copy leaves the signed file as it is."""
    path = S.file_of(R, sid)
    rows = signatures(path)
    if rows and os.path.realpath(path) == os.path.realpath(target) and not agreed:
        raise S.ReviewError("%s Save a copy under another name%s." % (signed.words(rows, signed.verdict(rows)), ", or say signed true to write into this file" if guard.CALLER.get() else ""))
    return rows


def signed_part(rows: list, path: str) -> bytes:
    """The bytes that were signed, as a digest."""
    if not rows:
        return b""
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read(max(r["end"] for r in rows))).digest()


def signed_after(rows: list, path: str, target: str, before: bytes) -> dict:
    """Whether the signed bytes are still in the new file, letter for letter."""
    if not rows:
        return {}
    same = signed_part(rows, target) == before
    return {"signatures": len(rows), "signed_part_kept": same, "signature": signed.verdict(rows) if same else "breaks", "signed_original": path if os.path.realpath(path) != os.path.realpath(target) else ""}


@router.get("/docs/{doc_id}/review/sets/{sid}/layers")
def get_layers(doc_id: str, sid: str) -> dict:
    def run(R):
        st = S.get_set(R, sid)
        rows = P.apart("app.review.pdflayers:read", S.file_of(R, sid)) if st["kind"] == "pdf" else []
        want = st.get("layers") or {}
        for r in rows:
            if r["id"]:
                r["file"] = r["on"]
                r["on"] = bool(want.get(str(r["id"]), r["on"]))
        return {"layers": rows, "changed": bool(want)}

    return _r().calc(doc_id, run)


@router.put("/docs/{doc_id}/review/sets/{sid}/layers")
def put_layers(doc_id: str, sid: str, body: Body) -> dict:
    """{"layers": {"12": false}} by id or by name, or {"reset": true} for what the file says."""
    v = body.all()
    rows = [r for r in get_layers(doc_id, sid)["layers"] if r["id"]]

    def run(R, d):
        st = _pdf(R, sid)
        if not rows:
            raise S.ReviewError("This PDF has no layers.")
        if v.get("reset"):
            st.pop("layers", None)
            return {"layers": {}}
        asked = v.get("layers")
        if not isinstance(asked, dict) or not asked:
            raise S.ReviewError("Give the layers with true or false for each, by id or name.")
        ids = {str(r["id"]): r for r in rows}
        now = {k: r["on"] for k, r in ids.items()}
        for k, on in asked.items():
            hits = [str(k)] if str(k) in ids else [i for i, r in ids.items() if r["name"].lower() == str(k).lower()]
            if not hits:
                raise S.ReviewError("There is no layer %s. The file has: %s." % (k, ", ".join(dict.fromkeys(r["name"] for r in rows))[:400]))
            for i in hits:
                now[i] = bool(on)
                if on and ids[i].get("alone") is not None:
                    for j, r in ids.items():
                        if j != i and r.get("alone") == ids[i]["alone"]:
                            now[j] = False
        change = {k: on for k, on in now.items() if on != ids[k]["file"]}
        if change:
            st["layers"] = change
        else:
            st.pop("layers", None)
        return {"layers": change}

    return _r().edit(doc_id, "REVIEWLAYERS", run)


@router.get("/docs/{doc_id}/review/sets/{sid}/form")
def get_form(doc_id: str, sid: str) -> dict:
    def run(R):
        st = S.get_set(R, sid)
        if st["kind"] != "pdf":
            return {"fields": [], "xfa": False}
        got = P.apart("app.review.pdfform:read", S.file_of(R, sid))
        for r in got["fields"]:
            if r["name"] in (st.get("form") or {}):
                r["value"], r["filled"] = st["form"][r["name"]], True
        return got

    return _r().calc(doc_id, run)


@router.put("/docs/{doc_id}/review/sets/{sid}/form")
def put_form(doc_id: str, sid: str, body: Body) -> dict:
    """{"values": {"Field": "text"}}; {"clear": true} goes back to what the file holds."""
    v = body.all()
    if v.get("clear"):
        return _r().edit(doc_id, "REVIEWFORM", lambda R, d: (_pdf(R, sid).pop("form", None), {"form": {}})[1])
    values = v.get("values")
    if not isinstance(values, dict) or not values:
        raise HTTPException(400, "Give the values of the fields by name.")
    good = _r().calc(doc_id, lambda R: P.apart("app.review.pdfform:check", (_pdf(R, sid), S.file_of(R, sid))[1], values))

    def run(R, d):
        st = _pdf(R, sid)
        st["form"] = {**(st.get("form") or {}), **good}
        return {"form": st["form"]}

    return _r().edit(doc_id, "REVIEWFORM", run)


def _boxes(R: dict, sid: str, raw: Any) -> tuple:
    """The places to clear: those that are given, and the markups with the subject of removal."""
    out: dict = {}
    marks = []
    if raw is None:
        for m in R["marks"]:
            if m["set"] == sid and is_removal(m):
                xs, ys = [p[0] for p in m["pts"]], [p[1] for p in m["pts"]]
                out.setdefault(m["page"], []).append([min(xs), min(ys), max(xs), max(ys)])
                marks.append(m["id"])
    else:
        for r in raw if isinstance(raw, list) else [None]:
            try:
                b = [float(x) for x in r["box"]]
                b = [min(b[0], b[2]), min(b[1], b[3]), max(b[0], b[2]), max(b[1], b[3])]
                n = int(r["page"])
            except (TypeError, KeyError, ValueError, IndexError):
                raise S.ReviewError("Give the places as {page, box [x0, y0, x1, y1]} in sheet millimetres.")
            out.setdefault(n, []).append(b)
    for n, rows in out.items():
        pg = S.page_of(R, sid, n)
        for b in rows:
            b[:] = [max(0.0, b[0]), max(0.0, b[1]), min(pg["w"], b[2]), min(pg["h"], b[3])]
            if not (b[2] - b[0] > 0.2 and b[3] - b[1] > 0.2):
                raise S.ReviewError("A place to clear on page %d is empty or not on the sheet." % n)
    if not out:
        raise S.ReviewError("Nothing is marked for removal. Draw boxes with the tool Remove for good, or mark words.")
    return out, marks


def is_removal(m: dict) -> bool:
    return m.get("subject") == SUBJECT and m["kind"] in ("rect", "highlight", "cloud", "polygon")


@router.post("/docs/{doc_id}/review/sets/{sid}/redact/mark")
def mark_words(doc_id: str, sid: str, body: Body) -> dict:
    """Marks every place of the given words for removal. {"words": [...], "whole": true, "pages": "1-3"}"""
    from app.routers.bim import _author

    v = body.all()
    words = [str(w).strip() for w in (v["words"] if isinstance(v.get("words"), list) else [v.get("words") or ""]) if len(str(w).strip()) > 1][:50]
    if not words:
        raise HTTPException(400, "Give the words, each with two letters or more.")

    def look(R):
        st = _pdf(R, sid)
        path = shown.to_write(R, sid)
        return P.apart("app.review.redact:find", path, words, SH.ranges(v.get("pages"), len(st["pages"])), bool(v.get("whole")), S.MAX_ITEMS, limit=pdfwork.LONG, doing="Looking for the words", heavy=True)

    found = _r().calc(doc_id, look)
    if not found:
        return {"result": {"places": 0, "marks": [], "pages": []}}

    def run(R, d):
        ids = []
        for f in found:
            b = f["box"]
            ids.append(S.add_mark(R, {"kind": "rect", "set": sid, "page": f["page"], "pts": [b[:2], b[2:]], "colour": "red", "fill": "black", "opacity": 0.6, "subject": SUBJECT}, _author(doc_id))["id"])
        return {"places": len(ids), "marks": ids, "pages": sorted({f["page"] for f in found})}

    return _r().edit(doc_id, "REDACTMARK", run)


@router.post("/docs/{doc_id}/review/sets/{sid}/redact")
def redact_set(doc_id: str, sid: str, body: Body) -> dict:
    """Writes a new PDF without what lies in the marked places. With use the set goes on with the new file."""
    v = body.all()
    target = _r()._pdf_target(v)
    use = bool(v.get("use"))

    def run(R):
        _r()._not_own(R, target, "Choose another file name: what is removed does not come back.")
        st = _pdf(R, sid)
        others = PS.current(R, sid)
        boxes, ids = _boxes(R, sid, v.get("places"))
        marks = [m for m in PS.to_write(R, sid) if not is_removal(m)]
        done = P.apart("app.review.redact:remove", shown.to_write(R, sid), target, boxes, marks, st.get("gone") or {}, st.get("uid") or "", bool(v.get("pictures")), limit=max(pdfwork.LONG, 4.0 * len(boxes)), doing="Removing the marked places", heavy=True)
        made = {"path": target, "pages": done["pages"], "where": [(sid, p["n"], 0) for p in st["pages"]]}
        return done, made, ids, others, (_r()._opened(target) if use else (None, None, "", ""))

    _r().own_uid(doc_id, sid)
    done, made, ids, others, (info, found, _why, when) = _r().calc(doc_id, run)
    words = done.pop("words")
    if use:
        def take(R, d):
            if others:
                M.sync(R, sid, *others[1:])
            live = {f["nm"] for rows in (found or {"pages": {}})["pages"].values() for f in rows}
            R["marks"] = [m for m in R["marks"] if m["set"] != sid or m["id"] not in ids and M.name_of(m) in live]
            out = SH.take_over(R, sid, made, info, found, when)
            for p in S.get_set(R, sid)["pages"]:
                if any(re.search(r"(?<!\w)%s(?!\w)" % r"\s+".join(re.escape(x) for x in w.split()), p.get("title") or "", re.I) for w in words):
                    p["title"] = ""
            return out

        _r().edit(doc_id, "REDACT", take)
    return {"path": target, **{k: v_ for k, v_ in done.items() if k != "unprotected"}, **({"unprotected": True} if done["unprotected"] else {})}


@router.get("/docs/{doc_id}/review/sets/{sid}/pages/{n}/found-links")
def found_links(doc_id: str, sid: str, n: int) -> dict:
    return _r().calc(doc_id, lambda R: {"links": SL.found(R, sid, n, S.file_of(R, sid))})


@router.post("/docs/{doc_id}/review/sets/{sid}/linked")
def linked_set(doc_id: str, sid: str, body: Body) -> dict:
    """Writes a PDF in which sheet numbers in the text lead to their sheets, with a bookmark for every sheet when it has none."""
    v = body.all()
    target = _r()._pdf_target(v)

    def run(R):
        import tempfile

        st = _pdf(R, sid)
        if not any(p.get("number") for p in st["pages"]):
            raise S.ReviewError("Number the sheets first, so that the numbers in the text can be matched.")
        _r()._not_own(R, target, "Choose another file name.")
        rows = SL.every(R, sid, S.file_of(R, sid))
        with tempfile.TemporaryDirectory(prefix="formcad-links-") as tmp:
            names = [[p["n"], " \u00b7 ".join(x for x in (str(p.get("number") or p.get("label") or p["n"]), p.get("title") or "") if x)] for p in st["pages"]]
            return {"path": target, **P.apart("app.review.sheetlinks:write", SH.with_marks(R, sid, tmp), target, rows, names, limit=pdfwork.LONG, doing="Writing the links", heavy=True)}

    return _r().calc(doc_id, run)


@router.get("/docs/{doc_id}/review/compare-sets")
def compare_plan(doc_id: str, a_set: str, b_set: str, by: str = "number") -> dict:
    return _r().read(doc_id, lambda R, d: SC.plan(R, a_set, b_set, by))


def _pair(R: dict, v: dict) -> dict:
    a, b = str(v.get("a_set") or ""), str(v.get("b_set") or "")
    x, y = int(v.get("a_page") or 0), int(v.get("b_page") or 0)
    S.page_of(R, a, x)
    S.page_of(R, b, y)
    return {"a_page": x, "b_page": y, **SC.sheet(S.file_of(R, a), x, S.file_of(R, b), y, "none" if v.get("align") == "none" else "auto")}


@router.post("/docs/{doc_id}/review/compare-sets/sheet")
def compare_pair(doc_id: str, body: Body) -> dict:
    return _r().calc(doc_id, lambda R: _pair(R, body.all()))


@router.post("/docs/{doc_id}/review/compare-sets/export")
def compare_report(doc_id: str, body: Body) -> dict:
    """The whole comparison as XLSX, CSV or PDF. Sheets that were compared before are not compared again."""
    from app.core.outputs import OutputRefused, checked

    v = body.all()
    try:
        target = checked(str(v.get("path") or ""), (".xlsx", ".csv", ".pdf"), ".xlsx")
    except OutputRefused as err:
        raise HTTPException(400, str(err))
    _r()._guard(target)

    def run(R):
        a, b = str(v.get("a_set") or ""), str(v.get("b_set") or "")
        plan = SC.plan(R, a, b, str(v.get("by") or "number"))
        rows = [_pair(R, {"a_set": a, "b_set": b, "align": v.get("align"), **p}) for p in plan["pairs"]]
        return {**SC.report(plan, rows, (R["sets"][a]["name"], R["sets"][b]["name"]), target), "changed": sum(1 for r in rows if r["what"] == "changed")}

    return _r().calc(doc_id, run)


@router.post("/docs/{doc_id}/review/carry-marks")
def carry_marks(doc_id: str, body: Body) -> dict:
    v = body.all()
    a, b = str(v.get("a_set") or ""), str(v.get("b_set") or "")
    got = _r().calc(doc_id, lambda R: CM.fits(R, a, b, str(v.get("by") or "number")))
    return _r().edit(doc_id, "MARKUPCARRY", lambda R, d: CM.carry(R, a, b, got, bool(v.get("only_open")), v.get("pins") is not False))


@router.post("/review/ready")
def get_ready() -> dict:
    """Starts the helper that reads PDF files, so that the first set does not wait for it."""
    return {"started": pdfwork.warm()}
