import math

import ifcopenshell.util.element as uel
import ifcopenshell.util.placement as upl
import ifcopenshell.util.unit as uun
import numpy as np

import bim_types

def _scale(f) -> float:
    return uun.calculate_unit_scale(f) * 1000.0


def _matrix(e, k: float) -> np.ndarray:
    m = np.array(upl.get_local_placement(e.ObjectPlacement), dtype=float) if e.ObjectPlacement else np.eye(4)
    m[:3, 3] *= k
    return m


def _xy(m: np.ndarray, p) -> list:
    v = m @ np.array([p[0], p[1], 0.0, 1.0])
    return [round(float(v[0]), 3), round(float(v[1]), 3)]


def _rep(e, ident: str):
    if not e.Representation:
        return None
    for r in e.Representation.Representations:
        if r.RepresentationIdentifier == ident:
            return r
    return None


def _extrusion(e):
    r = _rep(e, "Body")
    if r is None:
        return None
    for item in r.Items:
        while item.is_a("IfcBooleanResult") or item.is_a("IfcBooleanClippingResult"):
            item = item.FirstOperand
        if item.is_a("IfcExtrudedAreaSolid"):
            return item
        if item.is_a("IfcMappedItem"):
            for sub in item.MappingSource.MappedRepresentation.Items:
                if sub.is_a("IfcExtrudedAreaSolid"):
                    return sub
    return None


def _pos(item, k: float) -> np.ndarray:
    if item.Position is None:
        return np.eye(4)
    m = np.array(upl.get_axis2placement(item.Position), dtype=float)
    m[:3, 3] *= k
    return m


def _profile_points(prof, k: float) -> list | None:
    if prof.is_a("IfcArbitraryClosedProfileDef"):
        c = prof.OuterCurve
        if c.is_a("IfcPolyline"):
            pts = [[p.Coordinates[0] * k, p.Coordinates[1] * k] for p in c.Points]
        elif c.is_a("IfcIndexedPolyCurve"):
            pts = [[x[0] * k, x[1] * k] for x in c.Points.CoordList]
        else:
            return None
        if len(pts) > 2 and math.dist(pts[0], pts[-1]) < 1e-6:
            pts = pts[:-1]
        return pts
    if prof.is_a("IfcRectangleProfileDef"):
        x, y = prof.XDim * k / 2, prof.YDim * k / 2
        m = np.eye(4)
        if prof.Position is not None:
            m = np.array(upl.get_axis2placement(prof.Position), dtype=float)
            m[:3, 3] *= k
        return [_xy(m, p) for p in ((-x, -y), (x, -y), (x, y), (-x, y))]
    return None


def _storey_of(e) -> str:
    c = uel.get_container(e)
    while c is not None and not c.is_a("IfcBuildingStorey"):
        c = uel.get_container(c) if not c.is_a("IfcBuilding") else None
    return c.GlobalId if c is not None else ""


def _layers_thickness(e, k: float) -> float:
    mat = uel.get_material(e)
    if mat is None:
        return 0.0
    if mat.is_a("IfcMaterialLayerSetUsage"):
        mat = mat.ForLayerSet
    if mat.is_a("IfcMaterialLayerSet"):
        return sum(l.LayerThickness for l in mat.MaterialLayers) * k
    return 0.0


def _material_name(e) -> str:
    mat = uel.get_material(e)
    if mat is None:
        return ""
    if mat.is_a("IfcMaterialLayerSetUsage"):
        mat = mat.ForLayerSet
    if mat.is_a("IfcMaterialLayerSet") and mat.MaterialLayers:
        return mat.MaterialLayers[0].Material.Name or ""
    return getattr(mat, "Name", "") or ""


def material_words(e) -> str:
    mat = uel.get_material(e, should_skip_usage=True)
    if mat is None:
        return ""
    if mat.is_a("IfcMaterialLayerSet"):
        return " + ".join("%s %g" % (l.Material.Name if l.Material else "air", l.LayerThickness) for l in mat.MaterialLayers)
    if mat.is_a("IfcMaterialList"):
        return ", ".join(m.Name or "" for m in mat.Materials)
    parts = getattr(mat, "MaterialProfiles", None) or getattr(mat, "MaterialConstituents", None)
    if parts:
        return ", ".join((p.Material.Name if p.Material else p.Name) or "" for p in parts)
    return getattr(mat, "Name", "") or ""


