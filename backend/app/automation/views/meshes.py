import copy

import numpy as np

from app.automation.ops import OpError
from app.solid import scene, work
from app.solid.work import SolidError

SURFACE_KINDS = ("plane", "cylinder", "cone", "sphere", "torus", "bezier", "bspline", "revolution", "extrusion", "offset", "other")
CURVE_KINDS = ("line", "circle", "ellipse", "hyperbola", "parabola", "bezier", "bspline", "offset", "other")


def surface_kind(code: int) -> str:
    return SURFACE_KINDS[code] if 0 <= code < len(SURFACE_KINDS) else "other"


def curve_kind(code: int) -> str:
    return CURVE_KINDS[code] if 0 <= code < len(CURVE_KINDS) else "other"


def _raw(d, ent, detail: float) -> bytes:
    if ent.kind == "meshbody":
        from app.meshes import store as mesh_store

        return mesh_store.scene_bytes(d, ent)
    if ent.kind == "subdbody":
        from app.subd import store as subd_store

        return subd_store.scene_bytes(d, ent)
    return work.mesh_for(d, ent, detail)


def _pids(values, count: int) -> np.ndarray:
    return scene.pids(list(values or []), count).astype(np.int64)


def collect(doc, handles=None, detail: float = 1.0, visible_only: bool = True) -> list:
    wanted = {int(h) for h in handles} if handles else None
    with doc.lock:
        d = doc.drawing
        rows = []
        for e in d.ordered_entities():
            if e.kind not in scene.BODY_KINDS or (wanted is not None and e.handle not in wanted):
                continue
            seen = bool(d.visible(e))
            if visible_only and not seen and wanted is None:
                continue
            rows.append((copy.copy(e), seen, scene.colour_word(d, e)))
        scale = work.mm(d)
    if wanted is not None:
        missing = wanted - {r[0].handle for r in rows}
        if missing:
            raise OpError("No solid, mesh or subdivision body has handle %s." % ", ".join(str(h) for h in sorted(missing)))
    out = []
    for ent, seen, colour in rows:
        try:
            m = scene.parse(_raw(d, ent, detail))
        except SolidError as err:
            raise OpError(str(err))
        off = np.asarray(ent.offset, dtype=np.float64)
        rgb = None if colour == scene.NO_COLOUR else ((colour >> 16) & 255, (colour >> 8) & 255, colour & 255)
        has_ids = ent.kind != "subdbody"
        out.append({
            "handle": ent.handle, "name": ent.name, "kind": ent.kind, "layer": ent.layer, "visible": seen, "rgb": rgb,
            "pos": m["pos"].astype(np.float64) / scale + off,
            "idx": m["idx"].astype(np.int64).reshape(-1, 3),
            "tri_face": m["tri_face"].astype(np.int64),
            "faces": m["faces"].astype(np.int64),
            "edges": m["edges"].astype(np.int64),
            "epos": m["epos"].astype(np.float64) / scale + off,
            "face_pids": _pids(ent.face_ids if has_ids else [], m["nf"]),
            "edge_pids": _pids(ent.edge_ids if has_ids else [], m["ne"]),
        })
    return out
