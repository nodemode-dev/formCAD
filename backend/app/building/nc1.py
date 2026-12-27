import math
import re
from xml.sax.saxutils import escape

import numpy as np

from app.building import detailing as DT
from app.building import steel as S
from app.building import steelhold

HEAD = ("order", "drawing", "phase", "piece", "grade", "quantity", "profile", "code", "length", "height", "width", "flange", "web", "radius", "mass_m", "paint_m",
        "web_start", "web_end", "flange_start", "flange_end", "text1", "text2", "text3", "text4")
CONTOURS = ("AK", "IK", "KO", "PU")
BLOCKS = ("ST", "EN", "BO", "SI", "AK", "IK", "PU", "KO", "SC", "TO", "UE", "PR", "KA") + tuple("E%d" % i for i in range(10))
FACES = ("o", "v", "u", "h")


class Nc1Error(ValueError):
    pass


def _f(v: float) -> str:
    return "%.2f" % (0.0 if abs(v) < 0.005 else v)


def _header(order: str, drawing: str, piece: str, grade: str, profile: str, code: str, L: float, hgt: float, wid: float, tf: float, tw: float, r: float, mass_m: float, cuts=(0.0, 0.0, 0.0, 0.0), count: int = 1, paint: float = 0.0) -> list:
    return ["ST", "  %s" % order[:30], "  %s" % drawing[:30], "  1", "  %s" % piece[:30], "  %s" % (grade or "S355")[:20], "  %d" % count, "  %s" % profile[:30], "  %s" % code,
            "  %s" % _f(L), "  %s" % _f(hgt), "  %s" % _f(wid), "  %s" % _f(tf), "  %s" % _f(tw), "  %s" % _f(r), "  %.3f" % mass_m, "  %.3f" % paint] + ["  %.3f" % (c + 0.0) for c in cuts] + ["  -", "  -", "  -", "  -"]


def _hole_line(face: str, x: float, y: float, d: float, slot: float = 0.0, angle: float = 0.0) -> str:
    """A hole through the whole thickness has depth 0; a slot is given by the centre of its first round end, the way to the second one and its angle."""
    if slot > 0:
        a = math.radians(angle)
        return "  %s %10.2fs %9.2f %9.2f %9.2fl %9.2f %9.2f %9.2f" % (face, x - slot / 2.0 * math.cos(a), y - slot / 2.0 * math.sin(a), d, 0.0, slot, 0.0, angle)
    return "  %s %10.2fs %9.2f %9.2f %9.2f" % (face, x, y, d, 0.0)


def _contour(face: str, pts: list, bevels: dict | None = None) -> list:
    out = []
    for i, p in enumerate(pts):
        r = p[2] if len(p) > 2 else 0.0
        line = "  %s %10.2fu %9.2f %9.2f" % (face if i == 0 else " ", p[0], p[1], r)
        if bevels and i in bevels:
            line += " %9.2f %9.2f" % bevels[i]
        out.append(line)
    return out


MARKING = ("punch", "powder", "none")
FAB = {"camber": 0.0, "tol_minus": 0.0, "tol_plus": 0.0, "mark": "punch"}


def fab_defaults(h: dict) -> dict:
    return {**FAB, **((h.get("project") or {}).get("fab") or {})}


def fab_of(h: dict, e: dict | None) -> dict:
    return {**fab_defaults(h), "camber": 0.0, **((e or {}).get("fab") or {})}


def set_fab(h: dict, ids: list, raw: dict) -> dict:
    from app.building import model as M

    given = {}
    if raw.get("camber") is not None:
        given["camber"] = M.num(raw["camber"], "camber", -500.0, 500.0)
    for k in ("tol_minus", "tol_plus"):
        if raw.get(k) is not None:
            given[k] = M.num(raw[k], "length tolerance", 0.0, 100.0)
    if raw.get("mark") is not None:
        if raw["mark"] not in MARKING:
            raise Nc1Error("Marking is punch, powder or none.")
        given["mark"] = raw["mark"]
    if not given:
        raise Nc1Error("Give a camber, a tolerance or a marking.")
    if not ids:
        given.pop("camber", None)
        h.setdefault("project", {})["fab"] = {**fab_defaults(h), **given}
        return {"project": h["project"]["fab"]}
    done = []
    for i in ids:
        e = M.get(h, i)
        if e["kind"] not in ("column", "beam", "connection"):
            raise Nc1Error("%s is not a steel member or a connection." % i)
        if given.get("camber") and e["kind"] != "beam":
            raise Nc1Error("Camber goes on a beam.")
        e["fab"] = {**(e.get("fab") or {}), **given}
        done.append(i)
    return {"members": done, "values": given}


def _extras(f: dict, L: float) -> list:
    out = []
    if f["tol_minus"] or f["tol_plus"]:
        out += ["TO", "  %9.2f %9.2f" % (-abs(f["tol_minus"]), abs(f["tol_plus"]))]
    if f.get("camber"):
        out += ["UE", "  v %10.2f %9.2f" % (L / 2.0, f["camber"])]
    return out


