import os

from fastapi import APIRouter, HTTPException

from app.bim import links, store
from app.core.outputs import OutputRefused, checked
from app.routers import bim as rbim
from app.routers import building as rb

router = APIRouter(tags=["bim"])


def _v(body) -> dict:
    return dict(body.model_extra or {})


@router.get("/docs/{doc_id}/bim/links")
def summary(doc_id: str) -> dict:
    def run(h, doc):
        mon = rb.M.header(doc.drawing).get("monitor") or {}
        rows = []
        for mid in h["order"]:
            rec = h["models"][mid]
            row = {"id": mid, "name": rec["name"], "exists": os.path.isfile(rec["path"]), "watched": len((mon.get(mid) or {}).get("items") or {})}
            if row["exists"]:
                row["place"] = links.position(h, doc.id, rec)
                row["georef"] = links.georef(doc.id, rec)
            rows.append(row)
        return {"survey": links.survey(h), "positions": h.get("positions") or {}, "links": rows}

    return rbim._read(doc_id, run)


@router.post("/docs/{doc_id}/bim/survey")
def survey(doc_id: str, body: rbim.Body) -> dict:
    v = _v(body)

    def run(h, doc):
        if v.get("from"):
            return links.acquire(h, doc.id, str(v["from"]))
        return links.set_survey(h, v)

    return rbim._edit(doc_id, "BIMSURVEY", run)


@router.post("/docs/{doc_id}/bim/positions/{name}")
def positions(doc_id: str, name: str, body: rbim.Body) -> dict:
    v = _v(body)
    return rbim._edit(doc_id, "BIMPOSITION", lambda h, d: links.save_position(h, name, bool(v.get("use")), bool(v.get("remove"))))


@router.post("/docs/{doc_id}/bim/coordinates")
def coordinates(doc_id: str, body: rbim.Body) -> dict:
    v = _v(body)

    def run(h, doc):
        s = links.survey(h)
        if v.get("shared") is not None:
            q = [rb.M.num(c, "coordinate", -1e9, 1e9) for c in v["shared"]]
            return {"shared": q, "point": links.from_shared(s, q)}
        p = [rb.M.num(c, "coordinate", -1e10, 1e10) for c in v.get("point") or [0, 0, 0]]
        return {"point": p, "shared": links.to_shared(s, p)}

    return rbim._read(doc_id, run)


@router.post("/docs/{doc_id}/bim/models/{mid}/position")
def place(doc_id: str, mid: str, body: rbim.Body) -> dict:
    v = _v(body)
    return rbim._edit(doc_id, "BIMMOVE", lambda h, d: links.set_place(h, d.id, mid, v))


@router.get("/docs/{doc_id}/bim/models/{mid}/monitor")
def monitor(doc_id: str, mid: str) -> dict:
    return rbim._read(doc_id, lambda h, d: links.compare(rb.M.header(d.drawing), mid, links.levels(h, d.id, store.model(h, mid))))


@router.post("/docs/{doc_id}/bim/models/{mid}/monitor")
def monitor_act(doc_id: str, mid: str, body: rbim.Body) -> dict:
    v = _v(body)
    act = str(v.get("action") or "copy")
    if act not in ("copy", "accept", "ignore", "stop"):
        raise HTTPException(400, "Copy, accept, ignore or stop.")

    def run(b, d):
        h = store.header(d.drawing)
        rec = store.model(h, mid)
        if act == "stop":
            (b.get("monitor") or {}).pop(mid, None)
            return {"stopped": mid}
        found = links.levels(h, d.id, rec)
        if act == "copy":
            return links.copy_levels(b, mid, rec["name"], found, tuple(v.get("what") or ("storey", "grid")))
        return links.settle(b, mid, found, [str(g) for g in v.get("guids") or []], act == "accept")

    return rb.edit(doc_id, "BMONITOR", run)


@router.post("/docs/{doc_id}/bim/shared-export")
def shared_export(doc_id: str, body: rb.ExportBody) -> dict:
    out = rb.export_ifc(doc_id, body)
    try:
        path = checked(body.path, (".ifc", ".ifczip"), ".ifc")
    except OutputRefused as err:
        raise HTTPException(400, str(err))
    return {**out, "georeferenced": rbim._read(doc_id, lambda h, d: links.stamp(h, path))}
