import copy
import json
import math
import re
import struct
from collections import OrderedDict

import numpy as np

from app.render import appearances
from app.solid import blobs

MAX_PICTURE = 16 * 1024 * 1024
MAX_SIDE = 8192
MAX_MAPPED = 400
WHOLE = "*"
NAME = re.compile(r"^[0-9a-f]{24}\.(png|jpg|webp|uv)$")
MENTION = re.compile(r'"pic":(?:\["=",)?"([0-9a-f]{24}\.(?:png|jpg|webp|uv))"')
MEDIA = {"png": "image/png", "jpg": "image/jpeg", "webp": "image/webp", "uv": "application/octet-stream"}
UNIT_UV = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0]]
_maps: OrderedDict = OrderedDict()


class LookError(ValueError):
    pass


def sniff(data: bytes) -> tuple:
    """Kind and size of a picture, read from its own header."""
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) > 24:
        return "png", *struct.unpack(">II", data[16:24])
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP" and len(data) > 30:
        tag = data[12:16]
        if tag == b"VP8X":
            return "webp", 1 + int.from_bytes(data[24:27], "little"), 1 + int.from_bytes(data[27:30], "little")
        if tag == b"VP8L":
            bits = int.from_bytes(data[21:25], "little")
            return "webp", 1 + (bits & 0x3FFF), 1 + (bits >> 14 & 0x3FFF)
        if tag == b"VP8 ":
            w, h = struct.unpack("<HH", data[26:30])
            return "webp", w & 0x3FFF, h & 0x3FFF
    if data[:2] == b"\xff\xd8":
        at = 2
        while at + 9 < len(data):
            if data[at] != 0xFF:
                break
            mark = data[at + 1]
            if mark == 0xFF:
                at += 1
                continue
            if 0xC0 <= mark <= 0xCF and mark not in (0xC4, 0xC8, 0xCC):
                h, w = struct.unpack(">HH", data[at + 5:at + 9])
                return "jpg", w, h
            at += 2 + struct.unpack(">H", data[at + 2:at + 4])[0]
    raise LookError("A picture on a face is a PNG, JPEG or WebP file.")


def whole(ext: str, data: bytes) -> bool:
    if ext == "png":
        return b"IDAT" in data and b"IEND" in data[-64:]
    if ext == "webp":
        return int.from_bytes(data[4:8], "little") + 8 <= len(data)
    return b"\xff\xd9" in data[-1024:]


def put_picture(d, data: bytes, name: str = "") -> dict:
    if len(data) > MAX_PICTURE:
        raise LookError("A picture on a face is at most %d MB." % (MAX_PICTURE >> 20))
    ext, w, h = sniff(data)
    if not whole(ext, data):
        raise LookError("The picture file is cut off. Save or copy it again.")
    if not (0 < w <= MAX_SIDE and 0 < h <= MAX_SIDE):
        raise LookError("A picture on a face is at most %d pixels wide and high." % MAX_SIDE)
    pic = "%s.%s" % (blobs.digest(data), ext)
    d.blobs.setdefault(blobs.PICTURE_DIR + pic, data)
    return {"pic": pic, "px": [w, h], "name": clean_name(name)}


def put_uv(d, uv) -> str:
    data = np.asarray(uv, dtype="<f4").tobytes()
    pic = "%s.uv" % blobs.digest(data)
    d.blobs.setdefault(blobs.PICTURE_DIR + pic, data)
    return pic


def clean_name(name) -> str:
    return "".join(c for c in str(name or "") if c.isprintable())[:80]


def read(d, pic: str) -> bytes | None:
    return d.blobs.get(blobs.PICTURE_DIR + pic) if NAME.match(str(pic or "")) else None


def mentions(value) -> list:
    text = value if isinstance(value, str) else json.dumps(value, separators=(",", ":"))
    return list(dict.fromkeys(m.group(1) for m in MENTION.finditer(text))) if '"pic"' in text else []


