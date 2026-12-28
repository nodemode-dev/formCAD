from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel

from app.building import model as M
from app.building import annotate, placing, plandims, planview
from app.building import sheets as SH
from app.routers.building import edit, read

router = APIRouter(tags=["building"])


class Body(BaseModel):
    model_config = {"extra": "allow"}


def _v(body: Body) -> dict[str, Any]:
    return dict(body.model_extra or {})


def _change(doc_id: str, label: str, fn) -> dict:
    def run(h, d):
        out = fn(h, d)
        plandims.hold(d.drawing.header.get(M.HEADER), h)
        return out

    return edit(doc_id, label, run)


def _pinned(h: dict, d, storey: str) -> None:
    """A plan that is on a sheet keeps its place there when the plan gets dimensions."""
    if not isinstance(d.drawing.header.get(SH.HEADER), dict):
        return
    S = SH.header(d.drawing)
    was = M.clone(S["sheets"])
    for v in S["views"].values():
        if v["type"] == "plan" and v.get("storey") == storey:
            SH.pin(h, S, v["id"])
    if S["sheets"] != was:
        SH.save(d.drawing, S)


@router.get("/docs/{doc_id}/building/plan")
def get_plan(doc_id: str, storey: str, scale: float = 100.0, detail: str = "fine", cut: float = 1200.0, overall: bool = False, tags: bool = True) -> dict:
    return read(doc_id, lambda h, d: {"rev": d.rev, **planview.look(h, storey, scale, detail, cut, overall, tags)})


@router.get("/docs/{doc_id}/building/plan/near")
def near(doc_id: str, id: str) -> dict:
    return read(doc_id, lambda h, d: {"rev": d.rev, "id": id, "dims": plandims.near(h, id)})


@router.post("/docs/{doc_id}/building/plan/snap")
def snap(doc_id: str, body: Body) -> dict:
    v = _v(body)
    return read(doc_id, lambda h, d: annotate.snap(h, {"type": "plan", "storey": M.storey(h, v.get("storey"))["id"]}, M.pt(v.get("p"), "p"), M.num(v.get("tol", 100.0), "tolerance", 0.0, 1e5)))


@router.post("/docs/{doc_id}/building/plan/dims")
def add_dim(doc_id: str, body: Body) -> dict:
    v = _v(body)

    def run(h, d):
        storey = str(v.get("storey") or h["storeys"][0]["id"])
        _pinned(h, d, storey)
        return plandims.add(h, storey, v, M.num(v.get("scale", 100.0), "scale", 1.0, 5000.0))

    return edit(doc_id, "BPLANDIM", run)


@router.patch("/docs/{doc_id}/building/plan/dims/{nid}")
def edit_dim(doc_id: str, nid: str, body: Body) -> dict:
    v = _v(body)
    return edit(doc_id, "BPLANDIM", lambda h, d: plandims.edit(h, nid, v))


@router.delete("/docs/{doc_id}/building/plan/dims/{nid}")
def drop_dim(doc_id: str, nid: str) -> dict:
    return edit(doc_id, "BPLANDIM", lambda h, d: plandims.drop(h, nid))


@router.post("/docs/{doc_id}/building/plan/dims/{nid}/size")
def size_dim(doc_id: str, nid: str, body: Body) -> dict:
    v = _v(body)
    return _change(doc_id, "BDIMSIZE", lambda h, d: plandims.size_note(h, nid, v.get("value"), int(v.get("part") or 0), str(v.get("move") or "")))


@router.post("/docs/{doc_id}/building/plan/size")
def size(doc_id: str, body: Body) -> dict:
    v = _v(body)
    return _change(doc_id, "BDIMSIZE", lambda h, d: plandims.size(h, v.get("a"), v.get("b"), v.get("value"), str(v.get("move") or ""), str(v.get("dir") or "")))


@router.post("/docs/{doc_id}/building/plan/drag")
def drag(doc_id: str, body: Body) -> dict:
    v = _v(body)
    return _change(doc_id, "BMOVE", lambda h, d: planview.drag(h, str(v.get("id") or ""), str(v.get("grip") or "body"), v.get("to"), v.get("by"), v.get("joined", True) is not False, bool(v.get("copy"))))


@router.post("/docs/{doc_id}/building/plan/wall")
def draw_wall(doc_id: str, body: Body) -> dict:
    return _change(doc_id, "BELEMENT", lambda h, d: planview.wall(h, placing.resolve(h, _v(body))))


@router.post("/docs/{doc_id}/building/plan/box")
def draw_box(doc_id: str, body: Body) -> dict:
    return _change(doc_id, "BELEMENT", lambda h, d: planview.box(h, _v(body)))


@router.post("/docs/{doc_id}/building/plan/flip")
def flip(doc_id: str, body: Body) -> dict:
    v = _v(body)

    def run(h, d):
        out = planview.flip(h, list(v.get("ids") or []), str(v.get("what") or ""))
        turned = [i for i in out if h["elements"][i]["kind"] == "wall"]
        if turned:
            annotate.turned(d.drawing, h, turned)
        return out

    return _change(doc_id, "BFLIP", run)
