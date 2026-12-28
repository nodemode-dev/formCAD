import hashlib
import json
import struct
from collections import OrderedDict

import numpy as np

from app.building import geometry as G
from app.building import model as M
from app.building import edges, phases, ramps, rooms, roomtypes, solids, types, walls, worksets

MODEL_ID = "B"
CHANGES_MAGIC = 0x43494246
SAME = 1
KEEP_SENT = 3
_cache: dict = {}
_sent: dict = {}


def key(h: dict, forms: dict, mode: str, storey: str, kinds, upto: int = 0) -> str:
    raw = solids.pack([[forms[k] for k in h["elements"]], [(e.get("status"), e.get("option"), e.get("seq")) for e in h["elements"].values()],
                       h["storeys"], h["options"], [(k, v.get("graph", {}).get("name")) for k, v in (h.get("objects") or {}).items()], mode, storey, sorted(kinds or []), upto])
    return hashlib.sha1(raw + solids.pack([(e.get("layers"), e.get("priority"), e.get("unjoined")) for e in h["elements"].values() if e["kind"] == "wall"])).hexdigest()[:16]


def _built(doc_id: str, h: dict, mode: str, storey: str, kinds, upto: int) -> dict:
    forms = {eid: solids.form(e) for eid, e in h["elements"].items()}
    k = key(h, forms, mode, storey, kinds, upto)
    hit = _cache.get(doc_id)
    if not hit or hit["key"] != k:
        hit = _cache[doc_id] = {"key": k, "parts": G.build(h, mode, storey, kinds, upto, forms),"numbers": numbers(h)}
    return hit


def arrays(doc_id: str, h: dict, mode: str = "material", storey: str = "", kinds=None, upto: int = 0) -> tuple:
    hit = _built(doc_id, h, mode, storey, kinds, upto)
    if "arrays" not in hit:
        hit["arrays"] = G.arrays(hit["parts"], hit["numbers"])
    return hit["key"], hit["arrays"]


def changes(doc_id: str, stamp: tuple, read, mode: str, storey: str, kinds, upto: int, origin: list, gap: float, have: str) -> bytes:
    ask = (stamp, mode, storey, tuple(kinds or ()), upto, tuple(origin), gap)
    sent = _sent.setdefault(doc_id, OrderedDict())
    if have and have in sent and sent[have]["ask"] == ask:
        return _pack({"key": have}, SAME)
    h = read()
    hit = _built(doc_id, h, mode, storey, kinds, upto)
    parts = hit["parts"]
    order = {s["id"]: i for i, s in enumerate(sorted(h["storeys"], key=lambda s: s["elevation"]))} if gap > 0 else {}
    lift = [order.get(h["elements"][p["id"]]["storey"], 0) * gap for p in parts] if gap > 0 else [0.0] * len(parts)
    tag = "%s-%s" % (hit["key"], hashlib.sha1(repr((origin, gap)).encode()).hexdigest()[:8])
    old = sent.get(have)
    sent[tag] = {"ask": ask, "parts": parts, "lift": lift, "origin": list(origin)}
    sent.move_to_end(tag)
    while len(sent) > KEEP_SENT:
        sent.popitem(last=False)
    if have == tag:
        return _pack({"key": tag}, SAME)
    was = {p["id"]: i for i, p in enumerate(old["parts"])} if old and old["origin"] == list(origin) else {}
    source = np.full(len(parts), -1, np.int32)
    fresh = []
    for i, p in enumerate(parts):
        j = was.get(p["id"])
        if j is not None:
            q = old["parts"][j]
            if q["verts"] is p["verts"] and q["tris"] is p["tris"] and q["colour"] == p["colour"] and q.get("paint") == p.get("paint") and q["class"] == p["class"] and old["lift"][j] == lift[i]:
                source[i] = j
                continue
        fresh.append(i)
    rows = [[parts[i]["id"], parts[i]["class"], len(parts[i]["verts"]), len(parts[i]["tris"]), *(round(float(c), 5) for c in parts[i]["colour"][:3]), *([parts[i]["paint"]] if len(parts[i].get("paint") or ()) > 1 else [])] for i in fresh]
    base = np.asarray(origin, np.float64)
    verts = [(parts[i]["verts"] - (base - (0.0, 0.0, lift[i]))).astype(np.float32) for i in fresh]
    tris = [parts[i]["tris"].astype(np.uint32) for i in fresh]
    ids = np.asarray([hit["numbers"][p["id"]] for p in parts], np.uint32)
    return _pack({"key": tag, "rows": rows}, 0, len(parts), sum(map(len, verts)), sum(map(len, tris)), [ids, source, *verts, *tris])


def _pack(info: dict, flags: int, n: int = 0, nv: int = 0, nt: int = 0, blocks=()) -> bytes:
    text = json.dumps(info, separators=(",", ":")).encode("utf-8")
    text += b" " * (-len(text) % 4)
    return struct.pack("<8I", CHANGES_MAGIC, 1, flags, n, nv, nt, len(text), 0) + text + b"".join(b.tobytes() for b in blocks)


def numbers(h: dict) -> dict:
    return {eid: i for i, eid in enumerate(sorted(h["elements"]), start=1)}


def has_geometry(h: dict) -> bool:
    return any(M.visible(h, e) for e in h["elements"].values())


