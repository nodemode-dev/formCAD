import csv
import json
import math
import os
import re
from functools import lru_cache
from pathlib import Path

import numpy as np

from app.building import model as M
from app.building import steelhold, steelsections
from app.core import textfile

DENSITY = 7850.0
STOCK = 12000.0
LAP_D = 40.0
_I = {
    "IPE": [(100, 55, 4.1, 5.7, 7), (120, 64, 4.4, 6.3, 7), (140, 73, 4.7, 6.9, 7), (160, 82, 5.0, 7.4, 9), (180, 91, 5.3, 8.0, 9), (200, 100, 5.6, 8.5, 12), (220, 110, 5.9, 9.2, 12),
            (240, 120, 6.2, 9.8, 15), (270, 135, 6.6, 10.2, 15), (300, 150, 7.1, 10.7, 15), (330, 160, 7.5, 11.5, 18), (360, 170, 8.0, 12.7, 18), (400, 180, 8.6, 13.5, 21),
            (450, 190, 9.4, 14.6, 21), (500, 200, 10.2, 16.0, 21), (550, 210, 11.1, 17.2, 24), (600, 220, 12.0, 19.0, 24)],
    "HEA": [(100, 96, 5.0, 8.0, 12, 100), (120, 114, 5.0, 8.0, 12, 120), (140, 133, 5.5, 8.5, 12, 140), (160, 152, 6.0, 9.0, 15, 160), (180, 171, 6.0, 9.5, 15, 180), (200, 190, 6.5, 10.0, 18, 200),
            (220, 210, 7.0, 11.0, 18, 220), (240, 230, 7.5, 12.0, 21, 240), (260, 250, 7.5, 12.5, 24, 260), (280, 270, 8.0, 13.0, 24, 280), (300, 290, 8.5, 14.0, 27, 300)],
    "HEB": [(100, 100, 6.0, 10.0, 12, 100), (120, 120, 6.5, 11.0, 12, 120), (140, 140, 7.0, 12.0, 12, 140), (160, 160, 8.0, 13.0, 15, 160), (180, 180, 8.5, 14.0, 15, 180), (200, 200, 9.0, 15.0, 18, 200),
            (220, 220, 9.5, 16.0, 18, 220), (240, 240, 10.0, 17.0, 21, 240), (260, 260, 10.0, 17.5, 24, 260), (280, 280, 10.5, 18.0, 24, 280), (300, 300, 11.0, 19.0, 27, 300)],
}


_UPN = [(80, 45, 6.0, 8.0), (100, 50, 6.0, 8.5), (120, 55, 7.0, 9.0), (140, 60, 7.0, 10.0), (160, 65, 7.5, 10.5), (180, 70, 8.0, 11.0), (200, 75, 8.5, 11.5),
        (220, 80, 9.0, 12.5), (240, 85, 9.5, 13.0), (260, 90, 10.0, 14.0), (300, 100, 10.0, 16.0)]
_ANGLES = [(50, 5, 7), (60, 6, 8), (70, 7, 9), (80, 8, 10), (90, 9, 11), (100, 10, 12), (120, 12, 13), (150, 15, 16)]
ROUNDS = ("r", "r2", "ro", "ri", "slope", "mean", "td")


class SteelError(ValueError):
    pass


def _user_path() -> str:
    from app.core import config

    return os.path.join(str(config.data_dir()), "profiles.json")


@lru_cache(maxsize=1)
def _builtin() -> dict:
    out = {}
    for fam, rows in _I.items():
        for r in rows:
            if fam == "IPE":
                size, b, tw, tf, rr = r
                h = size
            else:
                size, h, tw, tf, rr, b = r
            out["%s%d" % (fam, size)] = {"kind": "i", "d": float(h), "w": float(b), "tw": float(tw), "tf": float(tf), "r": float(rr), "code": "I"}
    for a, t in ((80, 4), (100, 5), (120, 6), (150, 8), (200, 10)):
        out["SHS%dX%d" % (a, t)] = {"kind": "rect", "d": float(a), "w": float(a), "t": float(t), "ro": 1.5 * t, "ri": float(t), "code": "M"}
    for dia, t in ((114.3, 5.0), (168.3, 6.3), (219.1, 8.0)):
        out["CHS%gX%g" % (dia, t)] = {"kind": "circle", "w": dia, "d": dia, "t": t, "code": "RO"}
    for size, b, tw, tf in _UPN:
        out["UPN%d" % size] = {"kind": "channel", "d": float(size), "w": float(b), "tw": tw, "tf": tf, "r": tf, "r2": tf / 2.0, "slope": 0.08, "code": "U"}
    for a, t, rr in _ANGLES:
        out["L%dX%d" % (a, t)] = {"kind": "angle", "d": float(a), "w": float(a), "t": float(t), "r": float(rr), "r2": rr / 2.0, "code": "L"}
    old = set(out)
    for k, v in steelsections.sections().items():
        if k not in out:
            out[k] = v
    for k, v in out.items():
        v["area"] = area(v)
        v["mass"] = v.pop("listed", None) or round(v["area"] * 1e-6 * DENSITY, 2)
        v["late"] = k not in old
    return out


