from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.concept import store as CS
from app.doc.service import DocumentFault, service
from app.part import direct, lanes, store
from app.part.registry import PartError
from app.solid import work
from app.solid.work import SolidError

router = APIRouter(tags=["direct"])


class EdgeBody(BaseModel):
    body: int
    edges: list[int]


class SectionBody(BaseModel):
    plane: dict[str, Any]
    handles: list[int] = []


def _run(doc_id: str, fn):
    try:
        doc = service.get(doc_id)
    except DocumentFault as err:
        raise HTTPException(err.status, err.message)
    with doc.lock:
        try:
            return fn(doc)
        except SolidError as err:
            raise HTTPException(503, str(err))
        except (PartError, ValueError, KeyError) as err:
            raise HTTPException(400, str(err.args[0]) if isinstance(err, KeyError) and err.args else str(err))


@router.get("/{doc_id}/direct")
def direct_state(doc_id: str) -> dict:
    def run(doc):
        C = CS.header(doc.drawing)
        return {"rev": doc.rev, "mm": work.mm(doc.drawing), **direct.outline(doc), "drawings": direct.drawings(doc) if store.has_part(doc.drawing) else [], "sun": CS.light(C), "scenes": C["scenes"], "guides": C["guides"], "boxes": C["boxes"]}

    return _run(doc_id, run)


@router.post("/{doc_id}/direct/edges")
def direct_edges(doc_id: str, body: EdgeBody) -> dict:
    def run(doc):
        d = doc.drawing
        e = d.get(body.body)
        if e is None or e.kind != "solidbody":
            raise HTTPException(404, "No such solid body.")
        wid = work.worker_id(d, e)
        s = work.mm(d)
        adj = work.kcall("feat_topology", {"id": wid}, work.SHORT)["adjacency"]
        out = []
        for pid in body.edges:
            if pid not in e.edge_ids:
                raise HTTPException(404, "That edge is not there any more.")
            k = e.edge_ids.index(pid)
            g = work.kcall("geometry", {"id": wid, "edge": k}, work.SHORT)
            sides = work.kcall("feat_signatures", {"id": wid, "faces": adj[k]}, work.SHORT)["faces"]
            out.append({"edge": pid, "kind": g["kind"], "start": [v / s for v in g["start"]], "end": [v / s for v in g["end"]], "mid": [v / s for v in g["mid"]],
                        "faces": [{"pid": e.face_ids[i], "k": sides[str(i)].get("k"), "n": sides[str(i)].get("n")} for i in adj[k]]})
        return {"edges": out}

    return _run(doc_id, run)


@router.get("/{doc_id}/direct/face/{handle}/{pid}")
def direct_face(doc_id: str, handle: int, pid: int) -> dict:
    def run(doc):
        d = doc.drawing
        e = d.get(handle)
        if e is None or e.kind != "solidbody" or pid not in e.face_ids:
            raise HTTPException(404, "That face is not there any more.")
        wid = work.worker_id(d, e)
        s = work.mm(d)
        i = e.face_ids.index(pid)
        sig = work.kcall("feat_signatures", {"id": wid, "faces": [i]}, work.SHORT)["faces"][str(i)]
        out = {"k": sig.get("k"), "center": [v / s for v in sig["c"]], "normal": sig.get("n"), "area": sig["a"] / s / s}
        if sig.get("r") is not None:
            out["radius"] = sig["r"] / s
        path = lanes.path_of(d, handle)
        if path is not None and sig.get("k") == 1:
            key = direct.keys_of(doc, handle, [pid])[0]
            maker = store.get(d, key.split(":", 1)[0])
            out["fillet"] = maker["id"] if maker is not None and maker["type"] == "fillet" else None
        return out

    return _run(doc_id, run)


@router.post("/{doc_id}/direct/section")
def direct_section(doc_id: str, body: SectionBody) -> dict:
    return _run(doc_id, lambda doc: direct.section(doc, body.plane, body.handles or None))
