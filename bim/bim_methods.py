import itertools
import os

import numpy as np

import ifcopenshell
import ifcopenshell.api.aggregate
import ifcopenshell.api.context
import ifcopenshell.api.geometry
import ifcopenshell.api.georeference
import ifcopenshell.api.project
import ifcopenshell.api.pset
import ifcopenshell.api.root
import ifcopenshell.api.spatial
import ifcopenshell.api.unit
import ifcopenshell.geom
import ifcopenshell.util.unit
import ifcopenshell.util.element as ue
import ifcopenshell.util.placement as up

import bim_build
import bim_coord
import bim_direct
import bim_exchange
import bim_native
import bim_site

MODELS: dict = {}
NEXT = itertools.count(1)
MAX_ELEMENTS = 400000
SCHEMAS = {"IFC2X3": "IFC2X3", "IFC4": "IFC4", "IFC4X3": "IFC4X3_ADD2", "IFC4X3_ADD2": "IFC4X3_ADD2"}
SIMPLE = (str, int, float, bool)
PLAIN = [0.78, 0.78, 0.8, 1.0]


def model(params: dict) -> dict:
    mid = str(params.get("model") or "")
    if mid not in MODELS:
        raise ValueError("No open model %s." % mid)
    return MODELS[mid]


def entity(m: dict, ident) -> object:
    try:
        if isinstance(ident, str) and len(ident) == 22 and not ident.isdigit():
            return m["file"].by_guid(ident)
        return m["file"].by_id(int(ident))
    except (RuntimeError, TypeError, ValueError):
        raise ValueError("The model has no element %s." % ident)


def brief(e) -> dict:
    return {"id": e.id(), "guid": getattr(e, "GlobalId", None), "class": e.is_a(), "name": getattr(e, "Name", None) or ""}


def summary(mid: str) -> dict:
    m = MODELS[mid]
    f = m["file"]
    products = f.by_type("IfcProduct")
    counts: dict = {}
    for p in products:
        counts[p.is_a()] = counts.get(p.is_a(), 0) + 1
    project = (f.by_type("IfcProject") or [None])[0]
    return {"model": mid, "path": m["path"], "schema": f.schema, "project": brief(project) if project else None, "products": len(products), "counts": dict(sorted(counts.items())), "dirty": m["dirty"], "storeys": [brief(s) for s in f.by_type("IfcBuildingStorey")]}


def open_model(params: dict) -> dict:
    path = params.get("path")
    if not isinstance(path, str) or not os.path.isfile(path):
        raise ValueError("The IFC file was not found.")
    if not path.lower().endswith((".ifc", ".ifczip", ".ifcxml")):
        raise ValueError("FormCAD opens .ifc, .ifczip and .ifcxml files.")
    f = ifcopenshell.open(path)
    _owner(f)
    if len(f.by_type("IfcProduct")) > MAX_ELEMENTS:
        raise ValueError("The model has more than %d products, more than FormCAD opens at once." % MAX_ELEMENTS)
    mid = "m%d" % next(NEXT)
    MODELS[mid] = {"file": f, "path": path, "dirty": False}
    return summary(mid)


def _owner(f) -> None:
    """IFC2X3 requires an owner history on every rooted entity: one person and organisation for FormCAD's user and
    FormCAD as the application, which the owner settings then hand to every new entity in that file."""
    import ifcopenshell.api.owner
    import ifcopenshell.api.owner.settings as os_

    if f.schema != "IFC2X3":
        return
    if not f.by_type("IfcPersonAndOrganization"):
        person = ifcopenshell.api.owner.add_person(f, identification="formcad", family_name="FormCAD user")
        org = ifcopenshell.api.owner.add_organisation(f, identification="formcad", name="FormCAD user")
        ifcopenshell.api.owner.add_person_and_organisation(f, person=person, organisation=org)
        ifcopenshell.api.owner.add_application(f, application_developer=org, version="1", application_full_name="FormCAD", application_identifier="FormCAD")
    os_.get_user = lambda file: (file.by_type("IfcPersonAndOrganization") or [None])[0]
    os_.get_application = lambda file: (file.by_type("IfcApplication") or [None])[0]