def catalogue() -> dict:
    out = {k: dict(v) for k, v in _builtin().items()}
    built = set(out)
    try:
        with open(_user_path(), encoding="utf-8") as fh:
            extra = json.load(fh)
        for k, v in (extra or {}).items():
            if isinstance(v, dict) and v.get("kind") in M.PROFILES:
                out[str(k)[:60]] = {**v, "code": str(v.get("code") or ("I" if v["kind"] == "i" else "M"))[:2]}
    except (OSError, ValueError, AttributeError):
        pass
    from app.sizes import store

    for k, v in store.steel_profiles().items():
        if k not in out or out[k].get("late"):
            out[k] = v
    for k, v in out.items():
        v.pop("late", None)
        if k not in built or "mass" not in v or v.get("own"):
            v["area"] = area(v)
            v["mass"] = round(v["area"] * 1e-6 * DENSITY, 2)
    return out


def record(name) -> dict:
    """What the catalogue holds of one profile; the user's own sizes are read only for a name that is not built in."""
    k = str(name or "").upper()
    hit = _builtin().get(k)
    if hit is not None and not hit["late"]:
        return hit
    held = steelhold.shared()
    if held is None:
        return catalogue().get(k) or {}
    if "catalogue" not in held:
        held["catalogue"] = catalogue()
    return held["catalogue"].get(k) or {}


@lru_cache(maxsize=512)
def _named(kind: str, sizes: tuple) -> str:
    keys = ("d", "w") + (("tw", "tf") if kind in ("i", "channel", "tee") else ("t",))
    near = [(sum(abs(v[k] - s) for k, s in zip(keys, sizes)), v["late"], name) for name, v in _builtin().items() if v["kind"] == kind and all(abs(v[k] - s) <= 0.3 for k, s in zip(keys, sizes))]
    return min(near)[2] if near else ""


def known_as(p: dict) -> str:
    """The section of the tables that has these sizes, for members of other programs that come without a name."""
    kind = p.get("kind")
    if kind in ("i", "channel", "tee"):
        return _named(kind, (p["d"], p["w"], p["tw"], p["tf"]))
    return _named(kind, (p["d"], p["w"], p["t"])) if p.get("t") else ""


def full(p: dict) -> dict:
    rec = record(p.get("name"))
    return {**{k: rec[k] for k in ROUNDS if k in rec}, **p}


def girth(p: dict) -> float:
    """The outline of the section that is painted, in mm; the inside of a hollow section is not."""
    r, curve = p.get("r", 0.0), 8.0 - 2.0 * math.pi
    if p["kind"] == "i":
        return 4.0 * p["w"] + 2.0 * p["d"] - 2.0 * p["tw"] - curve * r
    if p["kind"] == "channel":
        return 4.0 * p["w"] + 2.0 * p["d"] - 2.0 * p["tw"] - curve / 2.0 * (r + p.get("r2", 0.0))
    if p["kind"] == "circle":
        return math.pi * p["w"]
    if p["kind"] == "angle":
        return 2.0 * (p["w"] + p["d"]) - curve / 4.0 * (r + 2.0 * p.get("r2", 0.0))
    return 2.0 * (p["w"] + p["d"]) - curve * p.get("ro", 0.0)