def _faceted(e, m: np.ndarray, k: float, start: list, end: list) -> tuple:
    """Height and thickness of a straight wall whose body is a set of faces."""
    r = _rep(e, "Body")
    pts = [p for item in (r.Items if r is not None else []) for p in _vertices(item)]
    if not pts:
        return None, 0.0
    w = np.asarray(pts, float) * k @ m[:3, :3].T + m[:3, 3]
    d = (np.asarray(end) - np.asarray(start)) / math.dist(start, end)
    across = (w[:, :2] - np.asarray(start)) @ np.array([-d[1], d[0]])
    return float(np.ptp(w[:, 2])), round(float(np.ptp(across)), 1)


def _wall(e, k: float, z0: dict) -> dict | None:
    m = _matrix(e, k)
    ex = _extrusion(e)
    axis = _rep(e, "Axis")
    start = end = None
    bulge = 0.0
    if axis is not None:
        for item in axis.Items:
            if item.is_a("IfcPolyline") and len(item.Points) >= 2:
                a, b = item.Points[0].Coordinates, item.Points[-1].Coordinates
                start, end = _xy(m, (a[0] * k, a[1] * k)), _xy(m, (b[0] * k, b[1] * k))
            elif item.is_a("IfcTrimmedCurve") or item.is_a("IfcIndexedPolyCurve"):
                pts = getattr(getattr(item, "Points", None), "CoordList", None)
                if pts and len(pts) == 3 and any(s.is_a("IfcArcIndex") for s in item.Segments or []):
                    a, c, b = pts
                    chord = math.dist(a, b) or 1.0
                    sag = ((c[0] - a[0]) * (b[1] - a[1]) - (c[1] - a[1]) * (b[0] - a[0])) / chord
                    bulge = 2.0 * sag / chord
                if pts:
                    start, end = _xy(m, (pts[0][0] * k, pts[0][1] * k)), _xy(m, (pts[-1][0] * k, pts[-1][1] * k))
    thick = _layers_thickness(e, k)
    height = None
    if ex is not None:
        height = ex.Depth * k
        prof = ex.SweptArea
        if start is None and prof.is_a("IfcRectangleProfileDef"):
            pm = m @ _pos(ex, k)
            length = prof.XDim * k
            centre = np.eye(4)
            if prof.Position is not None:
                centre = np.array(upl.get_axis2placement(prof.Position), dtype=float)
                centre[:3, 3] *= k
            cm = pm @ centre
            start, end = _xy(cm, (-length / 2, 0)), _xy(cm, (length / 2, 0))
            thick = thick or prof.YDim * k
        elif not thick and prof.is_a("IfcRectangleProfileDef"):
            thick = prof.YDim * k
        elif start is None:
            pts = _profile_points(prof, k)
            if pts:
                xs, ys = [p[0] for p in pts], [p[1] for p in pts]
                pm = m @ _pos(ex, k)
                mid = (min(ys) + max(ys)) / 2
                start, end = _xy(pm, (min(xs), mid)), _xy(pm, (max(xs), mid))
                thick = thick or (max(ys) - min(ys))
        elif not thick:
            pts = _profile_points(prof, k)
            if pts and start is not None:
                ax = np.array(end) - np.array(start)
                n = np.array([-ax[1], ax[0]]) / (np.linalg.norm(ax) or 1.0)
                world = [np.array(_xy(m @ _pos(ex, k), p)) for p in pts]
                d = [float((w - np.array(start)) @ n) for w in world]
                thick = max(d) - min(d)
                if abs(bulge) > 1e-9:
                    chord, turn = float(np.linalg.norm(ax)), 4.0 * math.atan(abs(bulge))
                    run = chord / (2.0 * math.sin(turn / 2.0)) * turn
                    size = abs(sum(pts[i][0] * pts[i - 1][1] - pts[i - 1][0] * pts[i][1] for i in range(len(pts)))) / 2.0
                    thick = round(size / run)
    if ex is None and start is not None and abs(bulge) < 1e-9 and math.dist(start, end) >= 1.0:
        height, across = _faceted(e, m, k, start, end)
        thick = thick or across
    if start is None or end is None or math.dist(start, end) < 1.0 or not thick or not height:
        return None
    return {"kind": "wall", "start": start, "end": end, "bulge": round(bulge, 6), "layers": bim_types._layers(uel.get_material(e), k), "thickness": round(thick, 3), "height": round(height, 3), "offset": round(float(m[2, 3]) - z0.get(_storey_of(e), 0.0), 3),
            "material": _material_name(e) or "Concrete", "external": bool(uel.get_pset(e, "Pset_WallCommon", "IsExternal")), "name": e.Name or ""}


