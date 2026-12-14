import numpy as np

from app.building import geometry as G
from app.building import model as M

MAPPING_DEFAULT = {"classes": {}, "predefined": {"wall": "SOLIDWALL", "slab": "FLOOR", "roof": "NOTDEFINED", "column": "COLUMN", "beam": "BEAM", "door": "DOOR", "window": "WINDOW"}, "rename": {}}


def _mesh(s) -> dict:
    if isinstance(s, tuple):
        return {"verts": np.asarray(s[1]).tolist(), "tris": np.asarray(s[2]).tolist()}
    m = s.to_mesh()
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


def payload(h: dict, out: str, schema: str = "IFC4", mvd: str = "reference", map_name: str = "", key: str = "") -> dict:
    hosted = {}
    for e in h["elements"].values():
        if e["kind"] in M.HOSTED and M.visible(h, e):
            hosted.setdefault(e["host"], []).append(e)
    ext = G._ends(h)
    from app.building import steel

    drilled = steel.holes(h) if any(c["kind"] == "connection" for c in h["elements"].values()) else {}
    elements = []
    bolts_out: list = []
    for e in sorted(h["elements"].values(), key=lambda x: x["id"]):
        if not M.visible(h, e) or e["kind"] == "mass":
            continue
        z = M.base_z(h, e)
        rec = {"id": e["id"], "kind": e["kind"], "class": G.IFC[e["kind"]] if e["kind"] not in ("object", "freeform") else e.get("ifc_class") or G.IFC[e["kind"]],
               "name": e["name"], "storey": e["storey"], "status": e.get("status"), "external": e.get("external", False), "psets": e.get("psets") or {},
               "classification": e.get("classification"), "material": e.get("material"), "layers": e.get("layers") or [], "colour": list(G.colour(e, "material")) + [1.0]}
        if e["kind"] == "wall" and abs(e.get("bulge", 0.0)) < 1e-9:
            a, b = np.asarray(e["start"], float), np.asarray(e["end"], float)
            d = (b - a) / np.linalg.norm(b - a)
            x0, x1 = ext.get(e["id"], (0.0, 0.0))
            rec["geometry"] = {"type": "wall", "start": (a - d * x0).tolist(), "end": (b + d * x1).tolist(), "thickness": e["thickness"], "height": M.top_z(h, e, e["height"]) - z, "z": z}
        elif e["kind"] == "slab":
            rec["geometry"] = {"type": "extrude", "outline": e["outline"], "z": z - e["thickness"], "depth": e["thickness"]}
        elif e["kind"] == "space":
            rec["geometry"] = {"type": "extrude", "outline": e["outline"], "z": z, "depth": e["height"]}
            rec["number"] = e.get("number")
            from app.building import rooms

            q = rooms.measure(h, e)
            rec["psets"] = {**rec["psets"], "FormCAD_Space": {"NetFloorArea_m2": q["area_m2"], "Volume_m3": q["volume_m3"]}}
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
            rec["geometry"] = {"type": "mesh", **_mesh(G.element_solid(h, e, ext, hosted))}
        if e["kind"] == "wall":
            rec["voids"] = [{"id": o["id"], **_mesh(G._opening(h, e, o, 1.0))} for o in hosted.get(e["id"], [])]
        if e["kind"] in M.HOSTED:
            rec["fills"] = e["id"]
        elements.append(rec)
    elements += bolts_out
    storeys = [{"id": s["id"], "name": s["name"], "elevation": s["elevation"]} for s in h["storeys"]]
    proj = dict(h.get("project") or {})
    proj["key"] = key or proj.get("key") or "formcad"
    return {"out": out, "schema": schema, "mvd": mvd, "mapping": mapping(h, map_name), "project": proj, "storeys": storeys, "elements": elements}
