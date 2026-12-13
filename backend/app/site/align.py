import math
import xml.etree.ElementTree as ET

import numpy as np

from app.site.tin import SiteError

KINDS = ("line", "arc", "spiral")
NS = "http://www.landxml.org/schema/LandXML-1.2"


def norm(raw: dict) -> dict:
    els = []
    for e in (raw.get("elements") or [])[:500]:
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
            "profile": [[float(p[0]), float(p[1])] for p in (raw.get("profile") or [])][:500]}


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
    pv = sorted(al.get("profile") or [])
    if not pv:
        return None
    if sta <= pv[0][0]:
        return pv[0][1]
    for (s0, z0), (s1, z1) in zip(pv, pv[1:]):
        if s0 <= sta <= s1:
            return z0 + (z1 - z0) * (sta - s0) / max(s1 - s0, 1e-9)
    return pv[-1][1]


def grades(al: dict) -> list:
    pv = sorted(al.get("profile") or [])
    return [{"from": s0, "to": s1, "grade_percent": round((z1 - z0) / max(s1 - s0, 1e-9) * 100.0, 3)} for (s0, z0), (s1, z1) in zip(pv, pv[1:])]


def ground_profile(al: dict, tin: dict | None, step: float = 5000.0) -> list:
    from app.site import tin as T

    pts = walk(al, step)
    if tin is None:
        return [{"sta": p["sta"], "ground": None, "design": profile_z(al, p["sta"])} for p in pts]
    z = T.sample(tin, np.array([[p["x"], p["y"]] for p in pts]))
    return [{"sta": round(p["sta"], 3), "ground": None if np.isnan(zz) else round(float(zz), 3), "design": profile_z(al, p["sta"])} for p, zz in zip(pts, z)]


def corridor(al: dict, assembly: dict, tin: dict | None = None, step: float = 5000.0) -> dict:
    lanes = float(assembly.get("lane", 3500.0))
    n = int(assembly.get("lanes", 2))
    fall = float(assembly.get("crossfall", 2.5)) / 100.0
    shoulder = float(assembly.get("shoulder", 1000.0))
    side = float(assembly.get("side_slope", 3.0))
    half = lanes * n / 2.0
    rows = []
    for p in walk(al, step):
        zc = profile_z(al, p["sta"])
        if zc is None:
            raise SiteError("Give the alignment a vertical profile before making a corridor.")
        nx, ny = -math.sin(p["th"]), math.cos(p["th"])
        offs = [-(half + shoulder), -half, 0.0, half, half + shoulder]
        zs = [zc - abs(o) * fall if abs(o) <= half else zc - half * fall - (abs(o) - half) * fall * 2 for o in offs]
        row = [[p["x"] + nx * o, p["y"] + ny * o, z] for o, z in zip(offs, zs)]
        if tin is not None:
            from app.site import tin as T

            for edge, sgn in ((0, -1.0), (len(row) - 1, 1.0)):
                ex, ey, ez = row[edge]
                for k in range(1, 60):
                    d = k * 500.0
                    gx, gy = ex + nx * sgn * d, ey + ny * sgn * d
                    g = T.sample(tin, np.array([[gx, gy]]))[0]
                    if np.isnan(g):
                        break
                    dz = d / side
                    zz = ez - dz if g < ez else ez + dz
                    if (g < ez and zz <= g) or (g >= ez and zz >= g):
                        pt = [gx, gy, float(g)]
                        row = [pt] + row if sgn < 0 else row + [pt]
                        break
        rows.append(row)
    w = min(len(r) for r in rows)
    rows = [r[:w] if len(r) == w else _trim(r, w) for r in rows]
    verts = np.array([p for r in rows for p in r], float)
    tris = []
    for i in range(len(rows) - 1):
        for j in range(w - 1):
            a, b = i * w + j, i * w + j + 1
            c, d = (i + 1) * w + j, (i + 1) * w + j + 1
            tris += [[a, c, b], [b, c, d]]
    return {"verts": verts, "tris": np.asarray(tris, np.int64), "width": w}


def _trim(r: list, w: int) -> list:
    extra = len(r) - w
    left = extra // 2
    return r[left:left + w]


def _ne(x, y) -> str:
    return "%.6f %.6f" % (y / 1000.0, x / 1000.0)


