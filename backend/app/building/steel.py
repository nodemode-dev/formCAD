import csv
import json
import math
import os
import re
from pathlib import Path

import numpy as np

from app.building import model as M

DENSITY = 7850.0
STOCK = 12000.0
LAP_D = 40.0
CONNECTIONS = ("endplate", "baseplate", "fin")
FACES = ("o", "u", "v", "h")
_I = {
    "IPE": [(100, 55, 4.1, 5.7, 7), (120, 64, 4.4, 6.3, 7), (140, 73, 4.7, 6.9, 7), (160, 82, 5.0, 7.4, 9), (180, 91, 5.3, 8.0, 9), (200, 100, 5.6, 8.5, 12), (220, 110, 5.9, 9.2, 12),
            (240, 120, 6.2, 9.8, 15), (270, 135, 6.6, 10.2, 15), (300, 150, 7.1, 10.7, 15), (330, 160, 7.5, 11.5, 18), (360, 170, 8.0, 12.7, 18), (400, 180, 8.6, 13.5, 21),
            (450, 190, 9.4, 14.6, 21), (500, 200, 10.2, 16.0, 21), (550, 210, 11.1, 17.2, 24), (600, 220, 12.0, 19.0, 24)],
    "HEA": [(100, 96, 5.0, 8.0, 12, 100), (120, 114, 5.0, 8.0, 12, 120), (140, 133, 5.5, 8.5, 12, 140), (160, 152, 6.0, 9.0, 15, 160), (180, 171, 6.0, 9.5, 15, 180), (200, 190, 6.5, 10.0, 18, 200),
            (220, 210, 7.0, 11.0, 18, 220), (240, 230, 7.5, 12.0, 21, 240), (260, 250, 7.5, 12.5, 24, 260), (280, 270, 8.0, 13.0, 24, 280), (300, 290, 8.5, 14.0, 27, 300)],
    "HEB": [(100, 100, 6.0, 10.0, 12, 100), (120, 120, 6.5, 11.0, 12, 120), (140, 140, 7.0, 12.0, 12, 140), (160, 160, 8.0, 13.0, 15, 160), (180, 180, 8.5, 14.0, 15, 180), (200, 200, 9.0, 15.0, 18, 200),
            (220, 220, 9.5, 16.0, 18, 220), (240, 240, 10.0, 17.0, 21, 240), (260, 260, 10.0, 17.5, 24, 260), (280, 280, 10.5, 18.0, 24, 280), (300, 300, 11.0, 19.0, 27, 300)],
}


class SteelError(ValueError):
    pass


def _user_path() -> str:
    from app.core import config

    return os.path.join(str(config.data_dir()), "profiles.json")


def catalogue() -> dict:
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
        out["SHS%dx%d" % (a, t)] = {"kind": "rect", "d": float(a), "w": float(a), "t": float(t), "code": "M"}
    for dia, t in ((114.3, 5.0), (168.3, 6.3), (219.1, 8.0)):
        out["CHS%gx%g" % (dia, t)] = {"kind": "circle", "w": dia, "d": dia, "t": t, "code": "RO"}
    try:
        with open(_user_path(), encoding="utf-8") as fh:
            extra = json.load(fh)
        for k, v in (extra or {}).items():
            if isinstance(v, dict) and v.get("kind") in M.PROFILES:
                out[str(k)[:60]] = {**v, "code": str(v.get("code") or ("I" if v["kind"] == "i" else "M"))[:2]}
    except (OSError, ValueError, AttributeError):
        pass
    for v in out.values():
        v["area"] = area(v)
        v["mass"] = round(v["area"] * 1e-6 * DENSITY, 2)
    return out


def area(p: dict) -> float:
    if p["kind"] == "i":
        return 2.0 * p["w"] * p["tf"] + (p["d"] - 2.0 * p["tf"]) * p["tw"] + (4.0 - math.pi) * p.get("r", 0.0) ** 2
    if p["kind"] == "circle":
        t = p.get("t")
        return math.pi * (p["w"] ** 2 - (p["w"] - 2 * t) ** 2) / 4.0 if t else math.pi * p["w"] ** 2 / 4.0
    t = p.get("t")
    return p["w"] * p["d"] - (p["w"] - 2 * t) * (p["d"] - 2 * t) if t else p["w"] * p["d"]


