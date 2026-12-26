from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel

from app.building import model as M
from app.building import moving, params, phases, placing, ramps, rooms, roomtypes, types, worksets, zones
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
    def run(h, d):
        params.check_type(_v(body).get("kind"), _v(body))
        return types.add(h, _v(body))

    return edit(doc_id, "BTYPE", run)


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
    def run(h, d):
        params.check_type(types.get(h, tid)["kind"], _v(body))
        return types.edit(h, tid, _v(body))

    return edit(doc_id, "BTYPE", run)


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


@router.get("/docs/{doc_id}/building/values")
def element_values(doc_id: str) -> dict:
    return read(doc_id, lambda h, d: {"elements": params.table()})


@router.get("/docs/{doc_id}/building/ramps/{rid}")
def ramp_report(doc_id: str, rid: str) -> dict:
    def run(h, d):
        e = M.get(h, rid)
        if e["kind"] != "ramp":
            raise M.BuildingError("%s is not a ramp." % rid)
        return ramps.report(h, e)

    return read(doc_id, run)


@router.get("/docs/{doc_id}/building/phases")
def list_phases(doc_id: str) -> dict:
    return read(doc_id, lambda h, d: phases.summary(h))


@router.post("/docs/{doc_id}/building/phases")
def add_phase(doc_id: str, body: Body) -> dict:
    v = _v(body)
    return edit(doc_id, "BPHASE", lambda h, d: phases.add(h, v.get("name"), str(v.get("after") or "")))


@router.patch("/docs/{doc_id}/building/phases/{pid}")
def rename_phase(doc_id: str, pid: str, body: Body) -> dict:
    return edit(doc_id, "BPHASE", lambda h, d: phases.rename(h, pid, _v(body).get("name")))


@router.delete("/docs/{doc_id}/building/phases/{pid}")
def drop_phase(doc_id: str, pid: str) -> dict:
    return edit(doc_id, "BPHASE", lambda h, d: phases.remove(h, pid))


@router.post("/docs/{doc_id}/building/phases/show")
def show_phase(doc_id: str, body: Body) -> dict:
    v = _v(body)
    return edit(doc_id, "BPHASE", lambda h, d: phases.show(h, str(v.get("phase") or ""), str(v.get("filter") or "")))


@router.post("/docs/{doc_id}/building/phases/give")
def give_phase(doc_id: str, body: Body) -> dict:
    v = _v(body)
    return edit(doc_id, "BPHASE", lambda h, d: {"changed": phases.give(h, list(v.get("elements") or []), v.get("phase"), v.get("demolished"))})


@router.get("/docs/{doc_id}/building/worksets")
def list_worksets(doc_id: str) -> dict:
    return read(doc_id, lambda h, d: worksets.summary(h))


@router.post("/docs/{doc_id}/building/worksets")
def add_workset(doc_id: str, body: Body) -> dict:
    return edit(doc_id, "BWORKSET", lambda h, d: worksets.add(h, _v(body).get("name")))


@router.post("/docs/{doc_id}/building/worksets/give")
def give_workset(doc_id: str, body: Body) -> dict:
    v = _v(body)
    return edit(doc_id, "BWORKSET", lambda h, d: {"changed": worksets.give(h, list(v.get("elements") or []), str(v.get("workset") or ""))})


@router.patch("/docs/{doc_id}/building/worksets/{wid}")
def edit_workset(doc_id: str, wid: str, body: Body) -> dict:
    return edit(doc_id, "BWORKSET", lambda h, d: worksets.edit(h, wid, _v(body)))


@router.delete("/docs/{doc_id}/building/worksets/{wid}")
def drop_workset(doc_id: str, wid: str) -> dict:
    return edit(doc_id, "BWORKSET", lambda h, d: worksets.remove(h, wid))


@router.get("/docs/{doc_id}/building/room-types")
def list_room_types(doc_id: str) -> dict:
    return read(doc_id, lambda h, d: {"room_types": roomtypes.summary(h)})


@router.post("/docs/{doc_id}/building/room-types")
def add_room_type(doc_id: str, body: Body) -> dict:
    return edit(doc_id, "BROOMTYPE", lambda h, d: roomtypes.add(h, _v(body)))


@router.post("/docs/{doc_id}/building/room-types/give")
def give_room_type(doc_id: str, body: Body) -> dict:
    v = _v(body)
    return edit(doc_id, "BROOMTYPE", lambda h, d: {"changed": roomtypes.give(h, list(v.get("rooms") or []), str(v.get("room_type") or ""))})


@router.patch("/docs/{doc_id}/building/room-types/{tid}")
def edit_room_type(doc_id: str, tid: str, body: Body) -> dict:
    return edit(doc_id, "BROOMTYPE", lambda h, d: roomtypes.edit(h, tid, _v(body)))


@router.delete("/docs/{doc_id}/building/room-types/{tid}")
def drop_room_type(doc_id: str, tid: str) -> dict:
    return edit(doc_id, "BROOMTYPE", lambda h, d: roomtypes.remove(h, tid))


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