def area(p: dict) -> float:
    if p["kind"] == "i":
        return 2.0 * p["w"] * p["tf"] + (p["d"] - 2.0 * p["tf"]) * p["tw"] + (4.0 - math.pi) * p.get("r", 0.0) ** 2
    if p["kind"] == "channel":
        k = p.get("slope", 0.0)
        a = math.pi / 2.0 + math.atan(k)
        corner = 1.0 / math.tan(a / 2.0) - (math.pi - a) / 2.0
        return p["d"] * p["tw"] + 2.0 * (p["w"] - p["tw"]) * (p["tf"] - (0.0 if p.get("mean") else k * p["tw"] / 2.0)) + 2.0 * corner * (p.get("r", 0.0) ** 2 - p.get("r2", 0.0) ** 2)
    if p["kind"] == "tee":
        return p["w"] * p["tf"] + (p["d"] - p["tf"]) * p["tw"] + (2.0 - math.pi / 2.0) * p.get("r", 0.0) ** 2
    if p["kind"] == "angle":
        return p["t"] * (p["w"] + p["d"] - p["t"]) + (1.0 - math.pi / 4.0) * (p.get("r", 0.0) ** 2 - 2.0 * p.get("r2", 0.0) ** 2)
    if p["kind"] == "circle":
        t = p.get("t")
        return math.pi * (p["w"] ** 2 - (p["w"] - 2 * t) ** 2) / 4.0 if t else math.pi * p["w"] ** 2 / 4.0
    t = p.get("t")
    return p["w"] * p["d"] - (p["w"] - 2 * t) * (p["d"] - 2 * t) - (4.0 - math.pi) * (p.get("ro", 0.0) ** 2 - p.get("ri", 0.0) ** 2) if t else p["w"] * p["d"]


def profile(name: str) -> dict:
    cat = catalogue()
    p = cat.get(str(name or "").upper().replace(" ", ""))
    if p is None:
        raise SteelError("No profile %s in the catalogue." % name)
    out = {"kind": p["kind"], "w": p["w"], "d": p["d"], "tw": p.get("tw", 8.0), "tf": p.get("tf", 12.0), "name": str(name).upper().replace(" ", "")}
    if p.get("t"):
        out["t"] = p["t"]
    return out


def axis(h: dict, e: dict) -> tuple:
    if e["kind"] == "column":
        z0 = M.base_z(h, e)
        z1 = M.top_z(h, e, e["height"])
        return np.array([e["at"][0], e["at"][1], z0], float), np.array([e["at"][0], e["at"][1], z1], float)
    zb = M.base_z(h, e)
    d = e["profile"]["d"]
    a = np.array([e["start"][0], e["start"][1], zb + e["z"] - d / 2.0], float)
    b = np.array([e["end"][0], e["end"][1], zb + e.get("z2", e["z"]) - d / 2.0], float)
    return a, b


def frame(h: dict, e: dict) -> tuple:
    a, b = axis(h, e)
    t = (b - a) / (np.linalg.norm(b - a) or 1.0)
    if e["kind"] == "column":
        r = math.radians(e.get("rotation", 0.0))
        side = np.array([math.cos(r), math.sin(r), 0.0])
        up = np.array([-math.sin(r), math.cos(r), 0.0])
        return a, t, side, up
    side = np.cross([0.0, 0.0, 1.0], t)
    if np.linalg.norm(side) < 1e-9:
        side = np.array([1.0, 0.0, 0.0])
    side /= np.linalg.norm(side)
    up = np.cross(t, side)
    return a, t, side, up


def framing(h: dict, e: dict) -> bool:
    return M.visible(h, e) and not (e.get("fab") or {}).get("assembly")


def joints(h: dict, tol: float = 60.0) -> list:
    cols = [e for e in h["elements"].values() if e["kind"] == "column" and framing(h, e)]
    beams = [e for e in h["elements"].values() if e["kind"] == "beam" and framing(h, e)]
    out = []
    if not cols:
        return out
    feet = [axis(h, c) for c in cols]
    at = np.array([(a[0], a[1], a[2], b[2], c["profile"]["d"] / 2.0) for c, (a, b) in zip(cols, feet)])
    for bm in beams:
        a, b = axis(h, bm)
        deep = bm["profile"]["d"] + tol
        for end, p in (("start", a), ("end", b)):
            near = (np.hypot(p[0] - at[:, 0], p[1] - at[:, 1]) <= at[:, 4] + deep) & (at[:, 2] - tol <= p[2]) & (p[2] <= at[:, 3] + deep)
            for i in _one_of_stack(at, np.nonzero(near)[0], p, (b if end == "start" else a)[2] > p[2] + bm["profile"]["d"], tol):
                out.append({"column": cols[i]["id"], "beam": bm["id"], "end": end, "at": p.tolist()})
    return out


def _one_of_stack(at, rows, p, rises: bool, tol: float) -> list:
    """Of two columns that stand on each other a beam goes to one: the one it lies beside, and at the joint itself the upper one when it rises from there."""
    def rank(i, k) -> tuple:
        return max(at[i, 2] - p[2], p[2] - at[i, 3], 0.0), (at[i, 2] < at[k, 2]) == rises

    stacked = lambda i, k: k != i and np.hypot(*(at[k, :2] - at[i, :2])) <= tol
    return [i for i in rows if all(rank(i, k) < rank(k, i) for k in rows if stacked(i, k))]


