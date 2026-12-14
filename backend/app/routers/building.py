from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.bim import store as bstore
from app.building import export, massing, objects, rooms, service
from app.building import model as M
from app.building.model import BuildingError
from app.core.outputs import OutputRefused, checked
from app.doc.document import CommandFailed
from app.doc.service import DocumentFault, service as docs
from app.services import bim
from app.team import client as team

router = APIRouter(tags=["building"])
FAILURES = (BuildingError, OutputRefused, ValueError, KeyError, CommandFailed)


class Body(BaseModel):
    model_config = {"extra": "allow"}


class IdsBody(BaseModel):
    ids: list[str]


class ExportBody(BaseModel):
    path: str
    schema_name: str = "IFC4"
    mvd: str = "reference"
    mapping: str = ""


class MassBody(BaseModel):
    programme: list[dict[str, Any]]
    storeys: int = 3
    at: list[float] = [0.0, 0.0]
    ratio: float = 1.5
    storey: str = ""


class ConvertBody(BaseModel):
    wall_thickness: float = 300.0
    slab_thickness: float = 250.0
    roof: str = "flat"


class FreeformBody(BaseModel):
    handle: int
    storey: str = ""
    ifc_class: str = "IfcBuildingElementProxy"
    name: str = ""
    wrap: bool = True
    wrap_cell: float = 0.0


def _doc(doc_id: str):
    try:
        return docs.get(doc_id)
    except DocumentFault as err:
        raise HTTPException(err.status, err.message)


def _fail(err):
    if isinstance(err, bim.BimError):
        raise HTTPException(503, str(err))
    if isinstance(err, CommandFailed):
        raise HTTPException(409, str(err))
    if isinstance(err, KeyError):
        raise HTTPException(404, str(err.args[0]) if err.args else "Not found.")
    raise HTTPException(400, str(err))


def edit(doc_id: str, label: str, fn):
    doc = _doc(doc_id)
    with doc.lock:
        if doc.get_runner().run is not None:
            raise HTTPException(409, "A command is running; finish it first.")
        try:
            with doc.transaction(label):
                if not bstore.is_bim(doc.drawing):
                    bstore.ensure(doc.drawing)
                h = M.ensure(doc.drawing)
                before = team.snapshot(doc.drawing)
                result = fn(h, doc)
                team.after_edit(doc.drawing, before, h, label)
                M.save(doc.drawing, h)
        except (*FAILURES, bim.BimError) as err:
            _fail(err)
        except team.TeamError as err:
            raise HTTPException(err.status if err.status in (401, 403, 409) else 503, str(err))
        return {"rev": doc.rev, "result": result}


def read(doc_id: str, fn):
    doc = _doc(doc_id)
    with doc.lock:
        try:
            return fn(M.header(doc.drawing), doc)
        except (*FAILURES, bim.BimError) as err:
            _fail(err)


@router.get("/docs/{doc_id}/building")
def get_building(doc_id: str) -> dict:
    return read(doc_id, lambda h, d: {"rev": d.rev, **service.summary(h), "kinds": list(M.KINDS), "status": list(M.STATUS), "roofs": list(M.ROOFS), "profiles": list(M.PROFILES)})


@router.post("/docs/{doc_id}/building/storeys")
def add_storey(doc_id: str, body: Body) -> dict:
    v = body.model_extra or {}
    return edit(doc_id, "BSTOREY", lambda h, d: M.add_storey(h, v.get("name", ""), v.get("elevation"), v.get("height", 3000.0)))


@router.patch("/docs/{doc_id}/building/storeys/{sid}")
def edit_storey(doc_id: str, sid: str, body: Body) -> dict:
    return edit(doc_id, "BSTOREY", lambda h, d: M.edit_storey(h, sid, body.model_extra or {}))


@router.delete("/docs/{doc_id}/building/storeys/{sid}")
def remove_storey(doc_id: str, sid: str) -> dict:
    return edit(doc_id, "BSTOREY", lambda h, d: M.remove_storey(h, sid))


@router.post("/docs/{doc_id}/building/grids")
def add_grid(doc_id: str, body: Body) -> dict:
    v = body.model_extra or {}
    return edit(doc_id, "BGRID", lambda h, d: M.add_grid(h, v.get("name", ""), v.get("axis", "x"), v.get("offset", 0.0), v.get("start"), v.get("end")))


