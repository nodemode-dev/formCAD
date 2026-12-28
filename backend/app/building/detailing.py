import marshal
import math

import numpy as np

from app.building import model as M
from app.building import steel as S
from app.building import steelhold

TYPES = ("endplate", "baseplate", "fin", "moment", "clip", "bent", "cap", "splice", "gusset")
LABELS = {"bent": "Bent plate","endplate": "End plate", "baseplate": "Base plate", "fin": "Fin plate", "moment": "Extended end plate", "clip": "Clip angles", "cap": "Cap plate", "splice": "Splice", "gusset": "Bracing gusset"}
SINGLE = ("baseplate", "cap")
SEATED = ("endplate", "fin", "moment", "clip", "bent")
CUTS = ("cope", "notch", "angle", "bevel")
Z = np.array([0.0, 0.0, 1.0])
_CACHE: dict = {}


class DetailError(ValueError):
    pass


def d0(d: float) -> float:
    return d + (2.0 if d < 27 else 3.0)


def _unit(v) -> np.ndarray:
    v = np.asarray(v, float)
    n = float(np.linalg.norm(v))
    return v / n if n > 1e-12 else v


def norm(h: dict, raw: dict, e: dict) -> dict:
    t = str(raw.get("type") or "endplate")
    if t not in TYPES:
        raise M.BuildingError("A connection is one of: %s." % ", ".join(TYPES))
    from app.building import steelnames

    steelnames.connection(raw)
    e["type"] = t
    mem = [str(m) for m in (raw.get("members") or [])][:2]
    els = h["elements"]
    need = 1 if t in SINGLE else 2
    if len(mem) != need or any(m not in els or els[m]["kind"] not in ("column", "beam") for m in mem):
        raise M.BuildingError("A %s connects %s, by id." % (LABELS[t].lower(), "one column" if need == 1 else "two members"))
    kinds = [els[m]["kind"] for m in mem]
    if t in SINGLE and kinds != ["column"]:
        raise M.BuildingError("A %s goes on a column." % LABELS[t].lower())
    if t in SEATED:
        if "beam" not in kinds:
            raise M.BuildingError("A %s carries a beam on a column or on another beam." % LABELS[t].lower())
        if kinds == ["beam", "column"]:
            mem = mem[::-1]
        elif kinds == ["beam", "beam"] and raw.get("end") is None and not _meets(h, els[mem[0]], els[mem[1]]):
            mem = mem[::-1]
    if t == "splice" and kinds[0] != kinds[1]:
        raise M.BuildingError("A splice joins two columns or two beams.")
    if t == "gusset":
        if sorted(kinds) != ["beam", "column"]:
            raise M.BuildingError("A gusset joins a column and a brace.")
        mem = sorted(mem, key=lambda m: 0 if els[m]["kind"] == "column" else 1)
    if t == "splice" and kinds == ["column", "column"]:
        mem = sorted(mem, key=lambda m: float(S.axis(h, els[m])[0][2]))
    e["members"] = mem
    e["end"] = str(raw.get("end") or "")
    if e["end"] not in ("", "start", "end"):
        raise M.BuildingError("A connection's end is start or end.")
    b = raw.get("bolts") or {}
    e["bolts"] = {"rows": int(M.num(b.get("rows", 2), "bolt rows", 1, 20)), "cols": int(M.num(b.get("cols", 2), "bolt columns", 1, 6)), "d": M.num(b.get("d", 20), "bolt diameter", 6, 64),
                  "pitch": M.num(b.get("pitch", 70 if t in ("fin", "clip", "bent", "splice", "gusset") else 100), "bolt pitch", 20, 1000), "gauge": M.num(b.get("gauge", 70 if t in ("fin", "gusset") else 100), "bolt gauge", 20, 1000),
                  "grade": str(b.get("grade") or "8.8")[:8]}
    p = raw.get("plate") or {}
    e["plate"] = {"t": M.num(p.get("t", 25 if t == "baseplate" else 10 if t in ("fin", "clip", "bent", "gusset", "splice") else 15), "plate thickness", 3, 200), "w": M.num(p.get("w", 0), "plate width", 0, 3000),
                  "h": M.num(p.get("h", 0), "plate height", 0, 3000), "grade": str(p.get("grade") or "S355")[:20]}
    e["weld"] = M.num(raw.get("weld", 6), "weld size", 0, 50)
    f = raw.get("forces") or {}
    e["forces"] = {"V": M.num(f.get("V", 0), "design shear", -1e5, 1e5), "N": M.num(f.get("N", 0), "design axial force", -1e5, 1e5), "M": M.num(f.get("M", 0), "design moment", -1e5, 1e5)}
    e["edge"] = M.num(raw.get("edge", 40), "edge distance", 10, 300)
    e["gap"] = M.num(raw.get("gap", 10), "gap", 0, 300)
    e["slot"] = M.num(raw.get("slot", 0), "slot length", 0, 200)
    if t == "splice" and raw.get("rise"):
        e["rise"] = M.num(raw["rise"], "height of the splice above the joint", 0, 3000)
    e["grout"] = M.num(raw.get("grout", 0), "grout hole", 0, 300)
    a = raw.get("angle") or {}
    e["angle"] = {"a": M.num(a.get("a", 90), "angle leg", 40, 250), "b": M.num(a.get("b", 90), "angle leg", 40, 250), "t": M.num(a.get("t", 10), "angle thickness", 5, 30)}
    e["stiffeners"] = bool(raw.get("stiffeners", t == "moment"))
    e["field"] = bool(raw.get("field", t in ("splice",)))
    if t in SEATED + ("gusset",) and not e["end"]:
        e["end"] = S._nearest_end(h, mem[1], mem[0]) if t == "gusset" or els[mem[0]]["kind"] == "column" else _beam_end(h, els[mem[0]], els[mem[1]])
    if t == "splice" and kinds == ["beam", "beam"] and not e["end"]:
        e["end"] = _shared_end(h, els[mem[0]], els[mem[1]])
    e["storey"] = els[mem[0]]["storey"]
    e["material"] = "Steel"
    return e


def norm_cuts(raw) -> list:
    if raw in (None, ""):
        return []
    if not isinstance(raw, list) or len([c for c in raw if not (isinstance(c, dict) and c.get("type") == "drill")]) > 8:
        raise M.BuildingError("A member holds up to 8 cuts.")
    out = []
    for c in raw:
        if isinstance(c, dict) and c.get("type") == "drill":
            from app.building import ncread

            out.append(ncread.norm_drill(c))
            continue
        if not isinstance(c, dict) or c.get("type") not in CUTS:
            raise M.BuildingError("A cut is a cope, a notch, an angle or a bevel.")
        from app.building import steelnames

        steelnames.cut(c)
        end = str(c.get("end") or "start")
        if end not in ("start", "end"):
            raise M.BuildingError("A cut is at the start or the end.")
        k = {"type": c["type"], "end": end}
        if c["type"] in ("cope", "notch", "bevel"):
            k["flange"] = str(c.get("flange") or "top")
            if k["flange"] not in ("top", "bottom") + (("both",) if c["type"] == "bevel" else ()):
                raise M.BuildingError("A %s is on the top or bottom flange." % c["type"])
        if c["type"] in ("cope", "notch"):
            k["length"] = M.num(c.get("length", 100), "cut length", 5, 2000)
        if c["type"] == "cope":
            k["depth"] = M.num(c.get("depth", 30), "cope depth", 5, 1000)
            k["radius"] = M.num(c.get("radius", 0), "cope radius", 0, 50)
        if c["type"] == "angle":
            k["web"] = M.num(c.get("web", 0), "web cut angle", -75, 75)
            k["flange_angle"] = M.num(c.get("flange_angle", 0), "flange cut angle", -75, 75)
        if c["type"] == "bevel":
            k["angle"] = M.num(c.get("angle", 45), "bevel angle", 10, 70)
            k["root"] = M.num(c.get("root", 2), "root face", 0, 20)
        out.append(k)
    return out


def _meets(h: dict, support: dict, beam: dict) -> bool:
    a, b = S.axis(h, beam)
    sa, sb = S.axis(h, support)
    for p in (a, b):
        t = _unit(sb - sa)
        s = float(np.dot(p - sa, t))
        if -50.0 <= s <= float(np.linalg.norm(sb - sa)) + 50.0 and np.linalg.norm((sa + t * s - p)[:2]) <= support["profile"]["w"] / 2.0 + 60.0:
            return True
    return False


def _beam_end(h: dict, support: dict, beam: dict) -> str:
    a, b = S.axis(h, beam)
    sa, sb = S.axis(h, support)
    t = _unit(sb - sa)

    def off(p):
        s = float(np.dot(p - sa, t))
        return float(np.linalg.norm((sa + t * s - p)[:2]))
    return "start" if off(a) <= off(b) else "end"


def _shared_end(h: dict, b0: dict, b1: dict) -> str:
    a0, e0 = S.axis(h, b0)
    a1, e1 = S.axis(h, b1)
    return "end" if min(np.linalg.norm(e0 - a1), np.linalg.norm(e0 - e1)) <= min(np.linalg.norm(a0 - a1), np.linalg.norm(a0 - e1)) else "start"


def _i(p: dict) -> dict:
    if p["kind"] == "i":
        return {"d": p["d"], "w": p["w"], "tw": p["tw"], "tf": p["tf"], "r": S.record(p.get("name")).get("r", 0.0), "off": 0.0}
    if p["kind"] == "channel":
        return {"d": p["d"], "w": p["w"], "tw": p["tw"], "tf": p["tf"], "r": S.record(p.get("name")).get("r", p["tf"]), "off": (p["tw"] - p["w"]) / 2.0}
    if p["kind"] == "angle":
        return {"d": p["d"], "w": p["w"], "tw": p["t"], "tf": p["t"], "r": S.record(p.get("name")).get("r", 0.0), "off": (p["t"] - p["w"]) / 2.0}
    t = min(p["w"], p["d"]) / 10.0
    return {"d": p["d"], "w": p["w"], "tw": p["w"] if p["kind"] == "rect" else t, "tf": t, "r": 0.0, "off": 0.0}