def _marked(f: dict, loops: list) -> list:
    if f["mark"] == "none" or not loops:
        return []
    out = ["KO" if f["mark"] == "punch" else "PU"]
    for face, pts in loops:
        out += _contour(face, pts)
    return out


def _sign(face: str, x: float, y: float, text: str) -> str:
    return "  %s %10.2fu %9.2f %8.2f %8.2fr %s" % (face, x, y, 0.0, 10.0, text[:40])


AXES = {"channel": (0.0, -1.0, 1.0, 0.0), "angle": (1.0, 0.0, 0.0, 1.0), "tee": (-1.0, 0.0, 0.0, -1.0)}


def axes(p: dict) -> tuple:
    """The Y and Z axes of the standard's piece as (side, up) of the member, with the size along each. X, Y and Z are right-handed and the front looks along -Z."""
    ys, yu, zs, zu = AXES.get(p["kind"], (0.0, 1.0, -1.0, 0.0))
    return (ys, yu), (zs, zu), p["w"] if ys else p["d"], p["d"] if ys else p["w"]


def member_local(h: dict, e: dict, pt, trim0: float, normal=None) -> tuple:
    a, t, side, up = S.frame(h, e)
    p = e["profile"]
    Y, Z, hy, hz = axes(p)
    rel = np.asarray(pt, float) - a
    x = float(np.dot(rel, t)) - trim0
    cs, cu = float(np.dot(rel, side)), float(np.dot(rel, up))
    y, z = cs * Y[0] + cu * Y[1] + hy / 2.0, cs * Z[0] + cu * Z[1] + hz / 2.0
    if normal is None:
        flat = min(y, hy - y) > 1.0
    else:
        n = np.asarray(normal, float)
        ns, nu = float(np.dot(n, side)), float(np.dot(n, up))
        flat = abs(ns * Z[0] + nu * Z[1]) >= abs(ns * Y[0] + nu * Y[1])
    if not flat:
        return x, z, "o" if y > hy / 2.0 else "u"
    return x, y, "h" if z < hz / 2.0 and (normal is None or p.get("t") and p["kind"] != "angle") else "v"


def skew(p: dict, cuts: list) -> tuple:
    """Where the angled start and end lie from the square ones: x = c + ky * Y + kz * Z in the axes of the piece."""
    out = []
    for end in ("start", "end"):
        c = next((c for c in cuts if c["type"] == "angle" and c["end"] == end), None)
        if c is None:
            out.append((0.0, 0.0, 0.0))
            continue
        sg = 1.0 if end == "start" else -1.0
        ku, ks = -sg * math.tan(math.radians(c["web"])), -sg * math.tan(math.radians(c["flange_angle"]))
        Y, Z, hy, hz = axes(p)
        ky, kz = ks * Y[0] + ku * Y[1], ks * Z[0] + ku * Z[1]
        out.append((sg * (hy / 2.0 * abs(ky) + hz / 2.0 * abs(kz)) - ky * hy / 2.0 - kz * hz / 2.0, ky, kz))
    return tuple(out)


def _slanted(loop: list, L: float, ends: tuple, face_y: float | None = None, face_z: float = 0.0) -> list:
    if not any(any(e) for e in ends):
        return loop
    out = [(*q[:2], q[2] if len(q) > 2 else 0.0) for q in loop[:-1]]
    for (c, ky, kz), x0, sg in ((ends[0], 0.0, 1.0), (ends[1], L, -1.0)):
        c, k = (c + kz * face_z, ky) if face_y is None else (c + ky * face_y, kz)
        if not (c or k):
            continue
        off = [sg * (q[0] - x0 - c - k * q[1]) for q in out]
        kept: list = []
        for i, q in enumerate(out):
            j = (i + 1) % len(out)
            p, d0, d1 = out[j], off[i], off[j]
            crosses = (d0 > 1e-7 and d1 < -1e-7) or (d0 < -1e-7 and d1 > 1e-7)
            if d0 >= -1e-7:
                kept.append((q[0], q[1], 0.0 if crosses else q[2]))
            if crosses:
                f = d0 / (d0 - d1)
                kept.append((q[0] + (p[0] - q[0]) * f, q[1] + (p[1] - q[1]) * f, 0.0))
        out = [q for i, q in enumerate(kept) if math.dist(q[:2], kept[i - 1][:2]) > 1e-6]
        if len(out) < 3:
            raise Nc1Error("The cuts of this member leave nothing of its %s; make it longer or change its cuts." % ("web" if face_y is None else "flange"))
    return out + [out[0]]


