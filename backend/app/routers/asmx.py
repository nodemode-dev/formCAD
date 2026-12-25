import os
from typing import Any, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.assembly import links, mirror, model
from app.assembly.store import AssemblyError
from app.bodies.refgeo import RefError
from app.core import reach
from app.doc.document import CommandFailed
from app.doc.service import DocumentFault, service
from app.mates import store as MS
from app.mates import suggest
from app.param.store import ParamError
from app.part.registry import PartError
from app.solid.work import SolidError

router = APIRouter(tags=["assembly"])
FAILURES = (AssemblyError, SolidError, RefError, ParamError, PartError, DocumentFault, ValueError, KeyError)


class SuggestBody(BaseModel):
    a: dict[str, Any]
    b: dict[str, Any]
    choice: int = 0
    flip: bool = False
    value: Optional[float] = None
    commit: bool = False
    options_only: bool = False


class MirrorBody(BaseModel):
    components: list[str]
    plane: Any
    way: str = "auto"


class LinkBody(BaseModel):
    key: str
    on: str = "face"
    index: int
    body: Optional[int] = None
    take: str = "auto"
    label: str = ""


class LinkEdit(BaseModel):
    frozen: Optional[bool] = None
    label: Optional[str] = None


class LinkUpdate(BaseModel):
    ids: Optional[list[str]] = None
    force: bool = False


class FreezeBody(BaseModel):
    frozen: bool = True


def _doc(doc_id: str):
    try:
        return service.get(doc_id)
    except DocumentFault as err:
        raise HTTPException(err.status, err.message)


def _fail(err):
    if isinstance(err, MS.MateRefused):
        raise HTTPException(409, {"message": err.message, "explanation": err.explanation})
    if isinstance(err, SolidError):
        raise HTTPException(503, str(err))
    if isinstance(err, DocumentFault):
        raise HTTPException(err.status, err.message)
    if isinstance(err, CommandFailed):
        raise HTTPException(409, str(err))
    raise HTTPException(400, str(err.args[0]) if isinstance(err, KeyError) and err.args else str(err))


def _edit(doc, label: str, fn):
    with doc.lock:
        if doc.get_runner().run is not None:
            raise HTTPException(409, "A command is running; finish it first.")
        try:
            with doc.transaction(label):
                return fn(doc)
        except (*FAILURES, MS.MateRefused, CommandFailed) as err:
            _fail(err)


def _read(doc, fn):
    with doc.lock:
        try:
            return fn(doc)
        except (*FAILURES, MS.MateRefused) as err:
            _fail(err)


def host_of(doc):
    ctx = getattr(doc, "in_context", None)
    if ctx and ctx["host"] in service.docs:
        return service.docs[ctx["host"]]
    wanted = {os.path.realpath(k["host_abs"]) for k in links.items(doc.drawing).values() if k.get("host_abs")}
    for d in service.docs.values():
        if d.path and os.path.realpath(d.path) in wanted:
            return d
    raise HTTPException(409, "Open the assembly this part was edited in; its links are read from there.")


@router.post("/{doc_id}/mates/suggest")
def suggest_mate(doc_id: str, body: SuggestBody) -> dict:
    doc = _doc(doc_id)
    run = lambda d: suggest.suggest(d, body.a, body.b, body.choice, body.flip, body.value, body.commit, body.options_only)
    return _edit(doc, "MATE", run) if body.commit else _read(doc, run)


@router.post("/{doc_id}/assembly/mirror")
def mirror_components(doc_id: str, body: MirrorBody) -> dict:
    return _edit(_doc(doc_id), "ASMMIRROR", lambda doc: mirror.mirror(doc, body.components, body.plane, body.way))


@router.get("/{doc_id}/assembly/context/links")
def list_links(doc_id: str) -> dict:
    return {"links": list(links.items(_doc(doc_id).drawing).values())}


@router.post("/{doc_id}/assembly/context/links")
def add_link(doc_id: str, body: LinkBody) -> dict:
    doc = _doc(doc_id)
    ctx = getattr(doc, "in_context", None)
    if not ctx:
        raise HTTPException(409, "Edit the part in its assembly first; then it can follow a neighbour.")
    host = host_of(doc)
    if not host.path:
        raise HTTPException(409, "Save the assembly first, so that the part can find it again.")
    return _edit(doc, "CONTEXTLINK", lambda d: links.add(d, host, ctx["cid"], body.key, body.on, body.index, body.body, body.take, body.label))


@router.post("/{doc_id}/assembly/context/links/update")
def update_links(doc_id: str, body: LinkUpdate = LinkUpdate()) -> dict:
    doc = _doc(doc_id)
    host = host_of(doc)
    return _edit(doc, "CONTEXTLINK", lambda d: links.update(d, host, body.ids, body.force))


@router.post("/{doc_id}/assembly/context/links/freeze")
def freeze_links(doc_id: str, body: FreezeBody) -> dict:
    return _edit(_doc(doc_id), "CONTEXTLINK", lambda d: links.freeze_all(d, body.frozen))


@router.patch("/{doc_id}/assembly/context/links/{lid}")
def edit_link(doc_id: str, lid: str, body: LinkEdit) -> dict:
    return _edit(_doc(doc_id), "CONTEXTLINK", lambda d: links.edit(d, lid, body.frozen, body.label))


@router.delete("/{doc_id}/assembly/context/links/{lid}")
def remove_link(doc_id: str, lid: str) -> dict:
    return _edit(_doc(doc_id), "CONTEXTLINK", lambda d: links.remove(d, lid))


@router.get("/{doc_id}/assembly/links/outdated")
def outdated_links(doc_id: str) -> dict:
    return {"parts": _read(_doc(doc_id), links.outdated)}


@router.post("/{doc_id}/assembly/links/update")
def update_linked_parts(doc_id: str) -> dict:
    host = _doc(doc_id)
    out = []
    for row in _read(host, links.outdated):
        before = set(service.docs)
        try:
            reach.need(row["path"], DocumentFault)
            part = service.open(row["path"])
        except DocumentFault as err:
            out.append({**row, "message": err.message, "moved": []})
            continue
        try:
            got = _edit(part, "CONTEXTLINK", lambda d: links.update(d, host))
            if got["moved"] or got["failed"]:
                service.save(part)
            out.append({**row, "moved": got["moved"], "failed": got["failed"], "message": ""})
        except HTTPException as err:
            out.append({**row, "moved": [], "message": str(err.detail)})
        finally:
            if part.id not in before:
                service.close(part, force=True)
        service.get(doc_id)
        paths = os.path.realpath(row["path"])

        def reload(d, paths=paths):
            from app.assembly import store, walk

            seen = [i.cid for i in walk.instances(d) if i.depth == 0 and not i.index and os.path.realpath(i.status.get("resolved") or "") == paths]
            return [model.reload(d, cid) for cid in seen if store.get(d.drawing, cid)]

        _edit(host, "ASMRELOAD", reload)
    return {"parts": out}