def _seat(h: dict, cn: dict) -> dict:
    sup = h["elements"][cn["members"][0]]
    bm = h["elements"][cn["members"][1]]
    ba, bb = S.axis(h, bm)
    p, q = (ba, bb) if cn["end"] == "start" else (bb, ba)
    along = _unit(q - p)
    toward = q - p
    toward[2] = 0.0
    toward = _unit(toward)
    sp = _i(sup["profile"])
    mid = float(p[2])
    if sup["kind"] == "column":
        ca, ct, cside, cup = S.frame(h, sup)
        if abs(float(np.dot(cup, toward))) >= abs(float(np.dot(cside, toward))):
            n = cup if float(np.dot(cup, toward)) >= 0 else -cup
            half, drill, face = sp["d"] / 2.0, sp["tf"], "flange"
        else:
            n = cside if float(np.dot(cside, toward)) >= 0 else -cside
            half, drill, face = (sp["tw"] / 2.0, sp["tw"], "web") if sup["profile"]["kind"] == "i" else (sp["w"] / 2.0, sp["tf"], "flange")
        base = np.array([ca[0], ca[1], p[2]])
        clear = sp["d"] - 2.0 * sp["tf"] - 2.0 * sp["r"] if face == "web" else sp["w"]
    else:
        a2, t2, side2, up2 = S.frame(h, sup)
        n = side2 if float(np.dot(side2, toward)) >= 0 else -side2
        half, drill, face = sp["tw"] / 2.0 + sp["off"] * float(np.dot(side2, n)), sp["tw"], "web"
        s = float(np.dot(p - a2, t2))
        base = a2 + t2 * s
        mid = float(base[2])
        base[2] = p[2]
        clear = sp["d"] - 2.0 * sp["tf"] - 2.0 * sp["r"]
    face_pt = base + n * half
    square = float(np.dot(toward, n))
    if square > 0.2:
        face_pt = np.array([*(p + toward * (float(np.dot(face_pt - p, n)) / square))[:2], face_pt[2]])
    u = _unit(np.cross(Z, n))
    _, bt, bside, bup = S.frame(h, bm)
    bp = _i(bm["profile"])
    return {"support": sup, "beam": bm, "p": p, "along": along, "toward": toward, "n": n, "face": face_pt, "drill": drill, "face_kind": face, "u": u, "v": Z.copy(),
            "clear": clear, "bp": bp, "web": bside * bp["off"], "bside": bside, "bup": bup, "kind": sup["kind"], "mid": mid}


def _trim(p: np.ndarray, along: np.ndarray, plane_pt: np.ndarray, n: np.ndarray) -> float:
    c = float(np.dot(along, n))
    return max(0.0, float(np.dot(plane_pt - p, n)) / c) if abs(c) > 1e-9 else 0.0


def _slants(s: dict) -> tuple:
    """How the face of the support leans against the end of the beam, in degrees: seen on its flange and seen on its web."""
    c = float(np.dot(s["along"], s["n"]))
    return tuple(math.degrees(math.atan2(float(np.dot(s[k], s["n"])), c)) if c > 1e-9 else 0.0 for k in ("bside", "bup"))


def _slant_cut(h: dict, cn: dict) -> dict | None:
    """The cut that makes the end of a beam run along the face it meets, or nothing where the two are square or too flat to join."""
    turn = _slant_cut_of(_seat(h, cn))
    if turn is None:
        return None
    return {"type": "angle", "end": cn["end"], "web": round(turn[1], 3), "flange_angle": round(turn[0], 3)}


def _seat_trim(cn: dict, s: dict, plane_pt: np.ndarray) -> dict:
    """Where the beam ends. An end cut along its support begins at its tip, which lies before the axis reaches the face."""
    c = float(np.dot(s["along"], s["n"]))
    if abs(c) < 1e-9:
        return {cn["end"]: 0.0}
    want = _slant_cut_of(s)
    own = next((q for q in s["beam"].get("cuts") or [] if q["type"] == "angle" and q["end"] == cn["end"]), None)
    if want is None or own is None or abs(own["flange_angle"] - want[0]) > 2.0 or abs(own["web"] - want[1]) > 2.0:
        return {cn["end"]: _trim(s["p"], s["along"], plane_pt, s["n"])}
    return {cn["end"]: float(np.dot(plane_pt - s["p"], s["n"])) / c - cut_lead(s["beam"]["profile"], own)}


def cut_lead(p: dict, c: dict) -> float:
    """How far the tip of an end cut at an angle stands before the axis of the member."""
    return p["w"] / 2.0 * abs(math.tan(math.radians(c["flange_angle"]))) + p["d"] / 2.0 * abs(math.tan(math.radians(c["web"])))


def _slant_cut_of(s: dict) -> tuple | None:
    turn = _slants(s)
    return turn if 3.0 < max(map(abs, turn)) <= 65.0 else None


def over_top(h: dict, s: dict, ph: float) -> tuple:
    """What an end plate loses at its top because the column ends there, and the highest a bolt may sit from the middle of the beam."""
    col = s["support"]
    if s["kind"] != "column":
        return 0.0, math.inf
    top = S.axis(h, col)[1]
    for e in h["elements"].values():
        if e["kind"] == "column" and e is not col and math.dist(e["at"], col["at"]) <= 60.0 and abs(float(S.axis(h, e)[0][2] - top[2])) <= 60.0:
            return 0.0, math.inf
    room = float(top[2] - s["p"][2])
    return max(0.0, ph / 2.0 - room), room


def _blank() -> dict:
    return {"plates": [], "angles": [], "bolts": [], "welds": [], "holes": {}, "marks": {}, "trims": {}}


def _plate(P: dict, cn: dict, c, u, v, n, w: float, hgt: float, t: float, holes: list, outline=None, on: str = "", name: str = "") -> dict:
    pl = {"name": name or "%s-P%d" % (cn["id"], len(P["plates"]) + 1), "c": np.asarray(c, float), "u": _unit(u), "v": _unit(v), "n": _unit(n), "w": float(w), "h": float(hgt), "t": float(t),
          "holes": holes, "outline": outline, "on": on, "grade": cn["plate"]["grade"], "grout": 0.0}
    P["plates"].append(pl)
    return pl


def _world(pl: dict, x: float, y: float, z: float = 0.0) -> np.ndarray:
    return pl["c"] + pl["u"] * x + pl["v"] * y + pl["n"] * z


def _bolts(P: dict, cn: dict, pts: list, n, grip: float) -> None:
    d = cn["bolts"]["d"]
    P["bolts"].append({"pts": [np.asarray(p, float) for p in pts], "n": _unit(n), "grip": float(grip), "d": d, "grade": cn["bolts"]["grade"], "length": bolt_length(d, grip), "field": cn["field"] or cn["type"] not in SINGLE})


def bolt_length(d: float, grip: float) -> float:
    return float(math.ceil((grip + 0.8 * d + 6.0 + 2.5 * max(d / 8.0, 1.5)) / 5.0) * 5.0)


def _hole(P: dict, mid: str, cn: dict, at, normal, depth: float, slot: float = 0.0, along=None) -> None:
    rec = {"at": [float(x) for x in at], "normal": [float(x) for x in _unit(normal)], "d": d0(cn["bolts"]["d"]), "depth": float(depth), "by": cn["id"], "slot": float(slot)}
    if along is not None:
        rec["slot_dir"] = [float(x) for x in _unit(along)]
    P["holes"].setdefault(mid, []).append(rec)


def _weld(P: dict, cn: dict, pts: list, a: float, on: str, part: str, both: bool = True, kind: str = "fillet", length: float = 0.0) -> None:
    if a <= 0:
        return
    pts = [np.asarray(p, float) for p in pts]
    L = length or float(sum(np.linalg.norm(q - p) for p, q in zip(pts, pts[1:])))
    P["welds"].append({"pts": pts, "a": float(a), "kind": kind, "both": both, "field": False, "on": on, "part": part, "length": L * (2 if both else 1)})


def _mark(P: dict, mid: str, poly: list) -> None:
    P["marks"].setdefault(mid, []).append([np.asarray(p, float) for p in poly])


def _profile_loop(bp: dict, c, side, up, kind: str = "i") -> list:
    d, w, tw, tf = bp["d"], bp["w"], bp["tw"], bp["tf"]
    if kind != "i":
        pts = [(-w / 2, -d / 2), (w / 2, -d / 2), (w / 2, d / 2), (-w / 2, d / 2), (-w / 2, -d / 2)]
    else:
        pts = [(-w / 2, -d / 2), (w / 2, -d / 2), (w / 2, -d / 2 + tf), (tw / 2, -d / 2 + tf), (tw / 2, d / 2 - tf), (w / 2, d / 2 - tf), (w / 2, d / 2), (-w / 2, d / 2),
               (-w / 2, d / 2 - tf), (-tw / 2, d / 2 - tf), (-tw / 2, -d / 2 + tf), (-w / 2, -d / 2 + tf), (-w / 2, -d / 2)]
    return [np.asarray(c, float) + side * x + up * y for x, y in pts]


def _grid(cols: int, rows: int, gauge: float, pitch: float) -> list:
    return [((i - (cols - 1) / 2.0) * gauge, (j - (rows - 1) / 2.0) * pitch) for i in range(cols) for j in range(rows)]


def _endplate(h: dict, cn: dict, P: dict, moment: bool) -> None:
    s = _seat(h, cn)
    bo, pl, bp = cn["bolts"], cn["plate"], s["bp"]
    t = pl["t"]
    e = cn["edge"]
    if moment:
        ext = max(2.0 * e + 10.0, 80.0)
        ph = pl["h"] or bp["d"] + 2.0 * ext
        yo = bp["d"] / 2.0 + ext / 2.0
        yi = bp["d"] / 2.0 - bp["tf"] - e
        ys = [yo, yi, -yi, -yo]
        extra = max(0, bo["rows"] - 4)
        ys += [yi - (k + 1) * (2.0 * yi) / (extra + 1) for k in range(extra)]
        gx = max(bo["gauge"], bp["tw"] + 2.0 * (d0(bo["d"]) + 20.0))
        grid = [(sx * gx / 2.0, y) for sx in (-1, 1) for y in ys]
        pw = pl["w"] or max(bp["w"] + 50.0, gx + 2.0 * e)
    else:
        pw = pl["w"] or max(bp["w"] + 50.0, bo["gauge"] * (bo["cols"] - 1) + 2.0 * e)
        ph = pl["h"] or max(bp["d"] + 60.0, bo["pitch"] * (bo["rows"] - 1) + 2.0 * e)
        grid = _grid(bo["cols"], bo["rows"], bo["gauge"], bo["pitch"])
    lost, room = over_top(h, s, ph)
    if lost > 0.5:
        ph -= lost
        grid = [(x, y + lost / 2.0) for x, y in grid if y <= room - 1.2 * d0(bo["d"])]
        if not grid or ph < bp["d"] / 2.0:
            raise DetailError("The column ends too low for this end plate.")
    else:
        lost = 0.0
    c = s["face"] + s["n"] * (t / 2.0) - s["v"] * (lost / 2.0)
    plate = _plate(P, cn, c, s["u"], s["v"], s["n"], pw, ph, t, [{"x": x, "y": y, "d": d0(bo["d"]), "slot": 0.0} for x, y in grid], on=s["beam"]["id"])
    _bolts(P, cn, [_world(plate, x, y, t / 2.0) for x, y in grid], -s["n"], t + s["drill"])
    for x, y in grid:
        _hole(P, s["support"]["id"], cn, _world(plate, x, y, -t / 2.0), -s["n"], s["drill"])
    beam_c = s["face"] + s["n"] * t
    _weld(P, cn, _profile_loop(bp, beam_c, s["u"], s["v"], s["beam"]["profile"]["kind"]), cn["weld"], s["beam"]["id"], plate["name"], both=False)
    P["trims"][s["beam"]["id"]] = _seat_trim(cn, s, beam_c)
    if moment and cn["stiffeners"] and s["kind"] == "column" and s["face_kind"] == "flange" and s["support"]["profile"]["kind"] == "i":
        col = s["support"]
        cp = _i(col["profile"])
        ca, ct, cside, cup = S.frame(h, col)
        ow = (cp["w"] - cp["tw"]) / 2.0 - 2.0
        ln = cp["d"] - 2.0 * cp["tf"]
        st = max(math.ceil(bp["tf"] / 5.0) * 5.0, 8.0)
        for zf in (s["p"][2] + bp["d"] / 2.0 - bp["tf"] / 2.0, s["p"][2] - bp["d"] / 2.0 + bp["tf"] / 2.0):
            for sg in (-1.0, 1.0):
                cc = np.array([ca[0], ca[1], zf]) + cside * sg * (cp["tw"] / 2.0 + ow / 2.0)
                sp_ = _plate(P, cn, cc, cup, cside, Z, ln, ow, st, [], on=col["id"], name="%s-S%d" % (cn["id"], len(P["plates"]) + 1))
                if sg > 0:
                    edge = [_world(sp_, x, -ow / 2.0, z) for x, z in ((-ln / 2.0, -st / 2.0), (ln / 2.0, -st / 2.0), (ln / 2.0, st / 2.0), (-ln / 2.0, st / 2.0), (-ln / 2.0, -st / 2.0))]
                    _mark(P, col["id"], edge)
                _weld(P, cn, [_world(sp_, -ln / 2.0, -ow / 2.0), _world(sp_, -ln / 2.0, ow / 2.0), _world(sp_, ln / 2.0, ow / 2.0), _world(sp_, ln / 2.0, -ow / 2.0)], cn["weld"], col["id"], sp_["name"])


