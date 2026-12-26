import math
import time
import xml.etree.ElementTree as ET

import numpy as np

from app.site.tin import SiteError

KINDS = ("line", "arc", "spiral")
NS = "http://www.landxml.org/schema/LandXML-1.2"


MOST = 20000


def _pvis(raw) -> list:
    out = []
    if len(raw or []) > MOST:
        raise SiteError("A vertical profile holds at most %s points; this one has %s." % (format(MOST, ","), format(len(raw), ",")))
    for p in raw or []:
        L = float(p[2]) if len(p) > 2 and p[2] not in (None, "") else 0.0
        if L < 0:
            raise SiteError("A vertical curve has a length of zero or more.")
        out.append([float(p[0]), float(p[1])] + ([L] if L > 0 else []))
    pv = sorted(out)
    for a, b in zip(pv, pv[1:]):
        if a[0] == b[0]:
            raise SiteError("Two profile points share the station %.3f m." % (a[0] / 1000.0))
        la, lb = (a[2] if len(a) > 2 and a is not pv[0] else 0.0), (b[2] if len(b) > 2 and b is not pv[-1] else 0.0)
        if la / 2 + lb / 2 > b[0] - a[0] + 1e-6:
            raise SiteError("The vertical curves at %.3f m and %.3f m overlap; make one shorter." % (a[0] / 1000.0, b[0] / 1000.0))
    return pv


def norm(raw: dict) -> dict:
    corners = None
    if raw.get("corners"):
        from app.site.plan import from_corners

        corners = from_corners(raw["corners"])
        raw = {**raw, **{k: corners[k] for k in ("start", "bearing", "elements")}}
    els = []
    if len(raw.get("elements") or []) > MOST:
        raise SiteError("An alignment holds at most %s elements; this one has %s." % (format(MOST, ","), format(len(raw["elements"]), ",")))
    for e in raw.get("elements") or []:
        k = str(e.get("type") or "")
        if k not in KINDS:
            raise SiteError("An alignment element is a line, an arc or a spiral.")
        L = float(e.get("length") or 0.0)
        if not 1.0 <= L <= 1e8:
            raise SiteError("An element length is 1 mm to 100 km.")
        out = {"type": k, "length": L}
        if k != "line":
            d = str(e.get("turn") or "left")
            if d not in ("left", "right"):
                raise SiteError("An arc or spiral turns left or right.")
            out["turn"] = d
        if k == "arc":
            out["radius"] = float(e.get("radius") or 0.0)
            if out["radius"] <= 0:
                raise SiteError("An arc has a radius.")
        if k == "spiral":
            rs = e.get("r_start")
            re_ = e.get("r_end")
            out["r_start"] = None if rs in (None, "", "inf", math.inf) else float(rs)
            out["r_end"] = None if re_ in (None, "", "inf", math.inf) else float(re_)
            if out["r_start"] is None and out["r_end"] is None:
                raise SiteError("A spiral has a radius at one end at least.")
        els.append(out)
    if not els:
        raise SiteError("An alignment needs one element or more.")
    start = [float(v) for v in (raw.get("start") or [0.0, 0.0])[:2]]
    return {"name": str(raw.get("name") or "Alignment")[:80], "start": start, "bearing": float(raw.get("bearing", 90.0)), "station": float(raw.get("station", 0.0)), "elements": els,
            "profile": _pvis(raw.get("profile")), **({"corners": corners["corners"]} if corners else {})}


def _curv(r):
    return 0.0 if r is None else 1.0 / r