def _web_loop(L: float, d: float, cuts: list) -> list:
    """The web seen from the front, counter-clockwise; the radius of a cope stands at the point where its arc begins."""
    cope = {(c["end"], c["flange"]): c for c in cuts if c["type"] == "cope"}

    def corner(end: str, flange: str) -> list:
        c = cope.get((end, flange))
        xs = (lambda v: v) if end == "start" else (lambda v: L - v)
        ys = (lambda v: v) if flange == "bottom" else (lambda v: d - v)
        if not c:
            return [(xs(0.0), ys(0.0))]
        n, k = c["length"], c["depth"]
        r = min(c.get("radius", 0.0), n - 0.5, k - 0.5)
        edge = [(xs(0.0), ys(k))]
        rest = [(xs(n - r), ys(k)), (xs(n), ys(k - r))] if r > 0.0 else [(xs(n), ys(k))]
        pts = edge + rest + [(xs(n), ys(0.0))]
        if (end == "start") != (flange == "bottom"):
            pts = pts[::-1]
        if r > 0.0:
            pts[1] = (*pts[1], -r)
        return pts
    pts = corner("start", "bottom") + corner("end", "bottom") + corner("end", "top") + corner("start", "top")
    return pts + [pts[0]]


def traced(loop: list) -> list:
    out = [tuple(loop[0][:2])]
    for a, b in zip(loop, loop[1:]):
        out += _arc(a[:2], b[:2], a[2] if len(a) > 2 else 0.0)
    return out


def _flange_loop(L: float, w: float, tw: float, cuts: list, flange: str) -> tuple:
    cope = {c["end"]: c for c in cuts if c["type"] == "cope" and c["flange"] == flange}
    notch = {c["end"]: c for c in cuts if c["type"] == "notch" and c["flange"] == flange}
    x0 = cope["start"]["length"] if "start" in cope else 0.0
    x1 = L - cope["end"]["length"] if "end" in cope else L
    lo, hi = w / 2.0 - tw / 2.0, w / 2.0 + tw / 2.0
    pts = []
    if "start" in notch and "start" not in cope:
        n = notch["start"]["length"]
        pts += [(x0, lo), (x0 + n, lo), (x0 + n, 0.0)]
    else:
        pts += [(x0, 0.0)]
    if "end" in notch and "end" not in cope:
        n = notch["end"]["length"]
        pts += [(x1 - n, 0.0), (x1 - n, lo), (x1, lo), (x1, hi), (x1 - n, hi), (x1 - n, w)]
    else:
        pts += [(x1, 0.0), (x1, w)]
    if "start" in notch and "start" not in cope:
        n = notch["start"]["length"]
        pts += [(x0 + n, w), (x0 + n, hi), (x0, hi)]
    else:
        pts += [(x0, w)]
    pts.append(pts[0])
    return pts


def member(h: dict, e: dict, order: str = "FormCAD", piece: str = "", count: int = 1) -> str:
    if e["kind"] not in ("column", "beam"):
        raise Nc1Error("NC1 files are written for straight members.")
    p = e["profile"]
    piece = piece or e["id"]
    a, b = S.axis(h, e)
    ca, cb = DT.cut_axis(h, e)
    trim0 = float(np.dot(ca - a, S.frame(h, e)[1]))
    L =float(np.linalg.norm(cb - ca))
    code = {"i": "I", "circle": "RO", "channel": "U", "angle": "L", "tee": "T"}.get(p["kind"], "M")
    ip = DT._i(p)
    tw, tf = (ip["tw"], ip["tf"]) if p["kind"] == "i" else (p["tw"], p["tf"]) if p["kind"] in ("channel", "tee") else (p["t"], p["t"]) if p.get("t") else (0.0, 0.0)
    Y, _Z, hgt, wid = axes(p)
    r = S.record(p.get("name")).get("r", 0.0)
    mass, paint = round(S.area(S.full(p)) * 1e-6 * S.DENSITY, 3), round(S.girth(S.full(p)) / 1000.0, 3)
    flat = p["kind"] == "rect" and not p.get("t") and str(p.get("name") or "").startswith("FL") and not any(c["type"] != "drill" for c in e.get("cuts") or [])
    if p["kind"] == "circle" and not p.get("t"):
        code = "RU"
    elif flat:
        code, hgt, tw = "B", max(p["d"], p["w"]), min(p["d"], p["w"])
        wid = tf = 0.0
        mass, paint = round(tw * 1e-3 * S.DENSITY, 3), 2.0
    cuts = e.get("cuts") or []
    ends = skew(p, cuts)
    angles = tuple(round(-math.degrees(math.atan(ends[i][k])), 3) for k in (1, 2) for i in (0, 1))
    lines = _header(order, piece, piece, e.get("grade") or "S355", p.get("name") or code, code, L, hgt, wid, tf, tw, r, mass, angles, count, paint)
    f = fab_of(h, e)
    lines += _extras(f, L)
    shaped = [c for c in cuts if c["type"] in ("cope", "notch", "bevel")]
    if shaped and p["kind"] == "channel":
        turned = [{**c, "flange": {"top": "bottom", "bottom": "top"}.get(c.get("flange"), c.get("flange"))} for c in cuts]
        lines.append("AK")
        for fl, face in (("top", "o"), ("bottom", "u")):
            lines += _contour(face, _slanted(_channel_flange(L, p["w"], tw, turned, fl), L, ends, p["d"] if fl == "top" else 0.0))
        lines += _contour("v", _slanted(_web_loop(L, p["d"], turned), L, ends, face_z=0.0))
    if shaped and p["kind"] == "i":
        lines.append("AK")
        for fl, face in (("top", "o"), ("bottom", "u")):
            loop = _slanted(_flange_loop(L, p["w"], tw, cuts, fl), L, ends, p["d"] if fl == "top" else 0.0)
            bev = {}
            for c in cuts:
                if c["type"] == "bevel" and c["flange"] in (fl, "both"):
                    xs = [q[0] for q in loop[:-1]]
                    xe, ye = (min(xs), p["w"]) if c["end"] == "start" else (max(xs), 0.0)
                    for i, q in enumerate(loop[:-1]):
                        if abs(q[0] - xe) < 1e-6 and abs(q[1] - ye) < 1e-6:
                            bev[i] = (c["angle"], c["root"])
            lines += _contour(face, loop, bev)
        lines += _contour("v", _slanted(_web_loop(L, p["d"], cuts), L, ends, face_z=p["w"] / 2.0))
    if shaped and p["kind"] not in ("i", "channel"):
        lines += _tube_or_angle(p, L, cuts, ends, shaped)
    hl = DT.holes(h).get(e["id"], [])
    if hl:
        lines.append("BO")
        for hole in hl:
            x, y, face = member_local(h, e, hole["at"], trim0, hole["normal"])
            if flat and Y[1] and p["w"] > p["d"]:
                y = p["w"] / 2.0 + float(np.dot(np.asarray(hole["at"], float) - a, S.frame(h, e)[2]))
            turn = 0.0
            if hole.get("slot") and hole.get("slot_dir"):
                x2, y2, _f2 = member_local(h, e, np.asarray(hole["at"], float) + 10.0 * np.asarray(hole["slot_dir"], float), trim0, hole["normal"])
                turn = round(math.degrees(math.atan2(y2 - y, x2 - x)), 3) + 0.0 if not flat else 0.0
            lines.append(_hole_line(face, x, y, hole["d"], hole.get("slot", 0.0), turn))
    marks = []
    for P in DT.all_parts(h).values():
        marks += P["marks"].get(e["id"], [])
    loops = []
    for poly in marks:
        loc = [member_local(h, e, q, trim0) for q in poly]
        loops.append((loc[0][2], [(x, y) for x, y, _ in loc]))
    lines += _marked(f, loops)
    lines += ["SI", _sign("v", min(100.0, L / 4.0), hgt / 2.0, piece)]
    lines.append("EN")
    return "\n".join(lines) + "\n"


