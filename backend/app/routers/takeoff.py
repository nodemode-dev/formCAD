from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.core.outputs import OutputRefused, checked
from app.review import takeoff as T
from app.review import takeoffbook as TB
from app.review import takeoffgroups as G
from app.review import takeoffmodel as TM
from app.routers.review import _guard, edit, read

router = APIRouter(tags=["takeoff"])


class ScaleBody(BaseModel):
    set: str
    pages: list[int]
    scale: float | None = None
    up: float | None = None
    points: list[list[float]] = []
    distance: float | str | None = None
    axis: str = ""


class ManyBody(BaseModel):
    ids: list[str]
    values: dict[str, Any] = {}


class SheetRef(BaseModel):
    set: str
    page: int


class CopyBody(BaseModel):
    ids: list[str]
    to: list[SheetRef]
    values: dict[str, Any] = {}


class UnitsBody(BaseModel):
    units: str = "metric"
    currency: str | None = None


class PathBody(BaseModel):
    path: str


@router.get("/docs/{doc_id}/review/takeoff/summary")
def summary(doc_id: str, by: str = "trade") -> dict:
    return read(doc_id, lambda R, d: G.summary(R, by))


@router.get("/docs/{doc_id}/review/takeoff/compare")
def compare(doc_id: str) -> dict:
    return read(doc_id, lambda R, d: TM.compare(T.table(R)["items"]))


@router.post("/docs/{doc_id}/review/takeoff/scale")
def scale(doc_id: str, body: ScaleBody) -> dict:
    return edit(doc_id, "TAKEOFFSCALE", lambda R, d: T.set_scale(R, body.set, body.pages, body.model_dump()))


@router.patch("/docs/{doc_id}/review/takeoff/items")
def many(doc_id: str, body: ManyBody) -> dict:
    return edit(doc_id, "TAKEOFF", lambda R, d: T.edit_many(R, body.ids, body.values))


@router.post("/docs/{doc_id}/review/takeoff/copy")
def copy(doc_id: str, body: CopyBody) -> dict:
    return edit(doc_id, "TAKEOFFCOPY", lambda R, d: T.copy_items(R, body.ids, [t.model_dump() for t in body.to], body.values))


@router.put("/docs/{doc_id}/review/takeoff/units")
def units(doc_id: str, body: UnitsBody) -> dict:
    return edit(doc_id, "TAKEOFFUNITS", lambda R, d: T.set_units(R, body.units, body.currency))


@router.post("/docs/{doc_id}/review/takeoff/book/export")
def export(doc_id: str, body: PathBody) -> dict:
    try:
        target = checked(body.path, (".xlsx", ".csv", ".pdf"), ".xlsx")
    except OutputRefused as err:
        raise HTTPException(400, str(err))
    _guard(target)
    return read(doc_id, lambda R, d: TB.export(R, target))