def web_room(s: dict, end: str, reach: float) -> tuple:
    """Lowest and highest place of a plate on the web of a beam, from its axis at the support: clear of the flanges and copes of the beam along `reach`, and of the flanges of a beam that carries it."""
    p, cuts = s["beam"]["profile"], {c["flange"]: c for c in s["beam"].get("cuts") or [] if c["type"] == "cope" and c["end"] == end}
    edge = s["bp"]["tf"] + s["bp"]["r"] if p["kind"] in ("i", "channel") else 0.0
    up, down = (p["d"] / 2.0 - max(edge, cuts[f]["depth"] if f in cuts else 0.0) for f in ("top", "bottom"))
    tilt = math.asin(max(-0.95, min(0.95, float(s["along"][2]))))
    near = float(np.linalg.norm((s["face"] - s["p"])[:2]))
    rises = (near * math.tan(tilt), (near + reach) * math.tan(tilt))
    lo, hi = max(rises) - down / math.cos(tilt), min(rises) + up / math.cos(tilt)
    if s["kind"] == "beam":
        mid = s["mid"] - float(s["p"][2])
        lo, hi = max(lo, mid - s["clear"] / 2.0 + 1.0), min(hi, mid + s["clear"] / 2.0 - 1.0)
    return lo, hi


def plate_shift(s: dict, end: str, high: float, reach: float) -> float:
    """How far a plate moves up or down from the axis of its beam to stay clear of flanges; one that has no room stays in the middle of what there is."""
    lo, hi = web_room(s, end, reach)
    if hi - lo < high:
        return (lo + hi) / 2.0
    return min(max(0.0, lo + high / 2.0), hi - high / 2.0)


def fin_side(s: dict) -> np.ndarray:
    return -s["bside"] if s["bp"]["off"] else s["bside"] if float(np.dot(s["bside"], s["u"])) >= 0 else -s["bside"]


def fin_start(cn: dict, s: dict, side: np.ndarray) -> tuple:
    """Where along the beam a fin plate begins, so that its corner touches the support it meets at a slant, and how far behind that its first bolts lie, to be clear of the end of the web."""
    c, near, tw, t = float(np.dot(s["toward"], s["n"])), cn["gap"] + cn["edge"], s["bp"]["tw"], cn["plate"]["t"]
    if c < 0.2 or c > 0.9999:
        return 0.0, near
    start = max(-float(np.dot(s["web"] + side * k, s["n"])) / c for k in (tw / 2.0, tw / 2.0 + t))
    return start, max(near, math.ceil((cn["gap"] / c + tw / 2.0 * math.sqrt(1.0 / (c * c) - 1.0) + cn["edge"] - start) / 5.0 - 1e-6) * 5.0)


def _fin(h: dict, cn: dict, P: dict) -> None:
    s = _seat(h, cn)
    bo, pl, bp = cn["bolts"], cn["plate"], s["bp"]
    t, e, gap = pl["t"], cn["edge"], cn["gap"]
    H = pl["h"] or (bo["rows"] - 1) * bo["pitch"] + 2.0 * e
    side = fin_side(s)
    off = bp["tw"] / 2.0 + t / 2.0
    start, first = fin_start(cn, s, side)
    W = pl["w"] or first + e + (bo["cols"] - 1) * bo["gauge"] + cn["slot"]
    c = s["face"] + s["web"] + s["toward"] * (W / 2.0 + start) + side * off + Z * plate_shift(s, cn["end"], H, W + start)
    xs = [first + cn["slot"] / 2.0 + i * bo["gauge"] - W / 2.0 for i in range(bo["cols"])]
    ys = [(j - (bo["rows"] - 1) / 2.0) * bo["pitch"] for j in range(bo["rows"])]
    plate = _plate(P, cn, c, s["toward"], Z, side, W, H, t, [{"x": x, "y": y, "d": d0(bo["d"]), "slot": cn["slot"], "dir": "u"} for x in xs for y in ys], on=s["support"]["id"])
    _bolts(P, cn, [_world(plate, x, y, t / 2.0) for x in xs for y in ys], -side, t + bp["tw"])
    for x in xs:
        for y in ys:
            _hole(P, s["beam"]["id"], cn, _world(plate, x, y, -t / 2.0), -side, bp["tw"])
    a0, a1 = _world(plate, -W / 2.0, -H / 2.0), _world(plate, -W / 2.0, H / 2.0)
    _weld(P, cn, [a0, a1], cn["weld"], s["support"]["id"], plate["name"])
    _mark(P, s["support"]["id"], [a0 - side * t / 2.0, a1 - side * t / 2.0, a1 + side * t / 2.0, a0 + side * t / 2.0, a0 - side * t / 2.0])
    P["trims"][s["beam"]["id"]] = _seat_trim(cn, s, s["face"] + s["n"] * gap)


def _clip(h: dict, cn: dict, P: dict) -> None:
    s = _seat(h, cn)
    bo, bp, ang = cn["bolts"], s["bp"], cn["angle"]
    la, lb, t, gap, e = ang["a"], ang["b"], ang["t"], cn["gap"], cn["edge"]
    H = (bo["rows"] - 1) * bo["pitch"] + 2.0 * e
    ys = [(j - (bo["rows"] - 1) / 2.0) * bo["pitch"] for j in range(bo["rows"])]
    side = s["bside"] if float(np.dot(s["bside"], s["u"])) >= 0 else -s["bside"]
    ya = gap + (la - gap + t) / 2.0
    yb = (lb + t) / 2.0
    web_pts = []
    for k, sg in enumerate((1.0, -1.0)):
        sd = side * sg
        name = "%s-A%d" % (cn["id"], k + 1)
        heel = s["face"] + s["web"] + sd * (bp["tw"] / 2.0) + Z * plate_shift(s, cn["end"], H, la)
        P["angles"].append({"name": name, "heel": heel, "a": s["n"], "b": sd, "up": Z.copy(), "la": la, "lb": lb, "t": t, "L": H, "grade": cn["plate"]["grade"],
                            "holes_a": [(y + H / 2.0, ya) for y in ys], "holes_b": [(y + H / 2.0, yb) for y in ys], "d": d0(bo["d"])})
        pb = [heel + sd * yb + Z * y + s["n"] * t for y in ys]
        _bolts(P, cn, pb, -s["n"], t + s["drill"])
        for y in ys:
            _hole(P, s["support"]["id"], cn, heel + sd * yb + Z * y, -s["n"], s["drill"])
        if sg > 0:
            web_pts = [heel + s["n"] * ya + Z * y + sd * t for y in ys]
    _bolts(P, cn, web_pts, -side, 2.0 * t + bp["tw"])
    for p in web_pts:
        _hole(P, s["beam"]["id"], cn, p - side * t, -side, bp["tw"])
    P["trims"][s["beam"]["id"]] = {cn["end"]: _trim(s["p"], s["along"], s["face"] + s["n"] * gap, s["n"])}


def flat_bend(angle: float, r: float, t: float) -> float:
    k = max(0.0, min(1.0, 0.65 + 0.5 * math.log10(max(r / t, 0.05)))) if r < 5.0 * t else 1.0
    return math.radians(angle) * (r + k * t / 2.0)


