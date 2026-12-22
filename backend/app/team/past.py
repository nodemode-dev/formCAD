import json

from app.team import live, shared, wire
from app.team import ops as O
from app.team.livehost import MAX_SNAPSHOT, unpack
from app.team.wire import TeamError

MAX_LIST = 2000
AREAS = {"BUILDING": "Building", "REVIEW": "Review and takeoff", "SITE": "Site", "CONCEPT": "Concept", "SYSTEMS": "Systems", "ELECTRICAL": "Electrical", "PERFORM": "Performance", "SHEETS": "Sheets", "BIM": "BIM models and issues", "PARTTREE": "Feature order", "ASSEMBLY": "Assembly"}


def drawing_at(s, rev: int):
    r = wire.request(s.url, "GET", "/live/docs/%s/snapshot?rev=%d" % (s.remote, rev), whole=True, timeout=300.0)
    return shared.build(json.loads(unpack(r.content, MAX_SNAPSHOT)))


def history(doc, before: int = 0, limit: int = 100) -> dict:
    s = live.need(doc)
    return wire.request(s.url, "GET", "/live/docs/%s/history?before=%d&limit=%d" % (s.remote, before, limit))


def name_version(doc, name: str, note: str = "") -> dict:
    s = live.need(doc)
    if s.co.pending:
        raise TeamError("Some of your changes have not reached the host yet; wait a moment and try again.", 409)
    return wire.request(s.url, "POST", "/live/docs/%s/versions" % s.remote, {"name": name, "note": note})


def between(a, b) -> list:
    keys = [("e", h) for h in b.ents] + [("e", h) for h in a.ents if h not in b.ents]
    for t in {*a.tables, *b.tables}:
        if t in shared.OWN_TABLES or t not in a.tables or t not in b.tables:
            continue
        keys += [("t", t, k) for k in {**b.tables[t]._items, **a.tables[t]._items}]
        keys.append(("o", t))
    keys += [("s", n) for n in {*a.spaces.keys(), *b.spaces.keys()}]
    keys += [("h", n) for n in {*a.header, *b.header}]
    keys = [k for k in keys if k[0] != "h" or k[1] not in shared.PERSONAL]
    return O.build(O.Side(a, {}, None, True), O.Side(b, {}, None, True), dict.fromkeys(keys), None)


def summary(a, b) -> dict:
    ops = between(a, b)
    out = {"added": [], "removed": [], "changed": [], "features": [], "records": [], "areas": [], "counts": {}}

    def row(d, h, **more):
        e = d.ents[h]
        return {"handle": h, "kind": e.kind, "layer": e.layer, **more}

    for op in ops:
        k = op[0]
        if k == "a":
            out["added"].append(row(b, op[1]))
        elif k == "x":
            out["removed"].append(row(a, op[1]))
        elif k in ("m", "r"):
            out["changed"].append(row(b, op[1], fields=sorted(op[2]) if k == "m" else ["kind"]))
        elif k == "t":
            how = {"+": "added", "-": "removed"}.get(op[3][0], "changed")
            rec = (a if how == "removed" else b).tables[op[1]]._items.get(op[2]) or {}
            if op[1] == "features":
                if how == "changed" and op[3][0] == "{" and set(op[3][1]) <= {"state", "segs"}:
                    continue
                out["features"].append({"id": rec.get("id", op[2]), "label": rec.get("label", op[2]), "how": how})
            else:
                out["records"].append({"table": op[1], "name": rec.get("name", op[2]), "how": how})
        elif k == "h":
            out["areas"].append(AREAS.get(op[1], op[1]))
    for name in ("added", "removed", "changed", "features", "records"):
        out["counts"][name] = len(out[name])
        out[name] = out[name][:MAX_LIST]
    return out


def compare(doc, older: int, newer: int = -1) -> dict:
    s = live.need(doc)
    a = drawing_at(s, older)
    if newer >= 0:
        return {"from": older, "to": newer, **summary(a, drawing_at(s, newer))}
    with doc.lock:
        return {"from": older, "to": -1, **summary(a, doc.drawing)}


def restore(doc, rev: int) -> dict:
    s = live.need(doc)
    old = drawing_at(s, rev)
    s._fetch_blobs(live.blob_names(old))
    with doc.lock:
        live._idle(doc)
        ops = between(doc.drawing, old)
        if not ops:
            return {"restored": rev, "changed": 0}
        with doc.transaction("RESTORE VERSION") as tx:
            tx.replay = True
            O.apply(doc.drawing, json.loads(shared.dumps(ops)))
        doc.selection = []
    return {"restored": rev, "changed": len(ops)}


def open_copy(doc, rev: int, title: str) -> dict:
    from app.doc.document import Document
    from app.doc.service import service

    s = live.need(doc)
    old = drawing_at(s, rev)
    old.blobs.update({n: doc.drawing.blobs[n] for n in live.blob_names(old) if n in doc.drawing.blobs})
    s._fetch_blobs(live.blob_names(old), old)
    copy = Document(old, title[:80] or "Version", "", doc.kind, old.metric)
    service._register(copy)
    return copy.summary()
