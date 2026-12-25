import os

import ifcopenshell
import ifcopenshell.geom

from bim_overlap import Shape, find

MAX_CLASHES = 5000
SKIP = ("IfcOpeningElement", "IfcSpace", "IfcSite", "IfcBuilding", "IfcBuildingStorey", "IfcProject", "IfcAnnotation", "IfcGrid", "IfcVirtualElement")


def _elements(f, classes: list) -> list:
    out = []
    for e in f.by_type("IfcElement"):
        if e.is_a() in SKIP or not getattr(e, "Representation", None):
            continue
        if classes and not any(e.is_a(c) for c in classes):
            continue
        out.append(e)
    return out


def clash(models: list, params: dict) -> dict:
    if len(models) < 1 or len(models) > 2:
        raise ValueError("A clash run takes one model against itself or two models.")
    mode = str(params.get("mode") or "intersection")
    if mode not in ("intersection", "clearance", "collision"):
        raise ValueError("A clash mode is intersection, clearance or collision.")
    tol = float(params.get("tolerance", 0.002))
    gap = float(params.get("clearance", 0.05))
    a_cls = [str(c) for c in params.get("a_classes") or []]
    b_cls = [str(c) for c in params.get("b_classes") or []]
    s = ifcopenshell.geom.settings()
    s.set("use-world-coords", True)
    fa, fb = models[0]["file"], models[-1]["file"]
    ea, eb = _elements(fa, a_cls), _elements(fb, b_cls)
    if not ea or not eb:
        return {"clashes": [], "a": len(ea), "b": len(eb)}
    tree = ifcopenshell.geom.tree(backend="opencascade.trianglebvh")
    shapes: list = []
    for m in models:
        it = ifcopenshell.geom.iterator(s, m["file"], max(1, min(os.cpu_count() or 1, 8)), include=_elements(m["file"], []) or None)
        got: dict = {}
        shapes.append(got)
        if it.initialize():
            while True:
                x = it.get()
                tree.add_element(x)
                if len(x.geometry.faces):
                    got[x.guid] = Shape(x.guid, x.geometry.verts, x.geometry.faces)
                if not it.next():
                    break
    if mode == "intersection":
        raw = tree.clash_intersection_many(ea, eb, tolerance=tol, check_all=True)
    elif mode == "clearance":
        raw = tree.clash_clearance_many(ea, eb, clearance=gap, check_all=False)
    else:
        raw = tree.clash_collision_many(ea, eb, allow_touching=False)
    out, seen = [], set()
    same = len(models) == 1
    for c in raw:
        a, b = c.a, c.b
        ga, gb = a.get_argument(0), b.get_argument(0)
        if ga == gb:
            continue
        key = tuple(sorted((ga, gb))) if same else (ga, gb)
        if key in seen or (gb, ga) in seen:
            continue
        seen.add(key)
        p1, p2 = list(c.p1), list(c.p2)
        out.append({"a": ga, "b": gb, "a_class": a.is_a(), "b_class": b.is_a(), "a_name": a.get_argument(2) or "", "b_name": b.get_argument(2) or "",
                    "point": [(p1[i] + p2[i]) * 500.0 for i in range(3)], "distance": float(c.distance) * 1000.0, "type": str(ifcopenshell.geom.tree.get_clash_type(c.clash_type))})
        if len(out) >= MAX_CLASHES:
            break
    named = {e.GlobalId: e for e in (*ea, *eb)}
    joined = _joined(models)
    least = tol if mode == "intersection" else 1e-4
    known = lambda g, h: (g, h) in seen or (h, g) in seen or frozenset((g, h)) in joined
    sides = [[got[e.GlobalId] for e in rows if e.GlobalId in got] for rows, got in ((ea, shapes[0]), (eb, shapes[-1]))]
    for ga, gb, deep, at in find(*sides, max(least, 1e-4), known, MAX_CLASHES - len(out)):
        a, b = named[ga], named[gb]
        out.append({"a": ga, "b": gb, "a_class": a.is_a(), "b_class": b.is_a(), "a_name": a.Name or "", "b_name": b.Name or "",
                    "point": [float(v) * 1000.0 for v in at], "distance": 0.0 if mode == "clearance" else deep * 1000.0, "type": {"intersection": "protrusion"}.get(mode, mode)})
    return {"clashes": out, "a": len(ea), "b": len(eb)}


def _joined(models: list) -> set:
    return {frozenset((r.RelatingElement.GlobalId, r.RelatedElement.GlobalId)) for m in models for r in m["file"].by_type("IfcRelConnectsPathElements") if r.RelatingElement and r.RelatedElement}


def diff(old_path: str, new_path: str) -> dict:
    import ifcdiff

    old, new = ifcopenshell.open(old_path), ifcopenshell.open(new_path)
    d = ifcdiff.IfcDiff(old, new, relationships=["attributes", "property", "container", "type", "geometry"])
    d.diff()
    changed = {}
    for guid, what in (d.change_register or {}).items():
        changed[guid] = sorted(k for k in (what or {}).keys())
    return {"added": sorted(d.added_elements), "deleted": sorted(d.deleted_elements), "changed": changed}


def checks(m: dict) -> dict:
    import ifcopenshell.util.element as ue
    import ifcopenshell.util.placement as up
    import ifcopenshell.util.unit as uu

    f = m["file"]
    k = uu.calculate_unit_scale(f) * 1000.0
    out = []
    seen: dict = {}
    for e in f.by_type("IfcRoot"):
        seen.setdefault(e.GlobalId, []).append(e)
    for g, es in seen.items():
        if len(es) > 1:
            out.append({"check": "duplicate GlobalId", "guid": g, "class": es[0].is_a(), "detail": "%d entities share it" % len(es)})
    storeys = sorted(((float(s.Elevation or 0.0) * k, s) for s in f.by_type("IfcBuildingStorey")), key=lambda x: x[0])
    places: dict = {}
    for el in f.by_type("IfcElement"):
        if el.is_a() in SKIP:
            continue
        if not (el.Name or "").strip():
            out.append({"check": "missing name", "guid": el.GlobalId, "class": el.is_a(), "detail": ""})
        cont = ue.get_container(el)
        if cont is None and ue.get_aggregate(el) is None and not getattr(el, "VoidsElements", None) and not getattr(el, "FillsVoids", None):
            out.append({"check": "not on a storey", "guid": el.GlobalId, "class": el.is_a(), "detail": ""})
        z = None
        if el.ObjectPlacement is not None:
            mat = up.get_local_placement(el.ObjectPlacement)
            z = float(mat[2][3]) * k
            key = (el.is_a(), el.Name or "", tuple(round(float(v), 3) for v in mat[0:3, 3]), el.Representation.id() if el.Representation else 0)
            if key in places:
                out.append({"check": "duplicate", "guid": el.GlobalId, "class": el.is_a(), "detail": "same class, name and place as %s" % places[key]})
            else:
                places[key] = el.GlobalId
        if z is not None and cont is not None and cont.is_a("IfcBuildingStorey") and storeys:
            elev = float(cont.Elevation or 0.0) * k
            above = [s for s, _ in storeys if s > elev + 1.0]
            top = above[0] if above else None
            if z < elev - 50.0 or (top is not None and z >= top - 1.0):
                out.append({"check": "off its storey", "guid": el.GlobalId, "class": el.is_a(), "detail": "placed at %.0f mm, storey %s at %.0f mm" % (z, cont.Name or "", elev)})
        if len(out) >= MAX_CLASHES:
            break
    counts: dict = {}
    for r in out:
        counts[r["check"]] = counts.get(r["check"], 0) + 1
    return {"issues": out, "counts": counts}
