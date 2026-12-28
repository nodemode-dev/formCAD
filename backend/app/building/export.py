import math
import os
import uuid
import zipfile

import numpy as np
import pyclipper

from app.building import data
from app.building import geometry as G
from app.building import model as M
from app.building import boundaries, curtainparts, finish, identity, ifcshapes, rooms, shapes, solids, steelhold, walls

OURS = ("bounds", "left_out", "notes", "guid", "quantities", "form", "parts", "as", "shape")
MAX_REFUSED = 8
WRITTEN = {"IfcWall", "IfcSlab", "IfcRoof", "IfcColumn", "IfcBeam", "IfcStair", "IfcRailing", "IfcCurtainWall", "IfcDoor", "IfcWindow", "IfcSpace", "IfcBuildingElementProxy",
           "IfcFurniture", "IfcFurnishingElement", "IfcSanitaryTerminal", "IfcCovering", "IfcPlate", "IfcMember", "IfcFooting", "IfcRamp", "IfcChimney", "IfcShadingDevice",
           "IfcReinforcingBar", "IfcMechanicalFastener", "IfcElementAssembly", "IfcElectricAppliance", "IfcSpaceHeater"}
NEWER =("IfcElectricAppliance", "IfcSpaceHeater")
OLDER = {"IfcFurniture": "IfcFurnishingElement", "IfcSanitaryTerminal": "IfcFurnishingElement", "IfcElectricAppliance": "IfcFurnishingElement", "IfcSpaceHeater": "IfcFurnishingElement",
         "IfcChimney": "IfcBuildingElementProxy", "IfcShadingDevice": "IfcBuildingElementProxy"}
MAPPING_DEFAULT ={"classes": {}, "predefined": {"ceiling": "CEILING", "wall": "SOLIDWALL", "slab": "FLOOR", "roof": "NOTDEFINED", "column": "COLUMN", "beam": "BEAM", "door": "DOOR", "window": "WINDOW", "panel": "CURTAIN_PANEL", "mullion": "MULLION", "transom": "MULLION"}, "rename": {}}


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


def _build(params: dict) -> dict:
    from app.services import bim

    try:
        return bim.call("build_ifc", params, timeout=900.0)
    except bim.BimError as err:
        if "is not one FormCAD writes" not in str(err) or not any(e["class"] in NEWER for e in params["elements"]):
            raise
    for e in params["elements"]:
        e["class"] = "IfcFurniture" if e["class"] in NEWER else e["class"]
    return bim.call("build_ifc", params, timeout=900.0)


def _refused(params: dict, first: Exception) -> list:
    """The elements the worker cannot write, found by halves: [(element, reason)]. With more than a few of them the fault is not theirs."""
    from app.services import bim

    bad: list = []

    def look(part: list, why: Exception) -> None:
        if len(part) == 1:
            bad.append((part[0], str(why)))
            if len(bad) > MAX_REFUSED:
                raise first
            return
        half = len(part) // 2
        for some in (part[:half], part[half:]):
            try:
                _build({**params, "elements": some})
            except bim.BimError as err:
                if not bim.status()["available"]:
                    raise
                look(some, err)

    if params["elements"]:
        try:
            _build({**params, "elements": []})
        except bim.BimError:
            raise first
        look(params["elements"], first)
    return bad