def _bent(h: dict, cn: dict, P: dict) -> None:
    s = _seat(h, cn)
    bo, bp = cn["bolts"], s["bp"]
    t, e, gap = cn["plate"]["t"], cn["edge"], cn["gap"]
    if s["bside"][2] ** 2 > 0.01:
        raise DetailError("A bent plate carries a level beam.")
    r = max(1.5 * t, 6.0)
    out = _unit([s["along"][0], s["along"][1], 0.0])
    lean = float(np.dot(out, s["u"]))
    u = s["u"] if lean <= 0 else -s["u"]
    turn = math.degrees(math.acos(max(-1.0, min(1.0, -float(np.dot(out, u))))))
    if not 25.0 <= turn <= 150.0:
        raise DetailError("A bent plate folds between 25 and 150 degrees; this beam meets its support too flat.")
    side = _unit(s["bside"]) if float(np.dot(s["bside"], u)) >= 0 else -_unit(s["bside"])
    back = (r + t) * math.tan(math.radians(turn / 2.0))
    n = s["n"]
    heel_off = bp["tw"] / 2.0 / max(math.sin(math.radians(turn)), 0.3)
    heel = s["face"] + u * heel_off
    H = (bo["rows"] - 1) * bo["pitch"] + 2.0 * e
    cols = min(bo["cols"], 2)
    first = max(back + d0(bo["d"]) / 2.0 + 0.75 * bo["d"], gap / max(math.sin(math.radians(turn)), 0.3) + e)
    web_x = [first + i * bo["gauge"] for i in range(cols)]
    sup_x = max(back + 1.3 * bo["d"], 45.0)
    la, lb = web_x[-1] + e, sup_x + e
    flat = flat_bend(turn, r, t)
    fa, fb = la - back, lb - back
    W = fb + flat + fa
    ys = [(j - (bo["rows"] - 1) / 2.0) * bo["pitch"] for j in range(bo["rows"])]
    d = d0(bo["d"])
    holes = [{"x": lb - sup_x - W / 2.0, "y": y, "d": d, "slot": 0.0} for y in ys] + [{"x": fb + flat + (x - back) - W / 2.0, "y": y, "d": d, "slot": 0.0} for x in web_x for y in ys]
    pl = _plate(P, cn, heel + out * (la / 2.0) + side * (t / 2.0), out, Z, side, W, H, t, holes, on=s["support"]["id"])
    pl["fold"] = {"x": fb + flat / 2.0, "angle": turn, "r": r, "legs": [{"c": heel + u * (lb / 2.0) + n * (t / 2.0), "u": u, "v": Z.copy(), "n": n, "w": lb, "h": H, "holes": [(sup_x - lb / 2.0, y) for y in ys]},
                                                                         {"c": heel + out * (la / 2.0) + side * (t / 2.0), "u": out, "v": Z.copy(), "n": side, "w": la, "h": H, "holes": [(x - la / 2.0, y) for x in web_x for y in ys]}]}
    leg_s, leg_w = pl["fold"]["legs"]
    at = [leg_s["c"] + u * x + Z * y + n * (t / 2.0) for x, y in leg_s["holes"]]
    _bolts(P, cn, at, -n, t + s["drill"])
    for p in at:
        _hole(P, s["support"]["id"], cn, p - n * t, -n, s["drill"])
    web = [leg_w["c"] + out * x + Z * y + side * (t / 2.0) for x, y in leg_w["holes"]]
    _bolts(P, cn, web, -side, t + bp["tw"])
    for p in web:
        _hole(P, s["beam"]["id"], cn, p - side * t, -side, bp["tw"])
    P["trims"][s["beam"]["id"]] = {cn["end"]: _trim(s["p"], s["along"], s["face"] + n * gap, n)}


def _base(h: dict, cn: dict, P: dict, cap: bool) -> None:
    col = h["elements"][cn["members"][0]]
    bo, pl = cn["bolts"], cn["plate"]
    ca, ct, cside, cup = S.frame(h, col)
    _, cb = S.axis(h, col)
    cp = col["profile"]
    t = pl["t"]
    pw = pl["w"] or max(cp["w"], cp["d"]) + (160.0 if not cap else 40.0)
    ph = pl["h"] or (pw if not cap else cp["d"] + 40.0)
    n = -ct if not cap else ct
    c = (ca if not cap else cb) + n * (t / 2.0)
    nr, nc = max(bo["rows"], 2), max(bo["cols"], 2)
    edge = 50.0 if not cap else cn["edge"]
    grid = [((i - (nc - 1) / 2.0) * (pw - 2 * edge) / max(nc - 1, 1), (j - (nr - 1) / 2.0) * (ph - 2 * edge) / max(nr - 1, 1)) for i in range(nc) for j in range(nr)]
    plate = _plate(P, cn, c, cside, cup, n, pw, ph, t, [{"x": x, "y": y, "d": d0(bo["d"]) + (4.0 if not cap else 0.0), "slot": 0.0} for x, y in grid], on=col["id"])
    plate["grout"] = cn["grout"]
    if not cap:
        _bolts(P, cn, [_world(plate, x, y, -t / 2.0) for x, y in grid], ct * -1.0, t + 300.0)
        P["bolts"][-1]["anchor"] = True
    seat = ca if not cap else cb
    _weld(P, cn, _profile_loop(_i(cp), seat, cside, cup, cp["kind"]), cn["weld"], col["id"], plate["name"], both=False)


