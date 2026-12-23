from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel

from app.building import authoring as A
from app.routers.building import Nothing, edit

router = APIRouter(tags=["building"])


class Body(BaseModel):
    model_config = {"extra": "allow"}


def _v(body: Body) -> dict[str, Any]:
    return body.model_extra or {}


@router.post("/docs/{doc_id}/building/grids/free")
def add_free_grid(doc_id: str, body: Body) -> dict:
    v = _v(body)
    kind = str(v.get("kind") or "line")

    def run(h, d):
        if kind == "line":
            return A.add_line(h, v.get("name"), v.get("start"), v.get("end"))
        if kind == "arc":
            return A.add_arc(h, v.get("name"), v.get("center"), v.get("radius"), v.get("a0", 0.0), v.get("a1", 90.0))
        if kind == "ray":
            return A.add_ray(h, v.get("name"), v.get("center"), v.get("angle", 0.0), v.get("r0", 0.0), v.get("r1", 20000.0))
        raise A.M.BuildingError("A free grid is a line, an arc or a ray.")

    return edit(doc_id, "BGRID", run)


@router.post("/docs/{doc_id}/building/grids/{gid}/move")
def move_grid(doc_id: str, gid: str, body: Body) -> dict:
    return edit(doc_id, "BGRID", lambda h, d: A.move_grid(h, gid, _v(body)))


@router.post("/docs/{doc_id}/building/grids/bind")
def bind_grid(doc_id: str, body: Body) -> dict:
    v = _v(body)
    return edit(doc_id, "BGRID", lambda h, d: [A.bind(h, str(e), list(v.get("grids") or []))["id"] for e in (v.get("elements") or [])])


@router.post("/docs/{doc_id}/building/storeys/insert")
def insert_storey(doc_id: str, body: Body) -> dict:
    v = _v(body)
    return edit(doc_id, "BSTOREY", lambda h, d: A.insert_storey(h, str(v.get("ref") or ""), str(v.get("where") or "above"), v.get("height", 3000.0), str(v.get("name") or "")))


@router.post("/docs/{doc_id}/building/copy-to-storeys")
def copy_to_storeys(doc_id: str, body: Body) -> dict:
    v = _v(body)

    def run(h, d):
        out = A.copy_to_storeys(h, list(v.get("elements") or []), list(v.get("storeys") or []), str(v.get("from") or ""))
        if not out["made"]:
            raise Nothing(out)
        return out

    return edit(doc_id, "BCOPY", run)


@router.post("/docs/{doc_id}/bim/models/{mid}/to-building")
def to_building(doc_id: str, mid: str, others: bool = True) -> dict:
    from app.bim import federation, links, store
    from app.routers.bim import _read
    from app.services import bim

    def fetch(h, doc):
        rec = store.model(h, mid)
        got = bim.call("native", {"model": links.handle(h, doc.id, rec)}, timeout=600.0)
        rest = {r["guid"]: r for r in got.get("rest") or []}
        if rest and others:
            got["meshes"] = federation.meshes(links.moved_arrays(h, doc.id, rec, federation.load_npz(federation.geometry(doc.id, rec)["mesh"]))[0], rest)
        return got

    data = _read(doc_id, fetch)
    return edit(doc_id, "BIMPORT", lambda h, d: A.adopt(h, data))


@router.post("/docs/{doc_id}/building/pushpull")
def push_pull(doc_id: str, body: Body) -> dict:
    v = _v(body)
    return edit(doc_id, "BPUSHPULL", lambda h, d: A.push_pull(h, str(v.get("element") or ""), str(v.get("face") or ""), v.get("distance", 0.0)))