def profile(name: str) -> dict:
    cat = catalogue()
    p = cat.get(str(name or "").upper().replace(" ", ""))
    if p is None:
        raise SteelError("No profile %s in the catalogue." % name)
    return {"kind": p["kind"], "w": p["w"], "d": p["d"], "tw": p.get("tw", 8.0), "tf": p.get("tf", 12.0), "name": str(name).upper().replace(" ", "")}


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


def joints(h: dict, tol: float = 60.0) -> list:
    cols = [e for e in h["elements"].values() if e["kind"] == "column" and M.visible(h, e)]
    beams = [e for e in h["elements"].values() if e["kind"] == "beam" and M.visible(h, e)]
    out = []
    for bm in beams:
        a, b = axis(h, bm)
        for end, p in (("start", a), ("end", b)):
            for c in cols:
                ca, cb = axis(h, c)
                d = math.hypot(p[0] - ca[0], p[1] - ca[1])
                if d <= c["profile"]["d"] / 2.0 + bm["profile"]["d"] + tol and ca[2] - tol <= p[2] <= cb[2] + bm["profile"]["d"] + tol:
                    out.append({"column": c["id"], "beam": bm["id"], "end": end, "at": p.tolist()})
    return out


def norm_connection(h: dict, raw: dict, e: dict) -> dict:
    t = str(raw.get("type") or "endplate")
    if t not in CONNECTIONS:
        raise M.BuildingError("A connection is an endplate, a baseplate or a fin plate.")
    e["type"] = t
    mem = [str(m) for m in (raw.get("members") or [])][:2]
    need = 1 if t == "baseplate" else 2
    if len(mem) != need or any(m not in h["elements"] or h["elements"][m]["kind"] not in ("column", "beam") for m in mem):
        raise M.BuildingError("A %s connects %s." % (t, "one column" if need == 1 else "a column and a beam, by their ids"))
    if t != "baseplate":
        kinds = sorted(h["elements"][m]["kind"] for m in mem)
        if kinds != ["beam", "column"]:
            raise M.BuildingError("An end plate or fin plate joins a column and a beam.")
        mem = sorted(mem, key=lambda m: 0 if h["elements"][m]["kind"] == "column" else 1)
    e["members"] = mem
    e["end"] = str(raw.get("end") or "")
    b = raw.get("bolts") or {}
    e["bolts"] = {"rows": int(M.num(b.get("rows", 2), "bolt rows", 1, 20)), "cols": int(M.num(b.get("cols", 2), "bolt columns", 1, 6)), "d": M.num(b.get("d", 20), "bolt diameter", 6, 64),
                  "pitch": M.num(b.get("pitch", 100), "bolt pitch", 20, 1000), "gauge": M.num(b.get("gauge", 100), "bolt gauge", 20, 1000)}
    p = raw.get("plate") or {}
    e["plate"] = {"t": M.num(p.get("t", 15 if t != "baseplate" else 25), "plate thickness", 3, 200), "w": M.num(p.get("w", 0), "plate width", 0, 3000), "h": M.num(p.get("h", 0), "plate height", 0, 3000)}
    e["weld"] = M.num(raw.get("weld", 6), "weld size", 0, 50)
    if t == "endplate" and not e["end"]:
        e["end"] = _nearest_end(h, mem[1], mem[0])
    e["storey"] = h["elements"][mem[0]]["storey"]
    e["material"] = "Steel"
    return e


def _nearest_end(h: dict, beam: str, col: str) -> str:
    bm, c = h["elements"][beam], h["elements"][col]
    a, b = axis(h, bm)
    ca, _ = axis(h, c)
    return "start" if math.hypot(a[0] - ca[0], a[1] - ca[1]) <= math.hypot(b[0] - ca[0], b[1] - ca[1]) else "end"