def norm_connection(h: dict, raw: dict, e: dict) -> dict:
    from app.building import detailing

    return detailing.norm(h, raw, e)


def _nearest_end(h: dict, beam: str, col: str) -> str:
    bm, c = h["elements"][beam], h["elements"][col]
    a, b = axis(h, bm)
    ca, _ = axis(h, c)
    return "start" if math.hypot(a[0] - ca[0], a[1] - ca[1]) <= math.hypot(b[0] - ca[0], b[1] - ca[1]) else "end"


def holes(h: dict) -> dict:
    from app.building import detailing

    return detailing.holes(h)


def connection_solid(h: dict, cn: dict):
    from app.building import detailing

    return detailing.solid(h, cn)


def hole_cutters(h: dict, e: dict, hl: list):
    import manifold3d as mf

    cut = None
    for hole in hl:
        nrm = np.asarray(hole["normal"], float)
        z = nrm / (np.linalg.norm(nrm) or 1.0)
        x = np.cross([0.0, 0.0, 1.0], z)
        if np.linalg.norm(x) < 1e-9:
            x = np.array([1.0, 0.0, 0.0])
        x /= np.linalg.norm(x)
        y = np.cross(z, x)
        m = np.eye(4)
        m[0:3, 0], m[0:3, 1], m[0:3, 2], m[0:3, 3] = x, y, z, np.asarray(hole["at"], float) - z * 2.0
        c = mf.Manifold.cylinder(hole["depth"] + 4.0, hole["d"] / 2.0, hole["d"] / 2.0, 24, False)
        if hole.get("slot") and hole.get("slot_dir"):
            way = np.asarray(hole["slot_dir"], float)
            u, v = float(np.dot(way, x)) * hole["slot"] / 2.0, float(np.dot(way, y)) * hole["slot"] / 2.0
            c = mf.Manifold.hull(c.translate([u, v, 0.0]) + c.translate([-u, -v, 0.0]))
        c = c.transform(m[0:3, :])
        cut = c if cut is None else cut + c
    return cut


def apply_rule(h: dict, template: dict, only_kind: str = "") -> list:
    made = []
    have = {(tuple(c["members"]), c.get("end", "")) for c in h["elements"].values() if c["kind"] == "connection"}
    for j in joints(h):
        if (( j["column"], j["beam"]), j["end"]) in have:
            continue
        c, b = h["elements"][j["column"]], h["elements"][j["beam"]]
        rule = template.get("when") or {}
        if rule.get("column_profile") and not c["profile"].get("name", "").startswith(str(rule["column_profile"])):
            continue
        if rule.get("beam_profile") and not b["profile"].get("name", "").startswith(str(rule["beam_profile"])):
            continue
        raw = {"kind": "connection", "type": template.get("type", "endplate"), "members": [j["column"], j["beam"]], "end": j["end"], "bolts": template.get("bolts") or {}, "plate": template.get("plate") or {}, "weld": template.get("weld", 6)}
        made.append(M.add(h, raw))
    return made


def local_hole(h: dict, e: dict, hole: dict) -> tuple:
    a, t, side, up = frame(h, e)
    rel = np.asarray(hole["at"], float) - a
    x = float(np.dot(rel, t))
    n = np.asarray(hole["normal"], float)
    p = e["profile"]
    if abs(float(np.dot(n, up))) >= abs(float(np.dot(n, side))):
        face = "o" if float(np.dot(n, up)) < 0 else "u"
        y = float(np.dot(rel, side)) + p["w"] / 2.0
    else:
        face = "v" if float(np.dot(n, side)) < 0 else "h"
        y = float(np.dot(rel, up)) + p["d"] / 2.0
    return x, y, face


