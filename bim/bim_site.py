import math
import os

import numpy as np

import ifcopenshell
import ifcopenshell.api.aggregate
import ifcopenshell.api.alignment
import ifcopenshell.api.context
import ifcopenshell.api.geometry
import ifcopenshell.api.georeference
import ifcopenshell.api.project
import ifcopenshell.api.pset
import ifcopenshell.api.root
import ifcopenshell.api.style
import ifcopenshell.api.unit
import ifcopenshell.guid

import bim_build

SI = 0.001
HTYPE = {"line": "LINE", "arc": "CIRCULARARC", "spiral": "CLOTHOID"}


def _radius(r, turn):
    if r is None or r == 0:
        return 0.0
    return float(r) * SI * (1.0 if turn == "left" else -1.0)


def _vertical(pv: list, curves: list) -> list:
    out, at = [], float(pv[0][0])
    z, cs = float(pv[0][1]), sorted(curves, key=lambda c: c["from"])
    for (sa, za), (sb, zb) in zip(pv, pv[1:]):
        g = (zb - za) / max(sb - sa, 1e-9)
        nxt = next((c for c in cs if abs(c["from"] + c["length"] / 2.0 - sb) < 1.0), None)
        end = nxt["from"] if nxt else sb
        if end - at > 1.0:
            out.append((at, z, end - at, g, g))
            z, at = z + g * (end - at), end
        if nxt:
            out.append((at, z, nxt["length"], nxt["g1"], nxt["g2"]))
            z, at = z + (nxt["g1"] + nxt["g2"]) / 2.0 * nxt["length"], nxt["to"]
    return out


def _roads(f, body, key: str, site, rows: list) -> int:
    if not rows:
        return 0
    road = ifcopenshell.api.root.create_entity(f, ifc_class="IfcRoad", name="Roads")
    road.GlobalId = bim_build.stable_guid(key, "roads")
    ifcopenshell.api.aggregate.assign_object(f, products=[road], relating_object=site)
    made = []
    for r in rows:
        el = ifcopenshell.api.root.create_entity(f, ifc_class="IfcPavement", name=str(r.get("name") or r["id"])[:80])
        el.GlobalId = bim_build.stable_guid(key, "road:" + r["id"])
        rep = ifcopenshell.api.geometry.add_mesh_representation(f, context=body, vertices=[(np.asarray(r["verts"], float) * SI).tolist()], faces=[[list(map(int, t)) for t in r["tris"]]])
        ifcopenshell.api.geometry.edit_object_placement(f, product=el, matrix=np.eye(4))
        ifcopenshell.api.geometry.assign_representation(f, product=el, representation=rep)
        made.append(el)
    f.createIfcRelContainedInSpatialStructure(ifcopenshell.guid.new(), None, None, None, made, road)
    return len(made)


def _place(f, g: dict) -> None:
    ifcopenshell.api.georeference.add_georeferencing(f)
    unit = float(g.get("unit_m") or 1.0)
    crs = {k: v for k, v in g["crs"].items() if v}
    ifcopenshell.api.georeference.edit_georeferencing(f, projected_crs=crs, coordinate_operation={k: float(v) for k, v in g["map_conversion"].items()})
    if unit != 1.0:
        dims = f.createIfcDimensionalExponents(1, 0, 0, 0, 0, 0, 0)
        ratio = f.createIfcMeasureWithUnit(f.createIfcLengthMeasure(unit), f.createIfcSIUnit(None, "LENGTHUNIT", None, "METRE"))
        f.by_type("IfcProjectedCRS")[0].MapUnit = f.createIfcConversionBasedUnit(dims, "LENGTHUNIT", "US survey foot" if abs(unit - 1200.0 / 3937.0) < 1e-9 else "map unit", ratio)


def _alignment(f, a: dict) -> dict:
    al = ifcopenshell.api.alignment.create(f, str(a.get("name") or "Alignment")[:80], include_vertical=bool(a.get("profile")))
    horiz = ifcopenshell.api.alignment.get_horizontal_layout(al)
    for i, s in enumerate(a["segments"]):
        turn = s.get("turn", "left")
        if s["type"] == "arc":
            r0 = r1 = _radius(s["radius"], turn)
        elif s["type"] == "spiral":
            r0, r1 = _radius(s.get("r_start"), turn), _radius(s.get("r_end"), turn)
        else:
            r0 = r1 = 0.0
        p = f.createIfcAlignmentHorizontalSegment(
            StartTag="H%d" % (i + 1), EndTag=None, StartPoint=f.createIfcCartesianPoint((float(s["start"][0]) * SI, float(s["start"][1]) * SI)),
            StartDirection=float(s["dir"]), StartRadiusOfCurvature=r0, EndRadiusOfCurvature=r1, SegmentLength=float(s["length"]) * SI,
            GravityCenterLineHeight=None, PredefinedType=HTYPE[s["type"]])
        ifcopenshell.api.alignment.create_layout_segment(f, horiz, p)
    pv = sorted(a.get("profile") or [])
    if len(pv) >= 2:
        vert = ifcopenshell.api.alignment.get_vertical_layout(al)
        s0 = float(a.get("station") or 0.0)
        for i, (sa, za, L, g1, g2) in enumerate(_vertical(pv, a.get("curves") or [])):
            bend = abs(g2 - g1) > 1e-12
            p = f.createIfcAlignmentVerticalSegment(StartTag="V%d" % (i + 1), EndTag=None, StartDistAlong=(sa - s0) * SI, HorizontalLength=L * SI, StartHeight=za * SI, StartGradient=g1, EndGradient=g2,
                                                    RadiusOfCurvature=L * SI / (g2 - g1) if bend else None, PredefinedType="PARABOLICARC" if bend else "CONSTANTGRADIENT")
            ifcopenshell.api.alignment.create_layout_segment(f, vert, p)
    ifcopenshell.api.alignment.add_stationing_referent(f, "Start", al, 0.0, float(a.get("station") or 0.0) * SI)
    return {"name": al.Name, "segments": len(a["segments"])}


