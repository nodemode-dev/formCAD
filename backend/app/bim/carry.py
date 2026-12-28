"""A linked IFC model taken over as the project's own building with what its elements carry: property sets, classification, status, zones, systems and curtain walls."""
import os
import re
import uuid

import numpy as np

from app.bim import faithful, federation, links
from app.building import authoring, curtainparts, solids, spf, zones
from app.building import model as M
from app.services import bim

SCHEMA = re.compile(r"(FILE_SCHEMA\s*\(\s*\(\s*')IFC2X3[^']*'", re.I)
GUIDS = re.compile(r"#(\d+)\s*=\s*(IFC[A-Z0-9]+)\s*\(\s*'([0-3][0-9A-Za-z_$]{21})'", re.I)
TIES = ("IFCRELASSOCIATESCLASSIFICATION", "IFCCLASSIFICATIONREFERENCE", "IFCCLASSIFICATION", "IFCRELASSIGNSTOGROUP", "IFCZONE", "IFCSYSTEM", "IFCDISTRIBUTIONSYSTEM", "IFCDISTRIBUTIONCIRCUIT", "IFCBUILDINGSYSTEM",
        "IFCRELAGGREGATES", "IFCRELDEFINESBYTYPE", "IFCRELSERVICESBUILDINGS")
STATUS = {"NEW": "new", "EXISTING": "existing", "DEMOLISH": "demolish", "TEMPORARY": "temporary"}
NOT_BUILT = ("IfcSpace", "IfcSite", "IfcOpeningElement", "IfcOpeningStandardCase", "IfcVoidingFeature", "IfcVirtualElement", "IfcGrid", "IfcAnnotation", "IfcBuilding", "IfcBuildingStorey", "IfcProject", "IfcSpatialZone")
OWN_CURTAIN = "FormCAD_Curtain"
BATCH = 200


def text(h: dict, doc_id: str, rec: dict) -> str:
    """The model as it stands, with its unsaved edits."""
    path = rec["path"]
    if not rec["journal"] and path.lower().endswith(".ifc"):
        with open(path, encoding="utf-8", errors="surrogateescape") as fh:
            return fh.read()
    copy = bim.call("moved", {"model": federation.live(doc_id, rec)["handle"], "matrix": np.eye(4).tolist()}, timeout=600.0)["model"]
    work = str(bim.scratch() / ("copy-%s.ifc" % uuid.uuid4().hex[:12]))
    try:
        bim.call("save", {"model": copy, "path": work}, timeout=600.0)
        with open(work, encoding="utf-8", errors="surrogateescape") as fh:
            return fh.read()
    finally:
        bim.call("close", {"model": copy})
        if os.path.exists(work):
            os.remove(work)


def raw(h: dict, doc_id: str, rec: dict) -> dict:
    """Walls, floors and the rest as plain values. A worker that does not read them from IFC2X3 is given the model under the IFC4 name."""
    try:
        return bim.call("native", {"model": links.handle(h, doc_id, rec)}, timeout=600.0)
    except bim.BimError as err:
        if str(err) != bim.OLD_NATIVE:
            raise
    given = re.sub(r"=\s*IFCFLOWTERMINAL\s*\(", "=IFCSANITARYTERMINAL(", SCHEMA.sub(r"\1IFC4'", text(h, doc_id, rec), count=1), flags=re.I)
    work = str(bim.scratch() / ("newer-%s.ifc" % uuid.uuid4().hex[:12]))
    opened = []
    try:
        with open(work, "w", encoding="utf-8", errors="surrogateescape", newline="\n") as fh:
            fh.write(given)
        opened.append(bim.call("open", {"path": work}, timeout=600.0)["model"])
        m = links.matrix(links.position(h, doc_id, rec))
        if not links.still(m):
            opened.append(bim.call("moved", {"model": opened[0], "matrix": m.tolist()}, timeout=600.0)["model"])
        return bim.call("native", {"model": opened[-1]}, timeout=600.0)
    finally:
        for handle in opened:
            bim.call("close", {"model": handle})
        if os.path.exists(work):
            os.remove(work)


def _ids(value: str) -> list:
    return [int(r) for r in spf.REF.findall(value)]