@router.delete("/docs/{doc_id}/building/grids/{gid}")
def remove_grid(doc_id: str, gid: str) -> dict:
    def run(h, d):
        before = len(h["grids"])
        h["grids"] = [g for g in h["grids"] if g["id"] != gid]
        if len(h["grids"]) == before:
            raise KeyError("No grid line %s." % gid)
        return {"removed": gid}

    return edit(doc_id, "BGRID", run)


@router.post("/docs/{doc_id}/building/elements")
def add_element(doc_id: str, body: Body) -> dict:
    raw = dict(body.model_extra or {})

    def run(h, d):
        if raw.get("grid"):
            a, b = raw.pop("grid")
            raw["at"] = M.grid_point(h, str(a), str(b))
        if raw.get("kind") in M.HOSTED and raw.get("near") and not raw.get("host"):
            raw["host"], raw["at"] = nearest_wall(h, str(raw.get("storey") or ""), M.pt(raw.pop("near"), "near"))
        return M.add(h, raw)

    return edit(doc_id, "BELEMENT", run)


def nearest_wall(h: dict, storey: str, p: list) -> tuple:
    import numpy as np

    best = None
    q = np.asarray(p, float)
    for w in h["elements"].values():
        if w["kind"] != "wall" or (storey and w["storey"] != storey) or abs(w.get("bulge", 0.0)) > 1e-9:
            continue
        a, b = np.asarray(w["start"], float), np.asarray(w["end"], float)
        seg = b - a
        u = max(0.0, min(1.0, float((q - a) @ seg) / float(seg @ seg)))
        dist = float(np.linalg.norm(a + u * seg - q))
        if best is None or dist < best[0]:
            best = (dist, w["id"], u * float(np.linalg.norm(seg)))
    if best is None or best[0] > 1000.0:
        raise BuildingError("Click on a straight wall to place it.")
    return best[1], best[2]


@router.post("/docs/{doc_id}/building/elements/batch")
def add_batch(doc_id: str, body: Body) -> dict:
    items = (body.model_extra or {}).get("elements") or []
    if not isinstance(items, list) or not items or len(items) > 2000:
        raise HTTPException(400, "Give elements, a list of 1 to 2000 element records.")
    return edit(doc_id, "BELEMENT", lambda h, d: [M.add(h, dict(r))["id"] for r in items])


@router.patch("/docs/{doc_id}/building/elements/{eid}")
def edit_element(doc_id: str, eid: str, body: Body) -> dict:
    return edit(doc_id, "BEDIT", lambda h, d: M.edit(h, eid, body.model_extra or {}))


@router.post("/docs/{doc_id}/building/elements/delete")
def delete_elements(doc_id: str, body: IdsBody) -> dict:
    return edit(doc_id, "BDELETE", lambda h, d: {"deleted": M.remove(h, body.ids)})


@router.post("/docs/{doc_id}/building/elements/{eid}/pset")
def element_pset(doc_id: str, eid: str, body: Body) -> dict:
    v = body.model_extra or {}
    return edit(doc_id, "BPSET", lambda h, d: M.set_pset(h, eid, str(v.get("pset") or ""), v.get("values") or {}))


@router.post("/docs/{doc_id}/building/spaces")
def detect_spaces(doc_id: str, body: Body) -> dict:
    v = body.model_extra or {}
    return edit(doc_id, "BSPACES", lambda h, d: [e["id"] for e in rooms.make_spaces(h, str(v.get("storey") or h["storeys"][0]["id"]), str(v.get("prefix") or ""))])


@router.post("/docs/{doc_id}/building/mass")
def add_mass(doc_id: str, body: MassBody) -> dict:
    return edit(doc_id, "BMASS", lambda h, d: massing.from_programme(h, body.programme, body.storeys, body.at, body.ratio, body.storey))


@router.post("/docs/{doc_id}/building/mass/{mid}/convert")
def convert_mass(doc_id: str, mid: str, body: ConvertBody) -> dict:
    return edit(doc_id, "BMASSBUILD", lambda h, d: massing.to_building(h, mid, body.wall_thickness, body.slab_thickness, body.roof))


@router.post("/docs/{doc_id}/building/options")
def set_option(doc_id: str, body: Body) -> dict:
    v = body.model_extra or {}
    return edit(doc_id, "BOPTION", lambda h, d: M.set_option(h, str(v.get("set") or ""), str(v.get("name") or "")))


