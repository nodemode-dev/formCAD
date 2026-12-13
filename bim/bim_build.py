import math
import os
import uuid

import numpy as np

import ifcopenshell
import ifcopenshell.api.aggregate
import ifcopenshell.api.classification
import ifcopenshell.api.context
import ifcopenshell.api.feature
import ifcopenshell.api.geometry
import ifcopenshell.api.material
import ifcopenshell.api.project
import ifcopenshell.api.pset
import ifcopenshell.api.root
import ifcopenshell.api.spatial
import ifcopenshell.api.style
import ifcopenshell.api.unit
import ifcopenshell.guid

MVD = {
    "IFC4": {"reference": "ViewDefinition [ReferenceView_V1.2]", "design": "ViewDefinition [DesignTransferView_V1.0]"},
    "IFC2X3": {"reference": "ViewDefinition [CoordinationView_V2.0]", "design": "ViewDefinition [CoordinationView_V2.0]"},
    "IFC4X3_ADD2": {"reference": "ViewDefinition [ReferenceView]", "design": "ViewDefinition [DesignTransferView]"},
}
ALLOWED = {"IfcWall", "IfcSlab", "IfcRoof", "IfcColumn", "IfcBeam", "IfcStair", "IfcRailing", "IfcCurtainWall", "IfcDoor", "IfcWindow", "IfcSpace", "IfcBuildingElementProxy",
           "IfcFurniture", "IfcFurnishingElement", "IfcSanitaryTerminal", "IfcCovering", "IfcPlate", "IfcMember", "IfcFooting", "IfcRamp", "IfcChimney", "IfcShadingDevice",
           "IfcReinforcingBar", "IfcMechanicalFastener", "IfcElementAssembly"}
SI = 0.001
STATUS = {"new": "NEW", "existing": "EXISTING", "demolish": "DEMOLISH", "temporary": "TEMPORARY"}
COMMON = {"IfcWall": "Pset_WallCommon", "IfcSlab": "Pset_SlabCommon", "IfcRoof": "Pset_RoofCommon", "IfcColumn": "Pset_ColumnCommon", "IfcBeam": "Pset_BeamCommon",
          "IfcStair": "Pset_StairCommon", "IfcRailing": "Pset_RailingCommon", "IfcCurtainWall": "Pset_CurtainWallCommon", "IfcDoor": "Pset_DoorCommon", "IfcWindow": "Pset_WindowCommon"}


def stable_guid(project: str, eid: str) -> str:
    return ifcopenshell.guid.compress(uuid.uuid5(uuid.NAMESPACE_URL, "formcad:%s:%s" % (project, eid)).hex)


def _matrix(x=0.0, y=0.0, z=0.0, angle=0.0) -> np.ndarray:
    m = np.eye(4)
    c, s = math.cos(angle), math.sin(angle)
    m[0, 0], m[0, 1], m[1, 0], m[1, 1] = c, -s, s, c
    m[:3, 3] = [x, y, z]
    return m


def _mesh_rep(f, body, verts, tris, scale):
    v = (np.asarray(verts, np.float64) * scale).tolist()
    return ifcopenshell.api.geometry.add_mesh_representation(f, context=body, vertices=[v], faces=[[list(map(int, t)) for t in tris]], force_faceted_brep=True)


def _profile(f, p: dict):
    if p["kind"] == "circle":
        return f.create_entity("IfcCircleProfileDef", ProfileType="AREA", Radius=p["w"] / 2.0)
    if p["kind"] == "i":
        return f.create_entity("IfcIShapeProfileDef", ProfileType="AREA", OverallWidth=p["w"], OverallDepth=p["d"], WebThickness=p["tw"], FlangeThickness=p["tf"])
    return f.create_entity("IfcRectangleProfileDef", ProfileType="AREA", XDim=p["w"], YDim=p["d"])


