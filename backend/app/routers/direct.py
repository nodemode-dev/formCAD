import os
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel

from app.concept import photomatch
from app.concept import store as CS
from app.doc.document import CommandFailed
from app.doc.service import DocumentFault, service
from app.part import backdrop, direct, edgemove, lanes, outlines, preview, store
from app.part.registry import PartError
from app.solid import scene, work
from app.solid.work import SolidError

router = APIRouter(tags=["direct"])


class EdgeBody(BaseModel):
    body: int
    edges: list[int]


class PreviewBody(BaseModel):
    what: str
    args: dict[str, Any] = {}
    detail: float = 0.6


class OffsetBody(BaseModel):
    distance: float
    body: int | None = None
    face: int | None = None
    sketch: str | None = None
    at: list[float] | None = None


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
        return {"rev": doc.rev, "mm": work.mm(doc.drawing), **direct.outline(doc), "drawings": direct.drawings(doc) if store.has_part(doc.drawing) else [], "sun": CS.light(C), "scenes": C["scenes"], "guides": C["guides"], "boxes": C["boxes"], "photos": C["photos"]}

    return _run(doc_id, run)


@router.get("/{doc_id}/direct/backdrop")
def direct_backdrop(doc_id: str, sketch: str = "") -> dict:
    return _run(doc_id, lambda doc: backdrop.view(doc, sketch))


@router.get("/{doc_id}/direct/photo/{pid}")
def direct_photo(doc_id: str, pid: str) -> FileResponse:
    def run(doc):
        row = next((p for p in CS.header(doc.drawing)["photos"] if p["id"] == pid), None)
        path = photomatch.file_of(row) if row else ""
        if not path or not os.path.isfile(path):
            raise HTTPException(404, "The photo is not on this computer. Choose the file again.")
        return FileResponse(path, media_type=photomatch.KINDS[os.path.splitext(path)[1].lower()])

    return _run(doc_id, run)


@router.post("/{doc_id}/direct/offset")
def direct_offset(doc_id: str, body: OffsetBody) -> dict:
    return _run(doc_id, lambda doc: outlines.preview(doc, body.distance, body=body.body, face=body.face, sketch=body.sketch, at=body.at))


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


@router.get("/{doc_id}/direct/topology/{handle}")
def direct_topology(doc_id: str, handle: int) -> dict:
    def run(doc):
        d = doc.drawing
        e = d.get(handle)
        if e is None or e.kind != "solidbody":
            raise HTTPException(404, "No such solid body.")
        s = work.mm(d)
        got = work.kcall("feat_signatures", {"id": work.worker_id(d, e), "faces": "all", "edges": "all"}, work.SHORT)
        faces = [{"pid": e.face_ids[int(i)], "k": f.get("k"), "center": [v / s for v in f["c"]], "normal": f.get("n"), "area": f["a"] / s / s} for i, f in got["faces"].items()]
        edges = [{"pid": e.edge_ids[int(i)], "k": g.get("k"), "mid": [v / s for v in g["c"]], "way": g.get("n"), "length": g["l"] / s} for i, g in got["edges"].items()]
        return {"handle": handle, "faces": faces, "edges": edges}

    return _run(doc_id, run)


@router.post("/{doc_id}/direct/preview")
def direct_preview(doc_id: str, body: PreviewBody) -> Response:
    a = body.args

    def change(doc):
        if body.what == "push":
            return direct.push(doc, a["body"], a["faces"], a["distance"], "follow" if a.get("follow") else "straight", a.get("merge", True))
        if body.what == "radius":
            return direct.set_radius(doc, a["body"], a["faces"][0], a["radius"])
        if body.what == "round":
            return direct.round_edges(doc, a["body"], a["edges"], a["size"], str(a.get("kind") or "fillet"))
        if body.what == "pull":
            return direct.pull(doc, a.get("at"), a["distance"], a.get("sketch"), a.get("target"), str(a.get("result") or "auto"))
        if body.what == "sweep":
            return direct.sweep(doc, a.get("body"), a.get("edges") or [], a.get("sketch"), a.get("at"), str(a.get("shape") or "round"), a.get("size", 5.0), a.get("height"), str(a.get("op") or "add"), a.get("path"))
        if body.what == "moveface":
            return direct.move_faces(doc, a["body"], a["faces"], a.get("translate"), a.get("rotate"))
        if body.what == "hollow":
            return direct.dress(doc, a["body"], "shell", {"thickness": a["thickness"]}, {"faces": [{"pid": int(f)} for f in a["faces"]]})
        if body.what == "moveedge":
            return edgemove.move(doc, a.get("body"), a.get("edges") or (), a.get("corners") or (), a.get("line"), a.get("face"), a.get("middle"), a.get("vector"), a.get("distance"))
        raise PartError("There is no preview for %s." % body.what)

    def run(doc):
        if doc.get_runner().run is not None:
            raise HTTPException(409, "A command is running; finish it first.")
        try:
            payload, info = preview.trial(doc, change, body.detail)
        except CommandFailed as err:
            raise HTTPException(409, str(err))
        return Response(content=payload, media_type=scene.MEDIA_TYPE, headers={"Cache-Control": "no-store", "X-FormCAD-Preview": preview.header(info)})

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