def site_ifc(params: dict) -> dict:
    out = str(params.get("out") or "")
    if not out.lower().endswith((".ifc", ".ifczip")):
        raise ValueError("The IFC export goes to an .ifc or .ifczip file.")
    key = str(params.get("key") or "formcad")
    f = ifcopenshell.api.project.create_file(version="IFC4X3_ADD2")
    project = ifcopenshell.api.root.create_entity(f, ifc_class="IfcProject", name=str(params.get("name") or "FormCAD site"))
    project.GlobalId = bim_build.stable_guid(key, "project")
    ifcopenshell.api.unit.assign_unit(f, length={"is_metric": True, "raw": "METERS"})
    model = ifcopenshell.api.context.add_context(f, context_type="Model")
    body = ifcopenshell.api.context.add_context(f, context_type="Model", context_identifier="Body", target_view="MODEL_VIEW", parent=model)
    site = ifcopenshell.api.root.create_entity(f, ifc_class="IfcSite", name=str(params.get("site") or "Site"))
    site.GlobalId = bim_build.stable_guid(key, "site")
    ifcopenshell.api.aggregate.assign_object(f, products=[site], relating_object=project)
    counts = {}
    ground = ifcopenshell.api.style.add_style(f, name="Ground")
    ifcopenshell.api.style.add_surface_style(f, style=ground, ifc_class="IfcSurfaceStyleShading", attributes={"SurfaceColour": {"Name": None, "Red": 0.42, "Green": 0.56, "Blue": 0.38}})
    for s in params.get("surfaces") or []:
        el = ifcopenshell.api.root.create_entity(f, ifc_class="IfcGeographicElement", name=str(s.get("name") or s["id"]), predefined_type="TERRAIN")
        el.GlobalId = bim_build.stable_guid(key, "surface:" + s["id"])
        v = (np.asarray(s["verts"], float) * SI).tolist()
        rep = ifcopenshell.api.geometry.add_mesh_representation(f, context=body, vertices=[v], faces=[[list(map(int, t)) for t in s["tris"]]])
        ifcopenshell.api.geometry.edit_object_placement(f, product=el, matrix=np.eye(4))
        ifcopenshell.api.geometry.assign_representation(f, product=el, representation=rep)
        ifcopenshell.api.style.assign_representation_styles(f, shape_representation=rep, styles=[ground])
        f.createIfcRelContainedInSpatialStructure(ifcopenshell.guid.new(), None, None, None, [el], site)
        counts["IfcGeographicElement"] = counts.get("IfcGeographicElement", 0) + 1
    made = []
    for a in params.get("alignments") or []:
        made.append(_alignment(f, a))
        counts["IfcAlignment"] = counts.get("IfcAlignment", 0) + 1
    n = _roads(f, body, key, site, params.get("roads") or [])
    if n:
        counts["IfcPavement"] = n
    if params.get("georef"):
        _place(f, params["georef"])
    stem, ext = os.path.splitext(out)
    tmp = stem + ".part" + ext
    f.write(tmp, format=".ifc", zipped=ext.lower() == ".ifczip")
    os.replace(tmp, out)
    return {"path": out, "bytes": os.path.getsize(out), "schema": "IFC4X3_ADD2", "counts": counts, "alignments": made, "georef": bool(params.get("georef"))}


SERVICES = ("IfcDuctSegment", "IfcPipeSegment", "IfcUnitaryEquipment", "IfcFan", "IfcPump", "IfcBoiler", "IfcChiller", "IfcAirTerminal", "IfcTank",
            "IfcDuctFitting", "IfcPipeFitting", "IfcSpaceHeater", "IfcSanitaryTerminal", "IfcFireSuppressionTerminal", "IfcDistributionChamberElement", "IfcValve", "IfcDamper",
            "IfcElectricDistributionBoard", "IfcOutlet", "IfcLightFixture", "IfcSwitchingDevice", "IfcElectricAppliance", "IfcElectricMotor", "IfcCableCarrierSegment")
