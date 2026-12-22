import math
from xml.sax.saxutils import escape

import numpy as np

from app.building import detailing as DT
from app.building import steel as S

HEAD = ("order", "drawing", "phase", "piece", "grade", "quantity", "profile", "code", "length", "height", "width", "flange", "web", "radius", "mass_m", "paint_m",
        "web_start", "web_end", "flange_start", "flange_end", "text1", "text2", "text3", "text4")
CONTOURS = ("AK", "IK", "KO", "PU")
BLOCKS = ("ST", "EN", "BO", "SI", "AK", "IK", "PU", "KO", "SC", "TO", "UE", "PR", "KA") + tuple("E%d" % i for i in range(10))
FACES = ("o", "v", "u", "h")


class Nc1Error(ValueError):
    pass


def _f(v: float) -> str:
    return "%.2f" % (0.0 if abs(v) < 0.005 else v)


def _header(order: str, drawing: str, piece: str, grade: str, profile: str, code: str, L: float, hgt: float, wid: float, tf: float, tw: float, r: float, mass_m: float, cuts=(0.0, 0.0, 0.0, 0.0)) -> list:
    return ["ST", "  %s" % order[:30], "  %s" % drawing[:30], "  1", "  %s" % piece[:30], "  %s" % (grade or "S355")[:20], "  1", "  %s" % profile[:30], "  %s" % code,
            "  %s" % _f(L), "  %s" % _f(hgt), "  %s" % _f(wid), "  %s" % _f(tf), "  %s" % _f(tw), "  %s" % _f(r), "  %.3f" % mass_m, "  %.3f" % 0.0] + ["  %.3f" % c for c in cuts] + ["  -", "  -", "  -", "  -"]


def _hole_line(face: str, x: float, y: float, d: float, depth: float, slot: float = 0.0, angle: float = 0.0) -> str:
    if slot > 0:
        return "  %s %10.2fs %9.2f %9.2f %9.2fl %9.2f %9.2f %9.2f" % (face, x, y, d, 0.0, slot, 0.0, angle)
    return "  %s %10.2fs %9.2f %9.2f %9.2f" % (face, x, y, d, depth)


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


def member_local(h: dict, e: dict, pt, trim0: float) -> tuple:
    a, t, side, up = S.frame(h, e)
    p = DT._i(e["profile"])
    rel = np.asarray(pt, float) - a
    x = float(np.dot(rel, t)) - trim0
    cu, cs = float(np.dot(rel, up)), float(np.dot(rel, side))
    if abs(cu) >= p["d"] / 2.0 - 1.0:
        return x, cs + p["w"] / 2.0, "o" if cu > 0 else "u"
    return x, cu + p["d"] / 2.0, "v" if cs > 0 else "h"


def _web_loop(L: float, d: float, cuts: list) -> list:
    cope = {(c["end"], c["flange"]): c for c in cuts if c["type"] == "cope"}
    pts = []
    c = cope.get(("start", "bottom"))
    pts += [(0.0, c["depth"]), (c["length"], c["depth"]), (c["length"], 0.0)] if c else [(0.0, 0.0)]
    c = cope.get(("end", "bottom"))
    pts += [(L - c["length"], 0.0), (L - c["length"], c["depth"]), (L, c["depth"])] if c else [(L, 0.0)]
    c = cope.get(("end", "top"))
    pts += [(L, d - c["depth"]), (L - c["length"], d - c["depth"]), (L - c["length"], d)] if c else [(L, d)]
    c = cope.get(("start", "top"))
    pts += [(c["length"], d), (c["length"], d - c["depth"]), (0.0, d - c["depth"])] if c else [(0.0, d)]
    return pts + [pts[0]]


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


