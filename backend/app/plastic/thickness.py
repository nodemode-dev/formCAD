import os
import tempfile
from contextlib import contextmanager

import numpy as np

from app.solid import work

METHODS = ("auto", "ray", "sphere")
SLACK = 1.1
BATCH = 1500
NARROW = 40


@contextmanager
def skin_of(call, wid):
    """The body as a bare skin. The kernel measures a distance of nothing from any place inside a solid, which shrinks
    every ball to a thousandth of its size; from its skin the distances are right."""
    skin = call("surf_join", {"ids": [wid], "solid": False, "tol": 1e-3, "angtol": 0.0175}, work.LONG)["id"]
    try:
        yield skin
    finally:
        call("shape_free", {"ids": [skin]}, work.SHORT)


def balls_at(call, skin, points, normals) -> np.ndarray:
    """The largest ball inside the material that touches the body at each point."""
    out = np.zeros(0)
    with tempfile.TemporaryDirectory(prefix="fcwt_") as tmp:
        pts, nrm, got = (os.path.join(tmp, n) for n in ("p.pts", "n.nrm", "o.wal"))
        for i in range(0, len(points), BATCH):
            np.ascontiguousarray(points[i : i + BATCH], dtype="<f4").tofile(pts)
            np.ascontiguousarray(normals[i : i + BATCH], dtype="<f4").tofile(nrm)
            call("pl_wall", {"id": skin, "method": "sphere", "points_path": pts, "normals_path": nrm, "out_path": got}, work.LONG)
            out = np.concatenate([out, np.fromfile(got, dtype="<f4").astype(np.float64)])
    return out


def across_faces(call, wid, skin, count: int) -> np.ndarray:
    """For every face, the ball that fits the material at the place farthest from the edges of that face."""
    at = call("pl_wall", {"id": wid, "method": "ray", "samples": 8, "margin": 1e9}, work.LONG)
    out = np.full(count, np.nan)
    if at["faces"]:
        for f, v in zip(at["faces"], balls_at(call, skin, np.asarray(at["points"], dtype=float), np.asarray(at["normals"], dtype=float))):
            if np.isfinite(v) and not v <= out[f]:
                out[f] = v
    return out


def behind_narrow(call, skin, wall, owner, most) -> None:
    """Faces too narrow for the coarse grid, such as the end of a profile, take the largest ball at their own points."""
    at = np.concatenate([np.nonzero(owner == f)[0][:: max(1, int(np.count_nonzero(owner == f)) // NARROW)] for f in np.unique(owner) if np.isnan(most[f])] or [np.zeros(0, dtype=np.int64)])
    if len(at):
        got = balls_at(call, skin, np.asarray(wall["points"], dtype=float)[at], np.asarray(wall["normals"], dtype=float)[at])
        for f, v in zip(owner[at], got):
            if np.isfinite(v) and not v <= most[f]:
                most[f] = v


def spheres(call, wid, samples: int, margin: float) -> dict:
    wall = call("pl_wall", {"id": wid, "method": "ray", "samples": samples, "margin": margin}, work.LONG)
    with skin_of(call, wid) as skin:
        got = balls_at(call, skin, np.asarray(wall["points"], dtype=float).reshape(-1, 3), np.asarray(wall["normals"], dtype=float).reshape(-1, 3))
    return dict(wall, method="sphere", thickness=[float(v) if np.isfinite(v) else None for v in got])


def measure(call, wid, samples: int, faces: list) -> dict:
    """The wall behind points spread over the body.

    The straight way through the material is the wall, except where it runs along the wall instead of through it:
    from the rim of a wall, the end of a shaft, a rounded edge, or the outside of a rib. There the way is longer
    than the ball that fits behind the middle of the face. Such a point counts with its own ball if that is the
    larger one, as behind a rib or a boss; else it is left out, because the faces beside it measure that wall."""
    with skin_of(call, wid) as skin:
        return _measure(call, wid, skin, samples, faces)


def _measure(call, wid, skin, samples: int, faces: list) -> dict:
    wall = call("pl_wall", {"id": wid, "method": "ray", "samples": samples, "margin": 0.0}, work.LONG)
    ray = np.array([np.nan if v is None else v for v in wall["thickness"]], dtype=float)
    owner = np.asarray(wall["faces"], dtype=np.int64)
    out = ray.copy()
    left = 0
    if len(ray):
        most = across_faces(call, wid, skin, len(faces))
        behind_narrow(call, skin, wall, owner, most)
        ball = most[owner]
        along = np.isfinite(ray) & np.isfinite(ball) & (ray > SLACK * ball)
        at = np.nonzero(along)[0]
        out[at] = np.nan
        round_r = np.array([_radius(faces[f]) for f in owner[at]], dtype=float) if len(at) else np.zeros(0)
        worth = at[~np.isnan(round_r)]
        limit = round_r[~np.isnan(round_r)]
        if len(worth):
            own = balls_at(call, skin, np.asarray(wall["points"], dtype=float)[worth], np.asarray(wall["normals"], dtype=float)[worth])
            keep = np.isfinite(own) & (own > SLACK * ball[worth]) & (own < 1.9 * limit)
            out[worth[keep]] = np.minimum(own[keep], ray[worth[keep]])
        left = int(np.count_nonzero(np.isnan(out)) - np.count_nonzero(np.isnan(ray)))
    return dict(wall, method="auto", thickness=[None if not np.isfinite(v) else float(v) for v in out], left_out=left)


def _radius(row) -> float:
    """How large a ball the shape of the face itself allows; not a number where that is not known."""
    if row.get("kind") == "plane" or row.get("kind") == "cylinder" and row.get("concave"):
        return float("inf")
    return float(row["radius"]) if row.get("kind") == "cylinder" and row.get("radius") else float("nan")