def create(params: dict) -> dict:
    schema = SCHEMAS.get(str(params.get("schema") or "IFC4").upper())
    if schema is None:
        raise ValueError("The schema is IFC2X3, IFC4 or IFC4X3.")
    f = ifcopenshell.api.project.create_file(version=schema)
    _owner(f)
    project = ifcopenshell.api.root.create_entity(f, ifc_class="IfcProject", name=str(params.get("name") or "FormCAD project"))
    length = ifcopenshell.api.unit.add_si_unit(f, unit_type="LENGTHUNIT", prefix="MILLI")
    area = ifcopenshell.api.unit.add_si_unit(f, unit_type="AREAUNIT")
    volume = ifcopenshell.api.unit.add_si_unit(f, unit_type="VOLUMEUNIT")
    ifcopenshell.api.unit.assign_unit(f, units=[length, area, volume])
    ctx = ifcopenshell.api.context.add_context(f, context_type="Model")
    ifcopenshell.api.context.add_context(f, context_type="Model", context_identifier="Body", target_view="MODEL_VIEW", parent=ctx)
    site = ifcopenshell.api.root.create_entity(f, ifc_class="IfcSite", name=str(params.get("site") or "Site"))
    building = ifcopenshell.api.root.create_entity(f, ifc_class="IfcBuilding", name=str(params.get("building") or "Building"))
    storey = ifcopenshell.api.root.create_entity(f, ifc_class="IfcBuildingStorey", name=str(params.get("storey") or "Level 0"))
    ifcopenshell.api.aggregate.assign_object(f, relating_object=project, products=[site])
    ifcopenshell.api.aggregate.assign_object(f, relating_object=site, products=[building])
    ifcopenshell.api.aggregate.assign_object(f, relating_object=building, products=[storey])
    for e in (site, building, storey):
        ifcopenshell.api.geometry.edit_object_placement(f, product=e)
    mid = "m%d" % next(NEXT)
    MODELS[mid] = {"file": f, "path": "", "dirty": True}
    return summary(mid)


def close(params: dict) -> dict:
    MODELS.pop(str(params.get("model") or ""), None)
    return {"ok": True}


def _children(e) -> list:
    out = []
    for rel in getattr(e, "IsDecomposedBy", None) or ():
        out.extend(rel.RelatedObjects)
    return out


def _contained(e) -> list:
    out = []
    for rel in getattr(e, "ContainsElements", None) or ():
        out.extend(rel.RelatedElements)
    return out


def tree(params: dict) -> dict:
    m = model(params)
    f = m["file"]
    seen = set()

    def node(e, depth=0):
        seen.add(e.id())
        row = brief(e)
        row["children"] = [node(c, depth + 1) for c in _children(e) if depth < 64 and c.id() not in seen]
        row["elements"] = [brief(c) for c in _contained(e)]
        for c in row["elements"]:
            seen.add(c["id"])
        return row

    roots = [node(p) for p in f.by_type("IfcProject")]
    loose = [brief(p) for p in f.by_type("IfcElement") if p.id() not in seen]
    return {"model": params.get("model"), "tree": roots, "unplaced": loose[:5000], "unplaced_count": len(loose)}


def _plain(value):
    if isinstance(value, SIMPLE) or value is None:
        return value
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value][:64]
    if isinstance(value, ifcopenshell.entity_instance):
        return {"ref": value.id(), "class": value.is_a()}
    return str(value)


def props(params: dict) -> dict:
    m = model(params)
    out = []
    for ident in (params.get("ids") or [])[:200]:
        e = entity(m, ident)
        info = {k: _plain(v) for k, v in e.get_info(recursive=False).items() if k not in ("id", "type") and (isinstance(v, SIMPLE) or v is None)}
        t = ue.get_type(e)
        c = ue.get_container(e)
        out.append({**brief(e), "attributes": info, "psets": {k: {p: _plain(v) for p, v in d.items() if p != "id"} for k, d in ue.get_psets(e, psets_only=True).items()},
                    "qtos": {k: {p: _plain(v) for p, v in d.items() if p != "id"} for k, d in ue.get_psets(e, qtos_only=True).items()},
                    "type": brief(t) if t else None, "material": bim_native.material_words(e), "container": brief(c) if c else None})
    return {"model": params.get("model"), "elements": out}