def norm_rebar(h: dict, raw: dict, e: dict) -> dict:
    from app.building import rebarfollow

    bars = rebarfollow.refresh(h, raw).get("bars") or []
    if not isinstance(bars, list) or not bars or len(bars) > 5000:
        raise M.BuildingError("A rebar set holds 1 to 5000 bars, each a list of points [x, y, z].")
    clean = []
    for bar in bars:
        if not isinstance(bar, list) or len(bar) < 2 or len(bar) > 4000:
            raise M.BuildingError("A bar is 2 to 4000 points.")
        clean.append([[M.num(c, "bar point") for c in p[:3]] for p in bar])
    e["bars"] = clean
    e["diameter"] = M.num(raw.get("diameter", 12), "bar diameter", 4, 60)
    e["host"] = str(raw.get("host") or "")
    from app.building import rebar

    e["covers"] = rebar.covers(raw.get("covers") or raw.get("cover"), 30.0)
    e["cover"] = min(e["covers"].values())
    e["mark"] = str(raw.get("mark") or "")[:20]
    e["role"] = str(raw.get("role") or "") if raw.get("role") in ("MAIN", "LIGATURE", "SHEAR", "PUNCHING", "EDGE", "RING") else ""
    e["grade"] = str(raw.get("grade") or "B500B")[:20]
    marks = raw.get("bar_marks")
    e["bar_marks"] = [str(m)[:12] for m in marks] if isinstance(marks, list) and len(marks) == len(clean) else []
    if raw.get("fab"):
        e["fab"] = raw["fab"]
    e["material"] = "Reinforcing steel"
    return e


def _turns(pts: list) -> list:
    out = []
    for i in range(1, len(pts) - 1):
        a, b = pts[i] - pts[i - 1], pts[i + 1] - pts[i]
        c = float(np.dot(a, b) / ((np.linalg.norm(a) * np.linalg.norm(b)) or 1.0))
        out.append(math.degrees(math.acos(max(-1.0, min(1.0, c)))))
    return out


def _hook_ends(pts: list, turns: list) -> tuple:
    segs = [float(np.linalg.norm(b - a)) for a, b in zip(pts, pts[1:])]
    big = max(segs)
    first = len(pts) >= 3 and turns[0] > 100.0 and segs[0] <= 0.35 * big
    last = len(pts) >= 3 and turns[-1] > 100.0 and segs[-1] <= 0.35 * big and len(pts) - (2 if first else 1) >= 2
    return first, last


def shape_class(bar: list) -> str:
    pts = [np.asarray(p, float) for p in bar]
    if len(pts) == 2:
        return "straight"
    closed = len(pts) >= 5 and np.linalg.norm(pts[0] - pts[-1]) < 1.0
    turns = _turns(pts)
    if len(pts) >= 10 and all(2.0 < t < 60.0 for t in turns):
        c = np.mean(pts, axis=0)
        _, sv, _ = np.linalg.svd(np.asarray(pts) - c)
        if sv[2] > 0.05 * sv[0]:
            return "spiral"
    if len(pts) == 7 and np.linalg.norm(pts[1] - pts[5]) < 0.25 * min(float(np.linalg.norm(pts[k + 1] - pts[k])) for k in range(1, 4)) and all(abs(t - 90.0) < 3.0 for t in turns[1:4]) and all(abs(t - 135.0) < 12.0 for t in (turns[0], turns[4])):
        return "link_hooked"
    if len(pts) == 7 and np.linalg.norm(pts[1] - pts[5]) < 0.25 * min(float(np.linalg.norm(pts[k + 1] - pts[k])) for k in range(1, 4)) and all(abs(t - 90.0) < 3.0 for t in turns):
        return "link_right_angles"
    first, last = _hook_ends(pts, turns)
    if (first or last) and not closed:
        return "hooked_both_ends" if first and last else "hooked_one_end"
    if len(pts) == 4 and all(5.0 < t < 80.0 for t in turns) and abs(turns[0] - turns[1]) < 3.0:
        d0, d2 = pts[1] - pts[0], pts[3] - pts[2]
        if float(np.dot(d0, d2) / ((np.linalg.norm(d0) * np.linalg.norm(d2)) or 1.0)) > 0.999:
            return "crank"
    right = all(abs(t - 90.0) < 3.0 for t in turns)
    if closed and right and len(pts) == 5:
        return "closed_rectangle"
    if right and len(turns) == 1:
        return "one_right_angle"
    if right and len(turns) == 2:
        return "two_right_angles"
    if len(turns) == 1 and 5.0 < turns[0] < 87.0:
        return "one_open_angle"
    return "other"


SHAPE_CLASSES = ("straight", "one_right_angle", "one_open_angle","two_right_angles_same_side", "two_right_angles_opposite", "two_right_angles", "closed_rectangle", "link_hooked", "link_right_angles", "hooked_one_end",
                 "hooked_both_ends", "crank", "spiral", "other")
DEFAULT_TABLE = "formcad"


