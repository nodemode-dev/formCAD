import math

import numpy as np

from app.building import data
from app.building import geometry as G
from app.building import model as M
from app.building import identity, shapes, solids, walls

NEWER = ("IfcElectricAppliance", "IfcSpaceHeater")
OLDER = {"IfcFurniture": "IfcFurnishingElement", "IfcSanitaryTerminal": "IfcFurnishingElement", "IfcElectricAppliance": "IfcFurnishingElement", "IfcSpaceHeater": "IfcFurnishingElement",
         "IfcChimney": "IfcBuildingElementProxy", "IfcShadingDevice": "IfcBuildingElementProxy"}
MAPPING_DEFAULT ={"classes": {}, "predefined": {"ceiling": "CEILING", "wall": "SOLIDWALL", "slab": "FLOOR", "roof": "NOTDEFINED", "column": "COLUMN", "beam": "BEAM", "door": "DOOR", "window": "WINDOW"}, "rename": {}}


def _mesh(s) -> dict:
    if isinstance(s, tuple):
        return {"verts": np.asarray(s[1]).tolist(), "tris": np.asarray(s[2]).tolist()}
    m = s.to_mesh64()
    return {"verts": np.asarray(m.vert_properties, np.float64)[:, :3].round(4).tolist(), "tris": np.asarray(m.tri_verts, np.int64).tolist()}


def mapping(h: dict, name: str) -> dict:
    if not name:
        return MAPPING_DEFAULT
    m = (h.get("mappings") or {}).get(name)
    if m is None:
        raise KeyError("No exchange mapping %s." % name)
    return {"classes": {**MAPPING_DEFAULT["classes"], **m.get("classes", {})}, "predefined": {**MAPPING_DEFAULT["predefined"], **m.get("predefined", {})}, "rename": dict(m.get("rename", {}))}


def set_mapping(h: dict, name: str, raw: dict) -> dict:
    if not name or len(name) > 40:
        raise M.BuildingError("A mapping name has 1 to 40 characters.")
    classes = {str(k): str(v) for k, v in (raw.get("classes") or {}).items() if k in M.KINDS}
    predefined = {str(k): str(v).upper()[:40] for k, v in (raw.get("predefined") or {}).items() if k in M.KINDS}
    rename = {str(k): str(v) for k, v in (raw.get("rename") or {}).items() if k.count(".") == 1 and str(v).count(".") == 1}
    h.setdefault("mappings", {})[name] = {"classes": classes, "predefined": predefined, "rename": rename}
    return h["mappings"][name]


def write(params: dict) -> dict:
    from app.services import bim

    if params["schema"] == "IFC2X3":
        for e in params["elements"]:
            e["class"] = OLDER.get(e["class"], e["class"])
    try:
        return bim.call("build_ifc", params, timeout=900.0)
    except bim.BimError as err:
        if "is not one FormCAD writes" not in str(err) or not any(e["class"] in NEWER for e in params["elements"]):
            raise
    for e in params["elements"]:
        e["class"] = "IfcFurniture" if e["class"] in NEWER else e["class"]
    return bim.call("build_ifc", params, timeout=900.0)


