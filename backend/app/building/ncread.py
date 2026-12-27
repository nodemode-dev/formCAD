"""Brings the pieces of NC1 files into the model as members with their holes, copes, notches and angled ends, and says what of a file could not be taken over."""
import math
import os
import re

import numpy as np

from app.building import model as M
from app.building import nc1 as NC
from app.building import steel as S

MAX_FILES = 500
MAX_COPIES = 200
KINDS = {"I": "i", "U": "channel", "C": "channel", "L": "angle", "T": "tee", "M": "rect", "RO": "circle", "RU": "circle"}
NEAR = 0.6


def profile_of(hd: dict) -> dict:
    """The catalogue profile the file names, in any of the usual spellings; a name that is not known is built from the sizes in the file."""
    said = str(hd.get("profile") or "").upper().replace(" ", "").replace("*", "X").replace(",", ".")
    cat = S.catalogue()
    tries = [said]
    m = re.fullmatch(r"HE(\d+)(AA|A|B|M)", said)
    if m:
        tries.append("HE%s%s" % (m[2], m[1]))
    m = re.fullmatch(r"IPE(\d+)([AO])", said)
    if m:
        tries.append("IPE%s%s" % (m[2], m[1]))
    m = re.fullmatch(r"(?:L|RSA|EA|UA)(\d+(?:\.\d+)?)X(\d+(?:\.\d+)?)X(\d+(?:\.\d+)?)", said)
    if m:
        tries += ["L%sX%s" % (m[1], m[3])] if m[1] == m[2] else ["L%sX%sX%s" % (m[1], m[2], m[3])]
    m = re.fullmatch(r"(?:SHS|RHS|QRO|RRO|HSS|TUB|MSH)(\d+(?:\.\d+)?)X(\d+(?:\.\d+)?)X(\d+(?:\.\d+)?)", said)
    if m:
        tries.append("SHS%sX%s" % (m[1], m[3]) if m[1] == m[2] else "RHS%sX%sX%s" % (m[1], m[2], m[3]))
    m = re.fullmatch(r"(?:CHS|RO|ROR|D|TUBE)(\d+(?:\.\d+)?)X(\d+(?:\.\d+)?)", said)
    if m:
        tries.append("CHS%sX%s" % (m[1], m[2]))
    kind = KINDS.get(str(hd.get("code") or ""), "")
    for name in tries:
        hit = cat.get(name)
        if hit and kind == hit["kind"] == "angle" and all(abs(a - b) <= 1.0 for a, b in zip(sorted((hit["d"], hit["w"])), sorted((hd["height"], hd["width"] or hd["height"])))):
            return {**S.profile(name), "w": hd["height"], "d": hd["width"] or hd["height"]}
        if hit and hit["kind"] == kind and abs(hit["d"] - hd["height"]) <= 0.02 * hit["d"] + 1.0:
            return S.profile(name)
    if not kind or not hd["height"]:
        raise NC.Nc1Error("Profile %s (type %s) is not a shape that can be built." % (hd.get("profile"), hd.get("code")))
    out = {"kind": kind, "w": hd["width"] or hd["height"], "d": hd["height"], "tw": hd["web"], "tf": hd["flange"], "name": said[:40]}
    if kind == "angle":
        out["w"], out["d"] = out["d"], out["w"]
    if kind in ("rect", "angle") or kind == "circle" and hd["web"]:
        out["t"] = hd["web"] or hd["flange"]
    return out


def _flat(hd: dict) -> dict:
    return {"kind": "rect", "d": hd["height"], "w": hd["web"] or hd["flange"], "name": "FL%gX%g" % (hd["height"], hd["web"] or hd["flange"])}


