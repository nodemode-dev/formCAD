from app.automation import ops
from app.automation.ops import OpError
from app.automation.views import local


def _doc(a) -> object:
    doc = ops.document(str(a.get("document") or ""))
    if doc.kind != "bim":
        raise OpError("This document is a %s; the BIM tools work on a BIM project. Create one with formcad_new_document template 'bim'." % doc.kind)
    return doc


def _path(doc, tail: str) -> str:
    return "/api/docs/%s/bim%s" % (doc.id, tail)


def tools() -> list:
    from app.automation.mcp import DOC, _ann, _obj, _result

    model = {"type": "string", "description": "A model id of the project, such as M1, as bim_query lists them."}

    def t_open(a):
        doc = _doc(a)
        return _result(local.json_of("POST", _path(doc, "/models"), body={"path": str(a.get("path") or ""), "name": str(a.get("name") or "")}))

    def t_query(a):
        doc = _doc(a)
        what = str(a.get("what") or "summary")
        if what == "summary":
            return _result(local.json_of("GET", _path(doc, "")))
        mid = str(a.get("model") or "")
        if not mid:
            raise OpError("Name the model.")
        if what == "tree":
            return _result(local.json_of("GET", _path(doc, "/models/%s/tree" % mid)))
        if what == "props":
            return _result(local.json_of("POST", _path(doc, "/models/%s/props" % mid), body={"ids": list(a.get("ids") or [])[:50]}))
        if what == "georef":
            return _result(local.json_of("GET", _path(doc, "/models/%s/georef" % mid)))
        raise OpError("what is summary, tree, props or georef.")

    def t_set(a):
        doc = _doc(a)
        mid = str(a.get("model") or "")
        body = {k: a[k] for k in ("op", "guid", "id", "pset", "values", "name", "value", "guids") if k in a}
        return _result(local.json_of("POST", _path(doc, "/models/%s/edit" % mid), body=body))

    def t_save(a):
        doc = _doc(a)
        return _result(local.json_of("POST", _path(doc, "/models/%s/save" % str(a.get("model") or "")), body={"path": str(a.get("path") or "")}))

    def t_ids(a):
        doc = _doc(a)
        return _result(local.json_of("POST", _path(doc, "/ids/check"), body={"ids_path": str(a.get("ids_path") or ""), "models": list(a.get("models") or []), "bcf_out": str(a.get("bcf_out") or "")}))

    def t_bcf_list(a):
        doc = _doc(a)
        s = local.json_of("GET", _path(doc, ""))
        b = s.get("bcf") or {"topics": []}
        status = a.get("status")
        topics = [t for t in b.get("topics", []) if not status or t.get("status") == status]
        return _result({"path": b.get("path"), "topics": [{k: t.get(k) for k in ("guid", "title", "status", "type", "author", "created", "model")} | {"comments": len(t.get("comments") or [])} for t in topics]})

    def t_bcf_add(a):
        doc = _doc(a)
        body = {k: a[k] for k in ("title", "description", "type", "status", "model", "selection", "comment") if k in a}
        return _result(local.json_of("POST", _path(doc, "/bcf/topics"), body=body))

    edit_schema = _obj({
        "model": model,
        "op": {"type": "string", "enum": ["pset", "attr", "delete"]},
        "guid": {"type": "string", "description": "The element's GlobalId."},
        "pset": {"type": "string"},
        "values": {"type": "object", "description": "Property name to value; null removes the property."},
        "name": {"type": "string", "enum": ["Name", "Description", "ObjectType", "Tag", "LongName"]},
        "value": {"type": ["string", "null"]},
        "guids": {"type": "array", "items": {"type": "string"}},
        "document": DOC,
    }, ["model", "op"])
    return [
        ("bim_open", "Federate an IFC file (.ifc, .ifczip or .ifcxml) into the active BIM project. The file must lie in a granted folder. Returns {model:{id,name,path}, summary:{schema,counts,storeys}, geometry:{elements,triangles,bbox}}. Example: {path:'/work/arch.ifc'}.",
         _obj({"path": {"type": "string"}, "name": {"type": "string"}, "document": DOC}, ["path"]), _ann("Federate an IFC model", readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False), t_open),
        ("bim_query", "Read a BIM project: what 'summary' lists the models, unsaved edits, BCF topics and IDS runs; 'tree' the spatial tree of one model; 'props' the attributes, property sets and quantities of up to 50 elements by GlobalId; 'georef' its map conversion. Example: {what:'props', model:'M1', ids:['2O2Fr$t4X7Zf8NOew3FLOH']}.",
         _obj({"what": {"type": "string", "enum": ["summary", "tree", "props", "georef"]}, "model": model, "ids": {"type": "array", "items": {"type": "string"}}, "document": DOC}, ["what"]), _ann("Read a BIM project", readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False), t_query),
        ("bim_set_properties", "Edit one element of a federated IFC model: op 'pset' sets properties of a property set (null removes one), op 'attr' sets Name, Description, ObjectType, Tag or LongName, op 'delete' removes elements by GlobalId. Each edit is one undo step and stays unsaved until bim_save. Example: {model:'M1', op:'pset', guid:'2O2Fr$t4X7Zf8NOew3FLOH', pset:'Pset_WallCommon', values:{FireRating:'REI60'}}.",
         edit_schema, _ann("Edit an IFC element", readOnlyHint=False, destructiveHint=True, idempotentHint=False, openWorldHint=False), t_set),
        ("bim_save", "Write a federated model's unsaved edits to its IFC file, or to a new .ifc or .ifczip path in a granted folder. Returns {path, bytes, edits}.",
         _obj({"model": model, "path": {"type": "string"}, "document": DOC}, ["model"]), _ann("Save an IFC model", readOnlyHint=False, destructiveHint=True, idempotentHint=False, openWorldHint=False), t_save),
        ("ids_check", "Check the project's models against an IDS file (Information Delivery Specification). Returns per model and specification how many applicable elements pass and fail, with the failing elements and reasons; bcf_out writes the failures as a BCF file. Example: {ids_path:'/work/handover.ids'}.",
         _obj({"ids_path": {"type": "string"}, "models": {"type": "array", "items": {"type": "string"}}, "bcf_out": {"type": "string"}, "document": DOC}, ["ids_path"]), _ann("Check models against IDS", readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False), t_ids),
        ("bcf_list", "List the project's BCF topics (issues) with their status, type, author and comment count; status filters them. Example: {status:'Open'}.",
         _obj({"status": {"type": "string", "enum": ["Open", "In Progress", "Resolved", "Closed"]}, "document": DOC}), _ann("List BCF topics", readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False), t_bcf_list),
        ("bcf_add", "Add a BCF topic to the project, optionally pointing at elements by GlobalId; it is saved with the project and written out with the BCF Save command. Example: {title:'Door clashes with duct', type:'Clash', model:'M1', selection:['2O2Fr$t4X7Zf8NOew3FLOH'], comment:'Found by the clash check.'}.",
         _obj({"title": {"type": "string"}, "description": {"type": "string"}, "type": {"type": "string", "enum": ["Issue", "Clash", "Request", "Remark", "Fault", "Inquiry"]}, "status": {"type": "string", "enum": ["Open", "In Progress", "Resolved", "Closed"]}, "model": model, "selection": {"type": "array", "items": {"type": "string"}}, "comment": {"type": "string"}, "document": DOC}, ["title"]),
         _ann("Add a BCF topic", readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False), t_bcf_add),
    ]