def to_landxml(alignments: list, surfaces: list) -> str:
    ET.register_namespace("", NS)
    root = ET.Element("{%s}LandXML" % NS, {"version": "1.2", "date": "2026-01-01", "time": "00:00:00"})
    ET.SubElement(root, "{%s}Units" % NS).append(ET.Element("{%s}Metric" % NS, {"linearUnit": "meter", "areaUnit": "squareMeter", "volumeUnit": "cubicMeter", "angularUnit": "decimal degrees", "directionUnit": "decimal degrees"}))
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
                attrs = {"staStart": "%.6f" % (sta / 1000.0), "length": "%.6f" % (e["length"] / 1000.0)}
                if e["type"] == "line":
                    el = ET.SubElement(cg, "{%s}Line" % NS, attrs)
                elif e["type"] == "arc":
                    attrs.update(rot="ccw" if e["turn"] == "left" else "cw", radius="%.6f" % (e["radius"] / 1000.0))
                    el = ET.SubElement(cg, "{%s}Curve" % NS, attrs)
                else:
                    attrs.update(rot="ccw" if e["turn"] == "left" else "cw", spiType="clothoid", radiusStart="INF" if e["r_start"] is None else "%.6f" % (e["r_start"] / 1000.0), radiusEnd="INF" if e["r_end"] is None else "%.6f" % (e["r_end"] / 1000.0))
                    el = ET.SubElement(cg, "{%s}Spiral" % NS, attrs)
                ET.SubElement(el, "{%s}Start" % NS).text = _ne(p0["x"], p0["y"])
                ET.SubElement(el, "{%s}End" % NS).text = _ne(p1["x"], p1["y"])
                sta += e["length"]
            if al.get("profile"):
                pr = ET.SubElement(ET.SubElement(a, "{%s}Profile" % NS), "{%s}ProfAlign" % NS, {"name": al["name"] + " design"})
                for s, z in sorted(al["profile"]):
                    ET.SubElement(pr, "{%s}PVI" % NS).text = "%.6f %.6f" % (s / 1000.0, z / 1000.0)
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode")


def from_landxml(text: str) -> dict:
    try:
        root = ET.fromstring(text)
    except ET.ParseError as err:
        raise SiteError("The LandXML file cannot be read: %s" % err)
    ns = root.tag.split("}")[0] + "}" if root.tag.startswith("{") else ""
    out = {"alignments": [], "surfaces": []}
    for a in root.iter(ns + "Alignment"):
        cg = a.find(ns + "CoordGeom")
        if cg is None:
            continue
        els = []
        first = None
        for el in cg:
            tag = el.tag[len(ns):]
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
                els.append({"type": "arc", "length": L, "radius": float(el.get("radius")) * 1000.0, "turn": "left" if el.get("rot") == "ccw" else "right"})
            elif tag == "Spiral":
                rs, re_ = el.get("radiusStart", "INF"), el.get("radiusEnd", "INF")
                els.append({"type": "spiral", "length": L, "turn": "left" if el.get("rot") == "ccw" else "right", "r_start": None if rs.upper() == "INF" else float(rs) * 1000.0, "r_end": None if re_.upper() == "INF" else float(re_) * 1000.0})
        if not els or first is None:
            continue
        bearing = 90.0
        st_el = cg[0]
        en = st_el.find(ns + "End")
        if st_el.tag.endswith("Line") and en is not None:
            n1, e1 = (float(v) for v in en.text.split()[:2])
            bearing = math.degrees(math.atan2(e1 * 1000.0 - first[0], n1 * 1000.0 - first[1])) % 360.0
        prof = []
        for pvi in a.iter(ns + "PVI"):
            s, z = (float(v) for v in pvi.text.split()[:2])
            prof.append([s * 1000.0, z * 1000.0])
        out["alignments"].append(norm({"name": a.get("name") or "Alignment", "start": [first[0], first[1]], "bearing": bearing, "station": float(a.get("staStart") or 0.0) * 1000.0, "elements": els, "profile": prof}))
    for s in root.iter(ns + "Surface"):
        pts = {}
        for p in s.iter(ns + "P"):
            n, e, z = (float(v) for v in p.text.split()[:3])
            pts[p.get("id")] = [e * 1000.0, n * 1000.0, z * 1000.0]
        ids = list(pts)
        index = {k: i for i, k in enumerate(ids)}
        faces = [[index[i] for i in f.text.split()[:3]] for f in s.iter(ns + "F") if f.text and all(i in index for i in f.text.split()[:3])]
        if pts and faces:
            out["surfaces"].append({"name": s.get("name") or "Surface", "verts": [pts[k] for k in ids], "tris": faces})
    return out