def _slab(e, k: float, z0: dict, kind: str) -> dict | None:
    ex = _extrusion(e)
    if ex is None:
        return None
    pts = _profile_points(ex.SweptArea, k)
    if not pts or len(pts) < 3:
        return None
    m = _matrix(e, k) @ _pos(ex, k)
    outline = [_xy(m, p) for p in pts]
    down = float((m[:3, :3] @ np.array(ex.ExtrudedDirection.DirectionRatios, dtype=float))[2]) < 0
    if abs(float(m[2, 2])) < 0.999:
        return None
    low = float(m[2, 3]) - (ex.Depth * k if down else 0.0)
    top = low if kind == "space" else low + ex.Depth * k
    out = {"kind": kind, "outline": outline, "name": e.Name or ""}
    if kind == "ceiling":
        out["thickness"] = round(ex.Depth * k, 3)
        out["material"] = _material_name(e) or "Plasterboard"
        out["height"] = round(low - z0.get(_storey_of(e), 0.0), 3)
        return out
    if kind == "roof":
        out["roof"] = "flat"
        out["thickness"] = round(ex.Depth * k, 3)
        out["material"] = _material_name(e) or "Roof covering"
        out["offset"] = round(low - z0.get(_storey_of(e), 0.0), 3)
        return out
    if kind == "space":
        out["height"] = round(ex.Depth * k, 3)
        out["number"] = e.Name or ""
        out["name"] = e.LongName or e.Name or ""
        out["offset"] = round(top - z0.get(_storey_of(e), 0.0), 3)
    else:
        out["thickness"] = round(ex.Depth * k, 3)
        out["layers"] = bim_types._layers(uel.get_material(e), k)
        out["material"] = _material_name(e) or "Concrete"
        out["offset"] = round(top - z0.get(_storey_of(e), 0.0), 3)
    return out


SECTIONS = {"IfcRectangleProfileDef": ("rect", "XDim", "YDim", {}), "IfcRectangleHollowProfileDef": ("rect", "XDim", "YDim", {"t": "WallThickness"}),
            "IfcIShapeProfileDef": ("i", "OverallWidth", "OverallDepth", {"tw": "WebThickness", "tf": "FlangeThickness"}), "IfcUShapeProfileDef": ("channel", "FlangeWidth", "Depth", {"tw": "WebThickness", "tf": "FlangeThickness"}),
            "IfcTShapeProfileDef": ("tee", "FlangeWidth", "Depth", {"tw": "WebThickness", "tf": "FlangeThickness"}), "IfcLShapeProfileDef": ("angle", "Width", "Depth", {"t": "Thickness"})}


def _section(prof, k: float):
    name = {"name": prof.ProfileName} if prof.ProfileName else {}
    if prof.is_a() in ("IfcCircleProfileDef", "IfcCircleHollowProfileDef"):
        d = round(prof.Radius * 2 * k, 3)
        return {"kind": "circle", "w": d, "d": d, **({"t": round(prof.WallThickness * k, 3)} if prof.is_a("IfcCircleHollowProfileDef") else {}), **name}
    if prof.is_a() not in SECTIONS:
        return None
    kind, w, d, more = SECTIONS[prof.is_a()]
    return {"kind": kind, "w": round((getattr(prof, w) or getattr(prof, d)) * k, 3), "d": round(getattr(prof, d) * k, 3), **{a: round(getattr(prof, b) * k, 3) for a, b in more.items()}, **name}


def _seat(prof, k: float) -> np.ndarray:
    """Where the section lies in the plane it is drawn in."""
    m = np.eye(4)
    if getattr(prof, "Position", None) is not None:
        m = np.array(upl.get_axis2placement(prof.Position), dtype=float)
        m[:3, 3] *= k
    return m