def _tube_or_angle(p: dict, L: float, cuts: list, ends: tuple, shaped: list) -> list:
    """Copes of a hollow section and of an angle on every side they reach; any other cut is refused and not left out."""
    t = p.get("t")
    if p["kind"] not in ("rect", "angle") or not t or any(c["type"] != "cope" for c in shaped):
        raise Nc1Error("A %s on %s cannot be written into an NC1 file. Cope it, cut its end at an angle or leave its end square." % (shaped[0]["type"], p.get("name") or "this section"))
    for c in shaped:
        far = c["flange"] == "bottom" or p["kind"] == "rect"
        if far and c["depth"] <= t or c["depth"] >= p["d"] - t:
            raise Nc1Error("A cope %g mm deep ends inside a wall of %s; make it deeper than %g mm and less than %g mm." % (c["depth"], p.get("name") or "the section", t if far else 0.0, p["d"] - t))
    side = _web_loop(L, p["d"], cuts)
    if p["kind"] == "angle":
        return ["AK"] + _contour("v", _slanted(_flange_loop(L, p["w"], t, cuts, "bottom"), L, ends, face_z=0.0)) + _contour("u", _slanted(side, L, ends, face_y=0.0))
    out = ["AK"]
    for face, z in (("v", p["w"]), ("h", 0.0)):
        out += _contour(face, _slanted(side, L, ends, face_z=z))
    for face, fl, y in (("o", "top", p["d"]), ("u", "bottom", 0.0)):
        out += _contour(face, _slanted(_flange_loop(L, p["w"], t, cuts, fl), L, ends, y))
    return out


def _channel_flange(L: float, w: float, tw: float, cuts: list, flange: str) -> list:
    cope = {c["end"]: c["length"] for c in cuts if c["type"] == "cope" and c["flange"] == flange}
    notch = {c["end"]: c["length"] for c in cuts if c["type"] == "notch" and c["flange"] == flange and c["end"] not in cope}
    x0, x1 = cope.get("start", 0.0), L - cope.get("end", 0.0)
    pts = [(x0, 0.0), (x1, 0.0)]
    pts += [(x1, tw), (x1 - notch["end"], tw), (x1 - notch["end"], w)] if "end" in notch else [(x1, w)]
    pts += [(x0 + notch["start"], w), (x0 + notch["start"], tw), (x0, tw)] if "start" in notch else [(x0, w)]
    return pts + [pts[0]]