def _angles(p: dict, hd: dict) -> list:
    Y, Z, _hy, _hz = NC.axes(p)
    out = []
    for end, sg, a, b in (("start", 1.0, hd["web_start"], hd["flange_start"]), ("end", -1.0, hd["web_end"], hd["flange_end"])):
        ky, kz = -math.tan(math.radians(a)), -math.tan(math.radians(b))
        web, flange = (round(math.degrees(math.atan(-sg * (ky * Y[i] + kz * Z[i]))), 3) + 0.0 for i in (1, 0))
        if abs(web) > 0.01 or abs(flange) > 0.01:
            out.append({"type": "angle", "end": end, "web": web, "flange_angle": flange})
    return out


def _corners(ring: list, L: float, high: float) -> list:
    """The rectangles missing at the corners of a contour as (end, side, length, depth, radius)."""
    pts = [(q["x"], q["y"], q["r"]) for q in ring]
    out = []
    for end, x0, sx in (("start", 0.0, 1.0), ("end", L, -1.0)):
        for side, y0, sy in (("bottom", 0.0, 1.0), ("top", high, -1.0)):
            near = [((x - x0) * sx, (y - y0) * sy, abs(r)) for x, y, r in pts]
            if any(a < NEAR and b < NEAR for a, b, _r in near):
                continue
            on_end = min((b for a, b, _r in near if a < NEAR and b < high * 0.9), default=None)
            on_edge = min((a for a, b, _r in near if b < NEAR and a < L * 0.9), default=None)
            if on_end is None or on_edge is None:
                continue
            r = max((r for a, b, r in near if a <= on_edge + NEAR and b <= on_end + NEAR), default=0.0)
            out.append((end, side, on_edge, on_end, r))
    return out


def _cuts(p: dict, hd: dict, contours: list) -> list:
    if p["kind"] in ("rect", "angle") and p.get("t"):
        ring = next((c["pts"] for c in contours if c["block"] == "AK" and c["face"] == ("v" if p["kind"] == "rect" else "u")), None)
        return [{"type": "cope", "end": end, "flange": side, "length": long, "depth": deep, "radius": min(r, 50.0)} for end, side, long, deep, r in _corners(ring, hd["length"], p["d"])] if ring else []
    if p["kind"] not in ("i", "channel"):
        return []
    L, out, coped = hd["length"], [], set()
    swap = {"top": "bottom", "bottom": "top"} if p["kind"] == "channel" else {}
    rings = {c["face"]: c["pts"] for c in contours if c["block"] == "AK"}
    for end, side, long, deep, r in _corners(rings["v"], L, p["d"]) if "v" in rings else []:
        flange = swap.get(side, side)
        coped.add((end, flange))
        out.append({"type": "cope", "end": end, "flange": flange, "length": long, "depth": deep, "radius": min(r, 50.0)})
    for face, side in (("o", "top"), ("u", "bottom")):
        flange = swap.get(side, side)
        done = set()
        for end, _s, long, _deep, _r in _corners(rings[face], L, p["w"]) if face in rings else []:
            if (end, flange) not in coped and end not in done:
                done.add(end)
                out.append({"type": "notch", "end": end, "flange": flange, "length": long})
    return out


def _drill(p: dict, holes: list) -> tuple:
    kept, lost = [], 0
    faces = {"i": "vou", "channel": "vou", "rect": "vhou", "angle": "vu", "tee": "v", "circle": "v"}[p["kind"]]
    for q in holes:
        if q["face"] not in faces or q.get("slot_w"):
            lost += 1
            continue
        a = math.radians(q.get("slot_angle", 0.0))
        s = q.get("slot", 0.0)
        kept.append({"face": q["face"], "x": q["x"] + s / 2.0 * math.cos(a), "y": q["y"] + s / 2.0 * math.sin(a), "d": q["d"], **({"slot": s, "turn": q.get("slot_angle", 0.0)} if s else {})})
    return kept, lost