def summary(h: dict) -> dict:
    els = []
    for e in sorted(h["elements"].values(), key=lambda x: x["id"]):
        row = {k: e.get(k) for k in ("id", "kind", "name", "storey", "status", "host", "option", "external", "classification", "seq")}
        if e["kind"] == "space":
            row.update(rooms.measure(h, e), number=e.get("number"), **{k: e[k] for k in ("finishes", "department", "occupancy") if e.get(k)})
        if e["kind"] == "wall":
            row["length_m"] = round(walls.length(e) / 1000.0, 3)
            row["thickness"] = e["thickness"]
            row["bulge"] = e.get("bulge") or 0.0
        if e["kind"] == "separator":
            row.update(start=e["start"], end=e["end"])
        for k in ("type", "own", "loose", "zone", "roof", "shape", "phase", "demolished", "workset", "room", "room_type", "slant"):
            if e.get(k):
                row[k] = e[k]
        if e.get("bound"):
            row["ties"] = edges.state(e)
        els.append(row)
    counts: dict = {}
    for e in h["elements"].values():
        counts[e["kind"]] = counts.get(e["kind"], 0) + 1
    return {"storeys": h["storeys"], "grids": h["grids"], "elements": els, "counts": counts, "options": h["options"], "project": h.get("project"), "mappings": sorted((h.get("mappings") or {}).keys()), "visible": h.get("visible", True),
            "object_names": ",".join(sorted(h.get("objects") or {})), "types": types.summary(h), "zones": list((h.get("zones") or {}).values()),
            "phases": phases.summary(h), "worksets": worksets.summary(h), "room_types": roomtypes.summary(h)}


def props(h: dict, eid: str) -> dict:
    e = M.get(h, eid)
    attrs = {"Name": e.get("name"), "Description": e.get("description"), "Tag": e["id"]}
    q = {}
    high = round(M.tall(h, e), 3) if e["kind"] in ("wall", "column", "opening") else None
    if e["kind"] == "wall" and e.get("attach"):
        from app.building import drawings

        box = drawings.shapes_of(h).box(e)
        high = round(box[5] - box[2], 3) if box else high
    if e["kind"] == "space":
        q["FormCAD_Space"] = rooms.measure(h, e)
    elif e["kind"] == "ramp":
        got = ramps.report(h, e)
        q["FormCAD_Ramp"] = {"Slope": got["slope"], "Flights": got["flights"], "Landings": got["landings"], "Length_m": round(got["length"] / 1000.0, 3)}
    elif e["kind"] == "wall":
        q["FormCAD_Wall"] = {"Length_m": round(walls.length(e) / 1000.0, 3), "Thickness_mm": e["thickness"], "Height_mm": high}
    try:
        q.setdefault("FormCAD_Volume", {})["Volume_m3"] = round(G.solid_volume(h, e) / 1e9, 4)
    except Exception:
        pass
    t = (h.get("types") or {}).get(e.get("type") or "")
    if t:
        q["Type"] = {k: v for k, v in t.items() if isinstance(v, (int, float, str, bool)) and k not in ("id", "kind", "guid")}
        if t.get("layers"):
            q["Type"]["layers"] = " | ".join("%s %g" % (l["material"], l["thickness"]) for l in t["layers"])
    params = {k: v for k, v in e.items() if k not in ("psets", "mesh", "id", "name", "kind") and isinstance(v, (int, float, str, bool))}
    if e.get("panels"):
        from app.building import curtainparts

        params["panels"] = curtainparts.spoken(e)
    if high is not None and "height" in params:
        params["height"] = high
    if e.get("expr"):
        from app.building import data

        q["FormCAD_Expressions"] = data.expressions(h, e)
    return {"history": list(e.get("history") or [])[-20:],"id": numbers(h).get(e["id"], 0), "guid": e["id"], "class": G.IFC[e["kind"]] if e["kind"] not in ("object", "freeform") else e.get("ifc_class"), "name": e.get("name") or "", "attributes": attrs,
            "psets": {**e.get("psets", {}), "FormCAD_Parameters": params}, "qtos": q, "type": {"class": G.IFC[e["kind"]] + "Type", "name": t["name"], "id": t["id"]} if t else None, "container": {"class": "IfcBuildingStorey", "name": M.storey(h, e["storey"])["name"]}, "native": True}


def tree(h: dict) -> dict:
    kids = []
    nums = numbers(h)
    for s in sorted(h["storeys"], key=lambda x: x["elevation"]):
        els = [{"id": nums[e["id"]], "guid": e["id"], "class": G.IFC[e["kind"]] if e["kind"] not in ("object", "freeform") else e.get("ifc_class"), "name": e.get("name") or ""}
               for e in sorted(h["elements"].values(), key=lambda x: x["id"]) if e["storey"] == s["id"]]
        kids.append({"id": -1, "guid": s["id"], "class": "IfcBuildingStorey", "name": s["name"], "children": [], "elements": els})
    root = {"id": -1, "guid": "", "class": "IfcProject", "name": (h.get("project") or {}).get("name") or "Building model", "children": [{"id": -1, "guid": "", "class": "IfcBuilding", "name": (h.get("project") or {}).get("building") or "Building", "children": kids, "elements": []}], "elements": []}
    return {"tree": [root], "unplaced": [], "unplaced_count": 0}