def plate(pl: dict, order: str = "FormCAD", fab: dict | None = None, piece: str = "", count: int = 1) -> str:
    w, hh, t = pl["w"], pl["h"], pl["t"]
    piece = piece or pl["name"]
    lines = _header(order, piece, piece, pl["grade"], "PL%g" % t, "B", w, hh, 0.0, 0.0, t, 0.0, round(t * 1e-3 * S.DENSITY, 3), count=count, paint=2.0)
    lines += _extras({**FAB, **(fab or {}), "camber": 0.0}, w)
    if pl["outline"]:
        lines.append("AK")
        lines += _contour("v", [(x + w / 2.0, y + hh / 2.0) for x, y in pl["outline"]])
    if pl.get("fold"):
        b = pl["fold"]
        toward = 1.0 if float(np.dot(np.cross(pl["u"], pl["v"]), pl["n"])) > 0.0 else -1.0
        lines += ["KA", "  %10.2f %9.2f %10.2f %9.2f %8.2f %8.2f" % (b["x"], 0.0, b["x"], hh, b["angle"] * toward, b["r"])]
    if pl["holes"]:
        lines.append("BO")
        for q in pl["holes"]:
            lines.append(_hole_line("v", q["x"] + w / 2.0, q["y"] + hh / 2.0, q["d"], q.get("slot", 0.0), 0.0 if q.get("dir", "u") == "u" else 90.0))
    if pl.get("grout"):
        R = pl["grout"] / 2.0
        cx, cy = w / 2.0, hh / 2.0
        lines.append("IK")
        lines += _contour("v", [(cx + R, cy, -R), (cx - R, cy, -R), (cx + R, cy, 0.0)])
    lines += ["SI", _sign("v", min(20.0, w / 4.0), min(20.0, hh / 4.0), piece)]
    lines.append("EN")
    return "\n".join(lines) + "\n"


def angle(an: dict, order: str = "FormCAD", fab: dict | None = None, piece: str = "", count: int = 1) -> str:
    prof = "L%gx%gx%g" % (an["la"], an["lb"], an["t"])
    piece = piece or an["name"]
    area = (an["la"] + an["lb"] - an["t"]) * an["t"]
    lines = _header(order, piece, piece, an["grade"], prof, "L", an["L"], an["la"], an["lb"], an["t"], an["t"], 0.0, round(area * 1e-6 * S.DENSITY, 3), count=count, paint=2.0 * (an["la"] + an["lb"]) / 1000.0)
    lines += _extras({**FAB, **(fab or {}), "camber": 0.0}, an["L"])
    right = float(np.dot(np.cross(an["up"], an["a"]), an["b"])) > 0.0
    lines.append("BO")
    for face, rows in (("v", an["holes_a"]), ("u", an["holes_b"])):
        for z, y in rows:
            lines.append(_hole_line(face, z if right else an["L"] - z, y, an["d"]))
    lines += ["SI", _sign("v", 10.0, an["la"] / 2.0, piece)]
    lines.append("EN")
    return "\n".join(lines) + "\n"


@steelhold.steady
def pieces(h: dict, ids: list | None = None, order: str = "FormCAD", left: list | None = None) -> list:
    """The files of a shop: one for every kind of piece, with the number of pieces. A piece that cannot be written goes into `left` by name, and the others are written."""
    from app.building import steelmarks

    N = steelmarks.numbers(h)
    out = []
    want = set(ids or [])
    for g in N["parts"]:
        if want and not any(w["owner"] in want for w in g["where"]):
            continue
        first = h["elements"][g["where"][0]["owner"]]
        made = (order, g["mark"], g["count"])
        try:
            if g["what"] == "member":
                out.append((g["mark"], member(h, first, *made)))
            else:
                out.append((g["mark"], (plate if g["what"] == "plate" else angle)(g["piece"], order, fab_of(h, first), g["mark"], g["count"])))
        except (ValueError, KeyError, IndexError, TypeError, ZeroDivisionError) as err:
            if left is None:
                raise Nc1Error("%s: %s" % (g["mark"], err))
            left.append({"piece": g["mark"], "members": [w["name"] for w in g["where"]][:20], "why": str(err) if isinstance(err, Nc1Error) else "its shape could not be worked out"})
    if left is not None:
        for e in h["elements"].values():
            if e["kind"] in ("column", "beam") and not e["profile"].get("name") and (e["profile"]["kind"] in ("i", "channel", "angle", "tee") or e["profile"].get("t")) and (not want or e["id"] in want):
                left.append({"piece": e["id"], "members": [e["id"]], "why": "its profile has no name; pick one from the section tables"})
    return out


_N = r"[+-]?\d+(?:\.\d*)?"
HOLE = re.compile(r"(?P<face>[ovuh])?\s*(?P<x>%s)(?:\s*(?P<ref>[ous])\s*|\s+|(?=[+-]))(?P<y>%s)(?:\s*(?P<code>[glms])\s*|\s+|(?=[+-]))(?P<d>%s)(?:\s+(?P<t>%s)\s*(?P<long>l)?(?P<more>(?:\s+%s)*))?\s*" % (_N, _N, _N, _N, _N))
POINT = re.compile(r"(?P<face>[ovuh])?\s*(?P<x>%s)(?:\s*(?P<ref>[ous])\s*|\s+|(?=[+-]))(?P<y>%s)\s*(?P<tool>[tw])?(?P<more>(?:\s+%s)*)\s*" % (_N, _N, _N))