def drilled(h: dict, e: dict) -> list:
    """The holes a member has of its own, in space."""
    own = [q for c in e.get("cuts") or [] if c["type"] == "drill" for q in c["holes"]]
    if not own:
        return []
    a, t, side, up = S.frame(h, e)
    p = e["profile"]
    Y, Z, hy, hz = NC.axes(p)
    vy, vz = side * Y[0] + up * Y[1], side * Z[0] + up * Z[1]
    kind, thick = p["kind"], float(p.get("t") or 0.0)
    out = []
    for q in own:
        f = q["face"]
        if f in ("v", "h"):
            if kind == "i":
                z, n, deep = (hz + p["tw"]) / 2.0, -1.0, p["tw"]
            elif kind in ("channel", "tee"):
                z, n, deep = p["tw"] if kind == "channel" else p["tf"], -1.0, p["tw"] if kind == "channel" else p["tf"]
            elif kind == "angle":
                z, n, deep = thick, -1.0, thick
            else:
                z, n, deep = (hz, -1.0, thick or hz) if f == "v" else (0.0, 1.0, thick or hz)
            at, normal, way = a + t * q["x"] + vy * (q["y"] - hy / 2.0) + vz * (z - hz / 2.0), vz * n, vy
        else:
            deep = p["tf"] if kind in ("i", "channel") else thick or hy
            y, n = (hy, -1.0) if f == "o" else (0.0, 1.0)
            at, normal, way = a + t * q["x"] + vz * (q["y"] - hz / 2.0) + vy * (y - hy / 2.0), vy * n, vz
        rec = {"at": [float(c) for c in at], "normal": [float(c) for c in normal], "d": q["d"], "depth": float(deep), "by": e["id"], "slot": float(q.get("slot", 0.0))}
        if rec["slot"]:
            turn = math.radians(q.get("turn", 0.0))
            rec["slot_dir"] = [float(c) for c in t * math.cos(turn) + way * math.sin(turn)]
        out.append(rec)
    return out


def norm_drill(raw: dict) -> dict:
    """The holes of a member's own as they are kept: a face of the piece, the place on it, the size and, for a slot, its length and turn."""
    rows = raw.get("holes")
    if not isinstance(rows, list) or not rows or len(rows) > 2000:
        raise M.BuildingError("Drilled holes are a list of 1 to 2000 {face, x, y, d}.")
    out = []
    for q in rows:
        if not isinstance(q, dict) or q.get("face") not in ("v", "o", "u", "h"):
            raise M.BuildingError("A hole is on face v, o, u or h.")
        one = {"face": q["face"], "x": M.num(q.get("x"), "hole x"), "y": M.num(q.get("y"), "hole y"), "d": M.num(q.get("d"), "hole diameter", 1, 1000)}
        if q.get("slot"):
            one["slot"], one["turn"] = M.num(q["slot"], "slot length", 0, 5000), M.num(q.get("turn", 0.0), "slot angle", -360, 360)
        out.append(one)
    return {"type": "drill", "end": "start", "flange": "top", "holes": out}


def _ring_area(pts: list) -> float:
    ring = NC.traced([(q["x"], q["y"], q["r"]) for q in pts])
    return abs(sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(ring, ring[1:] + ring[:1]))) / 2.0


def _compare(was: dict, now: dict) -> list:
    """What the piece in the model would be made without, told by writing its file again and holding it against the one that came."""
    out = []
    spot = lambda q: (q["face"], round(q["x"], 0), round(q["y"], 0), round(q["d"], 1))
    lost = len({spot(q) for q in was["holes"]} - {spot(q) for q in now["holes"]})
    if lost:
        out.append("%d of %d holes stand elsewhere or are missing" % (lost, len(was["holes"])))
    rings = {c["face"]: _ring_area(c["pts"]) for c in now["contours"] if c["block"] == "AK"}
    full = {"v": now["header"]["height"], "o": now["header"]["width"], "u": now["header"]["width"], "h": now["header"]["height"]}
    for c in was["contours"]:
        if c["block"] == "AK" and c["face"] in full:
            want, got = _ring_area(c["pts"]), rings.get(c["face"], full[c["face"]] * now["header"]["length"])
            if abs(want - got) > 0.004 * want:
                out.append("the outline of side %s is not the same (%.2f against %.2f m2)" % (c["face"], want * 1e-6, got * 1e-6))
    if any(c["block"] == "IK" for c in was["contours"]):
        out.append("inner openings are left out")
    if was["bends"] or was["other"].get("KA"):
        out.append("the folds are left out")
    return out