def set_props(params: dict) -> dict:
    m = model(params)
    f = m["file"]
    e = entity(m, params.get("id"))
    name = str(params.get("pset") or "")
    values = params.get("values") or {}
    if not name or not isinstance(values, dict):
        raise ValueError("Give a property set name and a values object.")
    if name.startswith("Qto_"):
        raise ValueError("Quantity sets are computed; edit the element instead.")
    found = ue.get_pset(e, name)
    pset = f.by_id(found["id"]) if found else ifcopenshell.api.pset.add_pset(f, product=e, name=name)
    ifcopenshell.api.pset.edit_pset(f, pset=pset, properties={str(k): v for k, v in values.items()})
    m["dirty"] = True
    return {"model": params.get("model"), "id": e.id(), "pset": name, "values": {k: _plain(v) for k, v in (ue.get_pset(e, name) or {}).items() if k != "id"}}


def set_attr(params: dict) -> dict:
    m = model(params)
    e = entity(m, params.get("id"))
    name = str(params.get("name") or "")
    if name not in ("Name", "Description", "ObjectType", "Tag", "LongName"):
        raise ValueError("Only Name, Description, ObjectType, Tag and LongName are edited here.")
    if not hasattr(e, name):
        raise ValueError("A %s has no %s." % (e.is_a(), name))
    value = params.get("value")
    setattr(e, name, None if value in (None, "") else str(value))
    m["dirty"] = True
    return brief(e) | {"attribute": name, "value": getattr(e, name)}


def delete(params: dict) -> dict:
    m = model(params)
    gone = []
    for ident in (params.get("ids") or [])[:5000]:
        e = entity(m, ident)
        if not e.is_a("IfcProduct") or e.is_a("IfcProject"):
            raise ValueError("Only products are deleted here; %s is a %s." % (ident, e.is_a()))
        gone.append(brief(e))
        ifcopenshell.api.root.remove_product(m["file"], product=e)
    m["dirty"] = True
    return {"model": params.get("model"), "deleted": gone}


def copy(params: dict) -> dict:
    m = model(params)
    made = []
    for ident in (params.get("ids") or [])[:5000]:
        e = entity(m, ident)
        if not e.is_a("IfcElement"):
            raise ValueError("Only building elements are copied here; %s is a %s." % (ident, e.is_a()))
        made.append(brief(ifcopenshell.api.root.copy_class(m["file"], product=e)))
    m["dirty"] = True
    return {"model": params.get("model"), "copies": made}


def save(params: dict) -> dict:
    m = model(params)
    path = str(params.get("path") or m["path"] or "")
    if not path:
        raise ValueError("Give a path to save the model to.")
    if not path.lower().endswith((".ifc", ".ifczip")):
        raise ValueError("FormCAD saves .ifc and .ifczip files.")
    stem, ext = os.path.splitext(path)
    tmp = stem + ".part" + ext
    if ext.lower() == ".ifczip":
        m["file"].write(tmp, format=".ifc", zipped=True)
    else:
        m["file"].write(tmp, format=".ifc")
    os.replace(tmp, path)
    m["path"] = path
    m["dirty"] = False
    return {"model": params.get("model"), "path": path, "bytes": os.path.getsize(path)}


def _colour(geo, index: int) -> list:
    try:
        mats = geo.materials
        if not mats:
            return [0.78, 0.78, 0.8, 1.0]
        mat = mats[max(0, min(index, len(mats) - 1))]
        d = mat.diffuse
        rgb = [float(d.r()), float(d.g()), float(d.b())] if hasattr(d, "r") else [float(v) for v in tuple(d)[:3]]
        clear = float(getattr(mat, "transparency", 0.0) or 0.0)
        alpha = 1.0 - (clear if clear == clear else 0.0)
        return [*rgb, max(0.05, min(alpha, 1.0))]
    except Exception:
        return [0.78, 0.78, 0.8, 1.0]


