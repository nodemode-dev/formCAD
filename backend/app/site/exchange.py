import copy
import math
import xml.etree.ElementTree as ET

import numpy as np

from app.site import align as A
from app.site import geodesy as Z
from app.site import plan as P
from app.site import store as S
from app.site import terrain as TR
from app.site.align import NS
from app.site.tin import SiteError, reads_a_file

FEET = {"foot": 0.3048, "ussurveyfoot": Z.FT_US, "inch": 0.0254, "mile": 1609.344}
METRES = {"millimeter": 0.001, "centimeter": 0.01, "meter": 1.0, "kilometer": 1000.0}


def _moved(St: dict, f) -> dict:
    k = f["k"]
    xy = lambda p: f["xy"](np.asarray([p[:2]], float))[0].tolist()
    z = lambda v: v * f["kz"] + f["z0"]
    p3 = lambda p: [*xy(p), z(p[2] if len(p) > 2 else 0.0)]
    out = {"surfaces": {}, "alignments": {}, "structures": {}, "pipes": {}, "points": {}, "gradings": {}, "parcels": {}}
    for sid, s in St["surfaces"].items():
        m = S.mesh_of(s)
        v = np.c_[f["xy"](m["verts"][:, :2]), m["verts"][:, 2] * f["kz"] + f["z0"]]
        out["surfaces"][sid] = {"name": s["name"], "verts": v, "tris": m["tris"], "breaklines": [[p3(p) for p in b] for b in s.get("breaklines") or []], "soft_breaklines": [[p3(p) for p in b] for b in s.get("soft_breaklines") or []],
                                "outer": [xy(p) for p in s["outer"]] if s.get("outer") else None, "hides": [[xy(p) for p in b] for b in s.get("hides") or []]}
    for aid, al in St["alignments"].items():
        a = copy.deepcopy(al)
        a["start"] = xy(al["start"])
        a["bearing"] = (al["bearing"] - f["turn"]) % 360.0
        s0 = al["station"]
        a["station"] = s0 * f["kz"]
        a["profile"] = [[s0 * f["kz"] + (p[0] - s0) * k, z(p[1])] + [q * k for q in p[2:]] for p in al.get("profile") or []]
        a["equations"] = [{"back": s0 * f["kz"] + (e["back"] - s0) * k, "ahead": e["ahead"] * f["kz"]} for e in al.get("equations") or []]
        for e in a["elements"]:
            for n in ("length", "radius", "r_start", "r_end"):
                if e.get(n):
                    e[n] *= k
        out["alignments"][aid] = a
    for sid, s in St["structures"].items():
        out["structures"][sid] = {**s, "at": xy(s["at"]), "rim": z(s["rim"]), "invert": z(s["invert"]), "diameter": s["diameter"] * f["kz"]}
    for pid, p in St["pipes"].items():
        out["pipes"][pid] = {**p, "diameter": p["diameter"] * f["kz"], "invert_out": z(p["invert_out"]), "invert_in": z(p["invert_in"])}
    for pid, p in (St.get("points") or {}).items():
        x = xy([p["x"], p["y"]])
        out["points"][pid] = {**p, "x": x[0], "y": x[1], "z": z(p["z"])}
    for gid, g in (St.get("gradings") or {}).items():
        out["gradings"][gid] = {"name": g["name"], "closed": g["closed"], "feature": [p3(p) for p in g["feature"]]}
    for pid, p in (St.get("parcels") or {}).items():
        out["parcels"][pid] = {**p, "ring": [xy(q) for q in p["ring"]]}
    return out