def layout(h: dict, cn: dict) -> dict:
    col = h["elements"][cn["members"][0]]
    bo = cn["bolts"]
    pl = cn["plate"]
    ca, ct, cside, cup = frame(h, col)
    if cn["type"] == "baseplate":
        pw = pl["w"] or max(col["profile"]["w"], col["profile"]["d"]) + 2 * 80.0
        ph = pl["h"] or pw
        centre = ca - ct * (pl["t"] / 2.0)
        normal = -ct
        u, v = cside, cup
        n_r, n_c = max(bo["rows"], 2), max(bo["cols"], 2)
        holes = [centre + u * ((i - (n_c - 1) / 2.0) * (pw - 2 * 50.0) / max(n_c - 1, 1)) + v * ((j - (n_r - 1) / 2.0) * (ph - 2 * 50.0) / max(n_r - 1, 1)) for i in range(n_c) for j in range(n_r)]
        return {"centre": centre, "normal": normal, "u": u, "v": v, "w": pw, "h": ph, "t": pl["t"], "holes": holes, "column_holes": [], "face": None}
    bm = h["elements"][cn["members"][1]]
    ba, bb = axis(h, bm)
    p = ba if cn["end"] == "start" else bb
    q = bb if cn["end"] == "start" else ba
    toward = q - p
    toward[2] = 0.0
    toward /= (np.linalg.norm(toward) or 1.0)
    face_n = cup if abs(float(np.dot(cup, toward))) >= abs(float(np.dot(cside, toward))) else cside
    if float(np.dot(face_n, toward)) < 0:
        face_n = -face_n
    half = (col["profile"]["d"] if face_n is cup or np.allclose(np.abs(face_n), np.abs(cup)) else col["profile"]["w"]) / 2.0
    c_axis = np.array([ca[0], ca[1], p[2]])
    face_pt = c_axis + face_n * half
    centre = face_pt + face_n * (pl["t"] / 2.0)
    u = np.cross([0.0, 0.0, 1.0], face_n)
    u /= (np.linalg.norm(u) or 1.0)
    v = np.array([0.0, 0.0, 1.0])
    pw = pl["w"] or max(bm["profile"]["w"] + 2 * 25.0, bo["gauge"] * (bo["cols"] - 1) + 2 * 45.0)
    ph = pl["h"] or max(bm["profile"]["d"] + 2 * 30.0, bo["pitch"] * (bo["rows"] - 1) + 2 * 45.0)
    holes = [centre + u * ((i - (bo["cols"] - 1) / 2.0) * bo["gauge"]) + v * ((j - (bo["rows"] - 1) / 2.0) * bo["pitch"]) for i in range(bo["cols"]) for j in range(bo["rows"])]
    col_holes = [hp - face_n * (pl["t"] / 2.0) for hp in holes]
    face = "o" if np.allclose(face_n, cup) else "u" if np.allclose(face_n, -cup) else "v" if np.allclose(face_n, cside) else "h"
    return {"centre": centre, "normal": face_n, "u": u, "v": v, "w": pw, "h": ph, "t": pl["t"], "holes": holes, "column_holes": col_holes, "face": face, "beam_end": p}


def holes(h: dict) -> dict:
    out: dict = {}
    for cn in h["elements"].values():
        if cn["kind"] != "connection" or not M.visible(h, cn):
            continue
        try:
            lay = layout(h, cn)
        except (KeyError, ValueError):
            continue
        d = cn["bolts"]["d"] + (2.0 if cn["bolts"]["d"] < 27 else 3.0)
        if lay["column_holes"]:
            col = h["elements"][cn["members"][0]]
            depth = col["profile"]["tf"] if col["profile"]["kind"] == "i" else 20.0
            for p in lay["column_holes"]:
                out.setdefault(col["id"], []).append({"at": [float(x) for x in p], "normal": [float(x) for x in -lay["normal"]], "d": d, "depth": depth, "face": lay["face"], "by": cn["id"]})
    return out


def connection_solid(h: dict, cn: dict):
    import manifold3d as mf

    lay = layout(h, cn)
    n, u, v = lay["normal"], lay["u"], lay["v"]
    plate = mf.Manifold.cube([lay["w"], lay["h"], lay["t"]], True)
    d = cn["bolts"]["d"] + 2.0
    for hp in lay["holes"]:
        loc = [float(np.dot(hp - lay["centre"], u)), float(np.dot(hp - lay["centre"], v)), 0.0]
        plate = plate - mf.Manifold.cylinder(lay["t"] * 3.0, d / 2.0, d / 2.0, 24, True).translate(loc)
    bolts = None
    for hp in lay["holes"]:
        loc = [float(np.dot(hp - lay["centre"], u)), float(np.dot(hp - lay["centre"], v)), 0.0]
        shank = mf.Manifold.cylinder(lay["t"] + 60.0, cn["bolts"]["d"] / 2.0 * 0.95, cn["bolts"]["d"] / 2.0 * 0.95, 16, True).translate([loc[0], loc[1], -lay["t"] / 2.0 + 10.0])
        head = mf.Manifold.cylinder(cn["bolts"]["d"] * 0.65, cn["bolts"]["d"] * 0.9, cn["bolts"]["d"] * 0.9, 6, False).translate([loc[0], loc[1], lay["t"] / 2.0])
        bolts = shank + head if bolts is None else bolts + shank + head
    solid = plate + bolts if bolts is not None else plate
    m = np.eye(4)
    m[0:3, 0], m[0:3, 1], m[0:3, 2], m[0:3, 3] = u, v, n, lay["centre"]
    return solid.transform(m[0:3, :])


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
        c = mf.Manifold.cylinder(hole["depth"] + 4.0, hole["d"] / 2.0, hole["d"] / 2.0, 24, False).transform(m[0:3, :])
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


