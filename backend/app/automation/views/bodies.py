import numpy as np

from app.automation import honest, ops
from app.automation.ops import OpError
from app.bodies import materials
from app.solid import scene, work
from app.solid.work import SolidError

MAX_MASS = 200


def _row(d, e) -> dict:
    out = {"handle": e.handle, "kind": e.kind, "name": getattr(e, "name", ""), "layer": e.layer, "visible": bool(d.visible(e))}
    if e.kind == "solidbody":
        s = e.summary or {}
        bb = s.get("bbox")
        scale = work.mm(d)
        out.update({
            "valid": s.get("valid"), "closed": s.get("closed"),
            "counts": {k: s.get(k) for k in ("solids", "shells", "faces", "edges", "vertices")},
            "bbox": [[bb[0] / scale + e.offset[0], bb[1] / scale + e.offset[1], bb[2] / scale + e.offset[2]], [bb[3] / scale + e.offset[0], bb[4] / scale + e.offset[1], bb[5] / scale + e.offset[2]]] if bb and len(bb) == 6 else None,
            "offset": list(e.offset), "material": e.material or None, "source": (e.source or {}).get("op", ""), "version": e.version,
        })
    return out


def listing(doc, handles=None, mass: bool = False, density: float | None = None) -> dict:
    wanted = {int(h) for h in handles} if handles else None
    with doc.lock:
        d = doc.drawing
        ents = [e for e in d.ordered_entities() if e.kind in scene.BODY_KINDS and (wanted is None or e.handle in wanted)]
        rows = [_row(d, e) for e in ents]
        unit = work.mm(d)
    if wanted is not None and len(rows) != len(wanted):
        missing = sorted(wanted - {r["handle"] for r in rows})
        raise OpError("No body has handle %s." % ", ".join(str(h) for h in missing))
    out = {"rev": doc.rev, "units": honest.units(doc)["units"], "mm_per_unit": unit, "count": len(rows), "bodies": rows}
    notes = ops.import_notes(doc)
    if notes:
        out["import_notes"] = notes
    if mass:
        solids = [e for e in ents if e.kind == "solidbody"]
        if len(solids) > MAX_MASS:
            raise OpError("Mass properties are limited to %d bodies per call; pass handles." % MAX_MASS)
        by = {r["handle"]: r for r in rows}
        for e in solids:
            try:
                mp = work.mass_properties(d, e, float(density) if density else 1.0)
            except SolidError as err:
                by[e.handle]["mass_error"] = str(err)
                continue
            row = {k: mp.get(k) for k in ("volume", "area", "mass", "centroid", "inertia", "principal") if k in mp}
            if not density:
                own = materials.density_of(d, e)
                if own and row.get("volume") is not None:
                    row.update(mass=row["volume"] * unit**3 * 1e-9 * own, mass_unit="kg", density_kg_m3=own)
                else:
                    row.pop("mass", None)
                    row["mass_note"] = "No mass: the body has no material. Assign one with MATERIAL or give a density."
            by[e.handle]["mass"] = row
        if density:
            out["density"] = float(density)
        out["mass_units"] = "Volume and area are in cubic and square %s. Inertia is about the centre of mass per unit density. %s" % (out["units"], "Mass is volume times the density given." if density else "Mass is in kilograms, from each body's material.")
    return out


def interference(doc, handles=None, clearance=None) -> dict:
    if doc.kind == "assembly":
        from app.mates import interf

        with doc.lock:
            return interf.check(doc, clearance)
    with doc.lock:
        d = doc.drawing
        wanted = {int(h) for h in handles} if handles else None
        bodies = [e for e in d.ordered_entities() if e.kind == "solidbody" and d.visible(e) and (wanted is None or e.handle in wanted)]
        if len(bodies) < 2:
            raise OpError("Interference needs at least two visible solid bodies.")
        from app.mates.interf import MAX_ITEMS, matrix12

        if len(bodies) > MAX_ITEMS:
            raise OpError("More than %d bodies cannot be checked together; pass handles." % MAX_ITEMS)
        mmu = work.mm(d)
        from app.solid import surfwork

        tol = surfwork.model_tolerance(d)["tol"]
        items, names = [], {}
        for e in bodies:
            key = str(e.handle)
            try:
                items.append({"key": key, "id": work.worker_id(d, e), "matrix": matrix12(np.eye(4), mmu)})
            except SolidError as err:
                raise OpError(str(err))
            names[key] = e.name or "body %d" % e.handle
    params = {"items": items, "fuzzy": tol, "min_volume": 1e-3, "skip": []}
    if clearance:
        params["clearance"] = float(clearance) * mmu
    try:
        res = work.kcall("asm_interference", params, work.LONG)
    except SolidError as err:
        raise OpError(str(err))
    out = {"bodies": len(items), "interferences": [], "clearances": [], "errors": res.get("errors", [])}
    for r in res["interferences"]:
        out["interferences"].append({"a": int(r["a"]), "b": int(r["b"]), "name_a": names[r["a"]], "name_b": names[r["b"]], "volume": r["volume"] / mmu**3, "centre": [v / mmu for v in r["centre"]]})
    for r in res["clearances"]:
        out["clearances"].append({"a": int(r["a"]), "b": int(r["b"]), "name_a": names[r["a"]], "name_b": names[r["b"]], "distance": r["distance"] / mmu, "contact": r["contact"], "point_a": [v / mmu for v in r["point_a"]], "point_b": [v / mmu for v in r["point_b"]]})
    out["count"] = len(out["interferences"])
    return out


def tools() -> list:
    from app.automation.mcp import DOC, _ann, _obj, _result

    def t_bodies(a):
        return _result(listing(ops.document(str(a.get("document") or "")), a.get("handles"), bool(a.get("mass")), a.get("density")))

    def t_interference(a):
        return _result(interference(ops.document(str(a.get("document") or "")), a.get("handles"), a.get("clearance")))

    handles = {"type": "array", "items": {"type": "integer"}, "description": "Only these bodies; all when left out."}
    bodies_desc = (
        "List the 3D bodies as data: handle, name, layer, visible, and for solids whether the shape is valid and closed, its faces and edges counted, "
        "bounding box, material and the operation that made it. mass true adds volume, area, mass in kilograms, centroid and inertia (needs the kernel). "
        "Use it to check an import or a modelling step."
    )
    interf_desc = (
        "Check where solid bodies overlap: pairs that interfere with the overlap volume and its centre, and with clearance set, pairs "
        "closer than it with the distance and nearest points. In an assembly it checks the components; elsewhere every visible solid "
        "body, or the ones in handles. Needs the kernel. Example: {clearance:0.5}."
    )
    return [
        ("formcad_bodies", bodies_desc, _obj({"handles": handles, "mass": {"type": "boolean", "description": "true: volume, area, mass and centroid too."}, "density": {"type": "number", "exclusiveMinimum": 0, "description": "Mass is volume times this number; the body's own material when left out."}, "document": DOC}), _ann("Read the 3D bodies", readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False), t_bodies),
        ("formcad_interference", interf_desc, _obj({"handles": handles, "clearance": {"type": "number", "minimum": 0}, "document": DOC}), _ann("Check bodies for interference", readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False), t_interference),
    ]
