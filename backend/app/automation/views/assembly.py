from app.automation import ops
from app.automation.ops import OpError
from app.automation.views import local

PARTS = {"tree": "assembly/tree", "bom": "assembly/bom", "mates": "mates", "status": "mates/status"}


def read(doc, include=None) -> dict:
    if doc.kind != "assembly":
        raise OpError("This document is a %s, not an assembly. formcad_bodies and formcad_feature_tree describe a part or a drawing." % doc.kind)
    want = list(include or PARTS)
    bad = [k for k in want if k not in PARTS]
    if bad:
        raise OpError("include takes %s." % ", ".join(PARTS))
    out = {"rev": doc.rev}
    for key in want:
        try:
            out[key] = local.json_of("GET", "/api/docs/%s/%s" % (doc.id, PARTS[key]))
        except OpError as err:
            out[key] = {"error": str(err)}
    return out


def tools() -> list:
    from app.automation.mcp import DOC, _ann, _obj, _result

    def handler(a):
        return _result(read(ops.document(str(a.get("document") or "")), a.get("include")))

    desc = (
        "Read an assembly: tree (components, instances and sub-assemblies with their placement and suppression), bom (the bill of "
        "materials with quantities), mates (each mate and what it joins) and status (whether the mates solve, and which components "
        "are fully placed, free or over-constrained). include picks some of them; all four by default. formcad_interference checks "
        "the components for overlaps. Example: {include:['status','bom']}."
    )
    schema = _obj({"include": {"type": "array", "items": {"type": "string", "enum": list(PARTS)}}, "document": DOC})
    return [("formcad_assembly", desc, schema, _ann("Read the assembly", readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False), handler)]