@router.patch("/docs/{doc_id}/building/project")
def set_project(doc_id: str, body: Body) -> dict:
    v = body.model_extra or {}

    def run(h, d):
        for k in ("name", "site", "building"):
            if k in v:
                h["project"][k] = str(v[k] or "")[:120]
        if "visible" in v:
            h["visible"] = bool(v["visible"])
        return h["project"]

    return edit(doc_id, "BPROJECT", run)


@router.get("/docs/{doc_id}/building/objects")
def object_library(doc_id: str) -> dict:
    return read(doc_id, lambda h, d: {"objects": objects.library(h)})


@router.post("/docs/{doc_id}/building/objects")
def add_object_definition(doc_id: str, body: Body) -> dict:
    v = body.model_extra or {}
    graph = v.get("graph")
    if not graph and v.get("path"):
        from app.cmd import barred
        from app.graph import runner

        why = barred.path_refusal(str(v["path"]))
        if why:
            raise HTTPException(403, why)
        graph = runner.read_graph_file(str(v["path"]))
    if not isinstance(graph, dict):
        raise HTTPException(400, "Give graph (a graph definition) or path (a .graph file).")
    return edit(doc_id, "BOBJECTDEF", lambda h, d: objects.add_definition(h, str(v.get("name") or ""), graph, str(v.get("ifc_class") or "IfcFurniture")))


@router.post("/docs/{doc_id}/building/freeform")
def freeform(doc_id: str, body: FreeformBody) -> dict:
    from app.automation.views import meshes

    doc = _doc(doc_id)
    try:
        got = meshes.collect(doc, [body.handle], 1.0, False)
    except Exception as err:
        raise HTTPException(400, str(err))
    m = got[0]

    def run(h, d):
        e = M.add(h, {"kind": "freeform", "storey": body.storey or h["storeys"][0]["id"], "name": body.name or m.get("name") or "Freeform %d" % body.handle,
                      "mesh": {"verts": m["pos"].tolist(), "tris": m["idx"].tolist()}, "ifc_class": body.ifc_class, "source": "%s %d" % (m["kind"], body.handle), "wrap": body.wrap, "wrap_cell": body.wrap_cell})
        return e

    return edit(doc_id, "BFREEFORM", run)


@router.get("/docs/{doc_id}/building/mappings")
def list_mappings(doc_id: str) -> dict:
    return read(doc_id, lambda h, d: {"mappings": h.get("mappings") or {}, "kinds": list(M.KINDS)})


@router.delete("/docs/{doc_id}/building/mappings/{name}")
def remove_mapping(doc_id: str, name: str) -> dict:
    def run(h, d):
        if name not in (h.get("mappings") or {}):
            raise M.BuildingError("There is no mapping %s." % name)
        del h["mappings"][name]
        return {"removed": name}

    return edit(doc_id, "BMAPPING", run)


@router.post("/docs/{doc_id}/building/mappings/{name}")
def set_mapping(doc_id: str, name: str, body: Body) -> dict:
    return edit(doc_id, "BMAPPING", lambda h, d: export.set_mapping(h, name, body.model_extra or {}))


@router.post("/docs/{doc_id}/building/export")
def export_ifc(doc_id: str, body: ExportBody) -> dict:
    from app.cmd import barred

    try:
        target = checked(body.path, (".ifc", ".ifczip"), ".ifc")
    except OutputRefused as err:
        raise HTTPException(400, str(err))
    why = barred.path_refusal(target)
    if why:
        raise HTTPException(403, why)

    def run(h, d):
        if not h["elements"]:
            raise BuildingError("The building has no elements to export.")
        return bim.call("build_ifc", export.payload(h, target, body.schema_name, body.mvd, body.mapping, key=d.id), timeout=900.0)

    return read(doc_id, run)


@router.get("/docs/{doc_id}/building/check")
def check(doc_id: str) -> dict:
    def run(h, d):
        problems = []
        for e in h["elements"].values():
            if e["kind"] == "space" and not e.get("name"):
                problems.append({"id": e["id"], "problem": "space without a name"})
            if e["kind"] in M.HOSTED and e.get("host") not in h["elements"]:
                problems.append({"id": e["id"], "problem": "host wall missing"})
            if e["kind"] not in ("space", "mass") and not any(s["id"] == e.get("storey") for s in h["storeys"]):
                problems.append({"id": e["id"], "problem": "not on a storey"})
        return {"problems": problems, "elements": len(h["elements"])}

    return read(doc_id, run)