def walk(al: dict, step: float = 1000.0) -> list:
    x, y = al["start"]
    th = math.radians(90.0 - al["bearing"])
    sta = al["station"]
    out = [{"sta": sta, "x": x, "y": y, "th": th, "el": -1}]
    for i, e in enumerate(al["elements"]):
        L = e["length"]
        n = max(1, int(math.ceil(L / step)))
        sgn = 1.0 if e.get("turn") == "left" else -1.0
        if e["type"] == "line":
            k0 = k1 = 0.0
        elif e["type"] == "arc":
            k0 = k1 = sgn / e["radius"]
        else:
            k0, k1 = sgn * _curv(e["r_start"]), sgn * _curv(e["r_end"])
        sub = 8
        ds = L / (n * sub)
        s = 0.0
        for j in range(n):
            for _ in range(sub):
                km = k0 + (k1 - k0) * ((s + ds / 2.0) / L)
                th_mid = th + km * ds / 2.0
                x += ds * math.cos(th_mid)
                y += ds * math.sin(th_mid)
                th += km * ds
                s += ds
            out.append({"sta": sta + s, "x": x, "y": y, "th": th, "el": i})
        sta += L
    return out


def stations(al: dict) -> list:
    out = [al["station"]]
    for e in al["elements"]:
        out.append(out[-1] + e["length"])
    return [round(s, 6) for s in out]


def ends(al: dict) -> list:
    pts = walk(al, 250.0)
    by = {}
    for p in pts:
        by[p["el"]] = p
    starts = [pts[0]] + [by[i] for i in range(len(al["elements"]) - 1)]
    return [(starts[i], by[i]) for i in range(len(al["elements"]))]


def profile_z(al: dict, sta: float):
    z = profile_zs(al, [sta])
    return None if z is None else float(z[0])


def profile_zs(al: dict, stas):
    pv = sorted(al.get("profile") or [])
    if not pv:
        return None
    s = np.asarray(stas, float)
    ps, pz = np.array([p[0] for p in pv]), np.array([p[1] for p in pv])
    z = np.interp(s, ps, pz)
    for c in curves(al):
        x = s - c["from"]
        on = (x > 0) & (x < c["length"])
        z[on] = c["z"] + c["g1"] * x[on] + (c["g2"] - c["g1"]) / (2.0 * c["length"]) * x[on] ** 2
    return z


def curves(al: dict) -> list:
    pv = sorted(al.get("profile") or [])
    out = []
    for a, b, c in zip(pv, pv[1:], pv[2:]):
        L = b[2] if len(b) > 2 else 0.0
        if L <= 0:
            continue
        g1, g2 = (b[1] - a[1]) / (b[0] - a[0]), (c[1] - b[1]) / (c[0] - b[0])
        rec = {"pvi": b[0], "pvi_z": b[1], "from": b[0] - L / 2.0, "to": b[0] + L / 2.0, "length": L, "g1": g1, "g2": g2, "z": b[1] - g1 * L / 2.0,
               "kind": "crest" if g1 > g2 else "sag", "k_m": round(L / 1000.0 / (abs(g2 - g1) * 100.0), 3) if abs(g2 - g1) > 1e-6 else None, "turn": None}
        if g1 * g2 < 0:
            x = -g1 * L / (g2 - g1)
            rec["turn"] = [rec["from"] + x, rec["z"] + g1 * x / 2.0]
        out.append(rec)
    return out


def grades(al: dict) -> list:
    pv = sorted(al.get("profile") or [])
    return [{"from": a[0], "to": b[0], "grade_percent": round((b[1] - a[1]) / max(b[0] - a[0], 1e-9) * 100.0, 3)} for a, b in zip(pv, pv[1:])]


def ground_profile(al: dict, tin: dict | None, step: float = 5000.0) -> list:
    from app.site import tin as T

    pts = walk(al, step)
    if tin is None:
        return [{"sta": p["sta"], "ground": None, "design": profile_z(al, p["sta"])} for p in pts]
    z = T.sample(tin, np.array([[p["x"], p["y"]] for p in pts]))
    return [{"sta": round(p["sta"], 3), "ground": None if np.isnan(zz) else round(float(zz), 3), "design": profile_z(al, p["sta"])} for p, zz in zip(pts, z)]


def _ne(x, y) -> str:
    return "%.6f %.6f" % (y / 1000.0, x / 1000.0)