def shape_keys(bar: list) -> list:
    cls = shape_class(bar)
    if cls in ("link_hooked", "link_right_angles"):
        return [cls, "closed_rectangle"]
    if cls in ("hooked_one_end", "hooked_both_ends"):
        pts = [np.asarray(q, float) for q in bar]
        first, last = _hook_ends(pts, _turns(pts))
        core = bar[1 if first else 0: len(bar) - 1 if last else len(bar)]
        return [cls] + [k for k in shape_keys(core) if k != "other"] + ["other"]
    if cls != "two_right_angles":
        return [cls]
    p = [np.asarray(q, float) for q in bar]
    s = [p[i + 1] - p[i] for i in range(3)]
    same = float(np.dot(np.cross(s[0], s[1]), np.cross(s[1], s[2]))) > 0
    return ["two_right_angles_same_side" if same else "two_right_angles_opposite", cls]


def _builtin_dir() -> Path:
    return Path(__file__).resolve().parent.parent / "data" / "rebar"


def user_table_dir() -> Path:
    from app.core import config

    d = Path(str(config.data_dir())) / "rebar"
    d.mkdir(parents=True, exist_ok=True)
    return d


def shape_tables() -> dict:
    out = {}
    for src, folder in (("imported", user_table_dir()), ("builtin", _builtin_dir())):
        for f in sorted(folder.glob("*.json")):
            try:
                t = json.loads(f.read_text(encoding="utf-8"))
                out[str(t["id"])] = {**t, "source": src}
            except (OSError, ValueError, KeyError, TypeError):
                continue
    return out


def table_for(h: dict, table: str = "", tables: dict | None = None) -> dict:
    tables = tables if tables is not None else shape_tables()
    want = table or str(h.get("project", {}).get("shape_codes") or DEFAULT_TABLE)
    return tables.get(want) or tables[DEFAULT_TABLE]


def shape_code(bar: list, table: str = DEFAULT_TABLE, t: dict | None = None) -> str:
    t = t or table_for({}, table)
    keys = shape_keys(bar)
    for k in keys[:1] if t.get("strict") else keys:
        if k in t["classes"]:
            return str(t["classes"][k])
    if "other" in t["classes"]:
        return str(t["classes"]["other"])
    return shape_code(bar, t=table_for({}, DEFAULT_TABLE)) if t["id"] != DEFAULT_TABLE else ""


def import_shape_table(path: str) -> dict:
    p = Path(path).expanduser()
    if not p.is_file():
        raise SteelError("No file at %s." % path)
    name = p.stem
    classes: dict = {}
    if p.suffix.lower() == ".json":
        try:
            raw = json.loads(p.read_text(encoding="utf-8-sig"))
        except ValueError as err:
            raise SteelError("That JSON file could not be read: %s" % err)
        if not isinstance(raw, dict) or not isinstance(raw.get("classes"), dict):
            raise SteelError("A shape code JSON file needs a \"classes\" object mapping shape classes to codes.")
        classes = raw["classes"]
        name = str(raw.get("name") or name)
    elif p.suffix.lower() == ".csv":
        with p.open(encoding=textfile.encoding_of(str(p)), newline="") as fh:
            rows = [r for r in csv.reader(fh) if r and any(c.strip() for c in r)]
        if rows and [c.strip().lower() for c in rows[0][:2]] == ["class", "code"]:
            rows = rows[1:]
        classes = {r[0].strip(): r[1].strip() for r in rows if len(r) >= 2}
    else:
        raise SteelError("A shape code table is a .json or .csv file.")
    clean = {k: str(v).strip()[:12] for k, v in classes.items() if k in SHAPE_CLASSES and str(v).strip()}
    if not clean:
        raise SteelError("No known shape classes in that file. Known classes: %s." % ", ".join(SHAPE_CLASSES))
    tid = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40] or "imported"
    if (_builtin_dir() / (tid + ".json")).exists() or tid == DEFAULT_TABLE:
        tid += "-imported"
    t = {"id": tid, "name": name[:80], "status": "imported", "note": "Imported from %s." % p.name, "classes": clean,
         "unmapped": [k for k in SHAPE_CLASSES if k not in clean and k != "two_right_angles"]}
    (user_table_dir() / (tid + ".json")).write_text(json.dumps(t, indent=1), encoding="utf-8")
    return t


def remove_shape_table(tid: str) -> None:
    f = user_table_dir() / (re.sub(r"[^a-z0-9-]+", "", tid) + ".json")
    if not f.is_file():
        raise SteelError("Only an imported shape code table can be removed.")
    f.unlink()


def bar_length(bar: list) -> float:
    return float(sum(np.linalg.norm(np.asarray(b, float) - np.asarray(a, float)) for a, b in zip(bar, bar[1:])))