def _column(e, k: float, z0: dict) -> dict | None:
    ex = _extrusion(e)
    if ex is None:
        return None
    sec = _section(ex.SweptArea, k)
    if sec is None:
        return None
    m = _matrix(e, k) @ _pos(ex, k) @ _seat(ex.SweptArea, k)
    rot =math.degrees(math.atan2(m[1, 0], m[0, 0]))
    return {"kind": "column", "at": _xy(m, (0, 0)), "profile": sec, "height": round(ex.Depth * k, 3), "rotation": round(rot, 3),
            "offset": round(float(m[2, 3]) - z0.get(_storey_of(e), 0.0), 3), "material": _material_name(e) or "Concrete", "name": e.Name or ""}


def _beam(e, k: float, z0: dict) -> dict | None:
    ex = _extrusion(e)
    if ex is None:
        return None
    sec = _section(ex.SweptArea, k)
    if sec is None:
        return None
    m = _matrix(e, k) @ _pos(ex, k) @ _seat(ex.SweptArea, k)
    d = np.array(ex.ExtrudedDirection.DirectionRatios, dtype=float)
    d = d / (np.linalg.norm(d) or 1.0)
    a = m @ np.array([0, 0, 0, 1.0])
    b = m @ np.array([*(d * ex.Depth * k), 1.0])
    base = z0.get(_storey_of(e), 0.0)
    return {"kind": "beam", "start": [round(float(a[0]), 3), round(float(a[1]), 3)], "end": [round(float(b[0]), 3), round(float(b[1]), 3)],
            "z": round(float(a[2]) - base, 3), "z2": round(float(b[2]) - base, 3), "profile": sec, "material": _material_name(e) or "Steel", "name": e.Name or ""}


def _opening(e, k: float, host_ids: dict) -> dict | None:
    host = None
    for rel in getattr(e, "FillsVoids", []) or []:
        op = rel.RelatingOpeningElement
        for v in getattr(op, "VoidsElements", []) or []:
            host = v.RelatingBuildingElement
    if host is None or host.GlobalId not in host_ids:
        return None
    w = (e.OverallWidth or 0) * k
    hgt = (e.OverallHeight or 0) * k
    if w <= 0 or hgt <= 0:
        return None
    m = _matrix(e, k)
    p = np.array(_xy(m, (0, 0)))
    wall = host_ids[host.GlobalId]
    s, t = np.array(wall["start"]), np.array(wall["end"])
    u = (t - s) / (np.linalg.norm(t - s) or 1.0)
    along = float((p - s) @ u) + w / 2
    sill = float(m[2, 3]) - (wall.get("_z", 0.0))
    kind = "door" if e.is_a("IfcDoor") else "window"
    out = {"kind": kind, "host_guid": host.GlobalId, "width": round(w, 3), "height": round(hgt, 3), "at": round(along, 3), "name": e.Name or ""}
    if abs(wall.get("bulge") or 0.0) > 1e-9:
        c = np.array(_xy(m, (w / 2, 0)))
        out["near"] = [round(float(c[0]), 3), round(float(c[1]), 3)]
    if kind == "window":
        out["sill"] = round(max(0.0, sill), 3)
    return out


def _holes(e, k: float) -> list:
    out = []
    for rel in getattr(e, "HasOpenings", None) or []:
        op = rel.RelatedOpeningElement
        if getattr(op, "HasFillings", None):
            continue
        ex = _extrusion(op)
        pts = _profile_points(ex.SweptArea, k) if ex is not None else None
        if pts:
            m = _matrix(op, k) @ _pos(ex, k)
            if abs(float(m[2, 2])) > 0.999:
                out.append({"kind": "opening", "host_guid": e.GlobalId, "outline": [_xy(m, p) for p in pts], "guid": op.GlobalId})
            continue
        r = _rep(op, "Body")
        flat = []
        for item in (r.Items if r is not None else []):
            for pt in _vertices(item):
                flat.append(pt)
        if flat:
            m = _matrix(op, k)
            w = [m @ np.array([p[0] * k, p[1] * k, p[2] * k, 1.0]) for p in flat]
            low = min(p[2] for p in w)
            ring = []
            for p in w:
                q = [round(float(p[0]), 2), round(float(p[1]), 2)]
                if p[2] < low + 0.5 and q not in ring:
                    ring.append(q)
            c = [sum(p[i] for p in ring) / len(ring) for i in (0, 1)]
            ring.sort(key=lambda p: math.atan2(p[1] - c[1], p[0] - c[0]))
            if len(ring) >= 3:
                out.append({"kind": "opening", "host_guid": e.GlobalId, "outline": ring, "guid": op.GlobalId})
    return out


