"""The one door through which triangles reach the solids library. It reads stray memory and can end the engine on a mesh with an
edge that has no partner, so every mesh is checked here first."""

import numpy as np


def paired(t, n: int) -> bool:
    """Every edge of the triangles runs as often one way as the other."""
    a, b = np.concatenate([t[:, 0], t[:, 1], t[:, 2]]), np.concatenate([t[:, 1], t[:, 2], t[:, 0]])
    return np.array_equal(np.sort(a * n + b), np.sort(b * n + a))


def solid(v, t, tolerance: float | None = None, single: bool = False):
    """The library's solid of a closed mesh, or None. A tolerance also joins the points along open edges; `single` rounds the
    points to single precision, as the building elements do."""
    import manifold3d as mf

    v, t = np.array(v, np.float32 if single else np.float64), np.array(t, np.int64)
    if v.ndim != 2 or v.shape[1] != 3 or t.ndim != 2 or t.shape[1] != 3 or not len(t):
        return None
    if t.min() < 0 or t.max() >= len(v) or not np.isfinite(v).all():
        return None
    if single:
        raw = mf.Mesh(vert_properties=v, tri_verts=t.astype(np.uint32))
    else:
        raw = mf.Mesh64(vert_properties=v, tri_verts=t.astype(np.uint64), tolerance=tolerance or 0.0)
    if tolerance is not None:
        raw.merge()
    w = t
    if len(raw.merge_from_vert):
        one = np.arange(len(v))
        one[np.asarray(raw.merge_from_vert, np.int64)] = np.asarray(raw.merge_to_vert, np.int64)
        w = one[t]
    if not paired(w, len(v)):
        return None
    s = mf.Manifold(raw)
    return s if s.status() == mf.Error.NoError else None