def bring(h: dict, files: list, storey: str = "", at=None, copies: bool = True) -> dict:
    """Lays the pieces side by side along x; an NC1 file says what a piece is and not where it stands."""
    if not files or len(files) > MAX_FILES:
        raise NC.Nc1Error("Choose 1 to %d NC1 files." % MAX_FILES)
    storey = storey or h["storeys"][0]["id"]
    M.storey(h, storey)
    x, y = M.pt(at, "at") if at else [0.0, 0.0]
    made, left = [], []
    for name, text in files:
        try:
            got = NC.parse(text)
            hd = got["header"]
            plate = str(hd.get("code") or "") == "B"
            if hd["length"] < 10.0:
                raise NC.Nc1Error("The piece has no length.")
            if plate and any(c["block"] == "AK" and abs(_ring_area(c["pts"]) - hd["length"] * hd["height"]) > 1.0 for c in got["contours"]):
                raise NC.Nc1Error("A shaped plate is not taken over; draw it as the plate of a connection.")
            p = _flat(hd) if plate else profile_of(hd)
            cuts = _angles(p, hd) + _cuts(p, hd, got["contours"])
            drill, odd = _drill(p, got["holes"])
            whole = cuts + ([{"type": "drill", "holes": drill}] if drill else [])
            count = min(max(int(float(hd.get("quantity") or 1)), 1), MAX_COPIES) if copies else 1
            for i in range(count):
                deep = p["d"]
                e = M.add(h, {"kind": "beam", "storey": storey, "start": [x, y], "end": [x + hd["length"], y], "z": deep, "profile": p, "grade": str(hd.get("grade") or "S355")[:20], "name": str(hd.get("piece") or name)[:40], "cuts": whole})
                e["fab"] = {"from": str(hd.get("piece") or name)[:30]}
                if got["tolerance"]:
                    e["fab"]["tol_minus"], e["fab"]["tol_plus"] = abs(got["tolerance"][0]), got["tolerance"][1]
                if got["camber"]:
                    e["fab"]["camber"] = got["camber"][0]["y"]
                y += p["w"] + 250.0
                if i == 0:
                    first = e
            what = _compare(got, NC.parse(NC.member(h, first)))
            if odd and not any("holes" in w for w in what):
                what.append("%d holes are of a kind that is not taken over" % odd)
            made.append({"file": name, "piece": str(hd.get("piece") or ""), "profile": p["name"], "member": first["id"], "count": count, "holes": len(drill), "cuts": len(cuts), "different": what})
        except (NC.Nc1Error, M.BuildingError, S.SteelError, ValueError, KeyError) as err:
            left.append({"file": name, "why": str(err.args[0] if err.args else err)})
    if not made:
        raise NC.Nc1Error("%s: %s" % (left[0]["file"], left[0]["why"]))
    return {"made": made, "members": sum(m["count"] for m in made), "left": left}


def read_files(paths: list, guard) -> list:
    """Texts of the files and of every NC1 file in the folders that are named."""
    out = []
    for raw in paths:
        p = os.path.abspath(os.path.expanduser(str(raw).strip()))
        guard(p)
        found = sorted(os.path.join(p, f) for f in os.listdir(p) if f.lower().endswith((".nc1", ".nc", ".dstv"))) if os.path.isdir(p) else [p]
        for f in found:
            if not os.path.isfile(f) or os.path.getsize(f) > 4 << 20:
                raise NC.Nc1Error("%s is not an NC1 file of at most 4 MB." % f)
            with open(f, encoding="latin-1") as fh:
                out.append((os.path.basename(f), fh.read()))
    return out
