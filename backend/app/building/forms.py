"""Shapes that building elements take from stored meshes. An element names a slice of a mesh in the drawing's own store, so
that thousands of elements share one block of numbers and an edit never copies them."""

import re
import weakref
from collections import OrderedDict

import numpy as np

BLOB = re.compile(r"^[0-9a-f]{24}$")
MAX_TRIANGLES = 1_000_000
KEEP = 16
_drawings: "weakref.WeakSet" = weakref.WeakSet()
_pool: "OrderedDict[str, tuple]" = OrderedDict()


def know(d) -> None:
    if getattr(d, "blobs", None):
        _drawings.add(d)


def stored(mesh) -> bool:
    return isinstance(mesh, dict) and bool(mesh.get("blob"))


def check(mesh: dict) -> dict:
    """The slice in its plain form; ValueError when it makes no sense."""
    blob = str(mesh.get("blob"))
    v, t = [int(x) for x in mesh.get("v") or ()], [int(x) for x in mesh.get("t") or ()]
    if not BLOB.match(blob) or len(v) != 2 or len(t) != 2 or not 0 <= v[0] < v[1] or not 0 <= t[0] < t[1] or t[1] - t[0] > MAX_TRIANGLES:
        raise ValueError("A stored shape names a mesh and a range of its points and triangles.")
    out = {"blob": blob, "v": v, "t": t}
    m = mesh.get("m")
    if m:
        m = [float(x) for x in m]
        if len(m) != 12 or not np.isfinite(m).all():
            raise ValueError("A stored shape is placed by twelve numbers.")
        out["m"] = m
    return out


def _whole(blob: str) -> tuple | None:
    got = _pool.get(blob)
    if got is not None:
        _pool.move_to_end(blob)
        return got
    from app.meshes import store

    path = store.mesh_path(blob)
    for d in list(_drawings):
        data = d.blobs.get(path)
        if data is not None:
            m, _points = store.unpack(data)
            got = _pool[blob] = (m.v, m.t)
            while len(_pool) > KEEP:
                _pool.popitem(last=False)
            return got
    return None


def arrays(mesh: dict) -> tuple:
    """Points and triangles of a slice, placed."""
    whole = _whole(mesh["blob"])
    a, b = mesh["v"]
    c, e = mesh["t"]
    if whole is None or b > len(whole[0]) or e > len(whole[1]):
        return np.zeros((0, 3)), np.zeros((0, 3), np.uint32)
    v, t = np.asarray(whole[0][a:b], np.float64), np.asarray(whole[1][c:e], np.int64)
    if len(t) and (t.min() < 0 or t.max() >= len(v)):
        return np.zeros((0, 3)), np.zeros((0, 3), np.uint32)
    m = mesh.get("m")
    if m:
        M = np.asarray(m, np.float64).reshape(3, 4)
        v = v @ M[:, :3].T + M[:, 3]
        if np.linalg.det(M[:, :3]) < 0:
            t = t[:, ::-1]
    return v, t.astype(np.uint32)


def placed(mesh: dict, m) -> dict:
    """The slice under one more placement, a matrix of three rows and four columns."""
    m = np.asarray(m, np.float64).reshape(3, 4)
    old = np.asarray(mesh.get("m") or [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0], np.float64).reshape(3, 4)
    new = np.concatenate([m[:, :3] @ old[:, :3], (m[:, :3] @ old[:, 3] + m[:, 3])[:, None]], axis=1)
    return {**mesh, "m": [round(float(x), 9) for x in new.ravel()]}


def moved(mesh: dict, dx: float, dy: float, dz: float = 0.0) -> dict:
    if stored(mesh):
        return placed(mesh, [1, 0, 0, dx, 0, 1, 0, dy, 0, 0, 1, dz])
    return {"verts": [[p[0] + dx, p[1] + dy, p[2] + dz] for p in mesh["verts"]], "tris": mesh["tris"]}


def solid(v, t, tolerance: float):
    """A solid from points and triangles, or None. The library reads stray memory and can crash on a mesh with an edge that
    has no partner, so that is found out here first."""
    import manifold3d as mf

    v, t = np.array(v, np.float64), np.array(t, np.int64)
    if not len(t) or t.min() < 0 or t.max() >= len(v) or not np.isfinite(v).all():
        return None
    raw = mf.Mesh64(vert_properties=v, tri_verts=t.astype(np.uint64), tolerance=tolerance)
    raw.merge()
    one = np.arange(len(v))
    if len(raw.merge_from_vert):
        one[np.asarray(raw.merge_from_vert, np.int64)] = np.asarray(raw.merge_to_vert, np.int64)
    w = one[t]
    a, b = np.concatenate([w[:, 0], w[:, 1], w[:, 2]]), np.concatenate([w[:, 1], w[:, 2], w[:, 0]])
    if not np.array_equal(np.sort(a * len(v) + b), np.sort(b * len(v) + a)):
        return None
    s = mf.Manifold(raw)
    return s if s.status() == mf.Error.NoError and not s.is_empty() and s.volume() > 0 else None


def body(mesh: dict):
    """A solid when the slice is closed, or its bare triangles."""
    v, t = arrays(mesh)
    try:
        s = solid(v, t, 0.01)
    except (RuntimeError, ValueError):
        s = None
    return ("raw", v, t) if s is None else s


def paint(raw) -> list | None:
    """Colours of a slice: how many points in a row take which colour."""
    out = []
    for r in (raw or [])[:200]:
        if len(r) != 4 or int(r[0]) < 1:
            raise ValueError("A colour run is a count of points and three numbers.")
        out.append([int(r[0]), *(round(min(1.0, max(0.0, float(c))), 4) for c in r[1:])])
    return out or None


def look(raw, width: float, height: float, tid) -> dict | None:
    """The stored shape that a door or window shows as long as its size and type stay what they were when it was read."""
    if not isinstance(raw, dict) or not stored(raw.get("mesh")):
        return None
    fit = [float(x) for x in raw.get("fit") or ()]
    if len(fit) != 2 or abs(fit[0] - width) > 0.01 or abs(fit[1] - height) > 0.01 or str(raw.get("type") or "") != str(tid or ""):
        return None
    out = {"mesh": check(raw["mesh"]), "fit": fit, "type": str(raw.get("type") or "")}
    p = paint(raw.get("paint"))
    if p:
        out["paint"] = p
    return out


def blobs_of(h) -> set:
    out = set()
    for e in ((h or {}).get("elements") or {}).values():
        for m in (e.get("mesh"), (e.get("look") or {}).get("mesh")):
            if stored(m):
                out.add(str(m["blob"]))
    return out