def geometry(params: dict) -> dict:
    m = model(params)
    out = str(params.get("out") or "")
    if not out.endswith(".npz"):
        raise ValueError("The geometry goes to an .npz file.")
    s = ifcopenshell.geom.settings()
    s.set("use-world-coords", True)
    s.set("apply-default-materials", True)
    chosen = [entity(m, i) for i in params["ids"][:MAX_ELEMENTS]] if params.get("ids") else None
    read, include, samples = bim_direct.split(m["file"], chosen if chosen is not None else m["file"].by_type("IfcElement"))
    if chosen is None:
        done = {e.id() for e, _v, _t, _c in read} - samples
        include = [p for p in m["file"].by_type("IfcProduct") if p.id() not in done and p.Representation] if done else None
    verts, tris, vstart, tstart, ids, guids, classes, colours = [], [], [], [], [], [], [], []
    nv = nt = 0
    failed = 0

    def put(v, t, ident, guid, cls, colour) -> None:
        nonlocal nv, nt
        vstart.append(nv)
        tstart.append(nt)
        verts.append(v)
        tris.append((t + nv).astype(np.uint32))
        nv += len(v)
        nt += len(t)
        ids.append(int(ident))
        guids.append(str(guid))
        classes.append(str(cls))
        colours.append(colour)

    usual: dict = {}
    it = ifcopenshell.geom.iterator(s, m["file"], max(1, min(os.cpu_count() or 1, 8)), include=include, geometry_library="opencascade") if include or include is None else None
    if it is not None and it.initialize():
        while True:
            shape = it.get()
            g = shape.geometry
            v = np.asarray(g.verts, dtype=np.float64).reshape(-1, 3) * 1000.0
            t = np.asarray(g.faces, dtype=np.int64).reshape(-1, 3)
            ms = list(g.material_ids) if len(g.material_ids) else [0]
            colour = _colour(g, ms[0])
            if int(shape.id) in samples:
                usual[str(shape.type)] = colour
            elif len(v) and len(t):
                put(v, t, shape.id, shape.guid, shape.type, colour)
            if not it.next():
                break
    elif not read:
        failed = 1
    for e, v, t, colour in read:
        put(v, t, e.id(), e.GlobalId, e.is_a(), colour or usual.get(e.is_a(), PLAIN))
    V = np.concatenate(verts) if verts else np.zeros((0, 3), np.float64)
    T = np.concatenate(tris) if tris else np.zeros((0, 3), np.uint32)
    np.savez_compressed(out[:-4], verts=V, tris=T, vstart=np.asarray(vstart, np.int64), tstart=np.asarray(tstart, np.int64), ids=np.asarray(ids, np.int64), guids=np.asarray(guids), classes=np.asarray(classes), colours=np.asarray(colours, np.float32).reshape(-1, 4))
    lo = V.min(axis=0).tolist() if len(V) else [0, 0, 0]
    hi = V.max(axis=0).tolist() if len(V) else [0, 0, 0]
    return {"model": params.get("model"), "out": out, "elements": len(ids), "vertices": int(nv), "triangles": int(nt), "bbox": [lo, hi], "empty": failed == 1 or not ids}