def build_ifc(params: dict) -> dict:
    out = str(params.get("out") or "")
    if not out.lower().endswith((".ifc", ".ifczip")):
        raise ValueError("The IFC export goes to an .ifc or .ifczip file.")
    schema = {"IFC4": "IFC4", "IFC2X3": "IFC2X3", "IFC4X3": "IFC4X3_ADD2", "IFC4X3_ADD2": "IFC4X3_ADD2"}.get(str(params.get("schema") or "IFC4").upper())
    if not schema:
        raise ValueError("The schema is IFC2X3, IFC4 or IFC4X3.")
    mvd = str(params.get("mvd") or "reference")
    if mvd not in ("reference", "design"):
        raise ValueError("The model view is reference or design.")
    mapping = params.get("mapping") or {}
    classes = mapping.get("classes") or {}
    predefined = mapping.get("predefined") or {}
    rename = mapping.get("rename") or {}
    proj = params.get("project") or {}
    key = str(proj.get("key") or "formcad")

    f = ifcopenshell.api.project.create_file(version=schema)
    if schema == "IFC2X3":
        from bim_methods import _owner

        _owner(f)
    f.header.file_description.description = (MVD[schema][mvd],)
    project = ifcopenshell.api.root.create_entity(f, ifc_class="IfcProject", name=str(proj.get("name") or "FormCAD project"))
    project.GlobalId = stable_guid(key, "project")
    ifcopenshell.api.unit.assign_unit(f, length={"is_metric": True, "raw": "MILLIMETERS"})
    model = ifcopenshell.api.context.add_context(f, context_type="Model")
    body = ifcopenshell.api.context.add_context(f, context_type="Model", context_identifier="Body", target_view="MODEL_VIEW", parent=model)
    site = ifcopenshell.api.root.create_entity(f, ifc_class="IfcSite", name=str(proj.get("site") or "Site"))
    building = ifcopenshell.api.root.create_entity(f, ifc_class="IfcBuilding", name=str(proj.get("building") or "Building"))
    site.GlobalId, building.GlobalId = stable_guid(key, "site"), stable_guid(key, "building")
    ifcopenshell.api.aggregate.assign_object(f, products=[site], relating_object=project)
    ifcopenshell.api.aggregate.assign_object(f, products=[building], relating_object=site)
    storeys = {}
    for s in params.get("storeys") or []:
        st = ifcopenshell.api.root.create_entity(f, ifc_class="IfcBuildingStorey", name=str(s["name"]))
        st.GlobalId = stable_guid(key, "storey:" + s["id"])
        st.Elevation = float(s["elevation"])
        ifcopenshell.api.geometry.edit_object_placement(f, product=st, matrix=_matrix(z=float(s["elevation"])), is_si=False)
        ifcopenshell.api.aggregate.assign_object(f, products=[st], relating_object=building)
        storeys[s["id"]] = st
    styles, materials, systems = {}, {}, {}

    def style_for(name, rgb, alpha=1.0):
        k = (name, tuple(round(c, 3) for c in rgb), round(alpha, 2))
        if k not in styles:
            st = ifcopenshell.api.style.add_style(f, name=name)
            attrs = {"SurfaceColour": {"Name": None, "Red": rgb[0], "Green": rgb[1], "Blue": rgb[2]}}
            if alpha < 0.999:
                attrs["Transparency"] = 1.0 - alpha
            ifcopenshell.api.style.add_surface_style(f, style=st, ifc_class="IfcSurfaceStyleShading", attributes=attrs)
            styles[k] = st
        return styles[k]

    def material(name):
        if name not in materials:
            materials[name] = ifcopenshell.api.material.add_material(f, name=name)
        return materials[name]

    made, openings = {}, {}
    counts: dict = {}
    for e in params.get("elements") or []:
        cls = classes.get(e["kind"]) or e.get("class") or "IfcBuildingElementProxy"
        if cls not in ALLOWED:
            raise ValueError("The class %s is not one FormCAD writes." % cls)
        el = ifcopenshell.api.root.create_entity(f, ifc_class=cls, name=str(e.get("name") or e["id"]), predefined_type=predefined.get(e["kind"]) or None)
        el.GlobalId = stable_guid(key, e["id"])
        if hasattr(el, "Tag"):
            el.Tag = e["id"]
        g = e["geometry"]
        rep = None
        if g["type"] == "wall":
            ax = np.asarray(g["end"], float) - np.asarray(g["start"], float)
            rep = ifcopenshell.api.geometry.add_wall_representation(f, context=body, length=float(np.linalg.norm(ax)) * SI, height=float(g["height"]) * SI, thickness=float(g["thickness"]) * SI, offset=-float(g["thickness"]) / 2.0 * SI)
            ifcopenshell.api.geometry.edit_object_placement(f, product=el, matrix=_matrix(g["start"][0], g["start"][1], g["z"], math.atan2(ax[1], ax[0])), is_si=False)
        elif g["type"] == "extrude":
            rep = ifcopenshell.api.geometry.add_slab_representation(f, context=body, depth=float(g["depth"]) * SI, polyline=[(float(p[0]) * SI, float(p[1]) * SI) for p in g["outline"]])
            ifcopenshell.api.geometry.edit_object_placement(f, product=el, matrix=_matrix(z=g["z"]), is_si=False)
        elif g["type"] == "profile":
            rep = ifcopenshell.api.geometry.add_profile_representation(f, context=body, profile=_profile(f, g["profile"]), depth=float(g["depth"]) * SI)
            ifcopenshell.api.geometry.edit_object_placement(f, product=el, matrix=_matrix(g["at"][0], g["at"][1], g["z"], math.radians(g.get("rotation", 0.0))), is_si=False)
        else:
            rep = _mesh_rep(f, body, g["verts"], g["tris"], SI)
            ifcopenshell.api.geometry.edit_object_placement(f, product=el, matrix=np.eye(4), is_si=False)
        ifcopenshell.api.geometry.assign_representation(f, product=el, representation=rep)
        rgb = e.get("colour") or [0.8, 0.8, 0.8, 1.0]
        ifcopenshell.api.style.assign_representation_styles(f, shape_representation=rep, styles=[style_for(e.get("material") or cls, rgb[:3], rgb[3] if len(rgb) > 3 else 1.0)])
        st = storeys.get(e.get("storey"))
        if st is not None:
            if cls == "IfcSpace":
                ifcopenshell.api.aggregate.assign_object(f, products=[el], relating_object=st)
                if hasattr(el, "LongName"):
                    el.LongName = str(e.get("name") or "")
                el.Name = str(e.get("number") or e.get("name") or e["id"])
            else:
                ifcopenshell.api.spatial.assign_container(f, products=[el], relating_structure=st)
        if e.get("layers"):
            lset = ifcopenshell.api.material.add_material_set(f, name="%s layers" % (e.get("name") or e["id"]), set_type="IfcMaterialLayerSet")
            for layer in e["layers"]:
                lay = ifcopenshell.api.material.add_layer(f, layer_set=lset, material=material(layer["material"]))
                ifcopenshell.api.material.edit_layer(f, layer=lay, attributes={"LayerThickness": float(layer["thickness"]), "IsVentilated": None})
            ifcopenshell.api.material.assign_material(f, products=[el], type="IfcMaterialLayerSet", material=lset)
        elif e.get("material") and cls != "IfcSpace":
            ifcopenshell.api.material.assign_material(f, products=[el], type="IfcMaterial", material=material(e["material"]))
        psets = {k: dict(v) for k, v in (e.get("psets") or {}).items()}
        common = COMMON.get(cls)
        if common:
            psets.setdefault(common, {})
            if cls in ("IfcWall", "IfcSlab", "IfcRoof", "IfcColumn", "IfcBeam", "IfcCurtainWall", "IfcDoor", "IfcWindow"):
                psets[common].setdefault("IsExternal", bool(e.get("external", False)))
            if e.get("status") and schema != "IFC2X3":
                psets[common].setdefault("Status", STATUS.get(e["status"], "NEW"))
        for pname, values in psets.items():
            vals = {}
            for k, v in values.items():
                full = "%s.%s" % (pname, k)
                if full in rename:
                    tp, tk = str(rename[full]).split(".", 1)
                    psets.setdefault(tp, {})
                    ifcopenshell.api.pset.edit_pset(f, pset=ifcopenshell.api.pset.add_pset(f, product=el, name=tp), properties={tk: v})
                    continue
                vals[k] = v
            if vals:
                ifcopenshell.api.pset.edit_pset(f, pset=ifcopenshell.api.pset.add_pset(f, product=el, name=pname), properties=vals)
        c = e.get("classification")
        if c and c.get("code"):
            sysname = c.get("system") or "Uniclass 2015"
            if sysname not in systems:
                systems[sysname] = ifcopenshell.api.classification.add_classification(f, classification=sysname)
            ifcopenshell.api.classification.add_reference(f, products=[el], identification=c["code"], name=c.get("title") or None, classification=systems[sysname])
        for v in e.get("voids") or []:
            op = ifcopenshell.api.root.create_entity(f, ifc_class="IfcOpeningElement", name="Opening %s" % v["id"])
            op.GlobalId = stable_guid(key, "opening:" + v["id"])
            orep = _mesh_rep(f, body, v["verts"], v["tris"], SI)
            ifcopenshell.api.geometry.edit_object_placement(f, product=op, matrix=np.eye(4), is_si=False)
            ifcopenshell.api.geometry.assign_representation(f, product=op, representation=orep)
            ifcopenshell.api.feature.add_feature(f, feature=op, element=el)
            openings[v["id"]] = op
        made[e["id"]] = el
        counts[cls] = counts.get(cls, 0) + 1
    for e in params.get("elements") or []:
        if e.get("fills") and e["fills"] in openings:
            ifcopenshell.api.feature.add_filling(f, opening=openings[e["fills"]], element=made[e["id"]])
    stem, ext = os.path.splitext(out)
    tmp = stem + ".part" + ext
    f.write(tmp, format=".ifc", zipped=ext.lower() == ".ifczip")
    os.replace(tmp, out)
    return {"path": out, "bytes": os.path.getsize(out), "schema": schema, "mvd": MVD[schema][mvd], "counts": dict(sorted(counts.items())), "elements": len(made), "openings": len(openings)}