def write(params: dict) -> dict:
    """The worker writes the bodies into a file of its own; the engine completes it and puts it in place whole."""
    from app.services import bim

    if params["schema"] == "IFC2X3":
        for e in params["elements"]:
            e["class"] = OLDER.get(e["class"], e["class"])
            e["colour"] = [*e["colour"][:3], 1.0]
    left = list(params.get("left_out") or [])
    target = params["out"]
    work = str(bim.scratch() / ("export-%s.ifc" % uuid.uuid4().hex[:12]))
    try:
        ask = {**{k: v for k, v in params.items() if k not in OURS}, "out": work, "elements": [{k: v for k, v in e.items() if k not in OURS} for e in params["elements"]]}
        try:
            out = _build(ask)
        except bim.BimError as err:
            if not bim.status()["available"]:
                raise
            bad = {e["id"]: why for e, why in _refused(ask, err)}
            if not bad:
                raise
            left += [{"id": e["id"], "name": e.get("name") or e["id"], "reason": bad[e["id"]]} for e in params["elements"] if e["id"] in bad]
            params = {**params, "elements": [e for e in params["elements"] if e["id"] not in bad]}
            out = _build({**ask, "elements": [e for e in ask["elements"] if e["id"] not in bad]})
        with open(work, encoding="utf-8", errors="surrogateescape") as fh:
            raw = fh.read()
        raw, bounds = finish.complete(raw, {**params, "title": os.path.basename(target)})
        stem, ext = os.path.splitext(target)
        part = stem + ".part" + ext
        try:
            if ext.lower() == ".ifczip":
                with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED) as z:
                    z.writestr(os.path.basename(stem) + ".ifc", raw.encode("utf-8", "surrogateescape"))
            else:
                with open(part, "w", encoding="utf-8", errors="surrogateescape", newline="\n") as fh:
                    fh.write(raw)
            os.replace(part, target)
        finally:
            if os.path.exists(part):
                os.remove(part)
    finally:
        if os.path.exists(work):
            os.remove(work)
    parts = {p for e in params["elements"] for p in e.get("parts") or []}
    got = {**out, "path": target, "bytes": os.path.getsize(target), "elements": out["elements"] - len(parts), "parts": len(parts), "boundaries": bounds,
           "quantities": sum(1 for e in params["elements"] if e.get("quantities") and e["id"] not in parts), "left_out": left, "notes": list(params.get("notes") or [])}
    if left:
        got["note"] = "%d of the building's elements could not be written and %s missing in the file: %s." % (len(left), "is" if len(left) == 1 else "are", "; ".join("%s (%s)" % (r["name"] if r["name"] == r["id"] else "%s %s" % (r["name"], r["id"]), r["reason"].rstrip(".")) for r in left[:5]) + (" and %d more" % (len(left) - 5) if len(left) > 5 else ""))
    return got


def _tidy(psets: dict) -> dict:
    """Only what a property can hold: text, yes or no, and real numbers."""
    out: dict = {}
    for name, values in (psets or {}).items():
        got = {}
        for k, v in values.items() if isinstance(values, dict) else ():
            if v is None or (isinstance(v, float) and not math.isfinite(v)):
                continue
            got[str(k)] = v if isinstance(v, (str, int, float, bool)) else ", ".join(map(str, v)) if isinstance(v, (list, tuple)) else str(v)
        if got:
            out[str(name)] = got
    return out


def _sound(g: dict) -> dict:
    """A body with a size that is no number would stop the whole file."""
    for k in ("verts", "outline", "bars", "at"):
        for row in g.get(k) or []:
            if not np.isfinite(np.asarray(row, float)).all():
                raise ValueError("its shape has a point that is not a number")
    if g["type"] in ("extrude", "profile") and not float(g["depth"]) > 0.0:
        raise ValueError("it has no height")
    if g["type"] == "mesh" and not len(g["tris"]):
        raise ValueError("it has no body")
    return g


class Edge:
    """Which side of a storey's walls is open air. It says so only when the walls close around something."""

    def __init__(self, h: dict) -> None:
        self.h, self.of = h, {}

    def rings(self, storey: str) -> list:
        if storey not in self.of:
            bounds = rooms.bounds(self.h, storey)
            shut = rooms.closed(bounds) if bounds else []
            outer = [p for p in shut if pyclipper.Area(p) > 0]
            holes = [p for p in shut if pyclipper.Area(p) < 0]
            self.of[storey] = [p for p in outer if any(pyclipper.PointInPolygon(q[0], p) == 1 for q in holes)]
        return self.of[storey]

    def open_air(self, w: dict, at: float | None = None) -> bool:
        rings = self.rings(w["storey"])
        if not rings:
            return False
        if w["kind"] == "wall":
            c, _d, n = walls.at(w, walls.length(w) / 2.0 if at is None else at)
            reach = float(w["thickness"]) / 2.0 + 50.0
        else:
            L = math.dist(w["start"], w["end"]) or 1.0
            c, n, reach = [(p + q) / 2.0 for p, q in zip(w["start"], w["end"])], (-(w["end"][1] - w["start"][1]) / L, (w["end"][0] - w["start"][0]) / L), 125.0
        inside = [any(pyclipper.PointInPolygon((int((c[0] + s * n[0] * reach) * rooms.SCALE), int((c[1] + s * n[1] * reach) * rooms.SCALE)), p) for p in rings) for s in (1.0, -1.0)]
        return inside[0] != inside[1]

    def enclosed(self, w: dict, at: float | None = None) -> bool:
        """Both sides of a wall lie inside the storey's outline, over its whole length or at one place."""
        rings = self.rings(w["storey"])
        if not rings:
            return False
        L, reach = walls.length(w), float(w["thickness"]) / 2.0 + 50.0
        for s in [at] if at is not None else [L * k for k in (0.1, 0.3, 0.5, 0.7, 0.9)]:
            c, _d, n = walls.at(w, s)
            if not all(any(pyclipper.PointInPolygon((int((c[0] + q * n[0] * reach) * rooms.SCALE), int((c[1] + q * n[1] * reach) * rooms.SCALE)), p) for p in rings) for q in (1.0, -1.0)):
                return False
        return True

    def outside(self, e: dict) -> bool:
        """Whether a wall, curtain wall, door or window is an outer one. A wall inside a closed outline is not, unless its type is made for outside."""
        if e["kind"] == "curtain":
            return bool(e.get("external")) or self.open_air(e)
        at = None if e["kind"] == "wall" else float(e["at"])
        w = e if at is None else self.h["elements"][e["host"]]
        if at is not None and self.open_air(w, at):
            return True
        kind = (self.h.get("types") or {}).get(w.get("type") or "") or {}
        return bool(w.get("external")) and (bool(kind.get("external")) or not self.enclosed(w, at))