def shown_station(al: dict, sta: float, before: bool = False) -> float:
    """The station written on the plan: past an equation it counts on from the equation's ahead station."""
    past = [e for e in al.get("equations") or [] if (sta > e["back"] if before else sta >= e["back"])]
    last = max(past, key=lambda e: e["back"], default=None)
    return float(sta) if last is None else float(sta) - last["back"] + last["ahead"]


def _tangents_meet(p0: dict, p1: dict) -> tuple:
    a, b = p0["th"], p1["th"]
    s = math.sin(b - a)
    dx, dy = p1["x"] - p0["x"], p1["y"] - p0["y"]
    t = (dx * math.sin(b) - dy * math.cos(b)) / s if abs(s) > 1e-9 else math.hypot(dx, dy) / 2.0
    return p0["x"] + t * math.cos(a), p0["y"] + t * math.sin(a)


def _angle_of(el, root, ns: str) -> float:
    """The turn of a curve in radians as the file gives it, or 0."""
    v = float(el.get("delta") or 0.0)
    u = root.find(ns + "Units")
    kind = (u[0].get("angularUnit") or "radians") if u is not None and len(u) else "decimal degrees"
    if "dd.mm.ss" in kind:
        d = math.floor(abs(v) + 1e-9)
        m = (abs(v) - d) * 100.0
        s = (m - math.floor(m + 1e-7)) * 100.0
        v, kind = d + math.floor(m + 1e-7) / 60.0 + s / 3600.0, "decimal degrees"
    return abs(v) * {"radians": 1.0, "grads": math.pi / 200.0}.get(kind, math.pi / 180.0)


def _sweep(el, ns: str, at: dict, R: float, near: tuple, said: float) -> float:
    """The turn from both ends and the radius. The long way round is taken when the file's angle or the line before or after asks for it."""
    (n0, e0), (n1, e1) = at["Start"], at["End"]
    chord = math.hypot(n1 - n0, e1 - e0)
    if chord > 2.0 * R * 1.0005 or chord < 1.0:
        raise SiteError("A curve of radius %.3f does not reach from its start to its end, %.3f away." % (R / 1000.0, chord / 1000.0))
    short = 2.0 * math.asin(min(chord / 2.0 / R, 1.0))
    both = (short, 2.0 * math.pi - short)
    if said:
        return min(both, key=lambda d: abs(d - said))
    side = 1.0 if el.get("rot") == "ccw" else -1.0
    for line, part in zip(near, (-0.5, 0.5)):
        ends = [_point(line, ns, n) for n in ("Start", "End")] if line is not None and line.tag == ns + "Line" else [None]
        if None in ends or math.dist(*ends) < 1.0:
            continue
        (a, b), (c, d) = ends
        want = math.atan2(c - a, d - b)
        return min(both, key=lambda t: abs(math.remainder(math.atan2(n1 - n0, e1 - e0) + side * part * t - want, 2.0 * math.pi)))
    return short


def _point(el, ns: str, name: str):
    x = el.find(ns + name)
    return [float(v) * 1000.0 for v in x.text.split()[:2]] if x is not None and x.text and len(x.text.split()) >= 2 else None


