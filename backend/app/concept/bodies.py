import math

import numpy as np

from app.building import model as M
from app.concept.shape import ConceptError, _clean, make_building
from app.solid import scene, work

FLOOR = 3000.0
SAME = 0.5
CORNERS = 48


def _ring(tris: np.ndarray, pos: np.ndarray) -> list:
    keys = [tuple(k) for k in np.round(pos[:, :2] / 0.01).astype(np.int64).tolist()]
    edges = {}
    for a, b, c in tris.tolist():
        for p, q in ((a, b), (b, c), (c, a)):
            p, q = keys[p], keys[q]
            if edges.pop((q, p), None) is None:
                edges[(p, q)] = True
    follow = {}
    for p, q in edges:
        if p in follow:
            return []
        follow[p] = q
    if len(follow) < 3:
        return []
    at = first = next(iter(follow))
    ring = []
    while at in follow:
        ring.append([at[0] * 0.01, at[1] * 0.01])
        at = follow.pop(at)
    return ring if at == first and not follow else []


def _area(ring: list) -> float:
    return abs(sum(p[0] * q[1] - q[0] * p[1] for p, q in zip(ring, ring[1:] + ring[:1]))) / 2.0


def prism(d, body) -> tuple:
    name = body.name or "The body"
    mesh = scene.parse(work.mesh_for(d, body, 1.0))
    pos = mesh["pos"].astype(np.float64) + np.asarray(body.offset, dtype=np.float64) * work.mm(d)
    tris = mesh["idx"].reshape(-1, 3)
    if not len(tris):
        raise ConceptError("%s has no faces." % name)
    lo, hi = float(pos[:, 2].min()), float(pos[:, 2].max())
    flat = lambda z: tris[(np.abs(pos[tris][:, :, 2] - z) <= SAME).all(axis=1)]
    rings = [_ring(flat(z), pos) for z in (lo, hi)]
    corners = pos[tris]
    volume = abs(float(np.einsum("ij,ij->i", corners[:, 0], np.cross(corners[:, 1], corners[:, 2])).sum()) / 6.0)
    if hi - lo < 1.0 or not all(rings) or abs(_area(rings[0]) - _area(rings[1])) > 1e-3 * _area(rings[1]) or abs(volume - _area(rings[1]) * (hi - lo)) > 2e-3 * volume:
        raise ConceptError("%s cannot be used: it needs upright sides, the same outline at the top and the bottom, and no holes." % name)
    ring = _clean(rings[1])
    if not 3 <= len(ring) <= CORNERS:
        raise ConceptError("%s cannot be used: it needs flat upright sides, at most %d." % (name, CORNERS))
    return ring, lo, hi - lo


def to_masses(d, h: dict, bodies: list, storeys=None) -> list:
    out = []
    for body in bodies:
        ring, base, height = prism(d, body)
        level = min(h["storeys"], key=lambda s: abs(float(s["elevation"]) - base))
        if abs(float(level["elevation"]) - base) > 1.0:
            raise ConceptError("%s starts at %.0f mm, where the building has no storey. Move it onto a storey first." % (body.name or "The body", base))
        count = int(storeys) if storeys else max(1, round(height / FLOOR))
        out.append(M.add(h, {"kind": "mass", "outline": ring, "height": round(height, 3), "storeys": count, "storey": level["id"], "name": body.name or ""}))
    return out


def building_from(d, h: dict, bodies: list, storeys=None, build: bool = True) -> dict:
    masses = to_masses(d, h, bodies, storeys)
    done = {"masses": [m["id"] for m in masses], "walls": 0, "slabs": 0}
    for m in masses if build else []:
        got = make_building(h, m["id"])
        done["walls"] += len(got.get("walls") or [])
        done["slabs"] += len(got.get("slabs") or [])
    return done