def in_use(d) -> set:
    held = [e.skin for e in d.ents.values() if getattr(e, "skin", None)]
    from app.part import store

    if store.has_part(d):
        held += list((store.tree(d).get("looks") or {}).values())
    tbl = d.tables.get("components")
    if tbl is not None:
        held += [b.get("skin") for r in tbl.values() for b in ((r.get("cache") or {}).get("bodies") or []) if b.get("skin")]
    return set(mentions(held))


def compact(row: dict) -> dict:
    """What a document keeps of a material, so it looks the same on a computer whose library does not have it."""
    clean = appearances.clean_row(row)
    return {"name": clean["name"], **{k: clean[k] for k, v in appearances.DEFAULTS.items() if clean[k] != v}}


def material(name) -> dict:
    row = appearances.find(str(name or ""))
    if row is None:
        raise LookError("There is no material called %s." % name)
    return compact(row)


def full(row: dict | None) -> dict:
    base = dict(row) if row else {"name": appearances.DEFAULT_NAME, "base_color": "#ffffff", "roughness": 0.6}
    return {**appearances.DEFAULTS, "category": "other", "provenance": "", "sources": {}, **base}


def number(v, what: str, lo: float = -1.0e7) -> float:
    try:
        out = float(v)
    except (TypeError, ValueError):
        raise LookError("%s needs a number." % what)
    if not math.isfinite(out) or not lo <= out <= 1.0e7:
        raise LookError("%s is out of range." % what)
    return out


def pair(v, what: str, lo: float = -1.0e7) -> list:
    if not isinstance(v, (list, tuple)) or len(v) != 2:
        raise LookError("%s needs two numbers." % what)
    return [number(x, what, lo) for x in v]


def clean(look: dict) -> dict:
    out = {}
    if isinstance(look.get("material"), dict):
        out["material"] = compact(look["material"])
    p = look.get("picture")
    if isinstance(p, dict):
        if not NAME.match(str(p.get("pic") or "")) or str(p["pic"]).endswith(".uv"):
            raise LookError("That picture is not in the document.")
        q = {"pic": p["pic"], "px": [int(number(x, "The picture size", 1)) for x in p.get("px") or [1, 1]], "name": clean_name(p.get("name")),
             "size": pair(p.get("size"), "The picture size", 1e-6), "turn": number(p.get("turn") or 0.0, "The turn") % 360.0, "offset": pair(p.get("offset") or [0.0, 0.0], "The offset")}
        if isinstance(p.get("uv"), dict) and NAME.match(str(p["uv"].get("pic") or "")):
            q["uv"] = {"pic": p["uv"]["pic"], "of": str(p["uv"].get("of") or "")}
        out["picture"] = q
    if not out:
        raise LookError("Give a material or a picture.")
    return out


def frame_of(n) -> tuple:
    n = np.asarray(n, dtype=np.float64)
    if abs(n[2]) < 0.999:
        u = np.array([-n[1], n[0], 0.0])
        u /= np.linalg.norm(u)
    else:
        u = np.array([1.0, 0.0, 0.0])
    v = np.cross(n, u)
    return u, v / np.linalg.norm(v)


def fit(p, n) -> dict:
    """How a face is laid out flat: p and n are corners and normals of its triangles, (count, 3, 3)."""
    cross = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
    area = np.linalg.norm(cross, axis=1)
    pts, nor = p.reshape(-1, 3), n.reshape(-1, 3)
    mean = np.repeat(area, 3) @ nor
    size = float(np.linalg.norm(mean))
    if size > 1e-12 and (nor @ (mean / size)).min() > 0.9999:
        u, v = frame_of(mean / size)
        return {"k": "flat", "m": [*u.tolist(), -float((pts @ u).min()), *v.tolist(), -float((pts @ v).min())]}
    return _round(pts, nor, np.repeat(area, 3)) or {"k": "box", "b": [*pts.min(axis=0).tolist(), *pts.max(axis=0).tolist()]}