def _curve_from_points(el, ns: str, L: float, near: tuple = (None, None), said: float = 0.0) -> tuple:
    at = {}
    for n in ("Start", "Center", "End"):
        x = el.find(ns + n)
        if x is not None and x.text and len(x.text.split()) >= 2:
            at[n] = [float(v) * 1000.0 for v in x.text.split()[:2]]
    R = float(el.get("radius") or 0.0) * 1000.0
    if not R and "Start" in at and "Center" in at:
        R = math.dist(at["Start"], at["Center"])
    if not L and len(at) == 3:
        (n0, e0), (nc, ec), (n1, e1) = at["Start"], at["Center"], at["End"]
        turn = math.atan2(n1 - nc, e1 - ec) - math.atan2(n0 - nc, e0 - ec)
        L = R * ((turn if el.get("rot") == "ccw" else -turn) % (2.0 * math.pi))
    if not R and L and said:
        R = L / said
    if not R and "Start" in at and "End" in at:
        chord = math.dist(at["Start"], at["End"])
        if not said and L > chord > 0:
            lo, hi = 1e-6, 2.0 * math.pi - 1e-9
            for _ in range(80):
                mid = (lo + hi) / 2.0
                lo, hi = (mid, hi) if 2.0 * math.sin(mid / 2.0) / mid > chord / L else (lo, mid)
            said = lo
        if said and math.sin(said / 2.0) > 1e-9:
            R = chord / 2.0 / math.sin(said / 2.0)
    if R and not L and "Start" in at and "End" in at:
        L = R * _sweep(el, ns, at, R, near, said)
    if R and not L and said:
        L = R * said
    if not R or not L:
        raise SiteError("A curve gives neither its radius nor what it follows from.")
    return R, L


def _split_unequal(pv: list) -> list:
    """An unequal vertical curve is two parabolas that meet at the station of its corner, each with a corner of its own."""
    out = []
    for i, p in enumerate(pv):
        if len(p) == 4:
            s, z, a, b = p
            if a <= 0 or b <= 0 or not 0 < i < len(pv) - 1:
                out.append([s, z, 0.0])
                continue
            g1, g2 = (z - pv[i - 1][1]) / (s - pv[i - 1][0]), (pv[i + 1][1] - z) / (pv[i + 1][0] - s)
            out += [[s - a / 2.0, z - g1 * a / 2.0, max(a - 2.0, 0.0)], [s + b / 2.0, z + g2 * b / 2.0, max(b - 2.0, 0.0)]]
        else:
            out.append(p)
    return out


