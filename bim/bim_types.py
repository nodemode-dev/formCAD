import math

import ifcopenshell
import ifcopenshell.api.material
import ifcopenshell.api.pset
import ifcopenshell.api.root
import ifcopenshell.guid
import ifcopenshell.util.element as uel

TYPE_CLASS = {"wall": "IfcWallType", "slab": "IfcSlabType", "roof": "IfcRoofType", "ceiling": "IfcCoveringType", "door": "IfcDoorType", "window": "IfcWindowType", "column": "IfcColumnType",
              "beam": "IfcBeamType", "stair": "IfcStairType", "railing": "IfcRailingType", "curtain": "IfcCurtainWallType"}
OLD_CLASS = {"door": "IfcDoorStyle", "window": "IfcWindowStyle", "roof": None, "stair": None}
PREDEFINED = {"wall": "SOLIDWALL", "slab": "FLOOR", "ceiling": "CEILING", "column": "COLUMN", "beam": "BEAM", "door": "DOOR", "window": "WINDOW"}
COMMON = {"wall": "Pset_WallCommon", "slab": "Pset_SlabCommon", "roof": "Pset_RoofCommon", "ceiling": "Pset_CoveringCommon", "door": "Pset_DoorCommon", "window": "Pset_WindowCommon",
          "column": "Pset_ColumnCommon", "beam": "Pset_BeamCommon", "stair": "Pset_StairCommon", "railing": "Pset_RailingCommon", "curtain": "Pset_CurtainWallCommon"}
CATEGORY = {"structure": "LoadBearing", "substrate": "Substrate", "insulation": "Insulation", "membrane": "Membrane", "finish": "Finish"}
OWN = "FormCAD_Type"
SIZES = ("width", "height", "sill", "frame", "form", "leaves", "cols", "rows", "mullion", "spacing", "infill", "waist", "going", "priority", "tile")


def _pset(f, product, name: str, values: dict) -> None:
    got = {k: v for k, v in values.items() if v not in (None, "")}
    if got:
        ifcopenshell.api.pset.edit_pset(f, pset=ifcopenshell.api.pset.add_pset(f, product=product, name=name), properties=got)


def make(f, types: list, material, guid, schema: str) -> dict:
    out = {}
    told = set()
    for t in types:
        kind = t["kind"]
        cls = OLD_CLASS.get(kind, TYPE_CLASS.get(kind)) if schema == "IFC2X3" else TYPE_CLASS.get(kind)
        if not cls:
            continue
        e = ifcopenshell.api.root.create_entity(f, ifc_class=cls, name=str(t["name"]))
        e.GlobalId = guid(t["id"])
        if hasattr(e, "PredefinedType") and schema != "IFC2X3" and kind in PREDEFINED:
            e.PredefinedType = PREDEFINED[kind]
        lset = None
        if t.get("layers"):
            lset = ifcopenshell.api.material.add_material_set(f, name=str(t["name"]), set_type="IfcMaterialLayerSet")
            for l in t["layers"]:
                m = material(l["material"])
                lay = ifcopenshell.api.material.add_layer(f, layer_set=lset, material=m)
                ifcopenshell.api.material.edit_layer(f, layer=lay, attributes={"LayerThickness": float(l["thickness"]), "IsVentilated": None})
                if hasattr(lay, "Category") and l.get("function"):
                    lay.Category = CATEGORY.get(l["function"])
                if schema != "IFC2X3" and l["material"] not in told and (l.get("k") or l.get("rho")):
                    told.add(l["material"])
                    _pset(f, m, "Pset_MaterialThermal", {"ThermalConductivity": l.get("k"), "SpecificHeatCapacity": l.get("cp")})
                    _pset(f, m, "Pset_MaterialCommon", {"MassDensity": l.get("rho")})
            ifcopenshell.api.material.assign_material(f, products=[e], type="IfcMaterialLayerSet", material=lset)
        common = {"FireRating": t.get("fire"), "AcousticRating": t.get("acoustic"), "ThermalTransmittance": t.get("u_value"), "IsExternal": t.get("external")}
        if kind in ("ceiling", "stair", "railing", "column", "beam"):
            common.pop("AcousticRating")
        _pset(f, e, COMMON[kind], common)
        if kind == "window":
            _pset(f, e, "Pset_DoorWindowGlazingType", {"SolarHeatGainTransmittance": t.get("shgc"), "VisibleLightTransmittance": t.get("vt")})
        _pset(f, e, "Pset_ManufacturerTypeInformation", {"Manufacturer": t.get("manufacturer"), "ArticleNumber": t.get("article")})
        _pset(f, e, OWN, {**{k: t.get(k) for k in SIZES}, "Material": t.get("material"), "Keynote": t.get("keynote"), "Description": t.get("description"), "Profile": (t.get("profile") or {}).get("name")})
        out[t["id"]] = {"type": e, "products": [], "layers": lset}
    return out


