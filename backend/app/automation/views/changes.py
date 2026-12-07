from app.automation import ops

MAX_ROWS = 2000
BODY_KINDS = ("solidbody", "meshbody", "subdbody")


def changes(doc, since: int, limit: int = 500) -> dict:
    since = max(0, int(since))
    limit = max(1, min(int(limit), MAX_ROWS))
    with doc.lock:
        d = doc.drawing
        rows = []
        for h, r in sorted(doc.ent_rev.items(), key=lambda kv: kv[1]):
            if r <= since or h not in d.ents:
                continue
            e = d.ents[h]
            row = {"handle": h, "kind": e.kind, "layer": e.layer, "rev": r}
            if getattr(e, "name", ""):
                row["name"] = e.name
            rows.append(row)
        removed = sorted(h for h, r in doc.removed_rev.items() if r > since and h not in d.ents)
        tables = sorted(k for k, r in doc.table_rev.items() if r > since)
        steps = [s.label for s in reversed(doc.undo.steps[-10:])]
        rev = doc.rev
    bodies = [r["handle"] for r in rows if r["kind"] in BODY_KINDS]
    out = {
        "since": since, "rev": rev, "changed_count": len(rows), "changed": rows[:limit], "removed": removed[:limit],
        "tables": tables, "bodies_changed": bodies[:limit], "recent_steps": steps,
    }
    if rev < since:
        out["note"] = "since is ahead of the document; it was reopened or reset. Read it again with since 0."
    if len(rows) > limit:
        out["truncated"] = True
    return out


def tools() -> list:
    from app.automation.mcp import DOC, _ann, _obj, _result

    def handler(a):
        return _result(changes(ops.document(str(a.get("document") or "")), a.get("since", 0), a.get("limit", 500)))

    desc = (
        "Say what changed in a document since a revision you saw before: the document's rev now, each object changed or added since "
        "(handle, kind, layer, name, the rev it changed at), the handles removed, the tables touched (layers, blocks, styles and so "
        "on), which of the changes are 3D bodies, and the names of the last undo steps, newest first. Every tool answer that carries "
        "rev gives you the value to pass next time. Use it after an edit to check that only what you meant changed. Example: {since:12}."
    )
    schema = _obj({"since": {"type": "integer", "minimum": 0}, "limit": {"type": "integer", "minimum": 1, "maximum": MAX_ROWS}, "document": DOC}, ["since"])
    return [("formcad_changes", desc, schema, _ann("Read what changed since a rev", readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False), handler)]