@router.get("/docs/{doc_id}/building/snap")
def snap_features(doc_id: str, storey: str = "") -> dict:
    def run(h, d):
        pts, segs = [], []
        for e in h["elements"].values():
            if not M.visible(h, e) or (storey and e.get("storey") != storey):
                continue
            k = e["kind"]
            if k in ("wall", "beam", "curtain") and e.get("start") and e.get("end"):
                a, b = [float(v) for v in e["start"][:2]], [float(v) for v in e["end"][:2]]
                pts += [{"at": a, "kind": "end", "id": e["id"]}, {"at": b, "kind": "end", "id": e["id"]}]
                segs.append({"a": a, "b": b, "kind": k, "id": e["id"]})
            elif k in ("slab", "space", "roof", "mass") and e.get("outline"):
                ring = [[float(v) for v in p[:2]] for p in e["outline"]]
                pts += [{"at": p, "kind": "corner", "id": e["id"]} for p in ring]
                segs += [{"a": ring[i], "b": ring[(i + 1) % len(ring)], "kind": "edge", "id": e["id"]} for i in range(len(ring))]
            elif k == "column" and e.get("at"):
                pts.append({"at": [float(v) for v in e["at"][:2]], "kind": "column", "id": e["id"]})
            elif k == "railing" and e.get("path"):
                path = [[float(v) for v in p[:2]] for p in e["path"]]
                pts += [{"at": p, "kind": "end", "id": e["id"]} for p in path]
                segs += [{"a": path[i], "b": path[i + 1], "kind": "railing", "id": e["id"]} for i in range(len(path) - 1)]
        lo_x = min([p["at"][0] for p in pts], default=-10000.0) - 5000.0
        hi_x = max([p["at"][0] for p in pts], default=10000.0) + 5000.0
        lo_y = min([p["at"][1] for p in pts], default=-10000.0) - 5000.0
        hi_y = max([p["at"][1] for p in pts], default=10000.0) + 5000.0
        xs, ys = [], []
        for g in h.get("grids") or []:
            if g.get("axis") == "x":
                xs.append(float(g.get("offset", 0.0)))
                segs.append({"a": [xs[-1], lo_y], "b": [xs[-1], hi_y], "kind": "grid", "id": g.get("name", "")})
            elif g.get("axis") == "y":
                ys.append(float(g.get("offset", 0.0)))
                segs.append({"a": [lo_x, ys[-1]], "b": [hi_x, ys[-1]], "kind": "grid", "id": g.get("name", "")})
            elif g.get("start") and g.get("end"):
                segs.append({"a": [float(v) for v in g["start"][:2]], "b": [float(v) for v in g["end"][:2]], "kind": "grid", "id": g.get("name", "")})
        pts += [{"at": [x, y], "kind": "grid", "id": ""} for x in xs for y in ys]
        return {"points": pts[:20000], "segments": segs[:20000], "storey": storey}

    return read(doc_id, run)


def _vec3(v, what: str) -> list:
    if not isinstance(v, list) or len(v) != 3:
        raise BuildingError("A fly-through camera's %s is three numbers." % what)
    return [M.num(x, what) for x in v]


@router.get("/docs/{doc_id}/building/flythrough")
def flythrough(doc_id: str) -> dict:
    return read(doc_id, lambda h, d: {"keys": h.get("flythrough") or []})


@router.put("/docs/{doc_id}/building/flythrough")
def set_flythrough(doc_id: str, body: Body) -> dict:
    raw = (body.model_extra or {}).get("keys") or []

    def run(h, d):
        if not isinstance(raw, list) or len(raw) > 200:
            raise BuildingError("A fly-through holds up to 200 views.")
        keys = []
        for k in raw:
            cam = (k or {}).get("camera") or {}
            proj = str(cam.get("projection") or "perspective")
            if proj not in ("perspective", "parallel"):
                raise BuildingError("A fly-through camera is perspective or parallel.")
            keys.append({"at": M.num(k.get("at", 0.0), "time", 0.0, 3600.0), "camera": {"position": _vec3(cam.get("position"), "position"), "target": _vec3(cam.get("target"), "target"),
                         "up": _vec3(cam.get("up") or [0.0, 0.0, 1.0], "up"), "projection": proj, "fov": M.num(cam.get("fov", 45.0), "field of view", 5.0, 120.0),
                         "height": M.num(cam.get("height", 1.0), "view height", 0.0, 1e9)}})
        keys.sort(key=lambda k: k["at"])
        h["flythrough"] = keys
        return {"keys": keys}

    return edit(doc_id, "BFLYTHROUGH", run)