SYSTEM_TYPES = {"supply": "AIRCONDITIONING", "return": "VENTILATION", "exhaust": "EXHAUST", "heating": "HEATING", "chilled": "CHILLEDWATER", "domestic": "DOMESTICCOLDWATER", "drainage": "DRAINAGE", "sprinkler": "FIREPROTECTION", "electrical": "ELECTRICAL"}


def services_ifc(params: dict) -> dict:
    out = str(params.get("out") or "")
    if not out.lower().endswith((".ifc", ".ifczip")):
        raise ValueError("The IFC export goes to an .ifc or .ifczip file.")
    key = str(params.get("key") or "formcad")
    f = ifcopenshell.api.project.create_file(version="IFC4X3_ADD2")
    project = ifcopenshell.api.root.create_entity(f, ifc_class="IfcProject", name=str(params.get("name") or "FormCAD services"))
    project.GlobalId = bim_build.stable_guid(key, "project")
    ifcopenshell.api.unit.assign_unit(f, length={"is_metric": True, "raw": "METERS"})
    model = ifcopenshell.api.context.add_context(f, context_type="Model")
    body = ifcopenshell.api.context.add_context(f, context_type="Model", context_identifier="Body", target_view="MODEL_VIEW", parent=model)
    site = ifcopenshell.api.root.create_entity(f, ifc_class="IfcSite", name="Site")
    site.GlobalId = bim_build.stable_guid(key, "site")
    ifcopenshell.api.aggregate.assign_object(f, products=[site], relating_object=project)
    groups, members, counts = {}, {}, {}
    for s in params.get("systems") or []:
        g = ifcopenshell.api.root.create_entity(f, ifc_class="IfcDistributionSystem", name=str(s["name"])[:60])
        g.GlobalId = bim_build.stable_guid(key, "system:" + s["id"])
        g.PredefinedType = SYSTEM_TYPES.get(s.get("type"), "NOTDEFINED")
        groups[s["id"]] = g
        members[s["id"]] = []
    placed = []
    for it in params.get("items") or []:
        cls = it["class"]
        if cls not in SERVICES:
            raise ValueError("%s is not a services class." % cls)
        el = ifcopenshell.api.root.create_entity(f, ifc_class=cls, name=str(it.get("name") or it["id"])[:80])
        el.GlobalId = bim_build.stable_guid(key, "item:" + it["id"])
        v = (np.asarray(it["verts"], float) * SI).tolist()
        rep = ifcopenshell.api.geometry.add_mesh_representation(f, context=body, vertices=[v], faces=[[list(map(int, t)) for t in it["tris"]]])
        ifcopenshell.api.geometry.edit_object_placement(f, product=el, matrix=np.eye(4))
        ifcopenshell.api.geometry.assign_representation(f, product=el, representation=rep)
        placed.append(el)
        for name, values in (it.get("psets") or {}).items():
            ps = ifcopenshell.api.pset.add_pset(f, product=el, name=str(name))
            ifcopenshell.api.pset.edit_pset(f, pset=ps, properties=values)
        if it.get("system") in members:
            members[it["system"]].append(el)
        counts[cls] = counts.get(cls, 0) + 1
    if placed:
        f.createIfcRelContainedInSpatialStructure(ifcopenshell.guid.new(), None, None, None, placed, site)
    for sid, g in groups.items():
        if members[sid]:
            f.createIfcRelAssignsToGroup(ifcopenshell.guid.new(), None, None, None, members[sid], None, g)
    stem, ext = os.path.splitext(out)
    tmp = stem + ".part" + ext
    f.write(tmp, format=".ifc", zipped=ext.lower() == ".ifczip")
    os.replace(tmp, out)
    return {"path": out, "bytes": os.path.getsize(out), "schema": "IFC4X3_ADD2", "counts": counts, "systems": len(groups)}


def site_read(params: dict) -> dict:
    f = ifcopenshell.open(str(params["path"]))
    out = []
    for al in f.by_type("IfcAlignment"):
        if ifcopenshell.api.alignment.get_parent_alignment(al) is not None:
            continue
        horiz = ifcopenshell.api.alignment.get_horizontal_layout(al)
        segs = []
        for s in ifcopenshell.api.alignment.get_layout_segments(horiz) if horiz else []:
            p = s.DesignParameters
            if p.SegmentLength == 0:
                continue
            segs.append({"type": p.PredefinedType, "length": p.SegmentLength / SI, "start": [c / SI for c in p.StartPoint.Coordinates], "dir": p.StartDirection,
                         "r_start": p.StartRadiusOfCurvature / SI if p.StartRadiusOfCurvature else None, "r_end": p.EndRadiusOfCurvature / SI if p.EndRadiusOfCurvature else None})
        out.append({"name": al.Name, "station": ifcopenshell.api.alignment.get_alignment_start_station(f, al) / SI, "segments": segs})
    return {"alignments": out, "terrain": len([e for e in f.by_type("IfcGeographicElement") if e.PredefinedType == "TERRAIN"])}