def nc1(h: dict, e: dict, order: str = "FormCAD") -> str:
    if e["kind"] not in ("column", "beam"):
        raise SteelError("NC1 files are written for straight members.")
    p = e["profile"]
    a, b = axis(h, e)
    L = float(np.linalg.norm(b - a))
    code = "I" if p["kind"] == "i" else "RO" if p["kind"] == "circle" else "M"
    tw, tf = (p.get("tw", 0.0), p.get("tf", 0.0)) if p["kind"] == "i" else (0.0, 0.0)
    mass = round(area({**p, "r": catalogue().get(p.get("name", ""), {}).get("r", 0.0)}) * 1e-6 * DENSITY, 3)
    lines = ["ST", "  %s" % order[:30], "  %s" % e["id"], "  1", "  %s" % e["id"], "  %s" % (e.get("grade") or "S355"), "  1", "  %s" % (p.get("name") or code), "  %s" % code,
             "  %.2f" % L, "  %.2f" % p["d"], "  %.2f" % p["w"], "  %.2f" % tf, "  %.2f" % tw, "  %.2f" % catalogue().get(p.get("name", ""), {}).get("r", 0.0), "  %.3f" % mass, "  %.3f" % 0.0,
             "  %.3f" % 0.0, "  %.3f" % 0.0, "  %.3f" % 0.0, "  %.3f" % 0.0, "  -", "  -", "  -", "  -"]
    hl = holes(h).get(e["id"], [])
    if hl:
        lines.append("BO")
        for hole in hl:
            x, y, face = local_hole(h, e, hole)
            lines.append("  %s %10.2fs %9.2f %9.2f %9.2f" % (face, x, y, hole["d"], hole["depth"]))
    lines.append("EN")
    return "\n".join(lines) + "\n"


def nc1_plate(h: dict, cn: dict, order: str = "FormCAD") -> str:
    lay = layout(h, cn)
    lines = ["ST", "  %s" % order[:30], "  %s" % cn["id"], "  1", "  %s-P" % cn["id"], "  S355", "  1", "  PL%g" % lay["t"], "  B",
             "  %.2f" % lay["h"], "  %.2f" % lay["w"], "  %.2f" % lay["t"], "  %.2f" % lay["t"], "  %.2f" % 0.0, "  %.2f" % 0.0, "  %.3f" % (lay["w"] * lay["h"] * lay["t"] * 1e-9 * DENSITY), "  %.3f" % 0.0,
             "  %.3f" % 0.0, "  %.3f" % 0.0, "  %.3f" % 0.0, "  %.3f" % 0.0, "  -", "  -", "  -", "  -", "BO"]
    d = cn["bolts"]["d"] + 2.0
    for hp in lay["holes"]:
        x = float(np.dot(hp - lay["centre"], lay["v"])) + lay["h"] / 2.0
        y = float(np.dot(hp - lay["centre"], lay["u"])) + lay["w"] / 2.0
        lines.append("  v %10.2fs %9.2f %9.2f %9.2f" % (x, y, d, lay["t"]))
    lines.append("EN")
    return "\n".join(lines) + "\n"


def plate_point(h: dict, cn: dict, x: float, y: float) -> list:
    lay = layout(h, cn)
    return (lay["centre"] + lay["v"] * (x - lay["h"] / 2.0) + lay["u"] * (y - lay["w"] / 2.0)).tolist()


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


def from_local(h: dict, e: dict, x: float, y: float, face: str) -> list:
    a, t, side, up = frame(h, e)
    p = e["profile"]
    if face in ("o", "u"):
        off = up * (p["d"] / 2.0) * (1.0 if face == "o" else -1.0)
        pt = a + t * x + side * (y - p["w"] / 2.0) + off
    else:
        off = side * (p["w"] / 2.0) * (1.0 if face == "v" else -1.0)
        pt = a + t * x + up * (y - p["d"] / 2.0) + off
    return pt.tolist()


