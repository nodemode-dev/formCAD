import datetime
import os
import uuid

import numpy as np

import ifcopenshell
import ifcopenshell.api.georeference
import ifcopenshell.util.unit


def _now():
    from xsdata.models.datatype import XmlDateTime

    return XmlDateTime.from_datetime(datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0))


def georef_read(f) -> dict:
    if f.schema == "IFC2X3":
        return {"schema": f.schema, "supported": False, "message": "IFC2X3 has no map conversion; FormCAD reads georeferencing from IFC4 and IFC4X3."}
    conv = (f.by_type("IfcMapConversion") or [None])[0]
    crs = (f.by_type("IfcProjectedCRS") or [None])[0]
    out = {"schema": f.schema, "supported": True, "map_conversion": None, "crs": None}
    if conv is not None:
        out["map_conversion"] = {k: getattr(conv, k, None) for k in ("Eastings", "Northings", "OrthogonalHeight", "XAxisAbscissa", "XAxisOrdinate", "Scale")}
    if crs is not None:
        out["crs"] = {k: getattr(crs, k, None) for k in ("Name", "Description", "GeodeticDatum", "VerticalDatum", "MapProjection", "MapZone")}
    project = ifcopenshell.util.unit.calculate_unit_scale(f)
    unit = getattr(crs, "MapUnit", None) if crs is not None else None
    if unit is not None and unit.is_a("IfcSIUnit"):
        out["map_unit_m"] = ifcopenshell.util.unit.get_prefix_multiplier(unit.Prefix)
    elif unit is not None and unit.is_a("IfcConversionBasedUnit"):
        out["map_unit_m"] = float(unit.ConversionFactor.ValueComponent.wrappedValue)
    else:
        out["map_unit_m"] = project
    sites = f.by_type("IfcSite")
    if sites:
        s = sites[0]
        out["site"] = {"latitude": list(s.RefLatitude) if getattr(s, "RefLatitude", None) else None, "longitude": list(s.RefLongitude) if getattr(s, "RefLongitude", None) else None, "elevation": getattr(s, "RefElevation", None)}
    return out


def georef_write(m: dict, params: dict) -> dict:
    f = m["file"]
    if f.schema == "IFC2X3":
        raise ValueError("IFC2X3 has no map conversion; save the model as IFC4 or IFC4X3 first.")
    crs = params.get("crs") or {}
    conv = params.get("map_conversion") or {}
    if not crs.get("Name"):
        raise ValueError("The projected coordinate system needs a name, such as EPSG:28356.")
    allowed_crs = ("Name", "Description", "GeodeticDatum", "VerticalDatum", "MapProjection", "MapZone")
    allowed_conv = ("Eastings", "Northings", "OrthogonalHeight", "XAxisAbscissa", "XAxisOrdinate", "Scale")
    if not f.by_type("IfcMapConversion"):
        ifcopenshell.api.georeference.add_georeferencing(f)
    ifcopenshell.api.georeference.edit_georeferencing(f, projected_crs={k: v for k, v in crs.items() if k in allowed_crs}, coordinate_operation={k: float(v) for k, v in conv.items() if k in allowed_conv and v is not None})
    if params.get("metres"):
        target = f.by_type("IfcProjectedCRS")[0]
        target.MapUnit = f.createIfcSIUnit(None, "LENGTHUNIT", None, "METRE")
        f.by_type("IfcMapConversion")[0].Scale = ifcopenshell.util.unit.calculate_unit_scale(f)
    m["dirty"] = True
    return georef_read(f)


def ids_check(m: dict, params: dict) -> dict:
    import ifctester.ids as I

    path = params.get("ids_path")
    if not isinstance(path, str) or not os.path.isfile(path):
        raise ValueError("The IDS file was not found.")
    spec_doc = I.open(path)
    spec_doc.validate(m["file"])
    specs = []
    total_fail = 0
    for spec in spec_doc.specifications:
        applicable = list(getattr(spec, "applicable_entities", []) or [])
        failures = {}
        reqs = []
        for req in spec.requirements:
            rows = []
            for fail in (getattr(req, "failures", None) or [])[:2000]:
                e = fail.get("element") if isinstance(fail, dict) else getattr(fail, "element", None)
                reason = fail.get("reason") if isinstance(fail, dict) else getattr(fail, "reason", "")
                if e is None:
                    continue
                failures[e.id()] = e
                rows.append({"id": e.id(), "guid": getattr(e, "GlobalId", None), "class": e.is_a(), "name": getattr(e, "Name", None) or "", "reason": str(reason or "")})
            reqs.append({"description": _facet_text(req), "failed": rows, "status": not rows})
        total_fail += len(failures)
        specs.append({"name": spec.name, "description": getattr(spec, "description", None) or "", "status": bool(spec.status), "applicable": len(applicable), "failed": len(failures), "passed": max(len(applicable) - len(failures), 0), "requirements": reqs})
    report = {"model": params.get("model"), "ids": path, "title": getattr(spec_doc.info, "get", lambda k, d=None: d)("title", "") if hasattr(spec_doc, "info") else "", "specifications": specs, "passed": all(s["status"] for s in specs), "failed_elements": total_fail}
    out = params.get("bcf_out")
    if out and total_fail:
        topics = []
        for s in specs:
            guids = sorted({r["guid"] for q in s["requirements"] for r in q["failed"] if r["guid"]})
            if guids:
                topics.append({"title": "IDS: %s" % s["name"], "description": "%d of %d applicable elements fail: %s" % (s["failed"], s["applicable"], "; ".join(q["description"] for q in s["requirements"] if not q["status"])), "type": "Issue", "status": "Open", "selection": guids[:500]})
        report["bcf"] = bcf_write({"path": out, "project": os.path.basename(path), "topics": topics, "author": params.get("author") or "FormCAD"})
    return report