def _num(tok: str) -> tuple:
    j = len(tok)
    while j and tok[j - 1].isalpha():
        j -= 1
    return float(tok[:j]), tok[j:]


CODES = ("I", "U", "L", "M", "R", "T", "B", "C", "RO", "RU", "SO")


def _aligned(st: list) -> list:
    """The header by its place: some programs leave lines empty and mean them, others put empty lines between, others leave out a name. The letter of the profile, followed by a length, says which."""
    at = HEAD.index("code")
    full = [s for s in st if s]
    for rows in (st, full):
        if len(rows) > at + 1 and rows[at] in CODES:
            return rows
    for k, s in enumerate(full[:-1]):
        if s in CODES and k >= 2 and re.match(r"\d", full[k + 1]):
            return [""] * (at - k) + full if k < at else full[k - at:]
    return full


def _size(s: str) -> float:
    """A number of the header; a length can carry the length for the saw behind a comma, and some files write the decimals with one."""
    s = str(s).strip()
    if re.fullmatch(r"[+-]?\d+,\d+", s):
        return float(s.replace(",", "."))
    return float(re.split(r"[,;\s]", s)[0])


def parse(text: str) -> dict:
    out: dict = {"header": {}, "holes": [], "contours": [], "signs": [], "cuts": [], "other": {}, "blocks": [], "tolerance": None, "camber": [], "bends": []}
    block = ""
    st: list = []
    cur = None
    for raw in text.splitlines():
        s = raw.strip()
        if not s and block == "ST":
            st.append("")
        if not s or s.startswith("**"):
            continue
        if not raw[:1].isspace() and (s in BLOCKS or (len(s) == 2 and s[0] in "BSAIPK" and s[1].isdigit())):
            block = s
            cur = None
            out["blocks"].append(s)
            continue
        try:
            if block == "ST":
                st.append(s)
            elif block == "BO":
                m = HOLE.fullmatch(s)
                if m is None:
                    raise ValueError(s)
                last = out["holes"][-1] if out["holes"] else {}
                hole = {"face": m["face"] or last.get("face", "v"), "x": float(m["x"]), "y": float(m["y"]), "d": float(m["d"]), "depth": float(m["t"] or 0.0), "code": m["long"] or m["code"] or "", "ref": m["ref"] or last.get("ref", "")}
                more = [float(v) for v in (m["more"] or "").split()]
                if m["long"] and more:
                    hole["slot"], hole["slot_w"], hole["slot_angle"] = (more + [0.0, 0.0])[:3]
                out["holes"].append(hole)
            elif block in CONTOURS:
                m = POINT.fullmatch(s)
                if m is None:
                    raise ValueError(s)
                if m["tool"]:
                    continue
                face = m["face"] or (cur["face"] if cur else "v")
                if cur is None or m["face"] and (_closed(cur) or face != cur["face"]):
                    cur = {"block": block, "face": face, "pts": []}
                    out["contours"].append(cur)
                more = [float(v) for v in m["more"].split()]
                pt = {"x": float(m["x"]), "y": float(m["y"]), "r": more[0] if more else 0.0}
                if len(more) >= 3:
                    pt["bevel"] = more[1:3]
                cur["pts"].append(pt)
            elif block == "SI":
                t = s.split(None, 5)
                x, _ = _num(t[1])
                y, _ = _num(t[2])
                out["signs"].append({"face": t[0], "x": x, "y": y, "text": t[5] if len(t) > 5 else ""})
            elif block == "SC":
                out["cuts"].append([float(v) for v in s.split()[:6]])
            elif block == "TO":
                pair = sorted(float(v) for v in s.split()[:2])
                out["tolerance"] = [pair[0], pair[-1]]
            elif block == "UE":
                t = s.split()
                face = t.pop(0) if t[0].isalpha() else "v"
                out["camber"].append({"face": face, "x": _num(t[0])[0], "y": _num(t[1])[0]})
            elif block == "KA":
                v = [_num(q)[0] for q in s.split() if q[-1:].isdigit() or q[:1] in "+-." or q[:1].isdigit()]
                if len(v) >= 5 and s[0] not in FACES:
                    out["bends"].append({"from": v[0:2], "to": v[2:4], "angle": v[4], "radius": v[5] if len(v) > 5 else 0.0})
                else:
                    out["other"].setdefault(block, []).append(s)
            elif block not in ("EN", ""):
                out["other"].setdefault(block, []).append(s)
        except (ValueError, IndexError):
            raise Nc1Error("Line %r in block %s could not be read." % (s[:60], block))
    if "ST" not in out["blocks"]:
        raise Nc1Error("That is not a DSTV file: it has no ST block.")
    st = _aligned(st)
    for i, k in enumerate(HEAD):
        if i < len(st):
            out["header"][k] = st[i]
    for k in ("length", "height", "width", "flange", "web", "radius", "web_start", "web_end", "flange_start", "flange_end"):
        try:
            v = _size(out["header"].get(k, "0"))
        except ValueError:
            v = 0.0
        out["header"][k] = v if math.isfinite(v) else 0.0
    return out


