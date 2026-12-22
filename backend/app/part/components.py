import copy
import math

import numpy as np

from app.part.registry import PartError

HEADER = "COMPONENTS"
SCHEMA = 1
DEEP = 12
MAX_PLACED = 5000
KINDS = ("component", "group")
UNIT = [1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0]


def blank() -> dict:
    return {"schema": SCHEMA, "next": 1, "defs": {}, "placed": {}}


def header(d) -> dict:
    raw = d.header.get(HEADER)
    out = blank()
    out["next"] += d.id_base or 0
    if isinstance(raw, dict):
        out.update(copy.deepcopy(raw))
    if int(out.get("schema", 1)) > SCHEMA:
        raise PartError("The components in this file were written by a newer FormCAD.")
    return out


def save(d, C: dict) -> None:
    if C["defs"] or C["placed"] or HEADER in d.header:
        d.set_header(HEADER, copy.deepcopy(C))


def new_id(C: dict, prefix: str) -> str:
    n = "%s%d" % (prefix, C["next"])
    C["next"] += 1
    return n


def square(rows) -> np.ndarray:
    m = np.eye(4)
    m[:3, :4] = np.asarray(rows if rows is not None else UNIT, dtype=float).reshape(3, 4)
    return m


def flat(m: np.ndarray) -> list:
    return [float(v) for v in np.asarray(m)[:3, :4].reshape(12)]


def rigid(rows) -> list:
    try:
        vals = [float(v) for v in rows]
    except (TypeError, ValueError):
        raise PartError("A placement is twelve numbers: three rows of rotation and position.")
    if len(vals) != 12 or not all(math.isfinite(v) for v in vals):
        raise PartError("A placement is twelve numbers: three rows of rotation and position.")
    r = square(vals)[:3, :3]
    if not np.allclose(r @ r.T, np.eye(3), atol=1e-6) or np.linalg.det(r) < 0:
        raise PartError("A component can be moved and turned, not stretched or mirrored.")
    return vals


def motion(translate=None, rotate=None) -> np.ndarray:
    m = np.eye(4)
    if rotate:
        a = np.asarray(rotate.get("axis") or [0, 0, 1], float)
        n = np.linalg.norm(a)
        if n < 1e-12:
            raise PartError("The rotation axis has no length.")
        x, y, z = a / n
        t = math.radians(float(rotate.get("degrees") or 0.0))
        c, s, k = math.cos(t), math.sin(t), 1.0 - math.cos(t)
        r = np.array([[c + x * x * k, x * y * k - z * s, x * z * k + y * s], [y * x * k + z * s, c + y * y * k, y * z * k - x * s], [z * x * k - y * s, z * y * k + x * s, c + z * z * k]])
        o = np.asarray(rotate.get("origin") or [0, 0, 0], float)
        m[:3, :3] = r
        m[:3, 3] = o - r @ o
    if translate:
        m[:3, 3] += np.asarray([float(v) for v in translate], float)
    return m


def is_unit(rows) -> bool:
    return rows is None or all(abs(a - b) < 1e-12 for a, b in zip(rows, UNIT))


def owned(C: dict) -> set:
    return {l for df in C["defs"].values() for l in df["lanes"]}


def leaves(C: dict, lanes) -> list:
    have = set(lanes)
    inside = owned(C)
    out = [(l, l, None) for l in lanes if l not in inside]

    def walk(def_id, path, m, depth):
        df = C["defs"].get(def_id)
        if df is None or depth > DEEP:
            return
        for l in df["lanes"]:
            if l in have:
                out.append(("%s:%s" % (path, l), l, flat(m)))
        for kid in df["kids"].values():
            walk(kid["def"], "%s/%s" % (path, kid["id"]), m @ square(kid["matrix"]), depth + 1)

    for p in C["placed"].values():
        walk(p["def"], p["id"], square(p["matrix"]), 0)
    return out


def split_path(path: str) -> tuple:
    head, sep, lane = path.rpartition(":")
    return (head.split("/") if sep else []), lane


def find(C: dict, ids: list) -> tuple:
    if not ids:
        return None, np.eye(4)
    box, m, rec = C["placed"], np.eye(4), None
    for i in ids:
        rec = box.get(i)
        if rec is None:
            raise PartError("That component is gone.")
        m = m @ square(rec["matrix"])
        df = C["defs"].get(rec["def"])
        if df is None:
            raise PartError("That component is gone.")
        box = df["kids"]
    return rec, m


def box_of(C: dict, ids: list) -> dict:
    if not ids:
        return C["placed"]
    return C["defs"][find(C, ids)[0]["def"]]["kids"]


def uses(C: dict, def_id: str) -> int:
    n = sum(1 for p in C["placed"].values() if p["def"] == def_id)
    return n + sum(1 for df in C["defs"].values() for k in df["kids"].values() if k["def"] == def_id)


def reaches(C: dict, start: str, goal: str, depth: int = 0) -> bool:
    if start == goal:
        return True
    if depth > DEEP:
        return True
    return any(reaches(C, k["def"], goal, depth + 1) for k in C["defs"].get(start, {"kids": {}})["kids"].values())


def fresh_name(C: dict, stem: str) -> str:
    have = {df["name"].casefold() for df in C["defs"].values()}
    if stem.casefold() not in have:
        return stem
    n = 2
    while ("%s %d" % (stem, n)).casefold() in have:
        n += 1
    return "%s %d" % (stem, n)


def clean_name(text) -> str:
    name = " ".join(str(text or "").split())
    if not name or len(name) > 80:
        raise PartError("A name holds 1 to 80 characters on one line.")
    return name


def drop_unused_groups(C: dict) -> list:
    lanes = []
    again = True
    while again:
        again = False
        for did, df in list(C["defs"].items()):
            if df["kind"] == "group" and not uses(C, did):
                lanes += df["lanes"]
                del C["defs"][did]
                again = True
    return lanes
