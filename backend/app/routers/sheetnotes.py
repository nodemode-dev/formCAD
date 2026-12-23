from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel

from app.building import annotate as N
from app.building import model as M
from app.building import sheets as SH
from app.routers.sheets import drawn, edit, read

router = APIRouter(tags=["sheets"])


class Body(BaseModel):
    model_config = {"extra": "allow"}


def _v(body: Body) -> dict[str, Any]:
    return dict(body.model_extra or {})


@router.get("/docs/{doc_id}/sheets/sheets/{sid}/map")
def sheet_map(doc_id: str, sid: str) -> dict:
    drawn(doc_id, lambda S: [SH.sheet_of(S, sid)])
    return read(doc_id, lambda h, S, d: {"rev": d.rev, **SH.sheet_map(h, S, sid)})


@router.post("/docs/{doc_id}/sheets/views/{vid}/snap")
def snap(doc_id: str, vid: str, body: Body) -> dict:
    v = _v(body)
    return read(doc_id, lambda h, S, d: N.snap(h, SH.view_of(S, vid), M.pt(v.get("p"), "p"), M.num(v.get("tol", 100.0), "tolerance", 0.0, 1e5)))


@router.post("/docs/{doc_id}/sheets/views/{vid}/notes")
def add_note(doc_id: str, vid: str, body: Body) -> dict:
    return edit(doc_id, "BNOTE", lambda h, S: SH.add_note(h, S, vid, _v(body)))


@router.patch("/docs/{doc_id}/sheets/views/{vid}/notes/{nid}")
def edit_note(doc_id: str, vid: str, nid: str, body: Body) -> dict:
    return edit(doc_id, "BNOTE", lambda h, S: SH.edit_note(h, S, vid, nid, _v(body)))


@router.delete("/docs/{doc_id}/sheets/views/{vid}/notes/{nid}")
def drop_note(doc_id: str, vid: str, nid: str) -> dict:
    return edit(doc_id, "BNOTE", lambda h, S: SH.drop_note(S, vid, nid))


@router.post("/docs/{doc_id}/sheets/views/{vid}/tags")
def tag_all(doc_id: str, vid: str, body: Body) -> dict:
    v = _v(body)
    return edit(doc_id, "BNOTE", lambda h, S: SH.tag_all(h, S, vid, str(v.get("kind") or "wall"), str(v.get("what") or "type")))


@router.post("/docs/{doc_id}/sheets/views/{vid}/callout")
def callout(doc_id: str, vid: str, body: Body) -> dict:
    return edit(doc_id, "BVIEW", lambda h, S: SH.callout(h, S, vid, _v(body)))


@router.post("/docs/{doc_id}/sheets/templates")
def add_template(doc_id: str, body: Body) -> dict:
    return edit(doc_id, "BVIEWTEMPLATE", lambda h, S: SH.set_template(h, S, "", _v(body)))


@router.patch("/docs/{doc_id}/sheets/templates/{tid}")
def edit_template(doc_id: str, tid: str, body: Body) -> dict:
    return edit(doc_id, "BVIEWTEMPLATE", lambda h, S: SH.set_template(h, S, tid, _v(body)))


@router.delete("/docs/{doc_id}/sheets/templates/{tid}")
def drop_template(doc_id: str, tid: str) -> dict:
    return edit(doc_id, "BVIEWTEMPLATE", lambda h, S: SH.drop_template(S, tid))


@router.put("/docs/{doc_id}/sheets/keynotes")
def keynotes(doc_id: str, body: Body) -> dict:
    v = _v(body)
    return edit(doc_id, "BKEYNOTES", lambda h, S: SH.set_keynotes(S, v.get("rows") or {}, bool(v.get("replace"))))


@router.get("/docs/{doc_id}/sheets/choices")
def choices(doc_id: str) -> dict:
    return read(doc_id, lambda h, S, d: {"notes": list(N.NOTES), "tags": list(N.TAGS), "fills": list(N.FILLS), "legends": list(SH.LEGENDS), "template_fields": list(SH.TEMPLATE)})
