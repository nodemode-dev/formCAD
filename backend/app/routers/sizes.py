from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.core.outputs import OutputRefused, checked
from app.routers.part import _edit, _read
from app.sizes import store

router = APIRouter(tags=["sizes"])


class FileBody(BaseModel):
    path: str
    unit: str = ""
    document: str = ""


class UseBody(BaseModel):
    kind: str
    name: str


def _try(fn):
    try:
        return fn()
    except store.SizeError as err:
        raise HTTPException(400, str(err))


def _guard(path: str) -> None:
    from app.cmd import barred

    why = barred.path_refusal(path)
    if why:
        raise HTTPException(403, why)


def _target(path: str) -> str:
    try:
        target = checked(path, (".csv", ".xlsx"), ".csv")
    except OutputRefused as err:
        raise HTTPException(400, str(err))
    _guard(target)
    return target


@router.get("/sizes")
def sizes(document: str = "") -> dict:
    return _read(document, lambda doc: store.listing(doc.drawing)) if document else store.listing()


@router.post("/sizes/preview")
def preview(body: FileBody) -> dict:
    _guard(body.path)
    return _try(lambda: store.read(body.path, body.unit))


@router.post("/sizes/import")
def take(body: FileBody) -> dict:
    _guard(body.path)
    return _try(lambda: store.take(body.path, body.unit))


@router.post("/sizes/template")
def template(body: FileBody) -> dict:
    target = _target(body.path)
    return _try(lambda: {"path": store.write(target, store.template())})


@router.post("/sizes/export")
def export(body: FileBody) -> dict:
    target = _target(body.path)
    rows = _read(body.document, lambda doc: store.export_rows(doc.drawing)) if body.document else store.export_rows()
    return _try(lambda: {"path": store.write(target, rows), "rows": len(rows) - 1})


@router.delete("/sizes/{kind}")
def forget_kind(kind: str) -> dict:
    return _try(lambda: {"removed": store.forget(kind)})


@router.delete("/sizes/{kind}/{name:path}")
def forget(kind: str, name: str) -> dict:
    return _try(lambda: {"removed": store.forget(kind, name)})


@router.post("/docs/{doc_id}/sizes/use")
def use(doc_id: str, body: UseBody) -> dict:
    return _edit(doc_id, "OWNSIZE", lambda doc: _try(lambda: {"stored": store.remember(doc.drawing, body.kind, body.name)}))