def _row(h: dict, sh: solids.Shapes, e: dict, edge: Edge) -> list:
    """What goes into the file for one element; parts of their own follow it."""
    k, z, more = e["kind"], M.base_z(h, e), []
    cls = G.IFC.get(k, "IfcBuildingElementProxy")
    if k in ("object", "freeform") or e.get("ifc_class"):
        cls = e.get("ifc_class") or cls
        cls = cls if cls in WRITTEN else "IfcSanitaryTerminal" if cls == "IfcFlowTerminal" else "IfcBuildingElementProxy"
    rec = {"id": e["id"], "kind": k, "class": cls, "name": e.get("name") or e["id"], "storey": e["storey"], "status": e.get("status"), "external": bool(e.get("external", False)), "psets": _tidy(e.get("psets")),
           "classification": e.get("classification"), "material": e.get("material"), "layers": e.get("layers") or [], "colour": list(G.colour(e, "material")) + [1.0]}
    if cls == "IfcBuildingElementProxy" and e.get("ifc_class"):
        rec["as"] = e["ifc_class"]
    if e.get("type") and k in M.TYPED:
        rec["type_id"] = e["type"]
        rec["own_layers"] = "layers" in (e.get("own") or [])
    if k == "wall":
        rings = sh.joins[e["id"]]["rings"]
        rec["axis"] = [[round(p[0], 4), round(p[1], 4)] for p in walls.axis(e)]
        rec["bulge"] = float(e.get("bulge") or 0.0)
        rec["external"] = edge.outside(e)
        if sh.plain_wall(e) and len(rings) == 1:
            rec["geometry"] = {"type": "extrude", "outline": [[p[0], p[1]] for p in rings[0]], "z": z, "depth": M.top_z(h, e, e["height"]) - z}
        else:
            rec["shape"] = ifcshapes.body(sh.wall_body(e), loose=bool(sh.hosted.get(e["id"])))
    elif k == "slab":
        rec["geometry"] = {"type": "extrude", "outline": e["outline"], "z": z - e["thickness"], "depth": e["thickness"]}
    elif k == "ceiling":
        rec["geometry"] = {"type": "extrude", "outline": e["outline"], "z": z + e["height"], "depth": e["thickness"]}
    elif k == "space" and not e.get("holes"):
        rec["geometry"] = {"type": "extrude", "outline": e["outline"], "z": z, "depth": e["height"]}
    elif k == "space":
        rec["shape"] = ifcshapes.body(shapes.prism(e["outline"], z, z + e["height"]) - shapes.prism([q if M.area(q) > 0 else q[::-1] for q in e["holes"]], z - 1.0, z + e["height"] + 1.0))
    elif k == "rebar":
        from app.building import rebar as RB

        rec["geometry"] = {"type": "bars", "bars": e["bars"], "diameter": e["diameter"], "bend": (2.0 if e["diameter"] <= 16 else 3.5) * e["diameter"]}
        rec["rebar"] = RB.ifc_attributes(e)
    elif k == "connection":
        from app.building import detailing

        P = detailing.all_parts(h).get(e["id"]) or detailing.parts(h, e)
        rec["shape"] = ifcshapes.joint(h, e, P)
        for gi, g in enumerate(P["bolts"]):
            fid = "%s-F%d" % (e["id"], gi + 1)
            more.append({"id": fid, "kind": "fastener", "class": "IfcMechanicalFastener", "name": "%d x M%g x %g %s" % (len(g["pts"]), g["d"], g["length"], g["grade"]), "storey": e["storey"],
                         "status": e.get("status"), "external": False, "psets": {"FormCAD_Fastener": {"Count": len(g["pts"]), "Grade": g["grade"], "Connection": e["id"]}}, "classification": None,
                         "material": "Steel", "layers": [], "colour": [0.55, 0.57, 0.6, 1.0], "fastener": {"diameter": g["d"], "length": g["length"], "anchor": bool(g.get("anchor"))},
                         "shape": ifcshapes.bolts(g)})
    elif k in ("column", "beam"):
        rec["shape"] = ifcshapes.member(h, e, sh)
    else:
        body = sh.solid(e)
        if body is None or (not isinstance(body, tuple) and body.is_empty()):
            return []
        at = ifcshapes.ONE
        if k in M.HOSTED:
            host = h["elements"][e["host"]]
            c, u, _, _ = walls.frame_at(host, e["at"], e["width"])
            at = ifcshapes.matrix((u[0], u[1], 0.0), (-u[1], u[0], 0.0), (0.0, 0.0, 1.0), (c[0] - u[0] * e["width"] / 2.0, c[1] - u[1] * e["width"] / 2.0, M.base_z(h, host) + e["sill"]))
        rec["shape"] = ifcshapes.body(body, at)
    if k == "space":
        rec["number"] = e.get("number")
        q = rooms.measure(h, e)
        rec["psets"] = {**rec["psets"], "FormCAD_Space": {"NetFloorArea_m2": q["area_m2"], "Volume_m3": q["volume_m3"]}}
        f = e.get("finishes") or {}
        if f:
            rec["psets"]["Pset_SpaceCoveringRequirements"] = {{"floor": "FloorCovering", "base": "SkirtingBoard", "wall": "WallCovering", "ceiling": "CeilingCovering"}[x]: v for x, v in f.items()}
    if k == "curtain":
        rec["external"] = edge.outside(e)
        L = math.dist(e["start"], e["end"])
        u = [(q - p) / L for p, q in zip(e["start"][:2], e["end"][:2])]
        rec["psets"]["FormCAD_Curtain"] = {"Rows": e["rows"], "Columns": e["cols"], "Mullion": e["mullion"], "Height": e["height"], "Offset": float(e.get("offset") or 0.0), "Axis": "%.3f %.3f %.3f %.3f" % (*e["start"][:2], *e["end"][:2]), **({"Panels": curtainparts.spoken(e)} if e.get("panels") else {})}
        for p in curtainparts.parts(h, e):
            w, tall, deep = p["size"]
            glass = p["kind"] == "panel"
            fill = p.get("fill") or {}
            solid = fill.get("kind") == "solid"
            more.append({"id": p["id"], "kind": p["kind"], "class": "IfcPlate" if glass else "IfcMember", "name": "%s %s" % (rec["name"], p["id"].split(":")[1]), "storey": "", "status": e.get("status"), "external": rec["external"],
                         "psets": {}, "classification": None, "material": fill.get("material") or ("Aluminium" if solid else "Glass") if glass else e.get("material") or "Aluminium", "layers": [], "colour": [0.42, 0.45, 0.5, 1.0] if solid else [0.55, 0.72, 0.86, 0.4] if glass else [0.55, 0.57, 0.6, 1.0],
                         "shape": ifcshapes.body(("", p["verts"], p["tris"]), ifcshapes.matrix((u[0], u[1], 0.0), (-u[1], u[0], 0.0), (0.0, 0.0, 1.0), p["verts"][0])),
                         "quantities": {"Qto_PlateBaseQuantities": {"Width": deep, "Perimeter": 2.0 * (w + tall), "GrossArea": w * tall / 1e6, "NetArea": w * tall / 1e6, "GrossVolume": w * tall * deep / 1e9, "NetVolume": w * tall * deep / 1e9}} if glass
                         else {"Qto_MemberBaseQuantities": {"Length": max(w, tall), "GrossVolume": w * tall * deep / 1e9, "NetVolume": w * tall * deep / 1e9}}})
        rec["parts"] = [p["id"] for p in more]
    if k == "wall":
        rec["voids"] = [{"id": o["id"], **_mesh(shapes.opening(h, e, o, 1.0))} for o in sh.hosted.get(e["id"], [])]
    elif k in ("slab", "ceiling"):
        rec["voids"] = _voids(h, sh, e, rec["geometry"])
    if k in M.HOSTED:
        rec["fills"] = e["id"]
        rec["size"] = [e["width"], e["height"]]
        rec["external"] = edge.outside(e)
    if k in ("stair", "roof"):
        rec["form"] = e.get("shape") if k == "stair" else e.get("roof")
    rec["quantities"] = data.qto(h, e, sh)
    for r in (rec, *more):
        if r.get("shape"):
            r["geometry"] = ifcshapes.STUB
        _sound(r["geometry"])
    return [rec, *more]