def member(h: dict, e: dict, order: str = "FormCAD") -> str:
    if e["kind"] not in ("column", "beam"):
        raise Nc1Error("NC1 files are written for straight members.")
    p = e["profile"]
    a, b = S.axis(h, e)
    ca, cb = DT.cut_axis(h, e)
    trim0 = float(np.linalg.norm(ca - a))
    L = float(np.linalg.norm(cb - ca))
    code = {"i": "I", "circle": "RO", "channel": "U", "angle": "L", "tee": "T"}.get(p["kind"], "M")
    ip = DT._i(p)
    tw, tf = (ip["tw"], ip["tf"]) if p["kind"] == "i" else (p["tw"], p["tf"]) if p["kind"] in ("channel", "tee") else (p["t"], p["t"]) if p.get("t") else (0.0, 0.0)
    hgt, wid = p["d"], p["w"]
    if p["kind"] == "circle" and not p.get("t"):
        code = "RU"
    elif p["kind"] == "rect" and not p.get("t") and str(p.get("name") or "").startswith("FL") and not e.get("cuts"):
        code, hgt, wid = "B", max(p["d"], p["w"]), min(p["d"], p["w"])
        tw = tf = wid
    r = S.catalogue().get(p.get("name", ""), {}).get("r", 0.0)
    mass =round(S.area({**p, "r": r}) * 1e-6 * S.DENSITY, 3)
    cuts = e.get("cuts") or []
    ang = {c["end"]: c for c in cuts if c["type"] == "angle"}
    angles = (ang["start"]["web"] if "start" in ang else 0.0, ang["end"]["web"] if "end" in ang else 0.0, ang["start"]["flange_angle"] if "start" in ang else 0.0, ang["end"]["flange_angle"] if "end" in ang else 0.0)
    lines = _header(order, e["id"], e["id"], e.get("grade") or "S355", p.get("name") or code, code, L, hgt, wid, tf, tw, r, mass, angles)
    f = fab_of(h, e)
    lines += _extras(f, L)
    shaped = [c for c in cuts if c["type"] in ("cope", "notch", "bevel")]
    if shaped and p["kind"] == "i":
        lines.append("AK")
        for fl, face in (("top", "o"), ("bottom", "u")):
            loop = _flange_loop(L, p["w"], tw, cuts, fl)
            bev = {}
            for c in cuts:
                if c["type"] == "bevel" and c["flange"] in (fl, "both"):
                    xs = [q[0] for q in loop[:-1]]
                    xe, ye = (min(xs), p["w"]) if c["end"] == "start" else (max(xs), 0.0)
                    for i, q in enumerate(loop[:-1]):
                        if abs(q[0] - xe) < 1e-6 and abs(q[1] - ye) < 1e-6:
                            bev[i] = (c["angle"], c["root"])
            lines += _contour(face, loop, bev)
        lines += _contour("v", _web_loop(L, p["d"], cuts))
    hl = DT.holes(h).get(e["id"], [])
    if hl:
        lines.append("BO")
        for hole in hl:
            x, y, face = S.local_hole(h, e, hole)
            lines.append(_hole_line(face, x - trim0, y, hole["d"], hole["depth"], hole.get("slot", 0.0)))
    marks = []
    for P in DT.all_parts(h).values():
        marks += P["marks"].get(e["id"], [])
    loops = []
    for poly in marks:
        loc = [member_local(h, e, q, trim0) for q in poly]
        loops.append((loc[0][2], [(x, y) for x, y, _ in loc]))
    lines += _marked(f, loops)
    lines += ["SI", _sign("v", min(100.0, L / 4.0), p["d"] / 2.0, e.get("mark") or e["id"])]
    lines.append("EN")
    return "\n".join(lines) + "\n"


def plate(pl: dict, order: str = "FormCAD", fab: dict | None = None) -> str:
    w, hh, t = pl["w"], pl["h"], pl["t"]
    mass_m = hh * t * 1e-6 * S.DENSITY
    lines = _header(order, pl["name"], pl["name"], pl["grade"], "PL%g" % t, "B", w, hh, t, t, t, 0.0, round(mass_m, 3))
    lines += _extras({**FAB, **(fab or {}), "camber": 0.0}, w)
    if pl["outline"]:
        lines.append("AK")
        lines += _contour("v", [(x + w / 2.0, y + hh / 2.0) for x, y in pl["outline"]])
    if pl.get("fold"):
        b = pl["fold"]
        lines += ["KA", "  %10.2f %9.2f %10.2f %9.2f %8.2f %8.2f" % (b["x"], 0.0, b["x"], hh, b["angle"], b["r"])]
    if pl["holes"]:
        lines.append("BO")
        for q in pl["holes"]:
            lines.append(_hole_line("v", q["x"] + w / 2.0, q["y"] + hh / 2.0, q["d"], t, q.get("slot", 0.0), 0.0 if q.get("dir", "u") == "u" else 90.0))
    if pl.get("grout"):
        R = pl["grout"] / 2.0
        cx, cy = w / 2.0, hh / 2.0
        lines.append("IK")
        lines += _contour("v", [(cx + R, cy, 0.0), (cx - R, cy, -R), (cx + R, cy, -R)])
    lines += ["SI", _sign("v", min(20.0, w / 4.0), min(20.0, hh / 4.0), pl["name"])]
    lines.append("EN")
    return "\n".join(lines) + "\n"


def angle(an: dict, order: str = "FormCAD", fab: dict | None = None) -> str:
    prof = "L%gx%gx%g" % (an["la"], an["lb"], an["t"])
    area = (an["la"] + an["lb"] - an["t"]) * an["t"]
    lines = _header(order, an["name"], an["name"], an["grade"], prof, "L", an["L"], an["la"], an["lb"], an["t"], an["t"], 0.0, round(area * 1e-6 * S.DENSITY, 3))
    lines += _extras({**FAB, **(fab or {}), "camber": 0.0}, an["L"])
    lines.append("BO")
    for z, y in an["holes_a"]:
        lines.append(_hole_line("v", z, y, an["d"], an["t"]))
    for z, y in an["holes_b"]:
        lines.append(_hole_line("u", z, y, an["d"], an["t"]))
    lines += ["SI", _sign("v", 10.0, an["la"] / 2.0, an["name"])]
    lines.append("EN")
    return "\n".join(lines) + "\n"


