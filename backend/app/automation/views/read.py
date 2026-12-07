import re

from app.automation import ops
from app.automation.ops import OpError
from app.automation.views import local

SEGMENT = re.compile(r"^[A-Za-z0-9_.:\-]+$")
DESCRIPTION = (
    "Read any of the engine's document views as JSON, the same data the window's panels show: the feature tree (part), "
    "assembly tree and bill of materials (assembly/tree, assembly/bom), mates and their status, layers, layouts, viewports, "
    "bodies, meshes, analysis, costing and manufacturability checks, sheet metal, pipes, schematic and board checks, PMI and more. "
    "route is the path after the document, such as 'part', 'assembly/bom' or 'sheetmetal/verify'; query holds its query parameters. "
    "Reading never changes the document. Call with list=true to get every route this FormCAD serves; a route in braces, such as "
    "'blocks/{name}', takes a value in place of the braces. A binary answer (a 3D scene, a picture) is reported by type and size only. "
    "Example: {route:'part'} returns the feature tree."
)


def _path(doc_id: str, route: str) -> str:
    parts = [p for p in str(route or "").strip().strip("/").split("/") if p]
    for p in parts:
        if p in (".", "..") or not SEGMENT.match(p):
            raise OpError("A route is plain path segments such as 'assembly/bom'; '%s' is not one." % p)
    return "/api/docs/%s%s" % (doc_id, ("/" + "/".join(parts)) if parts else "")


def _allowed(route: str) -> bool:
    parts = [p for p in route.strip("/").split("/") if p]
    for tpl in local.doc_routes():
        t = [p for p in tpl.split("/") if p]
        if len(t) == len(parts) and all(a == b or (a.startswith("{") and a.endswith("}")) for a, b in zip(t, parts)):
            return True
    return not parts


def read(args: dict) -> dict:
    if args.get("list"):
        return {"routes": [r for r in local.doc_routes() if local.permitted("GET", "/api/docs/_/" + r)]}
    route = str(args.get("route") or "")
    doc = ops.document(str(args.get("document") or ""))
    if not _allowed(route):
        raise OpError("FormCAD has no document view '%s'. Call with list=true for the routes it serves." % route)
    query = {str(k): (v if isinstance(v, (str, int, float, bool)) else local.pretty(v)) for k, v in (args.get("query") or {}).items()}
    res = local.call("GET", _path(doc.id, route), query)
    if res.status_code >= 400:
        raise OpError(local.detail(res))
    kind = res.headers.get("content-type", "")
    if kind.startswith("application/json"):
        return {"route": route, "rev": doc.rev, "data": res.json()}
    if kind.startswith("text/"):
        return {"route": route, "rev": doc.rev, "text": res.text}
    return {"route": route, "rev": doc.rev, "content_type": kind, "bytes": len(res.content), "note": "This view is binary; formcad_render_3d or formcad_window_capture show it as a picture."}


def tools() -> list:
    from app.automation.mcp import DOC, _ann, _obj, _result

    def handler(a):
        return _result(read(a))

    schema = _obj({"route": {"type": "string"}, "query": {"type": "object"}, "list": {"type": "boolean"}, "document": DOC})
    return [("formcad_read", DESCRIPTION, schema, _ann("Read a document view", readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False), handler)]