def to_landxml(alignments: list, surfaces: list) -> str:
    ET.register_namespace("", NS)
    root = ET.Element("{%s}LandXML" % NS, {"version": "1.2", "date": time.strftime("%Y-%m-%d"), "time": time.strftime("%H:%M:%S")})
    ET.SubElement(root, "{%s}Units" % NS).append(ET.Element("{%s}Metric" % NS, {"linearUnit": "meter", "areaUnit": "squareMeter", "volumeUnit": "cubicMeter", "temperatureUnit": "celsius", "pressureUnit": "HPA", "diameterUnit": "meter", "angularUnit": "decimal degrees", "directionUnit": "decimal degrees"}))
    if surfaces:
        ss = ET.SubElement(root, "{%s}Surfaces" % NS)
        for s in surfaces:
            sf = ET.SubElement(ss, "{%s}Surface" % NS, {"name": s["name"]})
            df = ET.SubElement(ET.SubElement(sf, "{%s}Definition" % NS, {"surfType": "TIN"}), "{%s}Pnts" % NS)
            for i, p in enumerate(s["verts"], 1):
                ET.SubElement(df, "{%s}P" % NS, {"id": str(i)}).text = "%.4f %.4f %.4f" % (p[1] / 1000.0, p[0] / 1000.0, p[2] / 1000.0)
            fc = ET.SubElement(sf.find("{%s}Definition" % NS), "{%s}Faces" % NS)
            for t in s["tris"]:
                ET.SubElement(fc, "{%s}F" % NS).text = "%d %d %d" % (t[0] + 1, t[1] + 1, t[2] + 1)
    if alignments:
        aa = ET.SubElement(root, "{%s}Alignments" % NS)
        for al in alignments:
            total = sum(e["length"] for e in al["elements"])
            a = ET.SubElement(aa, "{%s}Alignment" % NS, {"name": al["name"], "length": "%.6f" % (total / 1000.0), "staStart": "%.6f" % (al["station"] / 1000.0)})
            cg = ET.SubElement(a, "{%s}CoordGeom" % NS)
            sta = al["station"]
            for e, (p0, p1) in zip(al["elements"], ends(al)):
                attrs = {"staStart": "%.6f" % (sta / 1000.0), "length": "%.9f" % (e["length"] / 1000.0)}
                if e["type"] == "line":
                    el = ET.SubElement(cg, "{%s}Line" % NS, attrs)
                elif e["type"] == "arc":
                    attrs.update(rot="ccw" if e["turn"] == "left" else "cw", radius="%.9f" % (e["radius"] / 1000.0))
                    el = ET.SubElement(cg, "{%s}Curve" % NS, attrs)
                else:
                    attrs.update(rot="ccw" if e["turn"] == "left" else "cw", spiType="clothoid", radiusStart="INF" if e["r_start"] is None else "%.6f" % (e["r_start"] / 1000.0), radiusEnd="INF" if e["r_end"] is None else "%.6f" % (e["r_end"] / 1000.0))
                    el = ET.SubElement(cg, "{%s}Spiral" % NS, attrs)
                ET.SubElement(el, "{%s}Start" % NS).text = _ne(p0["x"], p0["y"])
                if e["type"] == "arc":
                    r = e["radius"] * (1.0 if e["turn"] == "left" else -1.0)
                    ET.SubElement(el, "{%s}Center" % NS).text = _ne(p0["x"] - r * math.sin(p0["th"]), p0["y"] + r * math.cos(p0["th"]))
                if e["type"] == "spiral":
                    ET.SubElement(el, "{%s}PI" % NS).text = _ne(*_tangents_meet(p0, p1))
                ET.SubElement(el, "{%s}End" % NS).text = _ne(p1["x"], p1["y"])
                sta += e["length"]
            for eq in sorted(al.get("equations") or [], key=lambda v: v["back"]):
                ET.SubElement(a, "{%s}StaEquation" % NS, {"staAhead": "%.6f" % (eq["ahead"] / 1000.0), "staBack": "%.6f" % (shown_station(al, eq["back"], True) / 1000.0), "staInternal": "%.6f" % (eq["back"] / 1000.0)})
            if al.get("profile"):
                pr = ET.SubElement(ET.SubElement(a, "{%s}Profile" % NS), "{%s}ProfAlign" % NS, {"name": al["name"] + " design"})
                for p in sorted(al["profile"]):
                    el = ET.SubElement(pr, "{%s}%s" % (NS, "ParaCurve" if len(p) > 2 else "PVI"), {"length": "%.6f" % (p[2] / 1000.0)} if len(p) > 2 else {})
                    el.text = "%.6f %.6f" % (p[0] / 1000.0, p[1] / 1000.0)
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode")


def from_landxml(text: str) -> dict:
    try:
        root = ET.fromstring(text)
    except ET.ParseError as err:
        raise SiteError("The LandXML file cannot be read: %s" % err)
    ns = root.tag.split("}")[0] + "}" if root.tag.startswith("{") else ""
    out = {"alignments": [], "surfaces": [], "left_out": []}
    for a in root.iter(ns + "Alignment"):
        try:
            al = _road(a, root, ns)
        except (SiteError, ValueError, TypeError, IndexError, ZeroDivisionError) as err:
            out["left_out"].append({"name": a.get("name") or "Alignment", "why": str(err) if isinstance(err, SiteError) else "A number in it is missing or cannot be read."})
            continue
        if al is not None:
            out["alignments"].append(al)
    for nth, s in enumerate(root.iter(ns + "Surface")):
        pts = {}
        for p in s.iter(ns + "P"):
            n, e, z = (float(v) for v in p.text.split()[:3])
            pts[p.get("id")] = [e * 1000.0, n * 1000.0, z * 1000.0]
        ids = list(pts)
        index = {k: i for i, k in enumerate(ids)}
        faces = []
        for f in s.iter(ns + "F"):
            w = (f.text or "").split()[:4]
            if len(w) < 3 or f.get("i") == "1" or any(i not in index for i in w):
                continue
            faces.append([index[i] for i in w[:3]])
            if len(w) == 4 and w[3] != w[2]:
                faces.append([index[w[0]], index[w[2]], index[w[3]]])
        if pts and faces:
            out["surfaces"].append({"name": s.get("name") or "Surface", "nth": nth, "verts": [pts[k] for k in ids], "tris": faces})
    return out


