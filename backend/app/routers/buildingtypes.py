from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel

from app.building import model as M
from app.building import moving, placing, rooms, types, zones
from app.routers.building import edit, read

router = APIRouter(tags=["building"])


class Body(BaseModel):
    model_config = {"extra": "allow"}


def _v(body: Body) -> dict[str, Any]:
    return dict(body.model_extra or {})


@router.get("/docs/{doc_id}/building/types")
def list_types(doc_id: str) -> dict:
    return read(doc_id, lambda h, d: {"types": types.summary(h), "driven": {k: list(v) for k, v in types.DRIVEN.items()}, "defaults": types.DEFAULTS, "functions": list(types.walls.FUNCTIONS)})


@router.post("/docs/{doc_id}/building/types")
def add_type(doc_id: str, body: Body) -> dict:
    return edit(doc_id, "BTYPE", lambda h, d: types.add(h, _v(body)))


@router.post("/docs/{doc_id}/building/types/starters")
def starter_types(doc_id: str) -> dict:
    return edit(doc_id, "BTYPE", lambda h, d: {"added": types.starters(h)})


@router.post("/docs/{doc_id}/building/types/collect")
def collect_types(doc_id: str, body: Body) -> dict:
    return edit(doc_id, "BTYPE", lambda h, d: types.from_elements(h, _v(body).get("kinds")))


@router.post("/docs/{doc_id}/building/types/assign")
def assign_type(doc_id: str, body: Body) -> dict:
    v = _v(body)
    return edit(doc_id, "BTYPE", lambda h, d: {"changed": types.assign(h, list(v.get("elements") or []), str(v.get("type") or ""))})


@router.post("/docs/{doc_id}/building/types/reset")
def reset_own(doc_id: str, body: Body) -> dict:
    return edit(doc_id, "BTYPE", lambda h, d: {"changed": types.clear_own(h, list(_v(body).get("elements") or []))})


@router.patch("/docs/{doc_id}/building/types/{tid}")
def edit_type(doc_id: str, tid: str, body: Body) -> dict:
    return edit(doc_id, "BTYPE", lambda h, d: types.edit(h, tid, _v(body)))


@router.post("/docs/{doc_id}/building/types/{tid}/duplicate")
def copy_type(doc_id: str, tid: str, body: Body) -> dict:
    return edit(doc_id, "BTYPE", lambda h, d: types.duplicate(h, tid, str(_v(body).get("name") or "")))


@router.delete("/docs/{doc_id}/building/types/{tid}")
def drop_type(doc_id: str, tid: str, into: str = "") -> dict:
    return edit(doc_id, "BTYPE", lambda h, d: types.remove(h, tid, into))


@router.post("/docs/{doc_id}/building/attach")
def attach(doc_id: str, body: Body) -> dict:
    v = _v(body)
    if v.get("detach"):
        return edit(doc_id, "BATTACH", lambda h, d: {"detached": placing.detach(h, list(v.get("elements") or []))})
    return edit(doc_id, "BATTACH", lambda h, d: placing.attach(h, list(v.get("elements") or []), str(v.get("target") or ""), str(v.get("end") or "top")))


@router.post("/docs/{doc_id}/building/move")
def move(doc_id: str, body: Body) -> dict:
    v = _v(body)
    return edit(doc_id, "BMOVE", lambda h, d: moving.move(h, list(v.get("elements") or []), v.get("dx", 0.0), v.get("dy", 0.0), bool(v.get("copy")), bool(v.get("stretch", True))))


@router.post("/docs/{doc_id}/building/stair-opening")
def stair_opening(doc_id: str, body: Body) -> dict:
    v = _v(body)
    return edit(doc_id, "BOPENING", lambda h, d: placing.stair_opening(h, str(v.get("stair") or ""), v.get("headroom", 2000.0), v.get("gap", 0.0)))


@router.post("/docs/{doc_id}/building/ceilings")
def ceilings(doc_id: str, body: Body) -> dict:
    v = _v(body)
    ids = list(v.pop("spaces", None) or [])
    return edit(doc_id, "BCEILING", lambda h, d: [placing.ceiling_from_space(h, str(i), v)["id"] for i in ids or [e["id"] for e in h["elements"].values() if e["kind"] == "space" and e["storey"] == v.get("storey")]])


@router.post("/docs/{doc_id}/building/rooms/at")
def room_at(doc_id: str, body: Body) -> dict:
    v = _v(body)
    return edit(doc_id, "BSPACE", lambda h, d: rooms.make_spaces(h, str(v.get("storey") or h["storeys"][0]["id"]), str(v.get("prefix") or ""), M.pt(v.get("at"), "at"), str(v.get("name") or ""))[0])


@router.get("/docs/{doc_id}/building/roofs/{rid}/edges")
def roof_edges(doc_id: str, rid: str) -> dict:
    return read(doc_id, lambda h, d: {"edges": placing.edges_of(h, rid)})


@router.get("/docs/{doc_id}/building/walls/{wid}/profile")
def wall_profile(doc_id: str, wid: str) -> dict:
    return read(doc_id, lambda h, d: placing.wall_view(h, wid))


@router.get("/docs/{doc_id}/building/zones")
def list_zones(doc_id: str) -> dict:
    return read(doc_id, lambda h, d: {"zones": zones.summary(h), "kinds": list(zones.KINDS)})


@router.post("/docs/{doc_id}/building/zones")
def add_zone(doc_id: str, body: Body) -> dict:
    return edit(doc_id, "BZONE", lambda h, d: zones.add(h, _v(body)))


@router.patch("/docs/{doc_id}/building/zones/{zid}")
def edit_zone(doc_id: str, zid: str, body: Body) -> dict:
    return edit(doc_id, "BZONE", lambda h, d: zones.edit(h, zid, _v(body)))


@router.delete("/docs/{doc_id}/building/zones/{zid}")
def drop_zone(doc_id: str, zid: str) -> dict:
    return edit(doc_id, "BZONE", lambda h, d: zones.remove(h, zid))