def bind(f, kinds: dict) -> None:
    for k in kinds.values():
        if k["products"]:
            f.create_entity("IfcRelDefinesByType", GlobalId=ifcopenshell.guid.new(), OwnerHistory=k["type"].OwnerHistory, RelatedObjects=k["products"], RelatingType=k["type"])


def zones(f, rows: list, made: dict, guid) -> int:
    n = 0
    for z in rows:
        spaces = [made[s] for s in z.get("spaces") or [] if s in made]
        e = ifcopenshell.api.root.create_entity(f, ifc_class="IfcZone", name=str(z["name"]))
        e.GlobalId = guid(z["id"])
        e.ObjectType = str(z.get("kind") or "")
        if spaces:
            f.create_entity("IfcRelAssignsToGroup", GlobalId=ifcopenshell.guid.new(), OwnerHistory=e.OwnerHistory, RelatedObjects=spaces, RelatingGroup=e)
        n += 1
    return n


def axis(f, context, pts: list, bulge: float, schema: str):
    P = [(float(p[0]), float(p[1])) for p in pts]
    if abs(bulge) > 1e-9 and schema != "IFC2X3":
        a, b = P[0], P[-1]
        mid = ((a[0] + b[0]) / 2.0 + (b[1] - a[1]) / 2.0 * bulge, (a[1] + b[1]) / 2.0 - (b[0] - a[0]) / 2.0 * bulge)
        curve = f.createIfcIndexedPolyCurve(f.createIfcCartesianPointList2D([a, mid, b]), [f.createIfcArcIndex((1, 2, 3))], False)
    else:
        curve = f.createIfcPolyline([f.createIfcCartesianPoint(p) for p in P])
    return f.createIfcShapeRepresentation(context, "Axis", "Curve2D", [curve])


def grids(f, rows: list, model, site, guid: str) -> None:
    import ifcopenshell.api.geometry
    import ifcopenshell.api.spatial

    ax: dict = {"U": [], "V": [], "W": []}
    curves = []
    for g in rows:
        c = f.createIfcPolyline([f.createIfcCartesianPoint((float(p[0]), float(p[1]))) for p in g["points"]])
        ax[g["side"]].append(f.createIfcGridAxis(str(g["name"]), c, True))
        curves.append(c)
    if not ax["U"]:
        ax["U"], ax["V"], ax["W"] = ax["V"] or ax["W"], ax["W"] if ax["V"] else [], []
    if not ax["V"]:
        ax["V"], ax["W"] = ax["W"], []
    if not ax["V"]:
        a = ax["U"]
        if len(a) < 2:
            return
        ax["U"], ax["V"] = a[:-1], a[-1:]
    e = ifcopenshell.api.root.create_entity(f, ifc_class="IfcGrid", name="Grid")
    e.GlobalId = guid
    e.UAxes, e.VAxes, e.WAxes = ax["U"], ax["V"], ax["W"] or None
    ifcopenshell.api.geometry.edit_object_placement(f, product=e)
    rep = f.createIfcShapeRepresentation(model, "FootPrint", "GeometricCurveSet", [f.createIfcGeometricCurveSet(curves)])
    e.Representation = f.createIfcProductDefinitionShape(None, None, [rep])
    ifcopenshell.api.spatial.assign_container(f, products=[e], relating_structure=site)


