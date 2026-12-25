from app.automation import ops
from app.automation.ops import OpError

COMPACT = ("id", "type", "label", "group", "index", "suppressed", "rolled", "parents", "children")
BRIEF_PARAM = ("name", "kind", "default", "choices")


def tree(doc, params: bool = False, feature: str = "", types: bool = False, kind: str = "") -> dict:
    from app.part import registry
    from app.part import tree as T
    from app.part.registry import PartError

    with doc.lock:
        try:
            if kind:
                return {"rev": doc.rev, "type": registry.get(kind).schema()}
            if feature:
                return {"rev": doc.rev, "feature": T.get_feature(doc, T.named(doc.drawing, feature) or feature)}
            full = T.listing(doc)
        except PartError as err:
            raise OpError(str(err))
    rows, failed, stale = [], [], []
    for f in full["features"]:
        st = f.get("state") or {}
        row = {k: f[k] for k in COMPACT}
        row["status"] = st.get("status", "")
        if st.get("message"):
            row["message"] = st["message"]
        if st.get("warnings"):
            row["warnings"] = st["warnings"]
        if params:
            row["params"] = f["params"]
            row["refs"] = f["refs"]
        rows.append(row)
        if row["status"] in ("error", "failed") or st.get("failed"):
            failed.append(f["id"])
        elif row["status"] == "stale":
            stale.append(f["id"])
    out = {
        "rev": full["rev"], "kind": doc.kind, "rollback": full["rollback"], "body": full["body"], "built": full["built"],
        "count": len(rows), "failed": failed, "stale": stale, "features": rows,
    }
    if not rows and doc.kind not in ("part", "assembly", "surface", "form"):
        out["note"] = "This %s has no feature tree; its bodies, if any, were imported or made directly. formcad_bodies lists them." % doc.kind
    if types:
        out["types"] = [
            {"type": t["type"], "label": t["label"], "group": t["group"], "params": [{k: p[k] for k in BRIEF_PARAM if p.get(k) is not None} for p in t["params"]],
             "refs": [{"name": r["name"], "kind": r["kind"], "multi": r["multi"], "required": r["required"]} for r in t["refs"]]}
            for t in registry.listing()
        ]
    return out


def tools() -> list:
    from app.automation.mcp import DOC, _ann, _obj, _result

    def handler(a):
        doc = ops.document(str(a.get("document") or ""))
        return _result(tree(doc, bool(a.get("params")), str(a.get("feature") or ""), bool(a.get("types")), str(a.get("type") or "")))

    desc = (
        "Read the part's feature tree in order: each feature's id, type, label, index, whether it is suppressed or past the rollback "
        "bar, its parents and children, and its build status with any message or warnings; failed and stale list the features that "
        "need attention. params=true adds each feature's parameters and references; feature='F12' or a feature's name returns one feature in full; "
        "types=true adds the catalogue of feature types with their parameters and references, and type='hole' returns just that one in full. Edit features through their commands with "
        "formcad_execute, then read the tree again."
    )
    schema = _obj({"params": {"type": "boolean"}, "feature": {"type": "string"}, "types": {"type": "boolean"}, "type": {"type": "string", "description": "One feature type, such as extrude, hole, pattern or fillet."}, "document": DOC})
    return [("formcad_feature_tree", desc, schema, _ann("Read the feature tree", readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False), handler)]