def _by_size(rows: list) -> list:
    out: dict = {}
    for r in rows:
        g = out.setdefault(r["size"], {"size": r["size"], "number": 0, "total_m": 0.0, "mass_kg": 0.0})
        g["number"] += r["number"]
        g["total_m"] += r["total_m"]
        g["mass_kg"] += r["mass_kg"]
    return [{**g, "total_m": round(g["total_m"], 3), "mass_kg": round(g["mass_kg"], 2)} for _k, g in sorted(out.items())]


def bending_schedule(h: dict, table: str = "", host: str = "") -> dict:
    from app.building import rebar as RB
    from app.building import rebarfollow, shapecodes

    t = table_for(h, table)
    by_rule = shapecodes.RULES.get(str(t.get("rule") or ""))
    R = RB.rules(h)
    shown: list = []
    too_long = 0
    rows = []
    total = 0.0
    mass = 0.0
    for e in sorted(h["elements"].values(), key=lambda x: x["id"]):
        if e["kind"] != "rebar" or not M.visible(h, e) or (host and e.get("host") != host):
            continue
        groups: dict = {}
        bm = RB.bar_names(e)
        for i, bar in enumerate(e["bars"]):
            L = bar_length(bar)
            code = shape_code(bar, t=t)
            std = by_rule(code, bar, e["diameter"]) if by_rule else {"dims": {}, "cut": L}
            key = (bm[i], code, round(std["cut"]), tuple(std["dims"].items()))
            g = groups.setdefault(key, {"n": 0, "dims": std["dims"], "long": bool(L > R["stock"] + 0.5 and shape_class(bar) != "spiral")})
            g["n"] += 1
            too_long += g["long"]
        shown.append(e)
        for (mark, code, L, _dims), g in sorted(groups.items()):
            each = L / 1000.0
            kg_m = e["diameter"] ** 2 / 162.0
            rows.append({"member": e["host"] or e["id"], "mark": mark, "type": "H", "size": e["diameter"], "size_name": (shapecodes.us_size(e["diameter"]) if t.get("rule") == "aci318" else "") or "H%g" % e["diameter"], "number": g["n"], "length_m": round(each, 3), "shape": code,
                         "total_m": round(each * g["n"], 3), "mass_kg": round(each * g["n"] * kg_m, 2), "long": g["long"], "element": e["id"], "dims": g["dims"]})
            total += rows[-1]["total_m"]
            mass += rows[-1]["mass_kg"]
    sleeves: dict = {}
    for c in RB.couplers(shown):
        sleeves[c["diameter"]] = sleeves.get(c["diameter"], 0) + 1
    return {"rows": rows, "total_m": round(total, 3), "mass_kg": round(mass, 2), "stock_m": R["stock"] / 1000.0, "lap": "%g x diameter" % R["lap"], "lap_d": R["lap"], "splice": R["splice"], "too_long": too_long, "stale": [e["id"] for e in shown if rebarfollow.stale(h, e)],
            "couplers": [{"size": k, "number": n} for k, n in sorted(sleeves.items())], "by_size": _by_size(rows), "shape_table": t["id"], "shape_codes": t["name"], "shape_codes_status": t["status"],
            "shape_note": t.get("note") or "", "length_rule": shapecodes.LENGTHS[str(t.get("rule") or "") if by_rule else ""], "length_rule_id": str(t.get("rule") or "") if by_rule else "corners", "letters": list(shapecodes.LETTERS) if by_rule and t.get("rule") != "bent" else []}


def model_rebar_length(h: dict) -> float:
    return sum(round(bar_length(b)) for e in h["elements"].values() if e["kind"] == "rebar" and M.visible(h, e) for b in e["bars"]) / 1000.0