def _facet_text(req) -> str:
    for attr in ("to_string",):
        fn = getattr(req, attr, None)
        if callable(fn):
            try:
                return str(fn("requirement"))
            except Exception:
                pass
    return type(req).__name__


def _point(p):
    return [float(p.x), float(p.y), float(p.z)] if p is not None else None


def bcf_read(params: dict) -> dict:
    import bcf.bcfxml as B

    path = params.get("path")
    if not isinstance(path, str) or not os.path.isfile(path):
        raise ValueError("The BCF file was not found.")
    b = B.load(path)
    if b is None:
        raise ValueError("The file is not a BCF archive FormCAD reads (2.1 or 3.0).")
    version = str(getattr(b.version, "version_id", "") or "")
    topics = []
    for guid, th in b.topics.items():
        tp = th.topic
        comments = th.comments if hasattr(th, "comments") else []
        if not comments and getattr(th.markup, "comment", None):
            comments = th.markup.comment
        views = []
        for name, vh in (th.viewpoints or {}).items():
            vi = vh.visualization_info
            cam = getattr(vi, "perspective_camera", None)
            ortho = getattr(vi, "orthogonal_camera", None)
            comps = getattr(vi, "components", None)
            sel = comps.selection.component if comps is not None and getattr(comps, "selection", None) is not None else []
            clip = getattr(getattr(vi, "clipping_planes", None), "clipping_plane", None) or []
            views.append({
                "name": name,
                "camera": {"kind": "perspective", "position": _point(cam.camera_view_point), "direction": _point(cam.camera_direction), "up": _point(cam.camera_up_vector), "fov": float(cam.field_of_view)} if cam is not None else
                          ({"kind": "orthogonal", "position": _point(ortho.camera_view_point), "direction": _point(ortho.camera_direction), "up": _point(ortho.camera_up_vector), "scale": float(getattr(ortho, "view_to_world_scale", 1.0) or 1.0)} if ortho is not None else None),
                "selection": [c.ifc_guid for c in sel if getattr(c, "ifc_guid", None)],
                "clipping": [{"location": _point(c.location), "direction": _point(c.direction)} for c in clip],
            })
        topics.append({
            "guid": guid, "title": tp.title, "description": tp.description or "", "status": tp.topic_status or "", "type": tp.topic_type or "",
            "author": tp.creation_author or "", "created": str(tp.creation_date or ""), "assigned": getattr(tp, "assigned_to", None) or "",
            "comments": [{"author": c.author, "date": str(c.date), "text": c.comment or ""} for c in (comments or [])],
            "viewpoints": views,
        })
    return {"path": path, "version": version, "project": getattr(getattr(b, "project_info", None) and b.project_info.project, "name", "") if getattr(b, "project_info", None) else "", "topics": topics}


def bcf_write(params: dict) -> dict:
    path = str(params.get("path") or "")
    if not path.lower().endswith((".bcf", ".bcfzip")):
        raise ValueError("FormCAD writes .bcf (or .bcfzip) files.")
    version = str(params.get("version") or "3.0")
    if version not in ("3.0", "2.1"):
        raise ValueError("FormCAD writes BCF 3.0 and 2.1.")
    author = str(params.get("author") or "FormCAD")
    if version == "3.0":
        from bcf.v3 import model as mdl
        from bcf.v3.bcfxml import BcfXml
    else:
        from bcf.v2 import model as mdl
        from bcf.v2.bcfxml import BcfXml
    b = BcfXml.create_new(str(params.get("project") or "FormCAD"))
    written = 0
    for t in (params.get("topics") or [])[:2000]:
        th = b.add_topic(str(t.get("title") or "Issue"), str(t.get("description") or ""), str(t.get("author") or author), str(t.get("type") or "Issue"), str(t.get("status") or "Open"))
        notes = [mdl.Comment(guid=str(uuid.uuid4()), date=_now(), author=str(c.get("author") or author), comment=str(c.get("text") or "")) for c in (t.get("comments") or []) if c.get("text")]
        if notes:
            if version == "3.0":
                th.topic.comments = mdl.TopicComments(comment=notes)
            else:
                th.markup.comment.extend(notes)
        guids = [str(g) for g in (t.get("selection") or [])][:500]
        cam = t.get("camera") or {}
        if guids or cam.get("position"):
            vh = th.add_viewpoint_from_point_and_guids(np.asarray(cam.get("target") or cam.get("position") or [0.0, 0.0, 0.0], dtype=np.float64), *guids)
            pc = getattr(vh.visualization_info, "perspective_camera", None)
            if pc is not None and cam.get("position") and cam.get("direction"):
                pc.camera_view_point.x, pc.camera_view_point.y, pc.camera_view_point.z = (float(v) for v in cam["position"])
                pc.camera_direction.x, pc.camera_direction.y, pc.camera_direction.z = (float(v) for v in cam["direction"])
                if cam.get("up"):
                    pc.camera_up_vector.x, pc.camera_up_vector.y, pc.camera_up_vector.z = (float(v) for v in cam["up"])
                if cam.get("fov"):
                    pc.field_of_view = float(cam["fov"])
        written += 1
    tmp = path + ".part"
    b.save(tmp)
    os.replace(tmp, path)
    return {"path": path, "version": version, "topics": written, "bytes": os.path.getsize(path)}