def _vertices(item) -> list:
    if item.is_a("IfcTriangulatedFaceSet") or item.is_a("IfcPolygonalFaceSet"):
        return list(item.Coordinates.CoordList)
    if item.is_a("IfcFacetedBrep"):
        return [p.Coordinates for face in item.Outer.CfsFaces for b in face.Bounds for p in b.Bound.Polygon]
    return []


def native(f) -> dict:
    k = _scale(f)
    storeys = []
    z0 = {}
    for s in f.by_type("IfcBuildingStorey"):
        z = (s.Elevation or 0.0) * k if s.Elevation is not None else float(_matrix(s, k)[2, 3])
        z0[s.GlobalId] = z
        storeys.append({"guid": s.GlobalId, "name": s.Name or "Storey", "elevation": round(z, 3)})
    storeys.sort(key=lambda x: x["elevation"])
    for i, s in enumerate(storeys):
        s["height"] = round(storeys[i + 1]["elevation"] - s["elevation"], 3) if i + 1 < len(storeys) else 3000.0
    out, skipped, walls = [], {}, {}
    types, of = bim_types.read(f, k)
    rest = []

    def keep(e, rec):
        if rec is None:
            skipped[e.is_a()] = skipped.get(e.is_a(), 0) + 1
            rest.append({"guid": e.GlobalId, "class": e.is_a(), "name": e.Name or "", "storey_guid": _storey_of(e), "material": _material_name(e)})
            return
        rec["guid"] = e.GlobalId
        rec["storey_guid"] = _storey_of(e)
        if e.GlobalId in of:
            rec["type_guid"] = of[e.GlobalId]
        out.append(rec)

    for e in f.by_type("IfcWall"):
        rec = _wall(e, k, z0)
        keep(e, rec)
        if rec is not None:
            walls[e.GlobalId] = {**rec, "_z": z0.get(rec["storey_guid"], 0.0) + rec.get("offset", 0.0)}
    for e in f.by_type("IfcSlab"):
        keep(e, _slab(e, k, z0, "slab"))
        out.extend(_holes(e, k) if out and out[-1]["guid"] == e.GlobalId else [])
    for e in f.by_type("IfcRoof"):
        if getattr(e, "IsDecomposedBy", None) and e.Representation is None:
            continue
        keep(e, _slab(e, k, z0, "roof"))
    for e in f.by_type("IfcCovering"):
        if e.PredefinedType == "CEILING":
            keep(e, _slab(e, k, z0, "ceiling"))
    for cls in ("IfcStair", "IfcRailing", "IfcCurtainWall", "IfcMember", "IfcPlate", "IfcFooting", "IfcFurnishingElement", "IfcFlowTerminal" if f.schema == "IFC2X3" else "IfcSanitaryTerminal", "IfcBuildingElementProxy"):
        for e in f.by_type(cls):
            if e.Representation is not None:
                keep(e, None)
    for e in f.by_type("IfcSpace"):
        keep(e, _slab(e, k, z0, "space"))
    for e in f.by_type("IfcColumn"):
        keep(e, _column(e, k, z0))
    for e in f.by_type("IfcBeam"):
        keep(e, _beam(e, k, z0))
    for e in list(f.by_type("IfcDoor")) + list(f.by_type("IfcWindow")):
        keep(e, _opening(e, k, walls))
    told = {r["guid"] for r in (*out, *rest) if r.get("guid")}
    for e in f.by_type("IfcElement"):
        if e.Representation is not None and e.GlobalId not in told and not e.is_a("IfcFeatureElement") and not e.is_a("IfcVirtualElement"):
            keep(e, None)
    used = {r.get("type_guid") for r in out}
    return {"storeys": storeys, "elements": out, "skipped": skipped, "types": [t for t in types if t["guid"] in used], "rest": rest, "grids": bim_types.read_grids(f, k, _matrix, _xy)}