def landxml(St: dict) -> str:
    g = St.get("geo")
    unit = 1.0
    if g:
        unit = g["crs"].get("unit") or 1.0
        f = {"k": g["scale"] / unit, "kz": 1.0 / unit, "z0": g["origin"][2] * 1000.0 / unit, "turn": g["rotation"], "xy": lambda q: Z.to_map(g, q) * 1000.0}
    else:
        f = {"k": 1.0, "kz": 1.0, "z0": 0.0, "turn": 0.0, "xy": lambda q: np.asarray(q, float)}
    M = _moved(St, f)
    text = A.to_landxml(list(M["alignments"].values()), [{"name": s["name"], "verts": s["verts"], "tris": s["tris"]} for s in M["surfaces"].values()])
    text = TR.extend_landxml(text, M)
    root = ET.fromstring(text.split("\n", 1)[1])
    q = lambda t: "{%s}%s" % (NS, t)
    metric = next((n for n, k in METRES.items() if abs(k - unit) < 1e-12), "")
    if metric:
        root.find(q("Units"))[0].set("linearUnit", metric)
        root.find(q("Units"))[0].set("diameterUnit", metric)
    else:
        u = root.find(q("Units"))
        u.clear()
        ET.SubElement(u, q("Imperial"), {"linearUnit": "USSurveyFoot" if abs(unit - Z.FT_US) < 1e-9 else "foot", "areaUnit": "squareFoot", "volumeUnit": "cubicYard", "temperatureUnit": "fahrenheit", "pressureUnit": "inchHG", "diameterUnit": "foot", "angularUnit": "decimal degrees", "directionUnit": "decimal degrees"})
    at = 1
    if g:
        c = g["crs"]
        a = {"name": c["name"], "desc": c["name"]}
        if str(c.get("code", "")).startswith("EPSG:"):
            a["epsgCode"] = c["code"][5:]
        if c["method"] != "local":
            from app.site.gis import wkt

            a.update(horizontalDatum=c.get("datum") or "", ellipsoidName=c["ellipsoid"] if isinstance(c["ellipsoid"], str) else "", horizontalCoordinateSystemName=c["name"], ogcWktCode=wkt(c))
        root.insert(at, ET.Element(q("CoordinateSystem"), {k: v for k, v in a.items() if v}))
        at += 1
    app = ET.Element(q("Application"), {"name": "FormCAD", "manufacturer": "NodeMode"})
    root.insert(at, app)
    if M["parcels"]:
        from app.site.parcels import courses, true_area

        ps = ET.SubElement(root, q("Parcels"))
        ne = lambda p: "%.6f %.6f" % (p[1] / 1000.0, p[0] / 1000.0)
        for p in M["parcels"].values():
            el = ET.SubElement(ps, q("Parcel"), {"name": p["name"], "area": "%.4f" % true_area(p), "parcelType": "Road" if p.get("kind") == "road" else "Single"})
            cg = ET.SubElement(el, q("CoordGeom"))
            for c in courses(p):
                if c["type"] == "curve":
                    side = (c["to"][0] - c["from"][0]) * (c["mid"][1] - c["from"][1]) - (c["to"][1] - c["from"][1]) * (c["mid"][0] - c["from"][0])
                    e = ET.SubElement(cg, q("Curve"), {"rot": "cw" if side > 0 else "ccw", "radius": "%.6f" % c["radius_m"], "length": "%.6f" % c["length_m"], "chord": "%.6f" % c["chord_m"]})
                else:
                    e = ET.SubElement(cg, q("Line"), {"length": "%.6f" % c["length_m"]})
                ET.SubElement(e, q("Start")).text = ne(c["from"])
                if c["type"] == "curve":
                    from app.site.parcels import _circle

                    o = _circle(c["from"], c["mid"], c["to"])
                    if o:
                        ET.SubElement(e, q("Center")).text = ne(o)
                ET.SubElement(e, q("End")).text = ne(c["to"])
    order = ["Units", "CoordinateSystem", "Project", "Application", "CgPoints", "Alignments", "Surfaces", "Parcels", "PlanFeatures", "PipeNetworks"]
    root[:] = sorted(root, key=lambda e: order.index(e.tag.split("}")[1]) if e.tag.split("}")[1] in order else 99)
    ET.register_namespace("", NS)
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode")


def _unit_of(root, ns: str) -> float:
    u = root.find(ns + "Units")
    m = next(iter(u), None) if u is not None else None
    n = (m.get("linearUnit") or "").lower().replace(" ", "") if m is not None else ""
    return FEET.get(n) or METRES.get(n) or 1.0


