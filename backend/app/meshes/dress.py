"""Materials and pictures of faces on their way into and out of mesh files."""

import os

import numpy as np

from app.meshes import core
from app.meshes.core import Mesh
from app.param.units import mm_per_unit
from app.render import looks
from app.render.looks import LookError



def rgb_of(row: dict) -> list:
    return [int(row["base_color"][i:i + 2], 16) / 255.0 for i in (1, 3, 5)]


def hex_of(rgb) -> str:
    return "#%02x%02x%02x" % tuple(round(max(0.0, min(1.0, float(v))) * 255) for v in rgb)


def weld_kept(pos, tri, tol: float):
    """Joins corners and says which triangles stayed, so what belongs to a triangle still finds it."""
    i, j = core.union_pairs(pos, tol)
    label = np.arange(len(pos))
    while True:
        before = label.copy()
        low = np.minimum(label[i], label[j])
        np.minimum.at(label, i, low)
        np.minimum.at(label, j, low)
        label = label[label]
        if (label == before).all():
            break
    t = label[tri]
    keep = (t[:, 0] != t[:, 1]) & (t[:, 1] != t[:, 2]) & (t[:, 0] != t[:, 2])
    return core.compact(Mesh(pos, t[keep])), keep


def groups_of(d, e, rows, tri_pts, face_of, count: int) -> list:
    """For each look the triangles that wear it, with places in the picture for their corners."""
    out = []
    left = np.ones(count, dtype=bool)
    for r in rows:
        if r.get("run"):
            take = np.zeros(count, dtype=bool)
            take[r["run"][0]:r["run"][0] + r["run"][1]] = True
        elif r["faces"]:
            take = np.isin(face_of, r["faces"])
        else:
            take = np.ones(count, dtype=bool)
        at = np.flatnonzero(take & left)
        if not len(at):
            continue
        left[at] = False
        uv = None
        data = looks.read(d, r["picture"]) if r["picture"] else None
        if data is not None:
            if r["map"]["k"] == "uv":
                own = np.frombuffer(looks.read(d, r["map"]["pic"]) or b"", dtype="<f4").reshape(-1, 3, 2)
                own = own[at - (r["run"][0] if r.get("run") else 0)] if len(own) >= len(at) else None
                uv = own.astype(np.float64) if own is not None else None
            else:
                uv = looks.coords(r["map"], tri_pts[at])
        out.append({"material": r["material"], "tris": at, "uv": uv, "picture": data if uv is not None else None, "pic": r["picture"] if uv is not None else ""})
    return out


def solid(d, e, linear: float, angular: float, tessellate):
    """A solid as one closed mesh with its looks; None when all its faces look the same."""
    inv = looks.poses(d).get(e.handle) if getattr(e, "skin", None) else None
    rows = looks.rows(d, e, inv)
    if not rows:
        return None
    p = tessellate(d, e, linear, angular)
    k = mm_per_unit(d)
    pos = p["pos"].astype(np.float64) + np.asarray(e.offset, dtype=np.float64) * k
    tri = p["idx"].astype(np.int64).reshape(-1, 3)
    size = float(np.linalg.norm(np.ptp(pos, axis=0)))
    m, keep = weld_kept(pos, tri, max(1e-7, size * 2e-6))
    ids = np.asarray(list(e.face_ids), dtype=np.int64)
    face_of = ids[np.clip(p["tri_face"].astype(np.int64), 0, len(ids) - 1)][keep]
    return m, groups_of(d, e, rows, pos[tri[keep]] / k, face_of, len(m.t))


def mesh(d, e, m: Mesh) -> list:
    rows = looks.rows(d, e)
    return groups_of(d, e, rows, m.v[m.t] / mm_per_unit(d), None, len(m.t)) if rows else []