def parse_nc1(text: str) -> dict:
    out = {"holes": [], "length": None, "profile": None}
    block = ""
    st = []
    for raw in text.splitlines():
        s = raw.strip()
        if s in ("ST", "BO", "AK", "IK", "SI", "EN"):
            block = s
            continue
        if block == "ST":
            st.append(s)
        elif block == "BO" and s:
            parts = s.split()
            out["holes"].append({"face": parts[0], "x": float(parts[1].rstrip("s")), "y": float(parts[2]), "d": float(parts[3])})
    if len(st) >= 9:
        out["profile"], out["length"] = st[6], float(st[8])
    return out


def norm_rebar(h: dict, raw: dict, e: dict) -> dict:
    bars = raw.get("bars") or []
    if not isinstance(bars, list) or not bars or len(bars) > 5000:
        raise M.BuildingError("A rebar set holds 1 to 5000 bars, each a list of points [x, y, z].")
    clean = []
    for bar in bars:
        if not isinstance(bar, list) or len(bar) < 2 or len(bar) > 50:
            raise M.BuildingError("A bar is 2 to 50 points.")
        clean.append([[M.num(c, "bar point") for c in p[:3]] for p in bar])
    e["bars"] = clean
    e["diameter"] = M.num(raw.get("diameter", 12), "bar diameter", 4, 60)
    e["host"] = str(raw.get("host") or "")
    e["cover"] = M.num(raw.get("cover", 30), "cover", 0, 300)
    e["mark"] = str(raw.get("mark") or "")[:20]
    e["material"] = "Reinforcing steel"
    return e


def shape_class(bar: list) -> str:
    pts = [np.asarray(p, float) for p in bar]
    if len(pts) == 2:
        return "straight"
    closed = len(pts) >= 5 and np.linalg.norm(pts[0] - pts[-1]) < 1.0
    turns = []
    for i in range(1, len(pts) - 1):
        a, b = pts[i] - pts[i - 1], pts[i + 1] - pts[i]
        c = float(np.dot(a, b) / ((np.linalg.norm(a) * np.linalg.norm(b)) or 1.0))
        turns.append(math.degrees(math.acos(max(-1.0, min(1.0, c)))))
    right = all(abs(t - 90.0) < 3.0 for t in turns)
    if closed and right and len(pts) == 5:
        return "closed_rectangle"
    if right and len(turns) == 1:
        return "one_right_angle"
    if right and len(turns) == 2:
        return "two_right_angles"
    return "other"


SHAPE_CLASSES = ("straight", "one_right_angle", "two_right_angles_same_side", "two_right_angles_opposite", "two_right_angles", "closed_rectangle", "other")
DEFAULT_TABLE = "formcad"


def shape_keys(bar: list) -> list:
    cls = shape_class(bar)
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
    for k in shape_keys(bar):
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
        with p.open(encoding="utf-8-sig", newline="") as fh:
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


def bending_schedule(h: dict, table: str = "") -> dict:
    t = table_for(h, table)
    rows = []
    total = 0.0
    mass = 0.0
    for e in sorted(h["elements"].values(), key=lambda x: x["id"]):
        if e["kind"] != "rebar" or not M.visible(h, e):
            continue
        groups: dict = {}
        for bar in e["bars"]:
            L = bar_length(bar)
            pieces = max(1, math.ceil((L - 1e-6) / STOCK)) if L > STOCK else 1
            laps = (pieces - 1) * LAP_D * e["diameter"]
            key = (shape_code(bar, t=t), round(L + laps))
            g = groups.setdefault(key, {"n": 0, "pieces": pieces})
            g["n"] += 1
        for (code, L), g in sorted(groups.items()):
            each = L / 1000.0
            kg_m = e["diameter"] ** 2 / 162.0
            rows.append({"member": e["host"] or e["id"], "mark": e["mark"] or e["id"], "type": "H", "size": e["diameter"], "number": g["n"], "length_m": round(each, 3), "shape": code,
                         "total_m": round(each * g["n"], 3), "mass_kg": round(each * g["n"] * kg_m, 2), "laps": g["pieces"] - 1, "element": e["id"]})
            total += each * g["n"]
            mass += each * g["n"] * kg_m
    return {"rows": rows, "total_m": round(total, 3), "mass_kg": round(mass, 2), "stock_m": STOCK / 1000.0, "lap": "%d x diameter" % LAP_D, "shape_table": t["id"], "shape_codes": t["name"], "shape_codes_status": t["status"]}


def model_rebar_length(h: dict) -> float:
    return sum(bar_length(b) for e in h["elements"].values() if e["kind"] == "rebar" and M.visible(h, e) for b in e["bars"]) / 1000.0