def _round(pts, nor, weight) -> dict | None:
    c = nor - nor.mean(axis=0)
    w, vec = np.linalg.eigh(c.T @ c / len(c))
    if w[0] > 1e-5 or w[1] < 1e-7:
        return None
    a = vec[:, 0]
    a = a * (-1.0 if a[np.abs(a) > 1e-6][-1] < 0 else 1.0)
    e1, e2 = frame_of(a)
    e1, e2 = (e1, e2) if np.cross(e1, e2) @ a > 0 else (e2, e1)
    step = max(1, len(pts) // 600)
    q, m = pts[::step], nor[::step]
    flat = np.stack([m @ e1, m @ e2], axis=1)
    long = np.linalg.norm(flat, axis=1)
    if long.min() < 1e-3:
        return None
    flat /= long[:, None]
    h = q @ a
    h = h - h.mean()
    at = np.stack([q @ e1, q @ e2], axis=1)
    rows = np.zeros((2 * len(q), 3))
    rows[0::2, 0], rows[1::2, 1] = 1.0, 1.0
    rows[:, 2] = flat.reshape(-1)
    got = np.append(np.linalg.lstsq(rows, at.reshape(-1), rcond=None)[0], 0.0)
    side = 1.0 if got[2] >= 0 else -1.0
    got[2] = abs(got[2])
    off = np.full(len(q), np.inf)
    for _turn in range(12):
        d = at - got[:2]
        far = np.maximum(np.linalg.norm(d, axis=1), 1e-12)
        off = far - got[2] - got[3] * h
        step = np.linalg.lstsq(np.stack([-d[:, 0] / far, -d[:, 1] / far, -np.ones(len(q)), -h], axis=1), -off, rcond=None)[0]
        got = got + step
        if np.abs(step).max() < 1e-9:
            break
    span = float(np.ptp(pts, axis=0).max())
    if not np.isfinite(got).all() or np.abs(off).max() > 5e-3 * span or not 1e-9 < got[2] < 1e3 * span:
        return None
    centre = got[0] * e1 + got[1] * e2
    out = pts - centre
    d = np.stack([out @ e1, out @ e2], axis=1)
    d /= np.maximum(np.linalg.norm(d, axis=1), 1e-12)[:, None]
    lean = (weight @ d) / max(float(weight.sum()), 1e-12)
    part = float(np.linalg.norm(lean)) > 0.05
    x = (lean[0] * e1 + lean[1] * e2) if part else (e1 if abs(a[2]) < 0.9 else np.array([0.0, -1.0, 0.0]) + a * a[1])
    x = x / np.linalg.norm(x)
    y = np.cross(a, x)
    rec = {"k": "round", "m": [*x.tolist(), -float(centre @ x), *y.tolist(), -float(centre @ y), *a.tolist(), 0.0], "r": side * float(got[2]), "s": math.sqrt(1.0 + float(got[3]) ** 2), "o": [0.0, 0.0]}
    st = lay(rec, pts.reshape(-1, 3, 3)).reshape(-1, 2)
    rec["o"] = [float(st[:, 0].min()), float(st[:, 1].min())]
    return rec


def lay(rec: dict, tri) -> np.ndarray:
    """Places on the flattened face, in document units, for corners of triangles."""
    if rec["k"] == "flat":
        m = np.asarray(rec["m"]).reshape(2, 4)
        return tri @ m[:, :3].T + m[:, 3]
    if rec["k"] == "round":
        m = np.asarray(rec["m"]).reshape(3, 4)
        q = tri @ m[:, :3].T + m[:, 3]
        t = np.arctan2(q[..., 1], q[..., 0])
        t = t - 2.0 * np.pi * np.round((t - t[:, :1]) / (2.0 * np.pi))
        return np.stack([t * rec["r"] - rec["o"][0], q[..., 2] * rec["s"] - rec["o"][1]], axis=-1)
    q = tri
    if rec.get("m"):
        m = np.asarray(rec["m"]).reshape(3, 4)
        q = tri @ m[:, :3].T + m[:, 3]
    lo, hi = np.asarray(rec["b"][:3]), np.asarray(rec["b"][3:])
    n = np.cross(q[:, 1] - q[:, 0], q[:, 2] - q[:, 0])
    k = np.abs(n).argmax(axis=1)
    up = n[np.arange(len(n)), k] >= 0
    x, y, z = q[..., 0], q[..., 1], q[..., 2]
    s = np.select([(k == 0) & up, k == 0, (k == 1) & up], [(y - lo[1]).T, (hi[1] - y).T, (hi[0] - x).T], (x - lo[0]).T).T
    t = np.select([k < 2, up], [(z - lo[2]).T, (y - lo[1]).T], (hi[1] - y).T).T
    return np.stack([s, t], axis=-1)


def affine(p: dict) -> list:
    c, s = math.cos(math.radians(p["turn"])), math.sin(math.radians(p["turn"]))
    (w, h), (x, y) = p["size"], p["offset"]
    return [[c / w, s / w, -(c * x + s * y) / w], [-s / h, c / h, (s * x - c * y) / h]]


def coords(rec: dict, tri) -> np.ndarray:
    m = np.asarray(rec["uv"])
    return lay(rec, tri) @ m[:, :2].T + m[:, 2]


def posed(rec: dict, inv) -> dict:
    """The same layout for a copy that stands somewhere else."""
    if inv is None:
        return rec
    m = np.asarray(rec["m"]).reshape(-1, 4) if rec.get("m") else np.eye(4)[:3]
    return {**rec, "m": [float(v) for v in (np.c_[m[:, :3] @ inv[:3, :3], m[:, :3] @ inv[:3, 3] + m[:, 3]]).reshape(-1)]}


def poses(d) -> dict:
    """Where each body of a component stands, as the way back into the component."""
    from app.part import components as CO
    from app.part import store

    held = store.tree(d).get("lanes") or {}
    out = dict(getattr(d, "way_back", None) or {})
    for path, _lane, rows in CO.leaves(CO.header(d), [p.rpartition(":")[2] for p in held]):
        if path in held and not CO.is_unit(rows):
            out[held[path]] = np.linalg.inv(CO.square(rows))
    return out


def solid_mesh(d, e) -> dict:
    from app.solid import scene, work

    m = scene.parse(work.mesh_for(d, e, 1.0))
    s = work.mm(d)
    return {"pos": m["pos"].astype(np.float64) / s + np.asarray(e.offset, dtype=np.float64), "nor": m["nor"].astype(np.float64), "idx": m["idx"].reshape(-1, 3).astype(np.int64), "face": m["tri_face"].astype(np.int64)}


def face_map(d, e, pid: int, inv=None, hold=None) -> dict | None:
    if pid not in e.face_ids:
        return None
    at = e.face_ids.index(pid)
    key = (e.blob, tuple(e.offset), at, None if inv is None else inv.tobytes(), d.header.get("INSUNITS"))
    got = _maps.get(key)
    if got is None:
        hold = hold if hold is not None else {}
        if "m" not in hold:
            hold["m"] = solid_mesh(d, e)
        m = hold["m"]
        tri = m["idx"][m["face"] == at]
        if not len(tri):
            return None
        p, n = m["pos"][tri], m["nor"][tri]
        if inv is not None:
            p, n = p @ inv[:3, :3].T + inv[:3, 3], n @ inv[:3, :3].T
        got = _maps[key] = posed(fit(p, n), inv)
        while len(_maps) > 4000:
            _maps.popitem(last=False)
    return got


def box_map(d, e, inv=None) -> dict:
    from app.solid import work

    s = work.mm(d)
    b = np.asarray((e.summary or {}).get("bbox") or [0.0] * 6, dtype=np.float64) / s
    c = np.array([[b[i], b[j], b[k]] for i in (0, 3) for j in (1, 4) for k in (2, 5)]) + np.asarray(e.offset, dtype=np.float64)
    if inv is not None:
        c = c @ inv[:3, :3].T + inv[:3, 3]
    return posed({"k": "box", "b": [*c.min(axis=0).tolist(), *c.max(axis=0).tolist()]}, inv)


def reach(d, e, faces, inv=None) -> tuple:
    """Width and height of what a picture is laid on."""
    if e.kind == "solidbody" and faces:
        hold: dict = {}
        rec = face_map(d, e, int(faces[0]), inv, hold)
        if rec is not None:
            m = hold.get("m") or solid_mesh(d, e)
            st = lay(rec, m["pos"][m["idx"][m["face"] == e.face_ids.index(int(faces[0]))]]).reshape(-1, 2)
            return tuple(np.ptp(st, axis=0).tolist())
    b = box_map(d, e)["b"]
    side = sorted((b[3 + k] - b[k] for k in range(3)), reverse=True)
    return side[0], side[1]


def rows(d, e, inv=None) -> list:
    """One entry for each run of faces that looks alike: what to draw on it and how a picture lies on it."""
    from app.solid.work import SolidError

    paint, skin = getattr(e, "paint", None) or {}, getattr(e, "skin", None) or {}
    if not paint and not skin:
        return []
    out = []
    hold: dict = {}

    def entry(faces, look, rec):
        p = look.get("picture")
        row = {"faces": faces, "material": full(look.get("material")), "picture": p["pic"] if p else ""}
        if p:
            row["set"] = {k: p[k] for k in ("size", "turn", "offset", "px", "name")}
        if p and rec is not None:
            row["map"] = {**rec, "uv": affine(p) if rec["k"] != "uv" else UNIT_UV}
        elif p:
            row["picture"] = ""
        out.append(row)

    if e.kind != "solidbody":
        for look in skin.get("runs") or ([skin[WHOLE]] if WHOLE in skin else []):
            p = look.get("picture") or {}
            uv = p.get("uv")
            rec = {"k": "uv", "pic": uv["pic"]} if uv and uv["of"] == e.blob else box_map(d, e)
            entry([], look, rec)
            if look.get("run"):
                out[-1]["run"] = look["run"]
        return out if (skin.get("of") or e.blob) == e.blob else []
    alike: dict = {}
    for pid, c in paint.items():
        if int(pid) in e.face_ids:
            alike.setdefault(tuple(c), []).append(int(pid))
    for c, faces in alike.items():
        out.append({"faces": faces, "material": {**full({"name": "Colour", "base_color": "#%02x%02x%02x" % tuple(round(max(0.0, min(1.0, float(v))) * 255) for v in c)}), "roughness": 0.52}, "picture": "", "rgb": list(c)})
    own = {int(k): v for k, v in skin.items() if k.isdigit() and int(k) in e.face_ids}
    rest = [f for f in e.face_ids if f not in own and str(f) not in paint] if WHOLE in skin else []
    same: dict = {}
    for f in (*own, *rest):
        look = own.get(f) or skin[WHOLE]
        if not look.get("picture"):
            same.setdefault(json.dumps(look, sort_keys=True), (look, []))[1].append(f)
            continue
        if f in rest and len(rest) > MAX_MAPPED:
            continue
        try:
            entry([f], look, face_map(d, e, f, inv, hold))
        except SolidError:
            entry([f], look, None)
    for look, faces in same.values():
        entry(faces, look, None)
    if len(rest) > MAX_MAPPED and skin[WHOLE].get("picture"):
        entry(rest, skin[WHOLE], box_map(d, e, inv))
    return out


def dressed(d) -> dict:
    """Every body with faces that look different, for the 3D view and for renders."""
    have = [e for e in d.ents.values() if e.kind in ("solidbody", "meshbody") and (getattr(e, "paint", None) or getattr(e, "skin", None))]
    if not have:
        return {}
    back = poses(d) if any(e.kind == "solidbody" and e.skin for e in have) else {}
    return {e.handle: r for e in have if (r := rows(d, e, back.get(e.handle)))}


def face_colours(e) -> list:
    """The plain colour of every face of a solid that has one of its own, by the number of the face: its paint, or the base
    colour of its material. A face with a picture has none."""
    paint, skin = getattr(e, "paint", None) or {}, getattr(e, "skin", None) or {}
    out = []
    for i, pid in enumerate(e.face_ids):
        k = str(pid)
        look = skin.get(k) or (None if k in paint else skin.get(WHOLE))
        if look and not look.get("picture") and look.get("material"):
            c = full(look["material"])["base_color"]
            out.append([i, *(int(c[n:n + 2], 16) / 255.0 for n in (1, 3, 5))])
        elif not look and k in paint:
            out.append([i, *(float(v) for v in paint[k][:3])])
    return out


def loss(ents, name: str, keeps=()) -> str:
    """A sentence on what of the looks of faces a file of this kind does not hold; empty when nothing is lost."""
    kinds, n = set(), 0
    for e in ents:
        skin = getattr(e, "skin", None) or {}
        worn = [v for v in skin.values() if isinstance(v, dict)] + list(skin.get("runs") or [])
        had = ({"colours"} if getattr(e, "paint", None) else set()) | ({"materials"} if any(v.get("material") for v in worn) else set()) | ({"pictures"} if any(v.get("picture") for v in worn) else set())
        had -= set(keeps)
        kinds |= had
        n += bool(had)
    if not kinds:
        return ""
    said = [k for k in ("colours", "materials", "pictures") if k in kinds]
    said = said[0] if len(said) == 1 else "%s and %s" % (", ".join(said[:-1]), said[-1])
    return "%s holds no %s of single faces; those of %d %s not in the file." % (name, said.replace(" and ", " or "), n, "body are" if n == 1 else "bodies are")


def rescale(e, k: float) -> None:
    if abs(k - 1.0) < 1e-12:
        return
    for look in [*(e.skin.get("runs") or []), *(v for v in e.skin.values() if isinstance(v, dict))]:
        if look.get("picture"):
            look["picture"]["size"] = [v * k for v in look["picture"]["size"]]
            look["picture"]["offset"] = [v * k for v in look["picture"]["offset"]]


def passed(old: tuple, had: list, faces: list, lineage: dict) -> tuple:
    """Colours and looks for one piece of a body that was cut: a face without its own takes those of the face it came from."""
    from_ = {str(f): str(f) if f in had else str(lineage.get(str(f))) for f in faces}
    return tuple({**({WHOLE: copy.deepcopy(o[WHOLE])} if WHOLE in o else {}), **{f: copy.deepcopy(o[p]) for f, p in from_.items() if p in o}} for o in old)


def moved_in(d, src, c) -> dict:
    """A body from another document gets face numbers of its own here; its looks go along. Returns old number to new."""
    from app.solid import ids

    faces, edges = list(src.face_ids), list(src.edge_ids)
    c.face_ids, c.edge_ids = ids.fresh(d, len(faces), len(edges))
    c.lineage = {}
    carry(src, c)
    return {**{("face", a): b for a, b in zip(faces, c.face_ids)}, **{("edge", a): b for a, b in zip(edges, c.edge_ids)}}


def carry(src, dst) -> None:
    """The looks of a body for a copy of it whose faces stand in the same order under new numbers."""
    if src.kind != "solidbody":
        dst.skin = copy.deepcopy(src.skin)
        return
    new = dict(zip(map(str, src.face_ids), map(str, dst.face_ids)))
    dst.paint = {new[k]: list(v) for k, v in (src.paint or {}).items() if k in new}
    dst.skin = {new.get(k, k): copy.deepcopy(v) for k, v in (src.skin or {}).items() if k in new or k == WHOLE}
