import hashlib
import json

import numpy as np

from app.building import geometry as G
from app.building import model as M
from app.building import rooms

MODEL_ID = "B"
_cache: dict = {}


def key(h: dict, mode: str, storey: str, kinds, upto: int = 0) -> str:
    raw = json.dumps({"e": h["elements"], "s": h["storeys"], "o": h["options"], "obj": {k: v.get("graph", {}).get("name") for k, v in (h.get("objects") or {}).items()}, "m": mode, "st": storey, "k": sorted(kinds or []), "u": upto}, sort_keys=True, default=str)
    return hashlib.sha1(raw.encode()).hexdigest()[:16]


def arrays(doc_id: str, h: dict, mode: str = "material", storey: str = "", kinds=None, upto: int = 0) -> tuple:
    k = key(h, mode, storey, kinds, upto)
    hit = _cache.get(doc_id)
    if hit and hit[0] == k:
        return k, hit[1]
    parts = G.build(h, mode, storey, kinds, upto)
    arr = G.arrays(parts, numbers(h))
    _cache[doc_id] = (k, arr)
    return k, arr


def numbers(h: dict) -> dict:
    return {eid: i for i, eid in enumerate(sorted(h["elements"]), start=1)}


def has_geometry(h: dict) -> bool:
    return any(M.visible(h, e) for e in h["elements"].values())


def summary(h: dict) -> dict:
    els = []
    for e in sorted(h["elements"].values(), key=lambda x: x["id"]):
        row = {k: e.get(k) for k in ("id", "kind", "name", "storey", "status", "host", "option", "external", "classification", "seq")}
        if e["kind"] == "space":
            row.update(rooms.measure(h, e), number=e.get("number"))
        if e["kind"] == "wall":
            row["length_m"] = round(sum(float(np.linalg.norm(b - a)) for a, b in zip(G.axis_points(e), G.axis_points(e)[1:])) / 1000.0, 3)
            row["thickness"] = e["thickness"]
        els.append(row)
    counts: dict = {}
    for e in h["elements"].values():
        counts[e["kind"]] = counts.get(e["kind"], 0) + 1
    return {"storeys": h["storeys"], "grids": h["grids"], "elements": els, "counts": counts, "options": h["options"], "project": h.get("project"), "mappings": sorted((h.get("mappings") or {}).keys()), "visible": h.get("visible", True)}


def props(h: dict, eid: str) -> dict:
    e = M.get(h, eid)
    attrs = {"Name": e.get("name"), "Description": e.get("description"), "Tag": e["id"]}
    q = {}
    if e["kind"] == "space":
        q["FormCAD_Space"] = rooms.measure(h, e)
    elif e["kind"] == "wall":
        q["FormCAD_Wall"] = {"Length_m": round(float(np.linalg.norm(np.asarray(e["end"]) - np.asarray(e["start"]))) / 1000.0, 3), "Thickness_mm": e["thickness"], "Height_mm": M.top_z(h, e, e["height"]) - M.base_z(h, e)}
    try:
        q.setdefault("FormCAD_Volume", {})["Volume_m3"] = round(G.solid_volume(h, e) / 1e9, 4)
    except Exception:
        pass
    params = {k: v for k, v in e.items() if k not in ("psets", "mesh", "id", "name", "kind") and isinstance(v, (int, float, str, bool))}
    if e.get("expr"):
        from app.building import data

        q["FormCAD_Expressions"] = data.expressions(h, e)
    return {"history": list(e.get("history") or [])[-20:],"id": numbers(h).get(e["id"], 0), "guid": e["id"], "class": G.IFC[e["kind"]] if e["kind"] not in ("object", "freeform") else e.get("ifc_class"), "name": e.get("name") or "", "attributes": attrs,
            "psets": {**e.get("psets", {}), "FormCAD_Parameters": params}, "qtos": q, "type": None, "container": {"class": "IfcBuildingStorey", "name": M.storey(h, e["storey"])["name"]}, "native": True}


def tree(h: dict) -> dict:
    kids = []
    nums = numbers(h)
    for s in sorted(h["storeys"], key=lambda x: x["elevation"]):
        els = [{"id": nums[e["id"]], "guid": e["id"], "class": G.IFC[e["kind"]] if e["kind"] not in ("object", "freeform") else e.get("ifc_class"), "name": e.get("name") or ""}
               for e in sorted(h["elements"].values(), key=lambda x: x["id"]) if e["storey"] == s["id"]]
        kids.append({"id": -1, "guid": s["id"], "class": "IfcBuildingStorey", "name": s["name"], "children": [], "elements": els})
    root = {"id": -1, "guid": "", "class": "IfcProject", "name": (h.get("project") or {}).get("name") or "Building model", "children": [{"id": -1, "guid": "", "class": "IfcBuilding", "name": (h.get("project") or {}).get("building") or "Building", "children": kids, "elements": []}], "elements": []}
    return {"tree": [root], "unplaced": [], "unplaced_count": 0}