def _parcels(root, ns: str) -> list:
    out = []
    for p in root.iter(ns + "Parcel"):
        cg = p.find(ns + "CoordGeom")
        if cg is None:
            continue
        ring = []
        for e in cg:
            t = e.tag[len(ns):]
            pts = {}
            for n in ("Start", "Center", "End"):
                x = e.find(ns + n)
                v = [float(c) for c in x.text.split()[:2]] if x is not None and x.text else None
                pts[n] = [v[1] * 1000.0, v[0] * 1000.0] if v and len(v) == 2 else None
            if t == "IrregularLine":
                x = e.find(ns + "PntList2D")
                v = [float(c) for c in (x.text or "").split()] if x is not None else []
                ring += [[v[i + 1] * 1000.0, v[i] * 1000.0] for i in range(0, len(v) - 1, 2)]
                continue
            if not pts["Start"] or not pts["End"]:
                continue
            ring.append(pts["Start"])
            if t == "Curve" and pts["Center"]:
                c, a, b = pts["Center"], pts["Start"], pts["End"]
                t0, t1 = math.atan2(a[1] - c[1], a[0] - c[0]), math.atan2(b[1] - c[1], b[0] - c[0])
                d = (t1 - t0) % (2 * math.pi) if e.get("rot") == "ccw" else -((t0 - t1) % (2 * math.pi))
                R = math.dist(a, c)
                n = max(4, int(math.ceil(abs(d) * R / math.sqrt(max(40.0 * R, 1.0)))))
                ring += [[c[0] + R * math.cos(t0 + d * i / n), c[1] + R * math.sin(t0 + d * i / n)] for i in range(1, n)]
        if len(ring) >= 3:
            out.append({"name": p.get("name") or "", "ring": ring, "road": (p.get("parcelType") or "").lower() == "road"})
    return out