@steelhold.steady
def payload(h: dict, out: str, schema: str = "IFC4", mvd: str = "reference", map_name: str = "", key: str = "") -> dict:
    sh = solids.Shapes(h)
    edge = Edge(h)
    elements, extra, left, base = [], [], [], {}
    maps = mapping(h, map_name)
    for e in sorted(h["elements"].values(), key=lambda x: x["id"]):
        if not M.visible(h, e) or e["kind"] in ("mass", "opening"):
            continue
        try:
            cls = maps["classes"].get(e["kind"])
            if cls and cls not in WRITTEN:
                raise ValueError("the exchange mapping gives it the class %s, which FormCAD does not write" % cls)
            rows = _row(h, sh, e, edge)
        except Exception as err:
            why = "no %s" % err if isinstance(err, KeyError) else str(err) or type(err).__name__
            left.append({"id": e["id"], "name": e.get("name") or e["id"], "reason": why})
            continue
        if schema == "IFC2X3" and e.get("status") not in (None, "", "new"):
            rows[0]["psets"]["FormCAD_Phase"] = {"Status": e["status"]}
        elements += rows[:1]
        extra += rows[1:]
        if e["kind"] == "space":
            base[e["id"]] = M.base_z(h, e) if not rows[0].get("shape") else 0.0
    came = identity.own(h)
    for rec in elements:
        if rec["id"] in came:
            rec["guid"] = came[rec["id"]]
    plain = [e["name"] for e in elements if e["kind"] == "wall" and not e["external"] and edge.open_air(h["elements"][e["id"]])]
    notes = ["%s on the outside of the building but %s not marked external: %s." % (*(("One wall stands", "is") if len(plain) == 1 else ("%d walls stand" % len(plain), "are")),", ".join(plain[:4]) + (" and more" if len(plain) > 4 else ""))] if plain else []
    inner = [e["name"] for e in elements if e["kind"] == "wall" and not e["external"] and h["elements"][e["id"]].get("external")]
    if inner:
        notes.append("%s inside the building but %s marked external. The file calls %s internal: %s." % (*(("One wall lies", "is", "it") if len(inner) == 1 else ("%d walls lie" % len(inner), "are", "them")), ", ".join(inner[:4]) + (" and more" if len(inner) > 4 else "")))
    elements += extra
    storeys = [{"id": s["id"], "name": s["name"], "elevation": s["elevation"]} for s in h["storeys"]]
    proj = dict(h.get("project") or {})
    proj["key"] = key or proj.get("key") or "formcad"
    here = {e["id"] for e in elements}
    zones = [{**z, "spaces": [s for s in z.get("spaces") or [] if s in here]} for z in (h.get("zones") or {}).values()]
    bounds = None
    if base:
        outside = {e["id"]: e["external"] for e in elements}
        rows, shared = boundaries.find(h, sh, lambda o: outside.get(o["id"], False))
        bounds = {"rows": rows, "shared": shared, "base": base}
    return {"out": out, "schema": schema, "mvd": mvd, "mapping": maps, "project": proj, "storeys": storeys, "elements": elements, "types": _types(h), "zones": zones, "grids": _grids(h),
            "bounds": bounds, "left_out": left, "notes": notes}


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