def _splice(h: dict, cn: dict, P: dict) -> None:
    m0, m1 = (h["elements"][m] for m in cn["members"])
    if m0["profile"]["kind"] != "i" or m1["profile"]["kind"] != "i":
        raise DetailError("A splice joins two I-section members.")
    bo, t, e, gap = cn["bolts"], cn["plate"]["t"], cn["edge"], cn["gap"]
    a, ax, side, up = S.frame(h, m0)
    rise = cn.get("rise", 0.0) if m0["kind"] == "column" else 0.0
    if m0["kind"] == "column":
        J = S.axis(h, m0)[1] + ax * rise
        ends = {m0["id"]: "end", m1["id"]: "start"}
    else:
        a0, b0 = S.axis(h, m0)
        J = b0 if cn["end"] == "end" else a0
        if cn["end"] == "start":
            ax = -ax
        a1, b1 = S.axis(h, m1)
        ends = {m0["id"]: cn["end"] or "end", m1["id"]: "start" if np.linalg.norm(a1 - J) <= np.linalg.norm(b1 - J) else "end"}
    bp = _i(m0["profile"])
    rows = bo["rows"]
    Lf = gap + 2.0 * (2.0 * e + (rows - 1) * bo["pitch"])
    xs = [k * (gap / 2.0 + e + r * bo["pitch"]) for k in (-1.0, 1.0) for r in range(rows)]
    owner = lambda x: m0["id"] if x < 0 else m1["id"]
    gx = min(bo["gauge"], bp["w"] - 2.0 * e)
    ys = [(i - (max(bo["cols"], 2) - 1) / 2.0) * gx / max(max(bo["cols"], 2) - 1, 1) for i in range(max(bo["cols"], 2))]
    for sg in (1.0, -1.0):
        nrm = up * sg
        c = J + nrm * (bp["d"] / 2.0 + t / 2.0)
        plate = _plate(P, cn, c, ax, side, nrm, Lf, bp["w"], t, [{"x": x, "y": y, "d": d0(bo["d"]), "slot": 0.0} for x in xs for y in ys])
        _bolts(P, cn, [_world(plate, x, y, t / 2.0) for x in xs for y in ys], -nrm, t + bp["tf"])
        for x in xs:
            for y in ys:
                _hole(P, owner(x), cn, _world(plate, x, y, -t / 2.0), -nrm, bp["tf"])
    hw = bp["d"] - 2.0 * bp["tf"] - 2.0 * bp["r"] - 10.0
    wr = max(1, int((hw - 2.0 * e) // bo["pitch"]) + 1)
    wy = [(j - (wr - 1) / 2.0) * bo["pitch"] for j in range(wr)]
    for sg in (1.0, -1.0):
        nrm = side * sg
        c = J + nrm * (bp["tw"] / 2.0 + t / 2.0)
        _plate(P, cn, c, ax, up, nrm, Lf, hw, t, [{"x": x, "y": y, "d": d0(bo["d"]), "slot": 0.0} for x in xs for y in wy])
    web = P["plates"][-2]
    _bolts(P, cn, [_world(web, x, y, t / 2.0) for x in xs for y in wy], -side, 2.0 * t + bp["tw"])
    for x in xs:
        for y in wy:
            _hole(P, owner(x), cn, _world(web, x, y, -t / 2.0), -side, bp["tw"])
    for mid, end in ends.items():
        P["trims"][mid] = {end: gap / 2.0 + (rise if mid == m1["id"] else -rise)}


GUSSETED = ("i", "channel", "angle")


def back_mark(leg: float) -> float:
    """Where the row of holes lies in the leg of an angle, from its heel."""
    return round(0.55 * leg / 5.0) * 5.0


def _gusset(h: dict, cn: dict, P: dict) -> None:
    col, br = (h["elements"][m] for m in cn["members"])
    kind = br["profile"]["kind"]
    if kind not in GUSSETED:
        raise DetailError("A gusset bolts to a brace of an I-section, a channel or an angle.")
    s = _seat(h, {**cn, "members": [col["id"], br["id"]]})
    bo, t, e = cn["bolts"], cn["plate"]["t"], cn["edge"]
    bp = s["bp"]
    along = s["along"]
    c_n = float(np.dot(along, s["n"]))
    if c_n < 0.2:
        raise DetailError("The brace runs along the column face; a gusset needs it to leave the face.")
    lam_f = (float(np.dot(s["face"] - s["p"], s["n"])) + web_depth(s)) / c_n
    lam0 = lam_f + (bp["d"] / 2.0 * abs(float(np.dot(s["bup"], s["n"]))) + bp["w"] / 2.0 * abs(float(np.dot(s["bside"], s["n"])))) / c_n + e + 30.0
    side = s["bside"] if float(np.dot(s["bside"], s["u"])) >= 0 else -s["bside"]
    if kind != "i":
        side = -s["bside"]
    face = bp["tw"] / 2.0 + abs(bp["off"])
    off = face + t / 2.0
    start = max(-float(np.dot(side * k, s["n"])) / float(np.dot(s["toward"], s["n"])) for k in (face, face + t))
    cols, gx = gusset_grid(br["profile"], cn)
    line = back_mark(bp["d"]) - bp["d"] / 2.0 if kind == "angle" else 0.0
    pts = []
    for r in range(bo["rows"]):
        for k in range(cols):
            pts.append(s["p"] + along * (lam0 + r * bo["pitch"]) + s["bup"] * (line + (k - (cols - 1) / 2.0) * gx))
    origin = s["face"] + side * off
    u = s["toward"]
    flat = lambda v: (float(np.dot(v, u)), float(np.dot(v, Z)))
    loc = [flat(p - s["face"]) for p in pts]
    ways = [flat(along * e * i + s["bup"] * e * j) if kind == "i" else (e * i, e * j) for i in (1, -1) for j in (1, -1)]
    ring = [(x + dx, y + dy) for x, y in loc for dx, dy in ways]
    ys = [y for _, y in ring]
    if kind == "i":
        c_, s_ = flat(along)
        back = min(x * c_ + y * s_ for x, y in ring)
        ends = sorted(((x, y) for x, y in ring if x * c_ + y * s_ < back + 1e-6), key=lambda q: q[1])
        low, high = ends[0][1] - 20.0, ends[-1][1] + 20.0
        if abs(s_) > 0.01:
            x, y = ends[-1] if s_ > 0 else ends[0]
            line = y - (x - start) * s_ / c_
            low, high = (min(low, line - 2.0 * e), line) if s_ > 0 else (line, max(high, line + 2.0 * e))
        ring += [(start, low), (start, high)]
    else:
        ring += [(start, min(ys) - 20.0), (start, max(ys) + 20.0)]
    feet = [y for _, y in ring[-2:]]
    hull = _hull(ring)
    xs_, ys_ = [p[0] for p in hull], [p[1] for p in hull]
    cx, cy = (min(xs_) + max(xs_)) / 2.0, (min(ys_) + max(ys_)) / 2.0
    outline = [(x - cx, y - cy) for x, y in hull]
    c = origin + u * cx + Z * cy
    holes = [{"x": x - cx, "y": y - cy, "d": d0(bo["d"]), "slot": 0.0} for x, y in loc]
    plate = _plate(P, cn, c, u, Z, side, max(xs_) - min(xs_), max(ys_) - min(ys_), t, holes, outline=outline + [outline[0]], on=col["id"])
    _bolts(P, cn, [_world(plate, hh["x"], hh["y"], t / 2.0) for hh in holes], -side, t + bp["tw"])
    for p in pts:
        _hole(P, br["id"], cn, p + side * face, -side, bp["tw"])
    a0, a1 = (s["face"] + side * off + u * start + Z * y for y in feet)
    _weld(P, cn, [a0, a1], cn["weld"], col["id"], plate["name"])
    _mark(P, col["id"], [a0 - side * t / 2.0, a1 - side * t / 2.0, a1 + side * t / 2.0, a0 + side * t / 2.0, a0 - side * t / 2.0])
    P["trims"][br["id"]] = {cn["end"]: max(0.0, lam0 - e - (0.0 if kind == "i" else 15.0))}


def web_depth(s: dict) -> float:
    """How far a member that comes to the web of a column at a slant, or is too wide for it, stays away from the web: to the tips of the flanges."""
    c = s["support"]["profile"]
    if s["kind"] != "column" or s["face_kind"] != "web" or c["kind"] != "i" or (float(np.dot(s["toward"], s["n"])) > 0.9986 and s["bp"]["w"] < s["clear"] - 4.0):
        return 0.0
    return (c["w"] - c["tw"]) / 2.0


def gusset_grid(p: dict, cn: dict) -> tuple:
    """Columns of bolts in a gusset and the distance between them that the brace has room for; the plate of an I-section lies between its flanges."""
    if p["kind"] == "angle" or cn["bolts"]["cols"] < 2:
        return 1, 0.0
    bp, d = _i(p), d0(cn["bolts"]["d"])
    gx = min(cn["bolts"]["gauge"], bp["d"] - 2.0 * (bp["tf"] + bp["r"]) - (2.0 * cn["edge"] + 2.0 if p["kind"] == "i" else 2.0 * d))
    return (2, gx) if gx >= 2.4 * d else (1, 0.0)


def _hull(pts: list) -> list:
    p = sorted(set((round(x, 6), round(y, 6)) for x, y in pts))
    if len(p) < 3:
        return p

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lo, hi = [], []
    for q in p:
        while len(lo) >= 2 and cross(lo[-2], lo[-1], q) <= 0:
            lo.pop()
        lo.append(q)
    for q in reversed(p):
        while len(hi) >= 2 and cross(hi[-2], hi[-1], q) <= 0:
            hi.pop()
        hi.append(q)
    return lo[:-1] + hi[:-1]


def parts(h: dict, cn: dict) -> dict:
    P = _blank()
    t = cn["type"]
    if t in ("endplate", "moment"):
        _endplate(h, cn, P, t == "moment")
    elif t == "fin":
        _fin(h, cn, P)
    elif t == "clip":
        _clip(h, cn, P)
    elif t == "bent":
        _bent(h, cn, P)
    elif t in ("baseplate", "cap"):
        _base(h, cn, P, t == "cap")
    elif t == "splice":
        _splice(h, cn, P)
    elif t == "gusset":
        _gusset(h, cn, P)
    return P


def all_parts(h: dict) -> dict:
    return steelhold.kept(h, "parts", lambda: _all_parts(h))


def _stamp(what):
    """Tells one state of the model from another; the plain values are packed, which is much faster than writing them out."""
    try:
        return hash(marshal.dumps(what, 2))
    except ValueError:
        return hash(repr(what))


def _all_parts(h: dict) -> dict:
    cns = [e for e in h["elements"].values() if e["kind"] == "connection" and M.visible(h, e)]
    if not cns:
        return {}
    ids = sorted({m for c in cns for m in c["members"]})
    sig = _stamp((cns, [h["elements"].get(m) for m in ids], h.get("storeys")))
    hit = _CACHE.get(id(h))
    if hit and hit[0] == sig:
        return hit[1]
    out = {}
    for c in cns:
        try:
            out[c["id"]] = parts(h, c)
        except (KeyError, ValueError, IndexError):
            continue
    _CACHE.clear()
    _CACHE[id(h)] = (sig, out)
    return out


def holes(h: dict) -> dict:
    return steelhold.kept(h, "holes", lambda: _holes(h))


def _holes(h: dict) -> dict:
    out: dict = {}
    for P in all_parts(h).values():
        for mid, hl in P["holes"].items():
            out.setdefault(mid, []).extend(hl)
    own = [e for e in h["elements"].values() if e["kind"] in ("column", "beam") and any(c["type"] == "drill" for c in e.get("cuts") or [])]
    if own:
        from app.building import ncread

        for e in own:
            out.setdefault(e["id"], []).extend(ncread.drilled(h, e))
    return out


def trims(h: dict) -> dict:
    return steelhold.kept(h, "trims", lambda: _trims(h))


def _trims(h: dict) -> dict:
    found: dict = {}
    for P in all_parts(h).values():
        for mid, ends in P["trims"].items():
            for end, v in ends.items():
                found.setdefault(mid, {}).setdefault(end, []).append(v)
    return {mid: {end: max(ends.get(end) or [0.0]) for end in ("start", "end")} for mid, ends in found.items()}


def cut_axis(h: dict, e: dict) -> tuple:
    a, b = S.axis(h, e)
    tr = trims(h).get(e["id"])
    if not tr:
        return a, b
    t = _unit(b - a)
    return a + t * tr["start"], b - t * tr["end"]


def solid(h: dict, cn: dict, plates: bool = True, bolts: bool = True, group: int = -1):
    import manifold3d as mf

    P = all_parts(h).get(cn["id"]) or parts(h, cn)
    if not plates:
        P = {**P, "plates": [], "angles": []}
    if not bolts:
        P = {**P, "bolts": []}
    elif group >= 0:
        P = {**P, "bolts": [P["bolts"][group]]}
    body = None

    def place(m, c, u, v, n):
        T = np.eye(4)
        T[0:3, 0], T[0:3, 1], T[0:3, 2], T[0:3, 3] = u, v, n, c
        return m.transform(T[0:3, :])

    def add(m):
        nonlocal body
        body = m if body is None else body + m
    for pl in P["plates"]:
        if pl.get("fold"):
            for leg in pl["fold"]["legs"]:
                m = mf.Manifold.cube([leg["w"], leg["h"], pl["t"]], True)
                for x, y in leg["holes"]:
                    m = m - mf.Manifold.cylinder(pl["t"] * 3.0, pl["holes"][0]["d"] / 2.0, pl["holes"][0]["d"] / 2.0, 20, True).translate([x, y, 0.0])
                add(place(m, leg["c"], leg["u"], leg["v"], leg["n"]))
            continue
        if pl["outline"]:
            m = mf.Manifold.extrude(mf.CrossSection([[(float(x), float(y)) for x, y in pl["outline"][:-1]]]), pl["t"]).translate([0.0, 0.0, -pl["t"] / 2.0])
        else:
            m = mf.Manifold.cube([pl["w"], pl["h"], pl["t"]], True)
        for hh in pl["holes"]:
            r = hh["d"] / 2.0
            cut = mf.Manifold.cylinder(pl["t"] * 3.0, r, r, 20, True).translate([hh["x"], hh["y"], 0.0])
            if hh.get("slot"):
                cut = cut + mf.Manifold.cube([hh["slot"], hh["d"], pl["t"] * 3.0], True).translate([hh["x"], hh["y"], 0.0]) + mf.Manifold.cylinder(pl["t"] * 3.0, r, r, 20, True).translate([hh["x"] + hh["slot"] / 2.0, hh["y"], 0.0]) \
                    + mf.Manifold.cylinder(pl["t"] * 3.0, r, r, 20, True).translate([hh["x"] - hh["slot"] / 2.0, hh["y"], 0.0])
            m = m - cut
        if pl.get("grout"):
            m = m - mf.Manifold.cylinder(pl["t"] * 3.0, pl["grout"] / 2.0, pl["grout"] / 2.0, 32, True)
        add(place(m, pl["c"], pl["u"], pl["v"], pl["n"]))
    for an in P["angles"]:
        leg_a = mf.Manifold.cube([an["la"], an["t"], an["L"]], False)
        leg_b = mf.Manifold.cube([an["t"], an["lb"], an["L"]], False)
        m = leg_a + leg_b
        for z, y in an["holes_a"]:
            m = m - mf.Manifold.cylinder(an["t"] * 3.0, an["d"] / 2.0, an["d"] / 2.0, 20, True).rotate([90.0, 0.0, 0.0]).translate([y, an["t"] / 2.0, z])
        for z, y in an["holes_b"]:
            m = m - mf.Manifold.cylinder(an["t"] * 3.0, an["d"] / 2.0, an["d"] / 2.0, 20, True).rotate([0.0, 90.0, 0.0]).translate([an["t"] / 2.0, y, z])
        add(place(m, an["heel"] - an["up"] * (an["L"] / 2.0), an["a"], an["b"], an["up"]))
    for g in P["bolts"]:
        r = g["d"] / 2.0
        for p in g["pts"]:
            shank = mf.Manifold.cylinder(g["length"], r * 0.95, r * 0.95, 16, False)
            head = mf.Manifold.cylinder(g["d"] * 0.65, g["d"] * 0.9, g["d"] * 0.9, 6, False).translate([0.0, 0.0, -g["d"] * 0.65])
            nut = mf.Manifold.cylinder(g["d"] * 0.8, g["d"] * 0.9, g["d"] * 0.9, 6, False).translate([0.0, 0.0, g["grip"]])
            n = g["n"]
            x = _unit(np.cross(Z, n)) if abs(float(np.dot(Z, n))) < 0.99 else np.array([1.0, 0.0, 0.0])
            y = np.cross(n, x)
            add(place(shank + head + nut, p, x, y, n))
    return body


def bolt_list(h: dict, cn: dict) -> list:
    P = all_parts(h).get(cn["id"]) or parts(h, cn)
    rows: dict = {}
    for g in P["bolts"]:
        k = ("M%g" % g["d"], g["grade"], g["length"], bool(g.get("anchor")))
        rows[k] = rows.get(k, 0) + len(g["pts"])
    return [{"size": k[0], "grade": k[1], "length": k[2], "anchor": k[3], "count": n} for k, n in sorted(rows.items())]


def plate_mass(pl: dict) -> float:
    area = _area(pl["outline"]) if pl["outline"] else pl["w"] * pl["h"]
    return area * pl["t"] * 1e-9 * S.DENSITY


def _area(loop: list) -> float:
    return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(loop, loop[1:]))) / 2.0


