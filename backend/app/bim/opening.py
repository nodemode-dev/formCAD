"""Opens a building model for the view in steps: all plain bodies at once, the rest while the person already looks at it.
Whatever needs the whole model asks federation.geometry, which reads it in one go."""

import os

import numpy as np

from app.bim import federation
from app.services import bim

FIRST = 3.0
STEP = 0.8


def can_step() -> bool:
    return "geometry_part" in ((bim.probe() or {}).get("methods") or [])


def _drop(cur: dict) -> None:
    step = cur.pop("step", None) or {"parts": []}
    for path in step["parts"]:
        if os.path.isfile(path):
            os.remove(path)


def _whole(cur: dict, key: str) -> bool:
    return cur.get("mesh_key") == key and bool(cur.get("mesh")) and os.path.isfile(cur["mesh"])


def _joined(step: dict) -> str:
    """One mesh file of all parts read so far."""
    if len(step["parts"]) > 1:
        parts = [federation.load_npz(p) for p in step["parts"]]
        nv = nt = 0
        for p in parts:
            p["tris"] = p["tris"] + np.uint32(nv)
            p["vstart"], p["tstart"] = p["vstart"] + nv, p["tstart"] + nt
            nv, nt = nv + len(p["verts"]), nt + len(p["tris"])
        first = step["parts"][0]
        spare = first[:-4] + "-new.npz"
        np.savez(spare[:-4], **{k: np.concatenate([p[k] for p in parts]) for k in parts[0]})
        os.replace(spare, first)
        for path in step["parts"][1:]:
            os.remove(path)
        step["parts"] = [first]
    return step["parts"][0]


def _finish(cur: dict) -> None:
    path = _joined(cur["step"])
    step = cur.pop("step")
    cur.update(mesh=path, mesh_key=step["key"], mesh_info=step["info"], mesh_edits=bim.edits(cur["handle"]))


def _advance(doc_id: str, rec: dict, cur: dict) -> None:
    step = cur["step"]
    step["count"] += 1
    out = str(bim.scratch() / ("%s-%s-next-%d.npz" % (doc_id[:12], rec["id"], step["count"])))
    try:
        got = bim.call("geometry_part", {"model": cur["handle"], "out": out, "at": step["done"], "seconds": STEP}, timeout=900.0)
    except bim.BimError:
        _drop(cur)
        raise
    step["parts"].append(out)
    a = step["info"]
    if got["elements"]:
        box = got["bbox"] if a["empty"] else [np.minimum(a["bbox"][0], got["bbox"][0]).tolist(), np.maximum(a["bbox"][1], got["bbox"][1]).tolist()]
        step["info"] = {**a, "elements": a["elements"] + got["elements"], "vertices": a["vertices"] + got["vertices"], "triangles": a["triangles"] + got["triangles"], "bbox": box, "empty": False}
    step["done"] = got["done"]
    if step["done"] >= step["total"]:
        _finish(cur)


def view(doc_id: str, rec: dict, steps: bool = False) -> dict:
    """What can be shown of a model: mesh file, its key, its numbers and, in steps, how many products are done of how many.
    Whoever does not ask for steps gets the whole model."""
    cur = federation.live(doc_id, rec)
    key = federation.geometry_key(cur, rec)
    step = cur.get("step")
    if step and (step["key"] != key or not all(os.path.isfile(p) for p in step["parts"])):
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
            got = bim.call("geometry_part", {"model": cur["handle"], "out": out, "seconds": FIRST}, timeout=900.0)
            cur["step"] = {"key": key, "parts": [out], "count": 0, "done": got.pop("done"), "total": got.pop("total"), "info": got}
            if cur["step"]["done"] >= cur["step"]["total"]:
                _finish(cur)
            while cur.get("step") and cur["step"]["info"]["empty"]:
                _advance(doc_id, rec, cur)
    return _shown(cur)


def _shown(cur: dict) -> dict:
    step = cur.get("step")
    if step:
        return {"mesh": _joined(step), "key": "%s-%d" % (step["key"], step["done"]), "info": step["info"], "summary": cur["summary"], "reading": {"done": step["done"], "total": step["total"]}}
    return {"mesh": cur["mesh"], "key": cur["mesh_key"], "info": cur["mesh_info"], "summary": cur["summary"], "reading": None}


def more(doc_id: str, rec: dict) -> dict | None:
    """Reads on for a moment and says how far it is; None when the model is whole."""
    cur = federation.live(doc_id, rec)
    step = cur.get("step")
    if not step or step["key"] != federation.geometry_key(cur, rec):
        view(doc_id, rec, True)
    else:
        _advance(doc_id, rec, cur)
    return reading(doc_id, rec["id"])


def reading(doc_id: str, mid: str) -> dict | None:
    """How far an opened model is, without starting anything."""
    step = (federation.opened(doc_id, mid) or {}).get("step")
    return {"done": step["done"], "total": step["total"]} if step else None