@reads_a_file
def read_landxml(St: dict, text: str, source: str) -> dict:
    from app.site import parcels as L
    from app.site.survey import add as add_points

    if "<!ENTITY" in text:
        raise SiteError("The LandXML file declares entities, which FormCAD does not read.")

    data, extra = A.from_landxml(text), TR.read_extra(text)
    root = ET.fromstring(text)
    ns = root.tag.split("}")[0] + "}" if root.tag.startswith("{") else ""
    unit = _unit_of(root, ns)
    lots = _parcels(root, ns)
    cs = root.find(ns + "CoordinateSystem")
    crs = None
    if cs is not None:
        try:
            crs = Z.lookup(cs.get("epsgCode")) if cs.get("epsgCode") else None
        except S.SiteError:
            crs = None
        if crs is None and cs.get("ogcWktCode"):
            from app.site.gis import _wkt

            crs = _wkt(cs.get("ogcWktCode"))
    mids = [s["verts"][0][:2] for s in data["surfaces"]] + [a["start"] for a in data["alignments"]] + [[p["x"], p["y"]] for p in extra["points"][:50]] + [p["ring"][0] for p in lots[:50]] + [s["at"] for s in extra["structures"][:50] if s["at"]]
    g = St.get("geo")
    if mids:
        mid = np.median(np.asarray(mids, float), axis=0) / 1000.0
        far = float(np.abs(mid).max()) * unit > 1e4
        if g is None and crs is None and not far and unit != 1.0:
            St["geo"] = {"crs": {"code": "", "name": "Grid of the file", "method": "local", "datum": "", "unit": unit}, "origin": [0.0, 0.0, 0.0], "rotation": 0.0, "scale": 1.0}
        elif g is None and (crs is not None or far):
            c = crs if crs is not None and crs["method"] != "geographic" else {"code": "", "name": (cs.get("name") or cs.get("desc") or "Grid of the file")[:80] if cs is not None else "Grid of the file", "method": "local", "datum": "", "unit": unit}
            St["geo"] = g = {"crs": c, "origin": [round(float(mid[0]), -1), round(float(mid[1]), -1), 0.0], "rotation": 0.0, "scale": 1.0}
    if g:
        w = g["crs"].get("unit") or 1.0
        per = 1.0 if abs(unit / w - 1.0) < 1e-5 else unit / w
        if mids and float(np.hypot(*(mid * per - g["origin"][:2]))) >= float(np.hypot(*(mid * per))):
            g = None
    if g:
        f = {"k": w * per / g["scale"], "kz": unit, "z0": -g["origin"][2] * 1000.0, "turn": -g["rotation"], "xy": lambda q: Z.from_map(g, np.asarray(q, float) * per / 1000.0)}
    else:
        f = {"k": unit, "kz": unit, "z0": 0.0, "turn": 0.0, "xy": lambda q: np.asarray(q, float) * unit}
    z = lambda v: v * f["kz"] + f["z0"]
    xy = lambda p: f["xy"]([p[:2]])[0].tolist()
    p3 = lambda p: [*xy(p), z(p[2] if len(p) > 2 else 0.0)]
    made = []
    for al in data["alignments"]:
        al["start"] = xy(al["start"])
        al["bearing"] = (al["bearing"] - f["turn"]) % 360.0
        s0 = al["station"]
        al["station"] *= f["kz"]
        for e in al["elements"]:
            for n in ("length", "radius", "r_start", "r_end"):
                if e.get(n):
                    e[n] *= f["k"]
        al["profile"] = [[s0 * f["kz"] + (p[0] - s0) * f["k"], z(p[1])] + [q * f["k"] for q in p[2:]] for p in al["profile"]]
        if al.get("equations"):
            al["equations"] = [{"back": s0 * f["kz"] + (e["back"] - s0) * f["k"], "ahead": e["ahead"] * f["kz"]} for e in al["equations"]]
        aid = S.new_id(St, "AL")
        St["alignments"][aid] = al
        made.append(aid)
    for s in data["surfaces"]:
        if len(St["surfaces"]) >= S.MAX_SURFACES:
            raise S.SiteError("A project holds at most %d surfaces." % S.MAX_SURFACES)
        sid = S.new_id(St, "T")
        src = extra["surfaces"].get(s["nth"]) or {}
        v = np.asarray(s["verts"], float)
        St["surfaces"][sid] = S.set_mesh({"id": sid, "name": s["name"][:80], "breaklines": [[p3(p) for p in b] for b in src.get("breaklines") or []], "soft_breaklines": [[p3(p) for p in b] for b in src.get("soft_breaklines") or []],
                                          "outer": [xy(p) for p in src["outer"]] if src.get("outer") else None, "hides": [[xy(p) for p in b] for b in src.get("hides") or []], "max_edge": 0.0, "source": source}, np.c_[f["xy"](v[:, :2]), v[:, 2] * f["kz"] + f["z0"]], s["tris"])
        made.append(sid)
    if extra["points"]:
        r = add_points(St, [{**p, **dict(zip("xyz", p3([p["x"], p["y"], p["z"]])))} for p in extra["points"]])
        made.append("%d points" % r["made"] if r["made"] > 20 else r["first"])
    ids = {}
    for s in extra["structures"]:
        if s["at"] is None or s["rim"] != s["rim"]:
            continue
        r = S.add_structure(St, {"name": s["desc"], "at": xy(s["at"]), "rim": z(s["rim"]), "invert": z(s["invert"]) if s["invert"] == s["invert"] else z(s["rim"]) - 1500.0, "diameter": s["diameter_mm"], "network": s["network"] or "storm"})
        ids[s["name"]] = r["id"]
        made.append(r["id"])
    for p in extra["pipes"]:
        if p["from"] in ids and p["to"] in ids and ids[p["from"]] != ids[p["to"]]:
            raw = {"from": ids[p["from"]], "to": ids[p["to"]], "diameter": p["diameter_mm"]}
            for n in ("invert_out", "invert_in"):
                if p[n] is not None:
                    raw[n] = z(p[n])
            made.append(S.add_pipe(St, raw)["id"])
    for p in lots:
        try:
            made.append(L.make(St, [xy(q) for q in p["ring"]], p["name"], None, "road" if p["road"] else "lot")["id"])
        except S.SiteError:
            continue
    feats = [{"name": x["name"], "points": [p3(p) for p in x["points"]]} for x in extra["features"]]
    return {"made": made, "features": feats, "geo": Z.describe(St), "left_out": data["left_out"]}


def ifc(St: dict) -> dict:
    als = []
    for al in St["alignments"].values():
        segs = [{**e, "start": [p[1], p[2]], "dir": p[3]} for e, p in zip(al["elements"], P.poses(al))]
        als.append({"name": al["name"], "station": al["station"], "segments": segs, "profile": [p[:2] for p in al["profile"]], "curves": [{k: c[k] for k in ("from", "to", "length", "g1", "g2", "z")} for c in A.curves(al)]})
    solids = [{"id": c["id"], "name": "%s %s" % (St["alignments"].get(c["alignment"], {}).get("name", ""), c["id"]), **{k: v.tolist() for k, v in S.mesh_of(c).items() if k in ("verts", "tris")}} for c in St["corridors"].values()]
    solids += [{"id": j["id"], "name": j["name"], **{k: v.tolist() for k, v in S.mesh_of(j).items() if k in ("verts", "tris")}} for j in (St.get("junctions") or {}).values()]
    return {"surfaces": [{"id": s["id"], "name": s["name"], **{k: v.tolist() for k, v in S.mesh_of(s).items() if k in ("verts", "tris")}} for s in St["surfaces"].values()], "alignments": als, "roads": solids, "georef": Z.ifc_params(St["geo"]) if St.get("geo") else None}