def _in_place(al: dict, given: list) -> dict:
    """The road if every part ends where the file says. A road of lines alone gets its corners; any other that lies elsewhere is refused."""
    from app.site.plan import from_corners, poses

    ends = {i: (p[1][1], p[1][0]) for i, p in enumerate(given) if p[1]}
    if not ends:
        return al

    def astray(road):
        at = poses({**road, "elements": [*road["elements"], {"type": "line", "length": 1.0}]})[1:]
        room = lambda i: 50.0 + 2.0 * i + 1e-5 * (at[i][0] - road["station"])
        return next((i for i in ends if math.dist(at[i][1:3], ends[i]) > room(i)), None), at

    i, at = astray(al)
    if i is None:
        return al
    last, (x0, y0) = max(ends), al["start"]
    lean = math.degrees(math.atan2(ends[last][0] - x0, ends[last][1] - y0) - math.atan2(at[last][1] - x0, at[last][2] - y0))
    turned = {**al, "bearing": (al["bearing"] + lean) % 360.0}
    if astray(turned)[0] is None:
        return turned
    if all(e["type"] == "line" for e in al["elements"]) and all(a and b for a, b in given):
        gap = next((k for k in range(1, len(given)) if math.dist(given[k - 1][1], given[k][0]) > 50.0), None)
        if gap is not None:
            raise SiteError("Its parts %d and %d do not join: there are %.3f between them." % (gap, gap + 1, math.dist(given[gap - 1][1], given[gap][0]) / 1000.0))
        c = from_corners(_sharp([(p[1], p[0]) for p in (given[0][0], *(b for _, b in given))]))
        return {**al, **{k: c[k] for k in ("start", "bearing", "elements")}}
    raise SiteError("Its part %d would end %.3f from the place in the file. A part here goes on in the direction of the one before, so a corner between lines and curves cannot be kept." % (i + 1, math.dist(at[i][1:3], ends[i]) / 1000.0))


def _sharp(pts: list) -> list:
    """Corners without a curve as the smallest curve an alignment can hold, a few thousandths of the file's unit across."""
    out = [[*pts[0], 0.0]]
    for a, b, c in zip(pts, pts[1:], pts[2:]):
        turn = abs(math.remainder(math.atan2(c[1] - b[1], c[0] - b[0]) - math.atan2(b[1] - a[1], b[0] - a[0]), 2.0 * math.pi))
        if turn < 1e-6:
            continue
        half = math.tan(min(turn / 2.0, 1.57))
        out.append([*b, max(10.0, 6.0 * half / turn) / half])
    return [*out, [*pts[-1], 0.0]]