def part_groups(p: dict) -> list:
    """The looks of a part and what is left of it, as runs of triangles."""
    n = len(p["mesh"].t)
    left = np.ones(n, dtype=bool)
    for g in p.get("groups") or []:
        left[g["tris"]] = False
    rest = np.flatnonzero(left)
    return ([{"material": None, "tris": rest, "uv": None, "picture": None, "pic": ""}] if len(rest) else []) + list(p.get("groups") or [])


def bring(d, body, found: list, report) -> None:
    """Puts looks read from a file on a mesh body. Each has a material row, first and count of its triangles, and perhaps picture bytes with places."""
    runs = []
    tri = None
    for f in found:
        look = {}
        if f.get("material"):
            look["material"] = f["material"]
        if f.get("picture") is not None:
            try:
                p = looks.put_picture(d, f["picture"], f.get("name") or "")
                uv = np.asarray(f["uv"], dtype=np.float64) if f.get("uv") is not None else None
                side = f.get("size")
                if side is None:
                    if tri is None:
                        from app.meshes import store

                        m = store.load(d, body)
                        tri = m.v[m.t] / mm_per_unit(d)
                    t = tri[f["first"]:f["first"] + f["count"]]
                    side = _side(t, uv, p["px"])
                p["size"] = side
                if uv is not None:
                    p["uv"] = {"pic": looks.put_uv(d, uv), "of": body.blob}
                look["picture"] = p
            except LookError as err:
                report.warn("A picture was left out: %s" % err)
        if look:
            try:
                runs.append({**looks.clean(look), "run": [int(f["first"]), int(f["count"])]})
            except (LookError, ValueError) as err:
                report.warn("A material was left out: %s" % err)
    if not runs:
        return
    if len(runs) == 1 and runs[0]["run"] == [0, int((body.summary or {}).get("triangles", -1))]:
        runs[0].pop("run")
        body.skin = {looks.WHOLE: runs[0]}
    else:
        body.skin = {"of": body.blob, "runs": runs}
    n = sum(1 for r in runs if r.get("picture"))
    report.count("materials", len(runs))
    if n:
        report.count("pictures", n)


def _side(tri, uv, px) -> list:
    """How large one picture is on the body, from the places the file gives."""
    if uv is not None and len(uv):
        a = np.linalg.norm(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]), axis=1).sum()
        e, f = uv[:, 1] - uv[:, 0], uv[:, 2] - uv[:, 0]
        b = np.abs(e[:, 0] * f[:, 1] - e[:, 1] * f[:, 0]).sum()
        if a > 0 and b > 0:
            w = float(np.sqrt(a / b * px[0] / px[1]))
            return [w, w * px[1] / px[0]]
    w = max(float(np.ptp(tri.reshape(-1, 3), axis=0).max()) if len(tri) else 1.0, 1e-6)
    return [w, w * px[1] / px[0]]


def beside(folder: str, name: str) -> bytes | None:
    """A picture a file names, read only from its own folder or one below it."""
    clean = str(name or "").replace("\\", "/").strip()
    parts = [x for x in clean.split("/") if x not in ("", ".")]
    if not parts or clean.startswith("/") or ".." in parts or ":" in parts[0]:
        parts = parts[-1:]
    if not parts or parts[0] == "..":
        return None
    base = os.path.realpath(folder)
    for tail in (parts, parts[-1:]):
        full = os.path.realpath(os.path.join(base, *tail))
        if os.path.commonpath([base, full]) == base and os.path.isfile(full) and os.path.getsize(full) <= looks.MAX_PICTURE:
            with open(full, "rb") as fh:
                return fh.read()
    return None


def sorted_runs(keys) -> tuple:
    """An order that puts equal keys together, and the first place and length of each."""
    keys = np.asarray(keys, dtype=np.int64)
    order = np.argsort(keys, kind="stable")
    k, first, count = np.unique(keys[order], return_index=True, return_counts=True)
    return order, [(int(a), int(b), int(c)) for a, b, c in zip(k, first, count)]