def pieces(h: dict, ids: list | None = None, order: str = "FormCAD") -> list:
    out = []
    want = set(ids or [])
    for e in sorted(h["elements"].values(), key=lambda x: x["id"]):
        if want and e["id"] not in want:
            continue
        if e["kind"] in ("column", "beam") and e["profile"].get("name"):
            out.append((e["id"], member(h, e, order)))
        elif e["kind"] == "connection":
            P = DT.all_parts(h).get(e["id"])
            if P is None:
                continue
            f = fab_of(h, e)
            for pl in P["plates"]:
                out.append((pl["name"], plate(pl, order, f)))
            for an in P["angles"]:
                out.append((an["name"], angle(an, order, f)))
    return out


def _num(tok: str) -> tuple:
    j = len(tok)
    while j and tok[j - 1].isalpha():
        j -= 1
    return float(tok[:j]), tok[j:]


def parse(text: str) -> dict:
    out: dict = {"header": {}, "holes": [], "contours": [], "signs": [], "cuts": [], "other": {}, "blocks": [], "tolerance": None, "camber": [], "bends": []}
    block = ""
    st: list = []
    cur = None
    for raw in text.splitlines():
        s = raw.strip()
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
                t = s.split()
                face = t[0] if t[0].isalpha() else "v"
                k = 1 if t[0].isalpha() else 0
                x, xs = _num(t[k])
                y, _ = _num(t[k + 1])
                d = float(t[k + 2])
                depth, code = _num(t[k + 3]) if len(t) > k + 3 else (0.0, "")
                hole = {"face": face, "x": x, "y": y, "d": d, "depth": depth, "code": code, "ref": xs}
                if code == "l" and len(t) >= k + 7:
                    hole["slot"], hole["slot_w"], hole["slot_angle"] = float(t[k + 4]), float(t[k + 5]), float(t[k + 6])
                out["holes"].append(hole)
            elif block in CONTOURS:
                t = s.split()
                if t[0].isalpha():
                    face, t = t[0], t[1:]
                    if cur is None or _closed(cur) or face != cur["face"]:
                        cur = {"block": block, "face": face, "pts": []}
                        out["contours"].append(cur)
                elif cur is None:
                    cur = {"block": block, "face": "v", "pts": []}
                    out["contours"].append(cur)
                x, _ = _num(t[0])
                y, _ = _num(t[1])
                rr = float(t[2]) if len(t) > 2 else 0.0
                pt = {"x": x, "y": y, "r": rr}
                if len(t) >= 5:
                    pt["bevel"] = [float(t[3]), float(t[4])]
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
                v = [float(q) for q in s.split()]
                out["bends"].append({"from": v[0:2], "to": v[2:4], "angle": v[4], "radius": v[5] if len(v) > 5 else 0.0})
            elif block not in ("EN", ""):
                out["other"].setdefault(block, []).append(s)
        except (ValueError, IndexError):
            raise Nc1Error("Line %r in block %s could not be read." % (s[:60], block))
    if "ST" not in out["blocks"]:
        raise Nc1Error("That is not a DSTV file: it has no ST block.")
    for i, k in enumerate(HEAD):
        if i < len(st):
            out["header"][k] = st[i]
    for k in ("length", "height", "width", "flange", "web", "radius", "web_start", "web_end", "flange_start", "flange_end"):
        try:
            out["header"][k] = float(out["header"].get(k, 0.0))
        except ValueError:
            out["header"][k] = 0.0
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
    cx, cy = mx - nx * hgt * sg, my - ny * hgt * sg
    a0, a1 = math.atan2(y0 - cy, x0 - cx), math.atan2(y1 - cy, x1 - cx)
    if sg > 0 and a1 <= a0:
        a1 += 2 * math.pi
    if sg < 0 and a1 >= a0:
        a1 -= 2 * math.pi
    return [(cx + R * math.cos(a0 + (a1 - a0) * k / steps), cy + R * math.sin(a0 + (a1 - a0) * k / steps)) for k in range(1, steps + 1)]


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
            pts = []
            prev = None
            for p in c["pts"]:
                q = (p["x"], p["y"])
                pts += [q] if prev is None else _arc(prev, q, p["r"])
                prev = q
            cls = {"AK": "nc-out", "IK": "nc-in", "KO": "nc-mark", "PU": "nc-mark"}[c["block"]]
            out.append('<polyline points="%s" class="%s"/>' % (" ".join("%.2f,%.2f" % (X(a), Y(f, b)) for a, b in pts), cls))
        for hole in parsed["holes"]:
            if hole["face"] != f and not (f == "v" and hole["face"] == "h"):
                continue
            rx, ry = max(hole["d"] / 2.0 * s, 0.8), max(hole["d"] / 2.0 * sv, 0.8)
            cx, cy = X(hole["x"]), Y(f, hole["y"])
            if hole.get("slot"):
                ln = hole["slot"] * s
                out.append('<rect x="%.2f" y="%.2f" width="%.2f" height="%.2f" rx="%.2f" ry="%.2f" class="nc-hole"/>' % (cx - ln / 2.0 - rx, cy - ry, ln + 2 * rx, 2 * ry, rx, ry))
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