def _closed(c: dict) -> bool:
    p = c["pts"]
    return len(p) >= 3 and abs(p[0]["x"] - p[-1]["x"]) < 1e-6 and abs(p[0]["y"] - p[-1]["y"]) < 1e-6


def faces_of(code: str) -> list:
    if code in ("I", "U", "C", "T"):
        return ["o", "v", "u"]
    if code == "L":
        return ["v", "u"]
    return ["v"]


def _face_height(hd: dict, face: str) -> float:
    if face == "v":
        return hd["height"] or 100.0
    return (hd["width"] or hd["height"] or 100.0) if hd.get("code") != "L" else (hd["width"] or 100.0)


def _arc(p0: tuple, p1: tuple, r: float, steps: int = 16) -> list:
    if abs(r) < 1e-9:
        return [p1]
    (x0, y0), (x1, y1) = p0, p1
    c = math.hypot(x1 - x0, y1 - y0)
    R = max(abs(r), c / 2.0)
    mx, my = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    hgt = math.sqrt(max(R * R - (c / 2.0) ** 2, 0.0))
    nx, ny = -(y1 - y0) / (c or 1.0), (x1 - x0) / (c or 1.0)
    sg = 1.0 if r > 0 else -1.0
    cx, cy = mx + nx * hgt * sg, my + ny * hgt * sg
    a0, a1 = math.atan2(y0 - cy, x0 - cx), math.atan2(y1 - cy, x1 - cx)
    if sg > 0 and a1 <= a0:
        a1 += 2 * math.pi
    if sg < 0 and a1 >= a0:
        a1 -= 2 * math.pi
    return [(cx + R * math.cos(a0 + (a1 - a0) * k / steps), cy + R * math.sin(a0 + (a1 - a0) * k / steps)) for k in range(1, steps + 1)]


def slot_ring(hole: dict) -> list:
    a, r = math.radians(hole.get("slot_angle", 0.0)), hole["d"] / 2.0
    c, s = math.cos(a), math.sin(a)
    b, k = hole["slot"], hole.get("slot_w", 0.0)
    return DT._hull([(hole["x"] + c * u - s * v + r * math.cos(q * math.pi / 8.0), hole["y"] + s * u + c * v + r * math.sin(q * math.pi / 8.0)) for u in (0.0, b) for v in (0.0, k) for q in range(16)])


def svg(parsed: dict, width: float = 600.0, strip: float = 60.0) -> str:
    hd = dict(parsed["header"])
    L = hd.get("length") or 1000.0
    faces = faces_of(str(hd.get("code", "")))
    s = (width - 70.0) / L
    gap = 22.0
    y = 26.0
    out = []
    top_of = {}
    for f in faces:
        Hf = _face_height(hd, f)
        sv = max(s, min(strip, Hf * s * 8.0) / max(Hf, 1e-9))
        top_of[f] = (y, Hf, sv)
        y += Hf * sv + gap
    total = y

    def X(x):
        return 50.0 + x * s

    def Y(f, v):
        t, Hf, sv = top_of[f]
        return t + (Hf - v) * sv
    for f in faces:
        t, Hf, sv = top_of[f]
        out.append('<text x="8" y="%.1f" class="nc-face">%s</text>' % (t + Hf * sv / 2.0 + 4.0, f))
        ak = [c for c in parsed["contours"] if c["block"] == "AK" and c["face"] == f]
        if not ak:
            out.append('<rect x="%.2f" y="%.2f" width="%.2f" height="%.2f" class="nc-out"/>' % (X(0), t, L * s, Hf * sv))
        for c in parsed["contours"]:
            if c["face"] != f and not (f == "v" and c["face"] == "h" and c["block"] != "AK"):
                continue
            pts = traced([(p["x"], p["y"], p["r"]) for p in c["pts"]])
            cls = {"AK": "nc-out", "IK": "nc-in", "KO": "nc-mark", "PU": "nc-mark"}[c["block"]]
            out.append('<polyline points="%s" class="%s"/>' % (" ".join("%.2f,%.2f" % (X(a), Y(f, b)) for a, b in pts), cls))
        for hole in parsed["holes"]:
            if hole["face"] != f and not (f == "v" and hole["face"] == "h"):
                continue
            rx, ry = max(hole["d"] / 2.0 * s, 0.8), max(hole["d"] / 2.0 * sv, 0.8)
            cx, cy = X(hole["x"]), Y(f, hole["y"])
            if hole.get("slot"):
                out.append('<polygon points="%s" class="nc-hole"/>' % " ".join("%.2f,%.2f" % (X(a), Y(f, b)) for a, b in slot_ring(hole)))
            else:
                out.append('<ellipse cx="%.2f" cy="%.2f" rx="%.2f" ry="%.2f" class="nc-hole"/>' % (cx, cy, rx, ry))
        for b in parsed["bends"] if f == "v" else []:
            out.append('<line x1="%.2f" y1="%.2f" x2="%.2f" y2="%.2f" class="nc-in"/><text x="%.2f" y="%.2f" class="nc-sign">%g° R%g</text>' % (X(b["from"][0]), Y(f, b["from"][1]), X(b["to"][0]), Y(f, b["to"][1]), X(b["to"][0]) + 4.0, Y(f, b["to"][1]) + 16.0, round(b["angle"], 1), b["radius"]))
        for b in parsed["camber"]:
            if b["face"] == f and abs(b["y"]) > 1e-9:
                mid = Y(f, Hf / 2.0)
                rise = math.copysign(min(Hf * sv * 0.4, 14.0), b["y"])
                out.append('<path d="M %.2f %.2f Q %.2f %.2f %.2f %.2f" class="nc-in"/><text x="%.2f" y="%.2f" class="nc-sign">%+g mm</text>' % (X(0), mid, X(b["x"]), mid - 2.0 * rise, X(L), mid, X(b["x"]) + 4.0, mid - rise - 3.0, b["y"]))
        for sg in parsed["signs"]:
            if sg["face"] == f:
                out.append('<text x="%.2f" y="%.2f" class="nc-sign">%s</text>' % (X(sg["x"]), Y(f, sg["y"]), escape(sg["text"])))
    title = "%s · %s · L %s · heights not to scale" % (escape(str(hd.get("piece", ""))), escape(str(hd.get("profile", ""))), _f(L))
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %.0f %.0f" class="nc-view"><text x="8" y="18" class="nc-title">%s</text>%s</svg>' % (width, total, title, "".join(out)))