def mesh_for(h: dict, slab_id: str, spacing: float = 200.0, diameter: float = 12.0, cover: float = 30.0, layer: str = "bottom", trim: bool = False, trim_bars: int = 0) -> list:
    s = h["elements"].get(slab_id)
    if s is None or s["kind"] != "slab":
        raise M.BuildingError("A mesh goes in a slab; give its id.")
    if not 50.0 <= spacing <= 1000.0:
        raise M.BuildingError("Bar spacing is 50 to 1000 mm.")
    from app.building import rebar, rebarfollow, rebarvoids

    top = M.base_z(h, s)
    sg = 1.0 if layer == "bottom" else -1.0
    z = (top - s["thickness"] + cover + diameter / 2.0) if layer == "bottom" else (top - cover - diameter / 2.0)
    side = cover + diameter / 2.0
    V = rebarvoids.Voids(h, s)
    lo, hi = np.min(V.edge, axis=0), np.max(V.edge, axis=0)
    if min(hi - lo) <= 2.0 * side:
        raise M.BuildingError("The slab is too small for that cover.")
    made = []
    for k, direction in enumerate("xy"):
        room = float(hi[1 - k] - lo[1 - k]) - 2.0 * side
        n = int(math.floor(room / spacing + 1e-6)) + 1
        start = float(lo[1 - k]) + side + (room - (n - 1) * spacing) / 2.0
        zz = z + sg * k * diameter
        bars = []
        for i in range(n):
            c = start + i * spacing
            p, q = ((lo[0], c), (hi[0], c)) if k == 0 else ((c, lo[1]), (c, hi[1]))
            for u, w in V.runs(p, q, cover, side):
                a, b = (round(float(lo[k] + (hi[k] - lo[k]) * x), 3) for x in (u, w))
                if b - a < 4.0 * diameter:
                    continue
                bars += rebar.split([[a, c, zz], [b, c, zz]] if k == 0 else [[c, a, zz], [c, b, zz]], diameter, rebar.rules(h))
        if bars:
            made.append(rebar.keep(h, {"kind": "rebar", "storey": s["storey"], "bars": bars, "diameter": diameter, "host": slab_id, "cover": cover, "mark": "%s-%s%s" % (slab_id, layer[0].upper(), direction.upper())}))
    if trim:
        made += rebarvoids.trim_slab(h, s, {"cover": cover, "bar_d": diameter, "spacing": spacing, "layers": (layer,), "trim_bars": trim_bars})
    return rebarfollow.noted(h, slab_id, "mesh", {"spacing": spacing, "diameter": diameter, "cover": cover, "layer": layer, "trim": trim, "trim_bars": trim_bars}, made)


def _chords(poly: list, c: float, direction: str) -> list:
    hits = []
    n = len(poly)
    for i in range(n):
        p, q = poly[i], poly[(i + 1) % n]
        a, b = (p[1], q[1]) if direction == "x" else (p[0], q[0])
        if (a <= c < b) or (b <= c < a):
            t = (c - a) / (b - a)
            hits.append((p[0] + t * (q[0] - p[0])) if direction == "x" else (p[1] + t * (q[1] - p[1])))
    hits.sort()
    return [(hits[i], hits[i + 1]) for i in range(0, len(hits) - 1, 2)]


def cover_check(h: dict) -> list:
    from app.building import rebar

    return rebar.cover_check(h)


def congestion(h: dict) -> dict:
    from app.building import rebardensity

    return rebardensity.by_set(h)


def sequence(h: dict) -> list:
    order = {"column": 0, "beam": 1, "connection": 2}
    items = [e for e in h["elements"].values() if e["kind"] in order]
    items.sort(key=lambda e: (M.storey(h, e["storey"])["elevation"], order[e["kind"]], e["id"]))
    step = 0
    out = []
    for e in items:
        step += 1
        e["seq"] = step
        out.append({"id": e["id"], "seq": step})
    return out


def analytical(h: dict, tol: float = 10.0) -> dict:
    nodes: list = []

    def node(p) -> str:
        for n in nodes:
            if np.linalg.norm(np.asarray(n["xyz"]) - p) <= tol:
                return n["id"]
        nid = "N%d" % (len(nodes) + 1)
        nodes.append({"id": nid, "xyz": [round(float(x), 3) for x in p]})
        return nid

    members = []
    snap = {}
    for j in joints(h):
        ca, cb = axis(h, h["elements"][j["column"]])
        top = float(cb[2])
        snap[(j["beam"], j["end"])] = np.array([ca[0], ca[1], min(top, max(float(ca[2]), j["at"][2]))])
        snap[(j["beam"], j["end"])][2] = top if abs(j["at"][2] - top) < h["elements"][j["beam"]]["profile"]["d"] + 60.0 else j["at"][2]
    for e in sorted(h["elements"].values(), key=lambda x: x["id"]):
        if e["kind"] not in ("column", "beam") or not framing(h, e):
            continue
        a, b = axis(h, e)
        if e["kind"] == "beam":
            a = snap.get((e["id"], "start"), a)
            b = snap.get((e["id"], "end"), b)
        members.append({"id": e["id"], "kind": e["kind"], "a": node(a), "b": node(b), "profile": e["profile"].get("name") or e["profile"]["kind"], "material": e.get("grade") or "S355"})
    supports = [{"node": m["a"], "type": "pinned"} for m in members if m["kind"] == "column"]
    return {"nodes": nodes, "members": members, "supports": supports, "units": "mm"}