def ties(source: str) -> dict:
    """What a file ties its elements to: classification and systems by element, the zones, and the parts of each whole, all by GlobalId."""
    guid = {int(m.group(1)): m.group(3) for m in GUIDS.finditer(source)}
    rows = spf.scan(source, TIES)
    by = lambda kind: [v for k, v in rows.values() if k == kind]
    typed: dict = {}
    for a in by("IFCRELDEFINESBYTYPE"):
        typed.setdefault(_ids(a[5])[0], []).extend(_ids(a[4]))
    classed: dict = {}
    for own in (False, True):
        for a in by("IFCRELASSOCIATESCLASSIFICATION"):
            kind, ref = rows.get((_ids(a[5]) or [0])[0], ("", []))
            if kind != "IFCCLASSIFICATIONREFERENCE":
                continue
            top, code = (_ids(ref[3]) or [0])[0], spf.plain(ref[1])
            for _ in range(12):
                k, v = rows.get(top, ("", []))
                if k != "IFCCLASSIFICATIONREFERENCE":
                    break
                top = (_ids(v[3]) or [0])[0]
            k, v = rows.get(top, ("", []))
            got = {"system": (spf.plain(v[3]) if k == "IFCCLASSIFICATION" else "")[:60] or "Classification", "code": code[:40], "title": spf.plain(ref[2])[:120]}
            for i in _ids(a[4]) if code else ():
                for e in [i] if own else typed.get(i, []):
                    if e in guid:
                        classed[guid[e]] = got
    groups, systems = [], {}
    for a in by("IFCRELASSIGNSTOGROUP"):
        kind, g = rows.get(_ids(a[6])[0], ("", []))
        if kind == "IFCZONE":
            groups.append({"name": spf.plain(g[2]) or "Zone", "kind": spf.plain(g[4]), "spaces": [guid[i] for i in _ids(a[4]) if i in guid]})
        elif kind:
            for i in _ids(a[4]):
                if i in guid and spf.plain(g[2]) not in systems.setdefault(guid[i], []):
                    systems[guid[i]].append(spf.plain(g[2]))
    kids: dict = {}
    for a in by("IFCRELAGGREGATES"):
        whole = guid.get(_ids(a[4])[0])
        kids.setdefault(whole, []).extend(guid[i] for i in _ids(a[5]) if i in guid)
    return {"classes": classed, "zones": groups, "systems": {g: [n for n in names if n] for g, names in systems.items()}, "parts": kids,
            "curtains": [m.group(3) for m in GUIDS.finditer(source) if m.group(2).upper() == "IFCCURTAINWALL"]}


def _props(handle: str, guids: list) -> dict:
    out = {}
    for i in range(0, len(guids), BATCH):
        for p in bim.call("props", {"model": handle, "ids": guids[i:i + BATCH]}, timeout=600.0)["elements"]:
            out[p["guid"]] = p
    return out


def _curtain(p: dict, m: np.ndarray) -> dict | None:
    v = (p.get("psets") or {}).get(OWN_CURTAIN) or {}
    try:
        x0, y0, x1, y1 = (float(c) for c in str(v["Axis"]).split())
        ends = [m @ np.array([x, y, 0.0, 1.0]) for x, y in ((x0, y0), (x1, y1))]
        return {"kind": "curtain", "start": [round(float(c), 3) for c in ends[0][:2]], "end": [round(float(c), 3) for c in ends[1][:2]], "height": float(v["Height"]), "rows": int(v["Rows"]), "cols": int(v["Columns"]),
                "mullion": float(v["Mullion"]), **({"panels": curtainparts.heard(v["Panels"])} if v.get("Panels") else {}), "offset": float(v.get("Offset") or 0.0), "name": p.get("name") or "", "guid": p["guid"], "storey_guid": (p.get("container") or {}).get("guid") or ""}
    except (KeyError, TypeError, ValueError):
        return None


def native(h: dict, doc_id: str, rec: dict, others: bool = True) -> dict:
    got = raw(h, doc_id, rec)
    tied = ties(text(h, doc_id, rec))
    handle = federation.live(doc_id, rec)["handle"]
    m = links.matrix(links.position(h, doc_id, rec))
    parts: set = set()
    walls = _props(handle, tied["curtains"])
    for g in tied["curtains"]:
        made = _curtain(walls[g], m)
        if made:
            got["elements"].append(made)
            parts |= {g, *tied["parts"].get(g, ())}
    arrays = links.moved_arrays(h, doc_id, rec, federation.load_npz(federation.geometry(doc_id, rec)["mesh"]))[0]
    bodies = faithful.bodies(arrays)
    changed = faithful.settle(got, bodies)
    got["volumes"] = {r["guid"]: faithful.volume(bodies[r["guid"]]) for r in got["elements"] if r["kind"] == "wall" and r.get("guid") in bodies}
    rest = {r["guid"]: r for r in (*(got.get("rest") or []), *changed) if r["guid"] not in parts}
    known = {*rest, *parts, *(r["guid"] for r in got["elements"] if r.get("guid"))}
    lost = {str(g): str(c) for g, c in zip(arrays["guids"].tolist(), arrays["classes"].tolist()) if g not in known and c not in NOT_BUILT}
    for g, p in _props(handle, list(lost)).items():
        rest[g] = {"guid": g, "class": lost[g], "name": p.get("name") or "", "storey_guid": (p.get("container") or {}).get("guid") or "", "material": p.get("material") or ""}
    got["skipped"] = {}
    for r in rest.values():
        got["skipped"][r["class"]] = got["skipped"].get(r["class"], 0) + 1
    got["bodies"] = [{"name": r["name"] or r["class"][3:], "reason": r["reason"]} for r in changed if r["reason"]]
    if rest and others:
        got["meshes"] = federation.meshes(arrays, rest)
    took = [r["guid"] for r in (*got["elements"], *(got.get("meshes") or [])) if r.get("guid") and r.get("kind") != "opening"]
    found = _props(handle, took)
    kinds = _props(handle, sorted({p["type"]["guid"] for p in found.values() if p.get("type") and p["type"].get("guid")}))
    got["carried"] = {g: _carried(p, kinds.get((p.get("type") or {}).get("guid") or ""), tied) for g, p in found.items()}
    got["zones"] = tied["zones"]
    return got