def summary(parsed: dict) -> dict:
    hd = parsed["header"]
    by: dict = {}
    for c in parsed["contours"]:
        by[c["block"]] = by.get(c["block"], 0) + 1
    return {"piece": hd.get("piece", ""), "profile": hd.get("profile", ""), "code": hd.get("code", ""), "length": hd.get("length", 0.0), "grade": hd.get("grade", ""),
            "holes": len(parsed["holes"]), "slots": sum(1 for x in parsed["holes"] if x.get("slot")), "contours": by, "signs": len(parsed["signs"]),
            "tolerance": parsed["tolerance"], "camber": parsed["camber"], "bends": parsed["bends"], "saw": [hd.get(k, 0.0) for k in ("web_start", "web_end", "flange_start", "flange_end")], "blocks": sorted(set(parsed["blocks"]))}


def plate_dxf(pl: dict, path: str) -> str:
    import ezdxf

    doc = ezdxf.new("R2018", setup=True)
    doc.units = 4
    doc.header["$INSUNITS"] = 4
    for name in ("CUT", "HOLES", "MARK"):
        if name not in doc.layers:
            doc.layers.add(name)
    msp = doc.modelspace()
    w, hh = pl["w"], pl["h"]
    loop = [(x + w / 2.0, y + hh / 2.0) for x, y in (pl["outline"][:-1] if pl["outline"] else [(-w / 2.0, -hh / 2.0), (w / 2.0, -hh / 2.0), (w / 2.0, hh / 2.0), (-w / 2.0, hh / 2.0)])]
    msp.add_lwpolyline(loop, close=True, dxfattribs={"layer": "CUT"})
    for q in pl["holes"]:
        cx, cy, r = q["x"] + w / 2.0, q["y"] + hh / 2.0, q["d"] / 2.0
        if q.get("slot"):
            hs = q["slot"] / 2.0
            if q.get("dir", "u") == "u":
                pts = [(cx - hs, cy - r, 0.0), (cx + hs, cy - r, 1.0), (cx + hs, cy + r, 0.0), (cx - hs, cy + r, 1.0)]
            else:
                pts = [(cx + r, cy - hs, 0.0), (cx + r, cy + hs, 1.0), (cx - r, cy + hs, 0.0), (cx - r, cy - hs, 1.0)]
            msp.add_lwpolyline(pts, format="xyb", close=True, dxfattribs={"layer": "HOLES"})
        else:
            msp.add_circle((cx, cy), r, dxfattribs={"layer": "HOLES"})
    if pl.get("grout"):
        msp.add_circle((w / 2.0, hh / 2.0), pl["grout"] / 2.0, dxfattribs={"layer": "HOLES"})
    if pl.get("fold"):
        doc.layers.add("BEND")
        x = pl["fold"]["x"]
        msp.add_line((x, 0.0), (x, hh), dxfattribs={"layer": "BEND"})
        msp.add_text("%g deg R%g" % (round(pl["fold"]["angle"], 1), pl["fold"]["r"]), height=min(6.0, hh / 12.0), dxfattribs={"layer": "BEND"}).set_placement((x + 2.0, hh / 2.0))
    msp.add_text("%s PL%g %s" % (pl["name"], pl["t"], pl["grade"]), height=min(10.0, hh / 8.0), dxfattribs={"layer": "MARK"}).set_placement((min(10.0, w / 10.0), min(10.0, hh / 10.0)))
    doc.saveas(path)
    return path