def _road(a, root, ns: str) -> dict | None:
    cg = a.find(ns + "CoordGeom")
    if cg is None:
        return None
    parts = [el for el in cg if isinstance(el.tag, str) and el.tag[len(ns):] in ("Line", "Curve", "Spiral", "IrregularLine", "Chain")]
    els = []
    first = None
    for i, el in enumerate(parts):
        tag = el.tag[len(ns):]
        if tag in ("IrregularLine", "Chain"):
            raise SiteError("It holds a line through many points, which an alignment here cannot follow.")
        L = float(el.get("length") or 0.0) * 1000.0
        st = el.find(ns + "Start")
        en = el.find(ns + "End")
        if first is None and st is not None and st.text:
            n, e = (float(v) for v in st.text.split()[:2])
            first = (e * 1000.0, n * 1000.0, en)
        if tag == "Line":
            if not L and st is not None and en is not None:
                n0, e0 = (float(v) for v in st.text.split()[:2])
                n1, e1 = (float(v) for v in en.text.split()[:2])
                L = math.hypot(n1 - n0, e1 - e0) * 1000.0
            els.append({"type": "line", "length": L})
        elif tag == "Curve":
            R, L = _curve_from_points(el, ns, L, (parts[i - 1] if i else None, parts[i + 1] if i + 1 < len(parts) else None), _angle_of(el, root, ns))
            els.append({"type": "arc", "length": L, "radius": R, "turn": "left" if el.get("rot") == "ccw" else "right"})
        else:
            rs, re_ = el.get("radiusStart", "INF"), el.get("radiusEnd", "INF")
            els.append({"type": "spiral", "length": L, "turn": "left" if el.get("rot") == "ccw" else "right", "r_start": None if rs.upper() == "INF" else float(rs) * 1000.0, "r_end": None if re_.upper() == "INF" else float(re_) * 1000.0})
    if not els or first is None:
        return None
    bearing = 90.0
    st_el = parts[0]
    en = st_el.find(ns + "End")
    if st_el.tag.endswith("Line") and en is not None:
        n1, e1 = (float(v) for v in en.text.split()[:2])
        bearing = math.degrees(math.atan2(e1 * 1000.0 - first[0], n1 * 1000.0 - first[1])) % 360.0
    else:
        c, pi = st_el.find(ns + "Center"), st_el.find(ns + "PI")
        if c is not None and c.text:
            nc, ec = (float(v) * 1000.0 for v in c.text.split()[:2])
            turn = 1.0 if st_el.get("rot") == "ccw" else -1.0
            bearing = math.degrees(math.atan2((nc - first[1]) * turn, -(ec - first[0]) * turn)) % 360.0
        elif pi is not None and pi.text and els[0].get("r_start") is None:
            np_, ep = (float(v) * 1000.0 for v in pi.text.split()[:2])
            bearing = math.degrees(math.atan2(ep - first[0], np_ - first[1])) % 360.0
        elif en is not None and en.text:
            ne, ee = (float(v) * 1000.0 for v in en.text.split()[:2])
            probe = walk({"start": [0.0, 0.0], "bearing": 0.0, "station": 0.0, "elements": els[:1]}, 1000.0)[-1]
            bearing = (math.degrees(math.atan2(ee - first[0], ne - first[1])) - math.degrees(math.atan2(probe["x"], probe["y"]))) % 360.0
    prof = []
    pa = next(a.iter(ns + "ProfAlign"), None)
    for pvi in pa if pa is not None else ():
        tag = pvi.tag[len(ns):]
        if tag not in ("PVI", "ParaCurve", "UnsymParaCurve", "CircCurve") or not pvi.text:
            continue
        s, z = (float(v) for v in pvi.text.split()[:2])
        if tag == "UnsymParaCurve":
            prof.append([s * 1000.0, z * 1000.0, float(pvi.get("lengthIn") or 0.0) * 1000.0, float(pvi.get("lengthOut") or 0.0) * 1000.0])
        else:
            prof.append([s * 1000.0, z * 1000.0, float(pvi.get("length") or 0.0) * 1000.0 if tag != "PVI" else 0.0])
    al = norm({"name": a.get("name") or "Alignment", "start": [first[0], first[1]], "bearing": bearing, "station": float(a.get("staStart") or 0.0) * 1000.0, "elements": els, "profile": _split_unequal(sorted(prof))})
    al = _in_place(al, [(_point(el, ns, "Start"), _point(el, ns, "End")) for el in parts])
    eqs =[{"back": float(q.get("staInternal")) * 1000.0, "ahead": float(q.get("staAhead")) * 1000.0} for q in a.iter(ns + "StaEquation") if q.get("staInternal") and q.get("staAhead")]
    if eqs:
        al["equations"] = sorted(eqs, key=lambda q: q["back"])
    return al