def _carried(p: dict, kind: dict | None, tied: dict) -> dict:
    """The sets an element has of its own; what its type says is left to the type."""
    out, given = {"psets": {}}, (kind or {}).get("psets") or {}
    for name, values in (p.get("psets") or {}).items():
        if name == "FormCAD_Phase" and values.get("Status") in STATUS.values():
            out["status"] = values["Status"]
        if name.startswith("FormCAD_"):
            continue
        mine = {k: v for k, v in values.items() if v is not None and (given.get(name) or {}).get(k) != v}
        if name.endswith("Common"):
            said = mine.pop("Status", "")
            state = STATUS.get(str(said[0] if isinstance(said, list) and said else said).upper())
            if state:
                out["status"] = state
        if mine:
            out["psets"][name] = mine
    g = p["guid"]
    if g in tied["classes"]:
        out["classification"] = tied["classes"][g]
    if tied["systems"].get(g):
        out["psets"]["Systems"] = {"Name": ", ".join(tied["systems"][g])}
    return out


def adopt(h: dict, data: dict) -> dict:
    out = authoring.adopt(h, data)
    carried = data.get("carried") or {}
    mine = {}
    for eid in out["added"]:
        e = h["elements"][eid]
        g = ((e.get("psets") or {}).get("Identity") or {}).get("IfcGlobalId") or ""
        mine[g] = eid
        got = carried.get(g)
        if not got:
            continue
        sets = {k: dict(v) for k, v in got["psets"].items()}
        for name, values in list(sets.items()):
            if e["kind"] == "wall" and name.endswith("Common"):
                e["external"] = bool(values.pop("IsExternal", e.get("external", False)))
                if not values:
                    del sets[name]
        e["psets"] = {**sets, **(e.get("psets") or {})}
        if got.get("classification"):
            e["classification"] = got["classification"]
        if got.get("status"):
            e["status"] = got["status"]
    made = 0
    for z in data.get("zones") or []:
        here = [mine[s] for s in z["spaces"] if s in mine and h["elements"][mine[s]]["kind"] == "space"]
        if not here:
            continue
        name, n = z["name"][:76], 2
        while any(x["name"].lower() == name.lower() for x in h["zones"].values()):
            name, n = "%s %d" % (z["name"][:76], n), n + 1
        kind = z["kind"].lower()
        zones.add(h, {"name": name, "kind": kind if kind in zones.KINDS else "other", "spaces": here})
        made += 1
    kept = data.get("bodies") or []
    note = ""
    if kept:
        note = "%d elements stay as fixed bodies, because FormCAD's own would have another shape: %s." % (len(kept), "; ".join("%s (%s)" % (r["name"], r["reason"]) for r in kept[:5]) + (" and %d more" % (len(kept) - 5) if len(kept) > 5 else ""))
    sh, other = solids.Shapes(h), []
    for g, was in (data.get("volumes") or {}).items():
        now = sh.volume(h["elements"][mine[g]]) if g in mine else was
        if abs(now - was) > 0.005 * max(now, was, 1.0):
            other.append({"id": mine[g], "name": h["elements"][mine[g]].get("name") or mine[g], "was_m3": round(was / 1e9, 3), "now_m3": round(now / 1e9, 3)})
    other.sort(key=lambda r: -abs(r["now_m3"] - r["was_m3"]))
    if other:
        said = "%d walls have another volume than in the file, because FormCAD joins them to the walls they meet: %s." % (len(other), "; ".join("%s (%.3f to %.3f m3)" % (r["name"], r["was_m3"], r["now_m3"]) for r in other[:5]) + (" and %d more" % (len(other) - 5) if len(other) > 5 else ""))
        note = " ".join(x for x in (note, said) if x)
    return {**out, "bodies": kept, "note": note, "other_volume": other, "zones": made, "classified": sum(1 for g in mine if (carried.get(g) or {}).get("classification"))}
