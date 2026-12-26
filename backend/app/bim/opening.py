"""Opens a building model for the view in steps: all plain bodies at once, the rest while the person already looks at it.
Whatever needs the whole model asks federation.geometry, which reads it in one go."""

import os

import numpy as np

from app.bim import federation
from app.services import bim

STEP = 0.8


def can_step() -> bool:
    return "geometry_part" in ((bim.probe() or {}).get("methods") or [])


def _drop(cur: dict) -> None:
    step = cur.pop("step", None)
    if step and os.path.isfile(step["mesh"]):
        os.remove(step["mesh"])


def _whole(cur: dict, key: str) -> bool:
    return cur.get("mesh_key") == key and bool(cur.get("mesh")) and os.path.isfile(cur["mesh"])


def _join(a: dict, b: dict) -> dict:
    if not len(b["ids"]):
        return a
    nv, nt = len(a["verts"]), len(a["tris"])
    b = {**b, "tris": b["tris"] + np.uint32(nv), "vstart": b["vstart"] + nv, "tstart": b["tstart"] + nt}
    return {k: np.concatenate([a[k], b[k]]) for k in a}


def _finish(cur: dict) -> None:
    step = cur.pop("step")
    cur.update(mesh=step["mesh"], mesh_key=step["key"], mesh_info=step["info"], mesh_edits=bim.edits(cur["handle"]))


def _advance(doc_id: str, rec: dict, cur: dict) -> None:
    step = cur["step"]
    out = str(bim.scratch() / ("%s-%s-next.npz" % (doc_id[:12], rec["id"])))
    try:
        got = bim.call("geometry_part", {"model": cur["handle"], "out": out, "at": step["done"], "seconds": STEP}, timeout=900.0)
        if got["elements"]:
            arrays = _join(federation.load_npz(step["mesh"]), federation.load_npz(out))
            spare = step["mesh"][:-4] + "-new.npz"
            np.savez(spare[:-4], **arrays)
            os.replace(spare, step["mesh"])
            a, b = step["info"], got
            box = b["bbox"] if a["empty"] else [np.minimum(a["bbox"][0], b["bbox"][0]).tolist(), np.maximum(a["bbox"][1], b["bbox"][1]).tolist()]
            step["info"] = {**a, "elements": a["elements"] + b["elements"], "vertices": a["vertices"] + b["vertices"], "triangles": a["triangles"] + b["triangles"], "bbox": box, "empty": False}
    finally:
        if os.path.isfile(out):
            os.remove(out)
    step["done"] = got["done"]
    if step["done"] >= step["total"]:
        _finish(cur)


def view(doc_id: str, rec: dict, steps: bool = False) -> dict:
    """What can be shown of a model: mesh file, its key, its numbers and, in steps, how many products are done of how many.
    Whoever does not ask for steps gets the whole model."""
    cur = federation.live(doc_id, rec)
    key = federation.geometry_key(cur, rec)
    step = cur.get("step")
    if step and (step["key"] != key or not os.path.isfile(step["mesh"])):
        _drop(cur)
        step = None
    if step and (not steps or _whole(cur, key)):
        _drop(cur)
        step = None
    if not step and not _whole(cur, key):
        # A model that was shown whole stays whole when an edit changes it.
        if not steps or cur.get("mesh") or not can_step():
            cur = federation.geometry(doc_id, rec)
        else:
            out = str(bim.scratch() / ("%s-%s-%s-part.npz" % (doc_id[:12], rec["id"], key)))
            got = bim.call("geometry_part", {"model": cur["handle"], "out": out}, timeout=900.0)
            cur["step"] = {"key": key, "mesh": out, "done": got.pop("done"), "total": got.pop("total"), "info": got}
            if cur["step"]["done"] >= cur["step"]["total"]:
                _finish(cur)
            while cur.get("step") and cur["step"]["info"]["empty"]:
                _advance(doc_id, rec, cur)
    return _shown(cur)


def _shown(cur: dict) -> dict:
    step = cur.get("step")
    if step:
        return {"mesh": step["mesh"], "key": "%s-%d" % (step["key"], step["done"]), "info": step["info"], "summary": cur["summary"], "reading": {"done": step["done"], "total": step["total"]}}
    return {"mesh": cur["mesh"], "key": cur["mesh_key"], "info": cur["mesh_info"], "summary": cur["summary"], "reading": None}


def more(doc_id: str, rec: dict) -> dict:
    """Reads on for a moment and says how far it is."""
    view(doc_id, rec, True)
    cur = federation.live(doc_id, rec)
    if cur.get("step"):
        _advance(doc_id, rec, cur)
    return _shown(cur)


def reading(doc_id: str, mid: str) -> dict | None:
    """How far an opened model is, without starting anything."""
    step = (federation.opened(doc_id, mid) or {}).get("step")
    return {"done": step["done"], "total": step["total"]} if step else None
