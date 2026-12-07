from app.automation import ops
from app.automation.ops import OpError
from app.automation.views import local

CHECKS = {
    "model_tolerance": ("model-tolerance", "The model tolerance and gap settings shapes are checked against."),
    "sketch_constraints": ("constraintstatus", "How constrained each sketch is: free, fully defined or over-defined, with the conflicting constraints."),
    "mates": ("mates/status", "Whether an assembly's mates solve, and which components are free or over-constrained."),
    "analysis": ("analysis/values", "The values of the active surface analyses (curvature, draft, zebra and similar)."),
    "sheetmetal": ("sheetmetal/verify", "Sheet metal rules: bend radii, reliefs, minimum flange and flattening problems."),
    "dfm": ("costing/dfm", "Manufacturability findings against the active rules: thin walls, deep pockets, small radii, holes and the like."),
    "costing": ("costing/estimate", "The cost estimate with its process, material and time breakdown."),
    "costing_inputs": ("costing/check", "What the cost estimate is missing (material, process, quantity) before it can run."),
    "plastic": ("plastic/rule", "Plastic part rules: wall thickness, draft and rib proportions."),
    "pcb_drc": ("pcb/drc", "The board's design rule check: clearances, widths, unrouted nets."),
    "schematic": ("schem/check", "Schematic checks: unconnected pins, duplicate references, missing values."),
    "erc": ("ecad/erc", "The electrical rule check of the linked electronics."),
    "inspection": ("inspection/report", "The inspection report with balloons and their measured values."),
    "pmi": ("pmi/report", "The product manufacturing information report: tolerances and datums on the model."),
    "mbd": ("mbd/report", "The model-based definition report."),
    "harness": ("harness/report", "The wire harness report: lengths, connectors and bundles."),
}


def run(doc, names) -> dict:
    want = list(names or [])
    if not want:
        raise OpError("Name one or more checks: %s." % ", ".join(CHECKS))
    bad = [n for n in want if n not in CHECKS]
    if bad:
        raise OpError("Unknown check %s. The checks are %s." % (", ".join(bad), ", ".join(CHECKS)))
    out = {"rev": doc.rev, "kind": doc.kind, "results": {}}
    for name in want:
        try:
            out["results"][name] = local.json_of("GET", "/api/docs/%s/%s" % (doc.id, CHECKS[name][0]))
        except OpError as err:
            out["results"][name] = {"error": str(err)}
    return out


def tools() -> list:
    from app.automation.mcp import DOC, _ann, _obj, _result

    def handler(a):
        return _result(run(ops.document(str(a.get("document") or "")), a.get("checks")))

    lines = "; ".join("%s: %s" % (k, v[1]) for k, v in CHECKS.items())
    desc = (
        "Read the results of FormCAD's checks as data, several at once. Each result is what the matching panel shows; a check that "
        "does not apply to this document answers with an error inside its result rather than failing the call. Checks: " + lines +
        " Body validity is in formcad_bodies. Example: {checks:['dfm','sketch_constraints']}."
    )
    schema = _obj({"checks": {"type": "array", "items": {"type": "string", "enum": list(CHECKS)}, "minItems": 1}, "document": DOC}, ["checks"])
    return [("formcad_checks", desc, schema, _ann("Run model checks", readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False), handler)]