def beam_joints(h: dict, tol: float = 60.0) -> list:
    beams = [e for e in h["elements"].values() if e["kind"] == "beam" and S.framing(h, e)]
    out = []
    if not beams:
        return out
    lines = [S.axis(h, e) for e in beams]
    from_, to = (np.array([q[k] for q in lines]) for k in (0, 1))
    long = np.linalg.norm(to - from_, axis=1)
    way = (to - from_) / np.maximum(long, 1e-12)[:, None]
    wide, deep = (np.array([e["profile"][k] / 2.0 for e in beams]) for k in ("w", "d"))
    for k, (sec, (a, b)) in enumerate(zip(beams, lines)):
        steep = abs(float(b[2] - a[2])) > 0.25 * float(np.linalg.norm((b - a)[:2]))
        for end, p in (("start", a), ("end", b)):
            s = np.einsum("ij,ij->i", p - from_, way)
            off = from_ + way * s[:, None] - p
            near = (tol < s) & (s < long - tol) & (np.hypot(off[:, 0], off[:, 1]) <= wide + tol) & (np.abs(off[:, 2]) <= deep) & (np.abs(way @ way[k]) < 0.98)
            near[k] = False
            for i in np.nonzero(near)[0]:
                lean = abs(float(way[i] @ way[k]))
                out.append({"primary": beams[i]["id"], "beam": sec["id"], "end": end, "at": p.tolist(), "turn": round(math.degrees(math.asin(min(lean, 1.0))), 1), "steep": steep})
    return out


def column_stacks(h: dict, tol: float = 60.0) -> list:
    cols = [e for e in h["elements"].values() if e["kind"] == "column" and S.framing(h, e)]
    out = []
    for lo in cols:
        _, top = S.axis(h, lo)
        for up in cols:
            if up is lo:
                continue
            base, _ = S.axis(h, up)
            if np.linalg.norm((base - top)[:2]) <= tol and abs(float(base[2] - top[2])) <= tol:
                out.append({"lower": lo["id"], "upper": up["id"]})
    return out


def _is_brace(h: dict, e: dict) -> bool:
    a, b = S.axis(h, e)
    run = float(np.linalg.norm((b - a)[:2]))
    return abs(float(b[2] - a[2])) > math.tan(math.radians(15.0)) * max(run, 1e-9)


DEFAULT_RULES = {"beam_column": "fin", "beam_beam": "fin", "braces": True, "bases": True, "caps": True, "splices": True, "moment_columns": []}


def autopilot(h: dict, rules: dict | None = None) -> dict:
    from app.building import steelnames

    steelnames.check("autopilot", rules or {})
    r = {**DEFAULT_RULES, **(rules or {})}
    if r["beam_column"] not in SEATED or r["beam_beam"] not in ("fin", "clip", "endplate"):
        raise DetailError("Beam to column is a fin plate, end plate, extended end plate or clip angles; beam to beam is a fin plate, end plate or clip angles.")
    els = h["elements"]
    have = set()
    for c in els.values():
        if c["kind"] == "connection":
            have.add((c["type"] in SINGLE and c["type"], tuple(c["members"]), c.get("end", "")))
            have.add(("any", tuple(sorted(c["members"])), c.get("end", "")))
    made: dict = {}
    copes = 0
    skipped, plated = [], []

    def place(raw, key):
        if ("any", tuple(sorted(raw["members"])), raw.get("end", "")) in have or key in have:
            return
        try:
            e = M.add(h, {"kind": "connection", **raw})
        except M.BuildingError as err:
            skipped.append({"members": raw["members"], "why": str(err)})
            return
        if e["type"] in ("fin", "clip"):
            plated.append(e["id"])
        have.add(("any", tuple(sorted(e["members"])), e.get("end", "")))
        made[e["type"]] = made.get(e["type"], 0) + 1
        cut_slant(h, e)
    stacks = column_stacks(h)
    uppers = {s["upper"] for s in stacks}
    lowers = {s["lower"] for s in stacks}
    if r["bases"]:
        for c in [c for c in els.values() if c["kind"] == "column" and S.framing(h, c) and c["id"] not in uppers and c["profile"].get("name")]:
            place({"type": "baseplate", "members": [c["id"]], "bolts": {"rows": 2, "cols": 2, "d": 24}}, ("baseplate", (c["id"],), ""))
    meets: dict = {}
    for j in S.joints(h):
        meets.setdefault(j["column"], []).append(j["at"][2])
    if r["splices"]:
        for s in stacks:
            lo, up = els[s["lower"]], els[s["upper"]]
            foot = float(S.axis(h, lo)[1][2])
            busy = [z - foot for c in (lo, up) for z in meets.get(c["id"], []) if abs(z - foot) < 2500.0]
            rise = next((q for q in (0.0, 500.0, 750.0, 1000.0, 1250.0) if all(abs(z - q) >= 350.0 for z in busy)), 1000.0)
            if lo["profile"]["kind"] == "i" and up["profile"]["kind"] == "i":
                place({"type": "splice", "members": [lo["id"], up["id"]], "bolts": {"rows": 2, "cols": 2, "d": 20, "pitch": 70, "gauge": max(60.0, min(140.0, lo["profile"]["w"] - 80.0))}, "rise": rise}, None)
    for j in S.joints(h):
        bm, col = els[j["beam"]], els[j["column"]]
        if _is_brace(h, bm):
            if r["braces"] and bm["profile"]["kind"] == "angle":
                size = 16.0 if bm["profile"]["d"] < 80.0 else 20.0
                place({"type": "gusset", "members": [col["id"], bm["id"]], "end": j["end"], "bolts": {"rows": 3, "cols": 1, "d": size, "pitch": 3.0 * size + 10.0}, "edge": 2.0 * size}, None)
            elif r["braces"] and bm["profile"]["kind"] in GUSSETED:
                place({"type": "gusset", "members": [col["id"], bm["id"]], "end": j["end"], "bolts": {"rows": 3, "cols": 2, "d": 20, "pitch": 70, "gauge": max(50.0, bm["profile"]["d"] - 2 * bm["profile"].get("tf", 10) - 60.0)}}, None)
            continue
        kind = "moment" if col["id"] in set(r.get("moment_columns") or []) else r["beam_column"]
        seat = _seat(h, {"members": [col["id"], bm["id"]], "end": j["end"], "gap": 10.0})
        web = seat["face_kind"] == "web" and col["profile"]["kind"] == "i"
        if web and kind == "moment":
            kind = "endplate"
        if kind == "clip" and _slant_cut_of(seat) is not None:
            kind = "fin"
        if web and kind in ("endplate", "clip") and (seat["bp"]["w"] + 20.0 > seat["clear"] or 2.0 * 90.0 + seat["bp"]["tw"] > seat["clear"]):
            kind = "fin"
        slant = web and 3.0 < abs(_slants(seat)[0]) <= 65.0
        if slant:
            kind = "fin"
        place({"type": kind, "members": [col["id"], bm["id"]], "end": j["end"], "bolts": _bolts_for(bm, kind), **({"gap": math.ceil(web_depth(seat) + 10.0)} if slant else {})}, None)
        if web and not slant and seat["bp"]["w"] > seat["clear"] - 4.0:
            copes += _notch_for(h, col, bm, j["end"], seat)
    for j in beam_joints(h):
        pri, sec = els[j["primary"]], els[j["beam"]]
        if ("any", tuple(sorted([pri["id"], sec["id"]])), j["end"]) in have:
            continue
        if j["steep"]:
            skipped.append({"members": [pri["id"], sec["id"]], "why": "The beam is steeper than 14 degrees where it meets the other beam; join them by hand."})
            continue
        if j["turn"] > 60.0:
            skipped.append({"members": [pri["id"], sec["id"]], "why": "The beams meet at %g degrees, too flat for a plate; join them by hand." % round(90.0 - j["turn"], 1)})
            continue
        seat = _seat(h, {"members": [pri["id"], sec["id"]], "end": j["end"], "gap": 10.0})
        kind = "fin" if _slant_cut_of(seat) is not None else r["beam_beam"]
        place({"type": kind, "members": [pri["id"], sec["id"]], "end": j["end"], "bolts": _bolts_for(sec, kind, seat["clear"])}, None)
        copes += _cope_for(h, pri, sec, j["end"])
    if r["caps"]:
        for c in [c for c in els.values() if c["kind"] == "column" and S.framing(h, c) and c["id"] not in lowers and c["profile"].get("name")]:
            place({"type": "cap", "members": [c["id"]], "bolts": {"rows": 2, "cols": 2, "d": 16}}, ("cap", (c["id"],), ""))
    for cid in plated:
        _fit_rows(h, els[cid])
    left = [set(x.get("members") or ()) for x in skipped]
    bad = [p for p in problems(h) if set(p["members"]) not in left]
    return {"made": made, "total": sum(made.values()), "copes": copes, "skipped": skipped, "failing": len(bad), "problems": bad}


def _fit_rows(h: dict, cn: dict) -> None:
    """Takes away bolt rows, and then pitch, until the plate has room between the flanges it stands between."""
    s, b = _seat(h, cn), dict(cn["bolts"])
    reach = cn["angle"]["a"] if cn["type"] == "clip" else sum(fin_start(cn, s, fin_side(s))) + cn["edge"] + (b["cols"] - 1) * b["gauge"]
    lo, hi = web_room(s, cn["end"], reach)
    room = hi - lo
    while b["rows"] > 2 and (b["rows"] - 1) * b["pitch"] + 2.0 * cn["edge"] > room:
        b["rows"] -= 1
    high = (b["rows"] - 1) * b["pitch"] + 2.0 * cn["edge"]
    if high > room:
        b["d"], edge = min(b["d"], 16.0), 30.0
        pitch = math.floor((room - 2.0 * edge) / (b["rows"] - 1) / 5.0) * 5.0
        if pitch >= 2.4 * d0(b["d"]):
            b["pitch"], cn["edge"] = pitch, edge
    cn["bolts"] = b


def problems(h: dict) -> list:
    """What the check of the joints finds, one row for each, the worst first; empty when every joint is right. A brace that runs through something stands in the place of the joint."""
    return [{k: r[k] for k in ("connection", "part", "check", "check_id", "value_mm", "need_mm")} | {"members": h["elements"][r["connection"]].get("members") or [r["connection"], r["part"]]} for r in checks(h) if not r["ok"]]


