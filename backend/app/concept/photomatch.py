import hashlib
import math
import os
import shutil

import numpy as np

from app.concept.shape import ConceptError

MAX_BYTES = 64 * 1024 * 1024
MAX_PHOTOS = 50
KINDS = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}


def folder() -> str:
    from app.core import config

    return os.path.join(str(config.data_dir()), "photos")


def size_of(path: str) -> tuple:
    with open(path, "rb") as fh:
        head = fh.read(26)
        if head[:8] == b"\x89PNG\r\n\x1a\n":
            return int.from_bytes(head[16:20], "big"), int.from_bytes(head[20:24], "big")
        if head[:2] != b"\xff\xd8":
            raise ConceptError("A site photo is a PNG or JPEG file.")
        fh.seek(2)
        while True:
            m = fh.read(2)
            if len(m) < 2 or m[0] != 0xFF:
                raise ConceptError("That JPEG file is damaged.")
            if m[1] == 0xFF:
                fh.seek(-1, 1)
                continue
            n = int.from_bytes(fh.read(2), "big")
            if 0xC0 <= m[1] <= 0xCF and m[1] not in (0xC4, 0xC8, 0xCC):
                body = fh.read(5)
                return int.from_bytes(body[3:5], "big"), int.from_bytes(body[1:3], "big")
            fh.seek(n - 2, 1)


def keep(path: str) -> dict:
    from app.core import reach

    reach.need(path, ConceptError)
    ext = os.path.splitext(path)[1].lower()
    if ext not in KINDS:
        raise ConceptError("A site photo is a PNG or JPEG file.")
    if not os.path.isfile(path):
        raise ConceptError("No photo at %s." % path)
    if os.path.getsize(path) > MAX_BYTES:
        raise ConceptError("A photo is at most 64 MB.")
    w, h = size_of(path)
    if min(w, h) < 16:
        raise ConceptError("That photo is too small.")
    with open(path, "rb") as fh:
        key = hashlib.sha256(fh.read()).hexdigest()[:24]
    os.makedirs(folder(), exist_ok=True)
    name = key + ext
    target = os.path.join(folder(), name)
    if not os.path.isfile(target):
        shutil.copyfile(path, target)
    return {"file": name, "width": w, "height": h}


def file_of(row: dict) -> str:
    return os.path.join(folder(), os.path.basename(str(row.get("file") or "")))


def crossing(lines) -> np.ndarray:
    a, b = [np.cross([*p, 1.0], [*q, 1.0]) for p, q in lines]
    v = np.cross(a / np.linalg.norm(a[:2]), b / np.linalg.norm(b[:2]))
    if abs(v[2]) < 1e-7:
        raise ConceptError("The two lines of one direction are parallel in the photo; choose lines that run into the depth.")
    return v[:2] / v[2]


def solve(width: float, height: float, x_lines, y_lines, origin, end, length: float, axis: str = "x") -> dict:
    c = np.array([width / 2.0, height / 2.0])

    def pt(p):
        return np.array([float(p[0]) - c[0], c[1] - float(p[1])])

    sets = {"x": [[pt(p) for p in s] for s in x_lines], "y": [[pt(p) for p in s] for s in y_lines]}
    for s in sets.values():
        if len(s) != 2 or any(np.linalg.norm(a - b) < 2 for a, b in s):
            raise ConceptError("Give two lines along each direction, each with some length.")
    vx, vy = crossing(sets["x"]), crossing(sets["y"])
    f2 = -float(vx @ vy)
    if f2 <= (0.05 * width) ** 2:
        raise ConceptError("The lines do not fit two directions at a right angle. Check that the red lines follow one side and the green lines the other.")
    f = math.sqrt(f2)
    o = np.array([*pt(origin), -f])

    def towards(v, s):
        d = np.array([v[0], v[1], -f])
        d /= np.linalg.norm(d)
        a, b = s[0]
        p = np.array([*a, -f])
        q = p + d * f * 1e-3
        step = q[:2] / -q[2] * f - a
        return d if float(step @ (b - a)) > 0 else -d

    X, Y = towards(vx, sets["x"]), towards(vy, sets["y"])
    Y = Y - X * float(X @ Y)
    Y /= np.linalg.norm(Y)
    Z = np.cross(X, Y)
    if Z[1] < 0:
        Y, Z = -Y, -Z
    q = np.array([*pt(end), -f])
    side = {"x": X, "y": Y, "z": Z}.get(axis)
    if side is None or not length > 0:
        raise ConceptError("Give the length of a line along x, y or z from the origin.")
    w = np.cross(o, q)
    if float(w @ w) < 1e-9:
        raise ConceptError("The known length starts and ends at the same point.")
    s = -length * float(np.cross(side, q) @ w) / float(w @ w)
    if s <= 0:
        s, side = -s, -side
    R = np.column_stack([X, Y, Z])
    home = -(R.T @ (o * s))
    look, up = R.T @ np.array([0.0, 0.0, -1.0]), R.T @ np.array([0.0, 1.0, 0.0])
    return {"position": home.tolist(), "direction": look.tolist(), "up": up.tolist(), "fov": math.degrees(2 * math.atan(height / 2.0 / f)), "focal": f}


def put(C: dict, raw: dict) -> dict:
    row = next((p for p in C["photos"] if p["id"] == raw.get("id")), None)
    if row is None:
        if not raw.get("path"):
            raise ConceptError("Choose a photo first.")
        if len(C["photos"]) >= MAX_PHOTOS:
            raise ConceptError("A model holds at most %d matched photos." % MAX_PHOTOS)
        from app.concept.store import new_id

        got = keep(str(raw["path"]))
        w, h = got["width"], got["height"]
        row = {"id": new_id(C, "PH"), "name": str(raw.get("name") or os.path.splitext(os.path.basename(str(raw["path"])))[0])[:60], **got,
               "x_lines": [[[w * 0.52, h * 0.64], [w * 0.84, h * 0.57]], [[w * 0.52, h * 0.33], [w * 0.84, h * 0.39]]],
               "y_lines": [[[w * 0.44, h * 0.64], [w * 0.18, h * 0.57]], [[w * 0.44, h * 0.33], [w * 0.18, h * 0.39]]],
               "origin": [w * 0.48, h * 0.7], "end": [w * 0.48, h * 0.27], "axis": "z", "length": float(raw.get("length") or 3000.0)}
        C["photos"].append(row)
    for k in ("x_lines", "y_lines"):
        if k in raw:
            row[k] = [[[float(v) for v in p[:2]] for p in s[:2]] for s in raw[k][:2]]
    for k in ("origin", "end"):
        if k in raw:
            row[k] = [float(v) for v in raw[k][:2]]
    if "length" in raw:
        row["length"] = float(raw["length"])
    if raw.get("axis") in ("x", "y", "z"):
        row["axis"] = raw["axis"]
    if raw.get("name"):
        row["name"] = str(raw["name"])[:60]
    row["camera"] = solve(row["width"], row["height"], row["x_lines"], row["y_lines"], row["origin"], row["end"], row["length"], row["axis"])
    return row