def add_proxy(params: dict) -> dict:
    m = model(params)
    f = m["file"]
    mesh = params.get("mesh") or {}
    verts = np.asarray(mesh.get("verts") or [], dtype=np.float64).reshape(-1, 3)
    faces = np.asarray(mesh.get("tris") or [], dtype=np.int64).reshape(-1, 3)
    if not len(verts) or not len(faces):
        raise ValueError("The body has no triangles.")
    if faces.max() >= len(verts) or faces.min() < 0:
        raise ValueError("A triangle names a vertex the body does not have.")
    body = next((c for c in f.by_type("IfcGeometricRepresentationSubContext") if c.ContextIdentifier == "Body"), None) or (f.by_type("IfcGeometricRepresentationContext") or [None])[0]
    if body is None:
        raise ValueError("The model has no geometric context to put a body in.")
    cls = str(params.get("ifc_class") or "IfcBuildingElementProxy")
    if cls not in bim_build.ALLOWED or cls in ("IfcSpace",):
        raise ValueError("FormCAD places %s here; %s is not one of them." % (", ".join(sorted(bim_build.ALLOWED - {"IfcSpace"})), cls))
    if f.schema == "IFC2X3":
        cls = bim_build.OLDER.get(cls, cls)
    e = ifcopenshell.api.root.create_entity(f, ifc_class=cls, name=str(params.get("name") or "FormCAD body"))
    ifcopenshell.api.geometry.edit_object_placement(f, product=e)
    rep = ifcopenshell.api.geometry.add_mesh_representation(f, context=body, vertices=[(verts * 0.001).tolist()], faces=[faces.tolist()], force_faceted_brep=f.schema == "IFC2X3")
    ifcopenshell.api.geometry.assign_representation(f, product=e, representation=rep)
    storeys = f.by_type("IfcBuildingStorey")
    target = entity(m, params["storey"]) if params.get("storey") else (storeys[0] if storeys else None)
    if target is not None:
        ifcopenshell.api.spatial.assign_container(f, relating_structure=target, products=[e])
    for name, values in (params.get("psets") or {}).items():
        if isinstance(values, dict) and values:
            ps = ifcopenshell.api.pset.add_pset(f, product=e, name=str(name))
            ifcopenshell.api.pset.edit_pset(f, pset=ps, properties=values)
    m["dirty"] = True
    return brief(e)


def placement(params: dict) -> dict:
    m = model(params)
    e = entity(m, params.get("id"))
    if not getattr(e, "ObjectPlacement", None):
        return {"id": e.id(), "matrix": None}
    mat = up.get_local_placement(e.ObjectPlacement)
    return {"id": e.id(), "matrix": [[float(v) for v in row] for row in mat]}


def moved(params: dict) -> dict:
    f = ifcopenshell.file.from_string(model(params)["file"].to_string())
    k = ifcopenshell.util.unit.calculate_unit_scale(f)
    M = np.array(params["matrix"], float)
    M[:3, 3] = M[:3, 3] / 1000.0 / k
    for p in f.by_type("IfcLocalPlacement"):
        if p.PlacementRelTo is not None:
            continue
        W = M @ np.array(up.get_axis2placement(p.RelativePlacement), dtype=float)
        p.RelativePlacement = f.createIfcAxis2Placement3D(f.createIfcCartesianPoint(W[:3, 3].tolist()), f.createIfcDirection(W[:3, 2].tolist()), f.createIfcDirection(W[:3, 0].tolist()))
    for s in f.by_type("IfcBuildingStorey"):
        if s.Elevation is not None:
            s.Elevation = float(s.Elevation) + float(M[2, 3])
    mid = "m%d" % next(NEXT)
    MODELS[mid] = {"file": f, "path": model(params)["path"], "dirty": False}
    return {"model": mid}


METHODS = {
    "moved": moved, "open": open_model, "create": create, "close": close, "summary": lambda p: model(p) and summary(str(p.get("model"))),
    "tree": tree, "props": props, "set_props": set_props, "set_attr": set_attr, "delete": delete, "copy": copy, "save": save,
    "geometry": geometry, "add_proxy": add_proxy, "placement": placement, "build_ifc": bim_build.build_ifc,
    "georef_read": lambda p: bim_exchange.georef_read(model(p)["file"]), "georef_write": lambda p: bim_exchange.georef_write(model(p), p),
    "ids_check": lambda p: bim_exchange.ids_check(model(p), p), "bcf_read": bim_exchange.bcf_read, "bcf_write": bim_exchange.bcf_write,
    "clash": lambda p: bim_coord.clash([model({"model": m}) for m in (p.get("models") or [])], p), "diff": lambda p: bim_coord.diff(str(p.get("old") or ""), str(p.get("new") or "")),
    "checks": lambda p: bim_coord.checks(model(p)), "site_ifc": bim_site.site_ifc, "site_read": bim_site.site_read, "services_ifc": bim_site.services_ifc,
    "native": lambda p: bim_native.native(model(p)["file"]),
}