def _bolts_for(bm: dict, kind: str, room: float | None = None) -> dict:
    p = _i(bm["profile"])
    d = 20.0 if p["d"] < 500 else 24.0
    pitch = 70.0 if kind in ("fin", "clip") else 100.0
    clear = p["d"] - 2.0 * p["tf"] - 2.0 * p["r"] - 2.0 * 40.0
    if room is not None:
        clear = min(clear, room - 2.0 * 40.0)
        if clear < pitch:
            d = 16.0
            pitch = max(50.0, clear)
    rows = max(2, min(8, int(clear // pitch) + 1))
    return {"rows": rows, "cols": 1 if kind in ("fin", "clip") else 2, "d": d, "pitch": pitch, "gauge": 70.0 if kind == "fin" else max(90.0, min(140.0, p["w"] - 60.0))}


def cut_for(h: dict, cn: dict) -> int:
    """Copes or notches the beam of a connection where it would run into its support; an end that is cut already stays as it is."""
    turned = cut_slant(h, cn)
    if cn["type"] not in ("fin", "clip", "endplate"):
        return turned
    return turned + _cope_or_notch(h, cn)


def cut_slant(h: dict, cn: dict) -> int:
    """Cuts the end of a beam along a support that it does not meet square; an end with an angle of its own stays."""
    if cn["type"] not in SEATED:
        return 0
    bm = h["elements"][cn["members"][1]]
    cut = _slant_cut(h, cn)
    if cut is None or bm["profile"]["kind"] == "circle" or any(c["type"] == "angle" and c["end"] == cn["end"] for c in bm.get("cuts") or []):
        return 0
    bm["cuts"] = norm_cuts([*(bm.get("cuts") or []), cut])
    return 1


def _cope_or_notch(h: dict, cn: dict) -> int:
    sup, bm = (h["elements"][m] for m in cn["members"])
    if any(c["type"] in ("cope", "notch") and c["end"] == cn["end"] for c in bm.get("cuts") or []) or bm["profile"]["kind"] not in ("i", "channel"):
        return 0
    if sup["kind"] == "beam":
        return _cope_for(h, sup, bm, cn["end"])
    seat = _seat(h, cn)
    if seat["face_kind"] == "web" and sup["profile"]["kind"] == "i" and seat["bp"]["w"] > seat["clear"] - 4.0 and cn["type"] != "endplate":
        return _notch_for(h, sup, bm, cn["end"], seat)
    return 0


def _notch_for(h: dict, col: dict, bm: dict, end: str, seat: dict) -> int:
    cp = _i(col["profile"])
    length = math.ceil((cp["w"] / 2.0 - cp["tw"] / 2.0 - 10.0 + 10.0) / 5.0) * 5.0
    cuts = [c for c in (bm.get("cuts") or []) if not (c["type"] == "notch" and c["end"] == end)]
    cuts += [{"type": "notch", "end": end, "flange": fl, "length": length} for fl in ("top", "bottom")]
    bm["cuts"] = norm_cuts(cuts)
    return 2


def _cope_for(h: dict, pri: dict, sec: dict, end: str) -> int:
    pp, sp = _i(pri["profile"]), _i(sec["profile"])
    pa, pb = S.axis(h, pri)
    a, b = S.axis(h, sec)
    p, q = (a, b) if end == "start" else (b, a)
    fall = _unit(pb - pa)
    mid = float(pa[2] + fall[2] * np.dot(p - pa, fall))
    high = (pp["d"] / 2.0 - pp["tf"] - pp["r"]) / math.hypot(fall[0], fall[1]) - (pp["w"] + sp["w"]) / 2.0 * abs(fall[2])
    top_p, bot_p = mid + high, mid - high
    cuts = [c for c in (sec.get("cuts") or []) if not (c["type"] == "cope" and c["end"] == end)]
    n = 0
    lean = abs(float(np.dot(_unit((b - a)[:2]), _unit((S.axis(h, pri)[1] - pa)[:2]))))
    turn = math.asin(min(lean, 0.95))
    rise = math.asin(max(-0.95, min(0.95, float(_unit(q - p)[2]))))
    length = math.ceil((((pp["w"] - pp["tw"]) / 2.0 + 15.0) / math.cos(turn) / math.cos(rise) + sp["w"] * math.tan(turn) + sp["d"] * abs(math.tan(rise))) / 5.0) * 5.0
    ends = (0.0, length * math.sin(rise))
    top = min((top_p - p[2] - z) / math.cos(rise) for z in ends)
    bottom = max((bot_p - p[2] - z) / math.cos(rise) for z in ends)
    if sp["d"] / 2.0 > top:
        depth = math.ceil((sp["d"] / 2.0 - top + 10.0) / 5.0) * 5.0
        cuts.append({"type": "cope", "end": end, "flange": "top", "length": length, "depth": depth, "radius": 10.0})
        n += 1
    if -sp["d"] / 2.0 < bottom:
        depth = math.ceil((bottom + sp["d"] / 2.0 + 10.0) / 5.0) * 5.0
        cuts.append({"type": "cope", "end": end, "flange": "bottom", "length": length, "depth": depth, "radius": 10.0})
        n += 1
    if n:
        sec["cuts"] = norm_cuts(cuts)
    return n


def clashes(h: dict, cn: dict, P: dict) -> list:
    """The steel in mm3 that a beam, its support and the plates between them share, for joints where that can happen: on another beam, at a slant, beside the axis of a column or in its web."""
    from app.building import geometry

    s = _seat(h, cn)
    if s["kind"] == "column" and s["face_kind"] != "web" and cn["type"] != "gusset":
        at = np.asarray(s["support"]["at"], float)
        beside = abs(float(np.dot(s["face"][:2] - at, s["u"][:2])))
        if _slant_cut_of(s) is None and beside + s["beam"]["profile"]["w"] / 2.0 <= max(s["clear"], s["beam"]["profile"]["w"]) / 2.0 + 1.0:
            return []
    held = steelhold.kept(h, "solids", dict)
    drilled, body = holes(h), []
    for e in (s["support"], s["beam"]):
        if e["id"] not in held:
            held[e["id"]] = geometry.other_solid(h, e, drilled)
        body.append(held[e["id"]])
    out = [(s["beam"]["id"], "beam clear of its support", float((body[0] ^ body[1]).volume()))]
    plates = solid(h, cn, bolts=False) if P["plates"] or P["angles"] else None
    if plates is not None:
        out += [(s["support"]["id"], "plates clear of the support", float((plates ^ body[0]).volume())), (s["beam"]["id"], "plates clear of the beam", float((plates ^ body[1]).volume()))]
    return out


def _in_each_other(h: dict) -> list:
    """Two joints on one member whose plates stand in the same place."""
    out, at, told = [], {}, set()
    for cid, P in sorted(all_parts(h).items()):
        body = solid(h, h["elements"][cid], bolts=False) if P["plates"] or P["angles"] else None
        if body is None:
            continue
        for m in h["elements"][cid]["members"]:
            for other, there in at.setdefault(m, []):
                over = 0.0 if (cid, other) in told else float((there ^ body).volume())
                if over >= 50.0:
                    told.add((cid, other))
                    out.append({**_row(cid, other, "plates clear of another joint", -round(over ** (1.0 / 3.0), 1), 0.0), "ok": False, "overlap_mm3": round(over)})
            at[m].append((cid, body))
    return out


def _braces_through(h: dict) -> list:
    """Braces that run through another member or through the plates of a joint they do not belong to. Two braces that cross are left to the clash check."""
    from app.building import geometry

    steel = [e for e in h["elements"].values() if e["kind"] in ("beam", "column") and (e.get("profile") or {}).get("kind") and (e["profile"]["kind"] not in ("rect", "circle") or e["profile"].get("t"))]
    braces = [e for e in steel if e["kind"] == "beam" and _is_brace(h, e)]
    if not braces:
        return []
    joined = {frozenset(cn.get("members") or ()) for cn in h["elements"].values() if cn["kind"] == "connection"}
    held, drilled, out = steelhold.kept(h, "solids", dict), holes(h), []

    def body(e):
        if e["id"] not in held:
            held[e["id"]] = geometry.other_solid(h, e, drilled)
        return held[e["id"]]

    def apart(a, b) -> bool:
        p, q = a.bounding_box(), b.bounding_box()
        return any(p[k] >= q[k + 3] or q[k] >= p[k + 3] for k in range(3))

    def tell(br, part, check, a, b):
        over = 0.0 if apart(a, b) else float((a ^ b).volume())
        if over >= 50.0:
            out.append({**_row(br, part, check, -round(over ** (1.0 / 3.0), 1), 0.0), "ok": False, "overlap_mm3": round(over)})

    slanted = {b["id"] for b in braces}
    plates = [(cid, set(h["elements"][cid].get("members") or ()), solid(h, h["elements"][cid], bolts=False)) for cid, P in sorted(all_parts(h).items()) if P["plates"] or P["angles"]]
    for br in braces:
        mine = body(br)
        for e in steel:
            if e["id"] not in slanted and frozenset((br["id"], e["id"])) not in joined:
                tell(br["id"], e["id"], "brace clear of another member", mine, body(e))
        for cid, members, there in plates:
            if br["id"] not in members and there is not None:
                tell(br["id"], cid, "brace clear of the plates of a joint", mine, there)
    return out


@steelhold.steady
def checks(h: dict) -> list:
    out = _in_each_other(h) + _braces_through(h)
    for cid, P in sorted(all_parts(h).items()):
        cn = h["elements"][cid]
        d = d0(cn["bolts"]["d"])
        for pl in P["plates"]:
            if not pl["holes"]:
                continue
            loop = pl["outline"] or [(-pl["w"] / 2.0, -pl["h"] / 2.0), (pl["w"] / 2.0, -pl["h"] / 2.0), (pl["w"] / 2.0, pl["h"] / 2.0), (-pl["w"] / 2.0, pl["h"] / 2.0), (-pl["w"] / 2.0, -pl["h"] / 2.0)]
            e_min = min(_edge(loop, hh["x"], hh["y"]) - hh.get("slot", 0.0) / 2.0 * (1 if hh.get("dir") == "u" else 0) for hh in pl["holes"])
            out.append(_row(cid, pl["name"], "edge distance", e_min, 1.2 * d))
            if cn["type"] != "baseplate":
                out += _spacing(cid, pl["name"], [(hh["x"], hh["y"]) for hh in pl["holes"]], d, pl["t"])
        for an in P["angles"]:
            e_a = min(min(z, an["L"] - z) for z, _ in an["holes_a"])
            out.append(_row(cid, an["name"], "edge distance", min(e_a, an["la"] - max(y for _, y in an["holes_a"])), 1.2 * d))
        for mid, hl in P["holes"].items():
            m = h["elements"].get(mid)
            if m is None or m["profile"]["kind"] != "i":
                continue
            mp = _i(m["profile"])
            a, t, side, up = S.frame(h, m)
            for hh in hl:
                n = np.asarray(hh["normal"])
                rel = np.asarray(hh["at"]) - a
                if abs(float(np.dot(n, side))) > abs(float(np.dot(n, up))):
                    y = abs(float(np.dot(rel, up)))
                    lim = mp["d"] / 2.0 - mp["tf"] - mp["r"]
                    out.append(_row(cid, mid, "hole in the web clear of the root", lim - y, hh["d"] / 2.0))
                else:
                    y = abs(float(np.dot(rel, side)))
                    out.append(_row(cid, mid, "hole in the flange clear of the edge", mp["w"] / 2.0 - y, 1.2 * d))
                    out.append(_row(cid, mid, "hole in the flange clear of the root", y - mp["tw"] / 2.0 - mp["r"], hh["d"] / 2.0))
        for mid, hl in P["holes"].items():
            m = h["elements"].get(mid)
            if m is None:
                continue
            ca, cb = cut_axis(h, m)
            L = float(np.linalg.norm(cb - ca))
            _a, t, side, up = S.frame(h, m)
            slant = {c["end"]: c for c in m.get("cuts") or [] if c["type"] == "angle"}
            left = []
            for q in hl:
                rel = np.asarray(q["at"], float) - ca
                x, y, z = (float(np.dot(rel, v)) for v in (t, side, up))
                for end, far, sg in (("start", x, 1.0), ("end", L - x, -1.0)):
                    c = slant.get(end)
                    if c:
                        ks, ku = math.tan(math.radians(c["flange_angle"])), math.tan(math.radians(c["web"]))
                        far = (far - cut_lead(m["profile"], c) + ks * y + ku * z) / math.sqrt(1.0 + ku * ku)
                    left.append(far)
            out.append(_row(cid, mid, "hole clear of the end of the member", min(left), 1.2 * d))
        for part, check, over in clashes(h, cn, P) if cn["type"] in (*SEATED, "gusset") else []:
            over = max(over, 0.0)
            row = _row(cid, part, check, -round(over ** (1.0 / 3.0), 1), 0.0)
            out.append({**row, "ok": over < 50.0, "overlap_mm3": round(over)})
        if cn["type"] == "splice":
            deep = [h["elements"][m]["profile"]["d"] for m in cn["members"]]
            out.append(_row(cid, cn["members"][1], "both members as deep as each other", -abs(deep[0] - deep[1]), -1.0, shown=abs(deep[0] - deep[1]), limit=1.0))
        if cn["type"] in ("endplate", "moment", "fin", "clip"):
            try:
                s = _seat(h, cn)
            except (KeyError, ValueError):
                continue
            if s["kind"] == "column" and cn["type"] == "fin":
                beside = abs(float(np.dot(s["face"][:2] - np.asarray(s["support"]["at"], float), s["u"][:2])))
                out.append(_row(cid, s["beam"]["id"], "beam meets the face of its column", s["clear"] / 2.0 - beside, s["bp"]["tw"] / 2.0 + cn["plate"]["t"]))
            if s["face_kind"] == "web" and s["kind"] == "beam":
                need = P["plates"][0]["h"] if P["plates"] else (P["angles"][0]["L"] if P["angles"] else 0.0)
                out.append(_row(cid, s["support"]["id"], "fits between the flanges", s["clear"], need))
            elif s["face_kind"] == "web" and s["support"]["profile"]["kind"] == "i":
                bp = s["bp"]
                need = {"fin": cn["plate"]["t"], "clip": 2.0 * cn["angle"]["b"] + bp["tw"]}.get(cn["type"], P["plates"][0]["w"] if P["plates"] else 0.0)
                out.append(_row(cid, s["support"]["id"], "fits between the flanges", s["clear"], need))
                notched = any(c["type"] == "notch" and c["end"] == cn["end"] for c in (s["beam"].get("cuts") or []))
                if not notched and cn["type"] in ("fin", "clip") and cn["gap"] < (s["support"]["profile"]["w"] - s["support"]["profile"]["tw"]) / 2.0:
                    out.append(_row(cid, s["beam"]["id"], "beam flange clear of the column flanges", s["clear"], bp["w"]))
    worst: dict = {}
    for r in out:
        k = (r["connection"], r["part"], r["check"])
        if k not in worst or r["margin"] < worst[k]["margin"]:
            worst[k] = r
    return sorted(worst.values(), key=lambda r: (r["ok"], r["margin"]))


def _edge(loop: list, x: float, y: float) -> float:
    best = 1e18
    for a, b in zip(loop, loop[1:]):
        ax, ay, bx, by = a[0], a[1], b[0], b[1]
        dx, dy = bx - ax, by - ay
        L2 = dx * dx + dy * dy or 1e-12
        t = max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / L2))
        best = min(best, math.hypot(x - ax - t * dx, y - ay - t * dy))
    return best


def _spacing(cid: str, part: str, pts: list, d: float, t: float) -> list:
    if len(pts) < 2:
        return []
    xs = sorted({round(p[0], 3) for p in pts})
    ys = sorted({round(p[1], 3) for p in pts})
    if len(xs) * len(ys) != len(pts):
        near = [min(math.hypot(p[0] - q[0], p[1] - q[1]) for q in pts if q is not p) for p in pts]
        return [_row(cid, part, "bolt spacing", min(near), 2.4 * d), _row(cid, part, "bolt spacing at most", min(14.0 * t, 200.0) - max(near), 0.0, shown=max(near), limit=min(14.0 * t, 200.0))]
    rows = []
    for vals, name, need in ((ys, "pitch", 2.2 * d), (xs, "gauge", 2.4 * d)):
        steps = [b - a for a, b in zip(vals, vals[1:]) if b - a > 1e-6]
        if steps:
            rows.append(_row(cid, part, name, min(steps), need))
            rows.append(_row(cid, part, name + " at most", min(14.0 * t, 200.0) - max(steps), 0.0, shown=max(steps), limit=min(14.0 * t, 200.0)))
    return rows


def _row(cid: str, part: str, check: str, value: float, need: float, shown: float | None = None, limit: float | None = None) -> dict:
    ok = value >= need - 0.05
    return {"connection": cid, "part": part, "check": check, "check_id": "_".join("".join(c if c.isalnum() else " " for c in check.lower()).split()), "value_mm": round(shown if shown is not None else value, 1), "need_mm": round(limit if limit is not None else need, 1), "ok": bool(ok), "margin": round(value - need, 1)}


def cutters(h: dict, e: dict, holes: bool = True):
    out = _shape_cutters(h, e)
    if holes and any(c["type"] == "drill" for c in e.get("cuts") or []):
        from app.building import ncread

        own = S.hole_cutters(h, e, ncread.drilled(h, e))
        out = own if out is None else out + own
    return out


def _shape_cutters(h: dict, e: dict):
    import manifold3d as mf

    cuts = e.get("cuts") or []
    if not cuts:
        return None
    a, b = cut_axis(h, e)
    L = float(np.linalg.norm(b - a))
    _, t, side, up = S.frame(h, e)
    p = _i(e["profile"])
    big = 4.0 * max(p["d"], p["w"]) + 100.0
    out = None
    for c in cuts:
        x0 = 0.0 if c["end"] == "start" else L
        sg = 1.0 if c["end"] == "start" else -1.0
        m = None
        if c["type"] == "cope":
            z0 = p["d"] / 2.0 - c["depth"] if c["flange"] == "top" else -p["d"] / 2.0 - 10.0
            box = mf.Manifold.cube([c["length"] + 10.0, p["w"] + 20.0, c["depth"] + 10.0], False).translate([-10.0 if sg > 0 else -c["length"], -p["w"] / 2.0 - 10.0, z0])
            m = box.translate([x0, 0.0, 0.0])
            r = min(c.get("radius", 0.0), c["length"] - 0.5, c["depth"] - 0.5)
            if r > 0.0:
                zs = 1.0 if c["flange"] == "top" else -1.0
                zc = zs * (p["d"] / 2.0 - c["depth"])
                fill = mf.Manifold.cube([2.0 * r, p["w"] + 30.0, 2.0 * r], True).translate([x0 + sg * c["length"], 0.0, zc])
                m = m - (fill - mf.Manifold.cylinder(p["w"] + 40.0, r, r, 32, True).rotate([90.0, 0.0, 0.0]).translate([x0 + sg * (c["length"] - r), 0.0, zc + zs * r]))
        elif c["type"] == "notch":
            z0 = p["d"] / 2.0 - p["tf"] if c["flange"] == "top" else -p["d"] / 2.0 - 10.0
            ow = (p["w"] - p["tw"]) / 2.0 + 10.0
            for ys in (p["tw"] / 2.0, -p["tw"] / 2.0 - ow):
                box = mf.Manifold.cube([c["length"] + 10.0, ow, p["tf"] + 10.0], False).translate([x0 + (-10.0 if sg > 0 else -c["length"]), ys, z0])
                m = box if m is None else m + box
        elif c["type"] == "angle":
            ku, ks = math.tan(math.radians(c["web"])), math.tan(math.radians(c["flange_angle"]))
            n = _unit([sg, ks, ku])
            v = _unit(np.cross(n, [0.0, 1.0, 0.0]) if abs(n[1]) < 0.9 else np.cross(n, [0.0, 0.0, 1.0]))
            H = np.column_stack([n, v, np.cross(n, v), [x0 + sg * (abs(ku) * p["d"] + abs(ks) * p["w"]) / 2.0, 0.0, 0.0]])
            wide = big * (1.0 + abs(ku) + abs(ks))
            m = mf.Manifold.cube([wide, 2.0 * wide, 2.0 * wide], True).translate([-wide / 2.0, 0.0, 0.0]).transform(H)
        elif c["type"] == "bevel":
            run = (p["tf"] - c["root"]) * math.tan(math.radians(c["angle"]))
            for fl in (("top", "bottom") if c["flange"] == "both" else (c["flange"],)):
                zo = p["d"] / 2.0 if fl == "top" else -p["d"] / 2.0
                zi = zo - (p["tf"] - c["root"]) * (1 if fl == "top" else -1)
                tri = [(x0, zo + (1 if fl == "top" else -1)), (x0 + sg * (run + 1.0), zo + (1 if fl == "top" else -1)), (x0, zi)]
                if (tri[1][0] - tri[0][0]) * (tri[2][1] - tri[0][1]) - (tri[1][1] - tri[0][1]) * (tri[2][0] - tri[0][0]) < 0:
                    tri = tri[::-1]
                w = mf.Manifold.extrude(mf.CrossSection([tri]), p["w"] + 20.0).rotate([90.0, 0.0, 0.0]).translate([0.0, p["w"] / 2.0 + 10.0, 0.0])
                m = w if m is None else m + w
        if m is not None:
            out = m if out is None else out + m
    if out is None:
        return None
    T = np.eye(4)
    T[0:3, 0], T[0:3, 1], T[0:3, 2], T[0:3, 3] = t, side, up, a
    return out.transform(T[0:3, :])
