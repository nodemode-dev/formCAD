from typing import Any, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.cmd.commands import sheetsets as C
from app.cmd.context import CommandError
from app.doc import layouts as L
from app.sheetset import fields, ops, package, publish, store
from app.sheetset.store import SheetSetError

router = APIRouter(tags=["sheet sets"])


class SetBody(BaseModel):
    path: str
    action: str = "info"
    args: dict[str, Any] = {}


class OutBody(BaseModel):
    path: str
    out: str
    sheets: Optional[list[str]] = None
    index: bool = True
    options: dict[str, Any] = {}


class NoDrawing:
    path = ""


class Outside:
    doc = NoDrawing()


@router.get("/sheetsets")
def list_sets(doc: str = "") -> dict:
    """Sheet sets used lately, and the one a drawing belongs to."""
    here = ""
    if doc:
        from app.doc.service import DocumentFault, service

        try:
            st = fields.set_for(service.get(doc))
            here = st["path"] if st else ""
        except DocumentFault as err:
            raise HTTPException(err.status, err.message)
    return {"recent": store.recent(), "here": here}


@router.post("/sheetsets")
def change_set(body: SetBody) -> dict:
    """Reads a sheet set or changes it; the actions and their arguments are those of the SHEETSET command."""
    try:
        return C.act(Outside(), {**body.args, "path": body.path, "action": body.action})
    except CommandError as err:
        raise HTTPException(400, str(err))


@router.post("/sheetsets/layouts")
def drawing_layouts(body: SetBody) -> dict:
    """The layouts of a drawing file, to choose sheets from."""
    try:
        doc = ops.drawing_of(store.os.path.realpath(store.os.path.expanduser(body.path)), ops.open_docs())
    except SheetSetError as err:
        raise HTTPException(400, str(err))
    return {"layouts": L.names(doc.drawing)}


@router.post("/sheetsets/publish")
def publish_set(body: OutBody) -> dict:
    try:
        return publish.run(store.load(body.path), body.out, body.sheets, body.index, body.options)
    except SheetSetError as err:
        raise HTTPException(400, str(err))


@router.post("/sheetsets/package")
def package_set(body: OutBody) -> dict:
    try:
        return package.run(store.load(body.path), body.out)
    except SheetSetError as err:
        raise HTTPException(400, str(err))