def payload(h: dict, out: str, schema: str = "IFC4", mvd: str = "reference", map_name: str = "", key: str = "") -> dict:
    sh = solids.Shapes(h)
    drilled = sh.drilled
    elements = []
    bolts_out: list = []
    for e in sorted(h["elements"].values(), key=lambda x: x["id"]):
        if not M.visible(h, e) or e["kind"] in ("mass", "opening"):
            continue
        z = M.base_z(h, e)
        rec = {"id": e["id"], "kind": e["kind"], "class": G.IFC[e["kind"]] if e["kind"] not in ("object", "freeform") else e.get("ifc_class") or G.IFC[e["kind"]],
               "name": e["name"], "storey": e["storey"], "status": e.get("status"), "external": e.get("external", False), "psets": e.get("psets") or {},
               "classification": e.get("classification"), "material": e.get("material"), "layers": e.get("layers") or [], "colour": list(G.colour(e, "material")) + [1.0]}
        if e.get("type") and e["kind"] in M.TYPED:
            rec["type_id"] = e["type"]
            rec["own_layers"] = "layers" in (e.get("own") or [])
        if e["kind"] == "wall":
            rings = sh.joins[e["id"]]["rings"]
            rec["axis"] = [[round(p[0], 4), round(p[1], 4)] for p in walls.axis(e)]
            rec["bulge"] = float(e.get("bulge") or 0.0)
            if sh.plain_wall(e) and len(rings) == 1:
                rec["geometry"] = {"type": "extrude", "outline": [[p[0], p[1]] for p in rings[0]], "z": z, "depth": M.top_z(h, e, e["height"]) - z}
            else:
                rec["geometry"] = {"type": "mesh", **_mesh(sh.wall_body(e))}
        elif e["kind"] == "slab":
            rec["geometry"] = {"type": "extrude", "outline": e["outline"], "z": z - e["thickness"], "depth": e["thickness"]}
        elif e["kind"] == "ceiling":
            rec["geometry"] = {"type": "extrude", "outline": e["outline"], "z": z + e["height"], "depth": e["thickness"]}
        elif e["kind"] == "space" and not e.get("holes"):
            rec["geometry"] = {"type": "extrude", "outline": e["outline"], "z": z, "depth": e["height"]}
        elif e["kind"] == "space":
            rec["geometry"] = {"type": "mesh", **_mesh(shapes.prism(e["outline"], z, z + e["height"]) - shapes.prism([q if M.area(q) > 0 else q[::-1] for q in e["holes"]], z - 1.0, z + e["height"] + 1.0))}
        elif e["kind"] == "rebar":
            from app.building import rebar as RB

            rec["geometry"] = {"type": "bars", "bars": e["bars"], "diameter": e["diameter"], "bend": (2.0 if e["diameter"] <= 16 else 3.5) * e["diameter"]}
            rec["rebar"] = RB.ifc_attributes(e)
        elif e["kind"] == "connection":
            from app.building import detailing

            rec["geometry"] = {"type": "mesh", **_mesh(detailing.solid(h, e, bolts=False))}
            P = detailing.all_parts(h).get(e["id"]) or detailing.parts(h, e)
            for gi, g in enumerate(P["bolts"]):
                fid = "%s-F%d" % (e["id"], gi + 1)
                bolts_out.append({"id": fid, "kind": "fastener", "class": "IfcMechanicalFastener", "name": "%d x M%g x %g %s" % (len(g["pts"]), g["d"], g["length"], g["grade"]), "storey": e["storey"],
                                  "status": e.get("status"), "external": False, "psets": {"FormCAD_Fastener": {"Count": len(g["pts"]), "Grade": g["grade"], "Connection": e["id"]}}, "classification": None,
                                  "material": "Steel", "layers": [], "colour": [0.55, 0.57, 0.6, 1.0], "fastener": {"diameter": g["d"], "length": g["length"], "anchor": bool(g.get("anchor"))},
                                  "geometry": {"type": "mesh", **_mesh(detailing.solid(h, e, plates=False, group=gi))}})
        elif e["kind"] == "column" and abs(e.get("rotation", 0.0)) < 360 and not drilled.get(e["id"]):
            rec["geometry"] = {"type": "profile", "profile": e["profile"], "at": e["at"], "z": z, "depth": M.top_z(h, e, e["height"]) - z, "rotation": e.get("rotation", 0.0)}
        else:
            body = sh.solid(e)
            if not isinstance(body, tuple) and body.is_empty():
                continue
            rec["geometry"] = {"type": "mesh", **_mesh(body)}
        if e["kind"] == "space":
            from app.building import rooms

            rec["number"] = e.get("number")
            q = rooms.measure(h, e)
            rec["psets"] = {**rec["psets"], "FormCAD_Space": {"NetFloorArea_m2": q["area_m2"], "Volume_m3": q["volume_m3"]}}
            f = e.get("finishes") or {}
            if f:
                rec["psets"]["Pset_SpaceCoveringRequirements"] = {{"floor": "FloorCovering", "base": "SkirtingBoard", "wall": "WallCovering", "ceiling": "CeilingCovering"}[k]: v for k, v in f.items()}
        if e["kind"] == "wall":
            rec["voids"] = [{"id": o["id"], **_mesh(shapes.opening(h, e, o, 1.0))} for o in sh.hosted.get(e["id"], [])]
        elif e["kind"] in ("slab", "ceiling"):
            rec["voids"] = _voids(h, sh, e, rec["geometry"])
        if e["kind"] in M.HOSTED:
            rec["fills"] = e["id"]
            host = h["elements"][e["host"]]
            c, u, _, _ = walls.frame_at(host, e["at"], e["width"])
            rec["frame"] = {"at": [c[0] - u[0] * e["width"] / 2.0, c[1] - u[1] * e["width"] / 2.0, M.base_z(h, host) + e["sill"]], "angle": math.atan2(u[1], u[0])}
            rec["size"] = [e["width"], e["height"]]
        rec["quantities"] = data.qto(h, e, sh)
        elements.append(rec)
    came = identity.own(h)
    for rec in elements:
        if rec["id"] in came:
            rec["guid"] = came[rec["id"]]
    elements += bolts_out
    storeys = [{"id": s["id"], "name": s["name"], "elevation": s["elevation"]} for s in h["storeys"]]
    proj = dict(h.get("project") or {})
    proj["key"] = key or proj.get("key") or "formcad"
    here = {e["id"] for e in elements}
    zones = [{**z, "spaces": [s for s in z.get("spaces") or [] if s in here]} for z in (h.get("zones") or {}).values()]
    return {"out": out, "schema": schema, "mvd": mvd, "mapping": mapping(h, map_name), "project": proj, "storeys": storeys, "elements": elements, "types": _types(h), "zones": zones, "grids": _grids(h)}


def _voids(h: dict, sh: solids.Shapes, e: dict, g: dict) -> list:
    out = []
    lo, hi = g["z"], g["z"] + g["depth"]
    for o in sh.hosted.get(e["id"], []):
        if o["kind"] == "opening":
            out.append({"id": o["id"], **_mesh(shapes.prism(o["outline"], lo - 1.0, hi + 1.0))})
    for o in sh.shafts:
        z0, z1 = M.base_z(h, o) + 1.0, M.top_z(h, o, o["height"]) + 1.0
        cut = shapes.prism(o["outline"], lo - 1.0, hi + 1.0)
        if z0 < (lo + hi) / 2.0 < z1 and not (cut ^ shapes.prism(e["outline"], lo, hi)).is_empty():
            out.append({"id": "%s:%s" % (o["id"], e["id"]), **_mesh(cut)})
    return out


def _types(h: dict) -> list:
    used = {e.get("type") for e in h["elements"].values()}
    return [{**t, "class": G.IFC[t["kind"]], "colour": list(G.KIND_COLOUR[t["kind"]])} for t in (h.get("types") or {}).values() if t["id"] in used]


def _grids(h: dict) -> list:
    from app.building import authoring

    return [{"id": g["id"], "name": g["name"], "points": [[float(p[0]), float(p[1])] for p in authoring.geom(g)], "side": "U" if g["axis"] == "x" else "V" if g["axis"] == "y" else "W"} for g in h["grids"]]
