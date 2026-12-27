import numpy as np

from app.automation import ops
from app.automation.ops import OpError
from app.automation.views import meshes

MAX_ROWS = 2000


def _names(doc) -> dict:
    try:
        from app.part import store

        t = store.tree(doc.drawing)
        return {int(pid): key for key, pid in (t.get("names") or {}).items()}
    except Exception:
        return {}


def _r(v) -> list:
    return [round(float(x), 9) for x in v]


def faces_of(b: dict, names: dict) -> list:
    pos, idx = b["pos"], b["idx"]
    a, c, e = pos[idx[:, 0]], pos[idx[:, 1]], pos[idx[:, 2]]
    cross = np.cross(c - a, e - a)
    area = np.linalg.norm(cross, axis=1) / 2.0
    cen = (a + c + e) / 3.0
    out = []
    for fi, (_i, first, count, kind) in enumerate(b["faces"]):
        if count <= 0:
            continue
        sl = slice(first, first + count)
        ar = area[sl]
        tot = float(ar.sum())
        centre = (cen[sl] * ar[:, None]).sum(axis=0) / tot if tot > 0 else cen[sl].mean(axis=0)
        n = cross[sl].sum(axis=0)
        ln = np.linalg.norm(n)
        pts = pos[idx[sl].reshape(-1)]
        pid = int(b["face_pids"][fi]) if fi < len(b["face_pids"]) else 0
        row = {"index": fi, "pid": pid or None, "surface": meshes.surface_kind(int(kind)), "area": tot, "centre": _r(centre), "bbox": [_r(pts.min(axis=0)), _r(pts.max(axis=0))]}
        if ln > 1e-12 and kind == 0:
            row["normal"] = _r(n / ln)
        if pid and pid in names:
            row["key"] = names[pid]
        out.append(row)
    return out


def midpoint(pts: np.ndarray, seg: np.ndarray) -> np.ndarray:
    if len(pts) < 2 or seg.sum() <= 0:
        return pts[0]
    run = np.concatenate([[0.0], np.cumsum(seg)])
    half = run[-1] / 2.0
    i = int(min(np.searchsorted(run, half, side="right") - 1, len(seg) - 1))
    t = (half - run[i]) / seg[i] if seg[i] > 0 else 0.0
    return pts[i] + (pts[i + 1] - pts[i]) * t


def _off(pts: np.ndarray, point) -> float:
    """How far a point lies from a run of points, anywhere along it."""
    p = np.asarray(point, dtype=np.float64)[:3]
    a, d = pts[:-1], np.diff(pts, axis=0)
    if not len(d):
        return float(np.linalg.norm(pts[0] - p))
    ll = np.einsum("ij,ij->i", d, d)
    t = np.clip(np.einsum("ij,ij->i", p - a, d) / np.where(ll > 0, ll, 1.0), 0.0, 1.0)
    return float(np.linalg.norm(a + d * t[:, None] - p, axis=1).min())


def edges_of(b: dict, names: dict, near=None) -> list:
    epos = b["epos"]
    out = []
    for ei, (_i, first, count, kind) in enumerate(b["edges"]):
        if count <= 0:
            continue
        pts = epos[first:first + count]
        seg = np.linalg.norm(np.diff(pts, axis=0), axis=1) if count > 1 else np.zeros(0)
        pid = int(b["edge_pids"][ei]) if ei < len(b["edge_pids"]) else 0
        row = {"index": ei, "pid": pid or None, "curve": meshes.curve_kind(int(kind)), "length": float(seg.sum()), "start": _r(pts[0]), "end": _r(pts[-1]), "mid": _r(midpoint(pts, seg)), "closed": bool(count > 2 and np.linalg.norm(pts[0] - pts[-1]) < 1e-9)}
        if pid and pid in names:
            row["key"] = names[pid]
        if near is not None:
            row["distance"] = _off(pts, near)
        out.append(row)
    return out


def _near(rows: list, point, field: str) -> list:
    p = np.asarray(point, dtype=np.float64)[:3]
    for r in rows:
        r["distance"] = float(np.linalg.norm(np.asarray(r[field]) - p))
    return sorted(rows, key=lambda r: r["distance"])


def only_body(doc) -> int:
    from app.solid import scene

    with doc.lock:
        found = [e for e in doc.drawing.ordered_entities() if e.kind in scene.BODY_KINDS]
    if not found:
        raise OpError("The document holds no 3D body yet.")
    if len(found) > 1:
        raise OpError("Say which body, by its handle: %s." % ", ".join("%d (%s)" % (e.handle, getattr(e, "name", "") or e.kind) for e in found[:20]))
    return found[0].handle


def topology(doc, handle: int,what: str = "both", near=None, surface: str = "", curve: str = "", limit: int = 200) -> dict:
    found = meshes.collect(doc, [int(handle)], 1.0, False)
    if not found:
        raise OpError("No body has handle %s." % handle)
    b = found[0]
    names = _names(doc)
    out = {"handle": b["handle"], "name": b["name"], "kind": b["kind"], "rev": doc.rev}
    limit = max(1, min(int(limit), MAX_ROWS))
    if what in ("faces", "both"):
        rows = [r for r in faces_of(b, names) if not surface or r["surface"] == surface]
        rows = _near(rows, near, "centre") if near is not None else rows
        out["face_count"] = len(rows)
        out["faces"] = rows[:limit]
    if what in ("edges", "both"):
        rows = [r for r in edges_of(b, names, near) if not curve or r["curve"] == curve]
        rows = sorted(rows, key=lambda r: r["distance"]) if near is not None else rows
        out["edge_count"] = len(rows)
        out["edges"] = rows[:limit]
    if b["kind"] == "subdbody":
        out["note"] = "Subdivision bodies have no persistent face or edge ids; use index."
    return out


def tools() -> list:
    from app.automation.mcp import DOC, _ann, _obj, _result

    def handler(a):
        doc = ops.document(str(a.get("document") or ""))
        return _result(topology(doc, a["handle"] if a.get("handle") is not None else only_body(doc),a.get("what", "both"), a.get("near"), a.get("surface", ""), a.get("curve", ""), a.get("limit", 200)))

    vec = {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3}
    desc = (
        "List a body's faces and edges with their persistent ids, so you can name one instead of picking it: each face's pid, surface "
        "type (plane, cylinder, cone, sphere, torus, bspline and so on), area, centre, bounding box and, for a plane, its normal; each "
        "edge's pid, curve type (line, circle, bspline and so on), length, ends and midpoint. In a part, key is the feature-relative "
        "name. near=[x,y,z] sorts by distance to that point; surface or curve filters by type. Pass a face or edge to a feature as "
        "{pid: 1043} or {key: 'F2:cap:end'} in its refs. Needs the kernel for solids. handle may be left out when there is one body. Example: {handle:256,what:'edges', curve:'circle'}."
    )
    schema = _obj({
        "handle": {"type": "integer"}, "what": {"type": "string", "enum": ["both", "faces", "edges"]}, "near": vec,
        "surface": {"type": "string", "enum": list(meshes.SURFACE_KINDS)}, "curve": {"type": "string", "enum": list(meshes.CURVE_KINDS)},
        "limit": {"type": "integer", "minimum": 1, "maximum": MAX_ROWS}, "document": DOC,
    })
    return [("formcad_topology", desc, schema, _ann("List faces and edges", readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False), handler)]