def mesh_for(h: dict, slab_id: str, spacing: float = 200.0, diameter: float = 12.0, cover: float = 30.0, layer: str = "bottom") -> list:
    s = h["elements"].get(slab_id)
    if s is None or s["kind"] != "slab":
        raise M.BuildingError("A mesh goes in a slab; give its id.")
    if not 50.0 <= spacing <= 1000.0:
        raise M.BuildingError("Bar spacing is 50 to 1000 mm.")
    import pyclipper

    top = M.base_z(h, s)
    z = (top - s["thickness"] + cover + diameter / 2.0) if layer == "bottom" else (top - cover - diameter / 2.0)
    ring = [(int(round(p[0])), int(round(p[1]))) for p in s["outline"]]
    off = pyclipper.PyclipperOffset()
    off.AddPath(ring, pyclipper.JT_MITER, pyclipper.ET_CLOSEDPOLYGON)
    inner = off.Execute(-cover)
    if not inner:
        raise M.BuildingError("The slab is too small for that cover.")
    poly = [[float(x), float(y)] for x, y in inner[0]]
    xs, ys = [p[0] for p in poly], [p[1] for p in poly]
    made = []
    for direction, dz in (("x", 0.0), ("y", diameter)):
        bars = []
        lo, hi = (min(ys), max(ys)) if direction == "x" else (min(xs), max(xs))
        n = int(math.floor((hi - lo) / spacing)) + 1
        start = lo + ((hi - lo) - (n - 1) * spacing) / 2.0
        for i in range(n):
            c = start + i * spacing
            for seg in _chords(poly, c, direction):
                a, b = seg
                if b - a < 2 * diameter:
                    continue
                bars.append([[a, c, z + dz], [b, c, z + dz]] if direction == "x" else [[c, a, z + dz], [c, b, z + dz]])
        if bars:
            made.append(M.add(h, {"kind": "rebar", "storey": s["storey"], "bars": bars, "diameter": diameter, "host": slab_id, "cover": cover, "mark": "%s-%s%s" % (slab_id, layer[0].upper(), direction.upper())}))
    return made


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
    out = []
    for e in h["elements"].values():
        if e["kind"] != "rebar" or e["host"] not in h["elements"]:
            continue
        host = h["elements"][e["host"]]
        if host["kind"] != "slab":
            continue
        top = M.base_z(h, host)
        bot = top - host["thickness"]
        r = e["diameter"] / 2.0
        bad = 0
        for bar in e["bars"]:
            for p in bar:
                if p[2] - r < bot + e["cover"] - 0.5 or p[2] + r > top - e["cover"] + 0.5:
                    bad += 1
                    break
        if bad:
            out.append({"element": e["id"], "host": host["id"], "bars": bad, "detail": "%d bars closer than %.0f mm to a face" % (bad, e["cover"])})
    return out


def congestion(h: dict) -> dict:
    per_host: dict = {}
    for e in h["elements"].values():
        if e["kind"] != "rebar" or not M.visible(h, e):
            continue
        host = e["host"] or e["id"]
        area = sum(math.pi * (e["diameter"] / 2.0) ** 2 for _ in e["bars"])
        per_host.setdefault(host, {"steel_mm2": 0.0, "elements": []})
        per_host[host]["steel_mm2"] += area
        per_host[host]["elements"].append(e["id"])
    out = {}
    for host, v in per_host.items():
        hel = h["elements"].get(host)
        section = 1.0
        if hel and hel["kind"] == "slab":
            xs = [p[0] for p in hel["outline"]]
            section = (max(xs) - min(xs)) * hel["thickness"]
        ratio = v["steel_mm2"] / max(section, 1.0) * 100.0
        level = "high" if ratio > 2.0 else "medium" if ratio > 1.0 else "low"
        for eid in v["elements"]:
            out[eid] = {"ratio_percent": round(ratio, 3), "level": level}
    return out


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
        if e["kind"] not in ("column", "beam") or not M.visible(h, e):
            continue
        a, b = axis(h, e)
        if e["kind"] == "beam":
            a = snap.get((e["id"], "start"), a)
            b = snap.get((e["id"], "end"), b)
        members.append({"id": e["id"], "kind": e["kind"], "a": node(a), "b": node(b), "profile": e["profile"].get("name") or e["profile"]["kind"], "material": e.get("grade") or "S355"})
    supports = [{"node": m["a"], "type": "pinned"} for m in members if m["kind"] == "column"]
    return {"nodes": nodes, "members": members, "supports": supports, "units": "mm"}