def _layers(mat, k: float) -> list:
    if mat is None:
        return []
    if mat.is_a("IfcMaterialLayerSetUsage"):
        mat = mat.ForLayerSet
    if not mat.is_a("IfcMaterialLayerSet"):
        return []
    back = {v: q for q, v in CATEGORY.items()}
    out = []
    for l in mat.MaterialLayers:
        m = l.Material
        if not l.LayerThickness:
            continue
        rec = {"material": (m.Name if m else "") or "Material", "thickness": round(l.LayerThickness * k, 4)}
        cat = getattr(l, "Category", None)
        if cat in back:
            rec["function"] = back[cat]
        props = {}
        for ps in getattr(m, "HasProperties", None) or [] if m else []:
            for p in getattr(ps, "Properties", None) or []:
                if p.is_a("IfcPropertySingleValue") and p.NominalValue is not None:
                    props[p.Name] = p.NominalValue.wrappedValue
        for a, b in (("k", "ThermalConductivity"), ("cp", "SpecificHeatCapacity"), ("rho", "MassDensity")):
            if props.get(b):
                rec[a] = float(props[b])
        out.append(rec)
    return out


def read(f, k: float) -> tuple:
    types, of = [], {}
    kinds = {v: q for q, v in TYPE_CLASS.items()}
    kinds.update({"IfcDoorStyle": "door", "IfcWindowStyle": "window"})
    for e in f.by_type("IfcTypeProduct"):
        kind = kinds.get(e.is_a())
        if not kind:
            continue
        ps = uel.get_psets(e)
        common, own = ps.get(COMMON[kind]) or {}, ps.get(OWN) or {}
        rec = {"guid": e.GlobalId, "kind": kind, "name": e.Name or kind.capitalize(), "layers": _layers(uel.get_material(e, should_skip_usage=False), k)}
        for a, b in (("fire", "FireRating"), ("acoustic", "AcousticRating"), ("u_value", "ThermalTransmittance"), ("external", "IsExternal")):
            if common.get(b) not in (None, ""):
                rec[a] = common[b]
        glass = ps.get("Pset_DoorWindowGlazingType") or {}
        for a, b in (("shgc", "SolarHeatGainTransmittance"), ("vt", "VisibleLightTransmittance")):
            if glass.get(b) is not None:
                rec[a] = glass[b]
        rec.update({q: own[q] for q in SIZES if own.get(q) not in (None, "")})
        for a, b in (("material", "Material"), ("keynote", "Keynote"), ("description", "Description")):
            if own.get(b):
                rec[a] = own[b]
        for p in uel.get_types(e):
            of[p.GlobalId] = e.GlobalId
            if not rec["layers"]:
                rec["layers"] = _layers(uel.get_material(p), k)
        types.append(rec)
    return types, of


def read_grids(f, k: float, matrix, xy) -> list:
    out = []
    for g in f.by_type("IfcGrid"):
        m = matrix(g, k)
        for a in [*(g.UAxes or []), *(g.VAxes or []), *(g.WAxes or [])]:
            c = a.AxisCurve
            pts = None
            if c.is_a("IfcPolyline"):
                pts = [p.Coordinates for p in c.Points]
            elif c.is_a("IfcIndexedPolyCurve"):
                pts = c.Points.CoordList
            elif c.is_a("IfcTrimmedCurve") and c.BasisCurve.is_a("IfcLine"):
                o, d = c.BasisCurve.Pnt.Coordinates, c.BasisCurve.Dir
                u, L = d.Orientation.DirectionRatios, d.Magnitude
                ends = []
                for trim in (c.Trim1, c.Trim2):
                    v = next((x for x in trim if not hasattr(x, "Coordinates")), None)
                    q = next((x for x in trim if hasattr(x, "Coordinates")), None)
                    ends.append(q.Coordinates if q is not None else (o[0] + u[0] * L * v.wrappedValue, o[1] + u[1] * L * v.wrappedValue))
                pts = ends
            if not pts or len(pts) < 2 or math.dist(pts[0][:2], pts[-1][:2]) * k < 1.0:
                continue
            w = [xy(m, (p[0] * k, p[1] * k)) for p in pts]
            out.append({"guid": "%s:%s" % (g.GlobalId, a.AxisTag), "name": a.AxisTag or "", "points": w if len(w) <= 60 else [w[0], w[-1]]})
    return out
