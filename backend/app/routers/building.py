from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.bim import store as bstore
from app.building import annotate, cutting, edges, export, holding, identity, massing, objects, overlaps, params, placing, ramps, rooms, service, solids, stairrules, walls
from app.building import model as M
from app.building.model import BuildingError
from app.core.outputs import OutputRefused, checked
from app.doc.document import CommandFailed
from app.doc.fastcopy import no_collect
from app.doc.service import DocumentFault, service as docs
from app.services import bim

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


class Nothing(Exception):
    def __init__(self, result):
        self.result = result


def edit(doc_id: str, label: str, fn):
    doc = _doc(doc_id)
    with doc.lock:
        if doc.get_runner().run is not None:
            raise HTTPException(409, "A command is running; finish it first.")
        try:
            with no_collect(), doc.transaction(label):
                if not bstore.is_bim(doc.drawing):
                    bstore.ensure(doc.drawing)
                h = M.ensure(doc.drawing)
                result = fn(h, doc)
                said = M.save(doc.drawing, h)
        except Nothing as none:
            result, said = none.result, []
        except (*FAILURES, bim.BimError) as err:
            _fail(err)
        return {"rev": doc.rev, "result": result, **({"notes": said} if said else {})}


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

    def run(h, d):
        params.names(v, ("name", "elevation", "height"), "a storey")
        return M.add_storey(h, v.get("name", ""), v.get("elevation"), v.get("height", 3000.0))

    return edit(doc_id, "BSTOREY", run)


@router.patch("/docs/{doc_id}/building/storeys/{sid}")
def edit_storey(doc_id: str, sid: str, body: Body) -> dict:
    v = body.model_extra or {}

    def run(h, d):
        params.names(v, ("name", "elevation", "height", "follow"), "a storey")
        return M.edit_storey(h, sid, v)

    return edit(doc_id, "BSTOREY", run)


@router.delete("/docs/{doc_id}/building/storeys/{sid}")
def remove_storey(doc_id: str, sid: str) -> dict:
    return edit(doc_id, "BSTOREY", lambda h, d: M.remove_storey(h, sid))


@router.post("/docs/{doc_id}/building/grids")
def add_grid(doc_id: str, body: Body) -> dict:
    v = body.model_extra or {}

    def run(h, d):
        params.names(v, ("name", "axis", "offset", "start", "end"), "a grid line")
        return M.add_grid(h, v.get("name", ""), v.get("axis", "x"), v.get("offset", 0.0), v.get("start"), v.get("end"))

    return edit(doc_id, "BGRID", run)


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
    return edit(doc_id, "BELEMENT", lambda h, d: _stair_told(h, _made(h, body.model_extra or {})))


def _made(h: dict, raw: dict) -> dict:
    if not isinstance(raw, dict):
        raise BuildingError("An element is given as names and values.")
    params.check(raw.get("kind"), raw)
    return M.add(h, placing.resolve(h, dict(raw)))


def _changed(h: dict, eid: str, values: dict) -> dict:
    params.check(M.get(h, eid)["kind"], values)
    return M.edit(h, eid, values)


def _stair_told(h: dict, e: dict) -> dict:
    if e["kind"] == "ramp":
        for line in ramps.warnings(e):
            holding.say(h, "Ramp %s: %s" % (e["id"], line))
    if e["kind"] == "stair":
        for line in stairrules.steps(h, e):
            holding.say(h, "Stair %s: %s" % (e["id"], line))
    return e


@router.post("/docs/{doc_id}/building/elements/batch")
def add_batch(doc_id: str, body: Body) -> dict:
    items = (body.model_extra or {}).get("elements") or []
    if not isinstance(items, list) or not items or len(items) > 2000:
        raise HTTPException(400, "Give elements, a list of 1 to 2000 element records.")
    return edit(doc_id, "BELEMENT", lambda h, d: [_made(h, r)["id"] for r in items])


@router.patch("/docs/{doc_id}/building/elements/{eid}")
def edit_element(doc_id: str, eid: str, body: Body) -> dict:
    return edit(doc_id, "BEDIT", lambda h, d: _stair_told(h, _changed(h, eid, body.model_extra or {})))


@router.post("/docs/{doc_id}/building/from-walls")
def from_walls(doc_id: str, body: Body) -> dict:
    return edit(doc_id, "BFROMWALLS", lambda h, d: {"made": edges.from_walls(h, dict(body.model_extra or {}))})


@router.post("/docs/{doc_id}/building/edges")
def tie_edges(doc_id: str, body: Body) -> dict:
    v = dict(body.model_extra or {})
    ids = [str(i) for i in v.get("elements") or []]

    def run(h, d):
        if v.get("free"):
            return {"freed": edges.free(h, ids)}
        if "side" in v or "overhang" in v:
            return {"edges": {i: edges.state(edges.shift(h, i, str(v.get("side") or ""), v.get("overhang", 0.0))) for i in ids}}
        return edges.attach(h, ids, v.get("reach", 1.0))

    return edit(doc_id, "BEDGES", run)


@router.post("/docs/{doc_id}/building/walls/{wid}/split")
def split_wall(doc_id: str, wid: str, body: Body) -> dict:
    return edit(doc_id, "BSPLIT", lambda h, d: _split(h, d, wid, (body.model_extra or {}).get("at")))


def _split(h: dict, d, wid: str, at) -> dict:
    out = cutting.split(h, wid, at)
    annotate.parted(d.drawing, h, *out["walls"])
    return out


@router.post("/docs/{doc_id}/building/walls/split")
def split_near(doc_id: str, body: Body) -> dict:
    v = body.model_extra or {}
    return edit(doc_id, "BSPLIT", lambda h, d: _split(h, d, placing.wall_near(h, str(v.get("storey") or ""), M.pt(v.get("at"), "point"))[0], v.get("at")))


@router.post("/docs/{doc_id}/building/walls/trim")
def trim_walls(doc_id: str, body: Body) -> dict:
    v = body.model_extra or {}

    def run(h, d):
        p, q = M.pt(v.get("near"), "point"), M.pt(v.get("near2"), "point")
        one, two = (str(v.get(k) or placing.wall_near(h, str(v.get("storey") or ""), x)[0]) for k, x in (("first", p), ("second", q)))
        return cutting.trim(h, one, p, two, q, bool(v.get("both", True)))

    return edit(doc_id, "BTRIM", run)


@router.post("/docs/{doc_id}/building/walls/turn")
def turn_walls(doc_id: str, body: Body) -> dict:
    def run(h, d):
        done = cutting.turn(h, list((body.model_extra or {}).get("elements") or []))
        annotate.turned(d.drawing, h, done)
        return {"turned": done}

    return edit(doc_id, "BTURN", run)


@router.post("/docs/{doc_id}/building/walls/{wid}/length")
def wall_length(doc_id: str, wid: str, body: Body) -> dict:
    v = body.model_extra or {}
    return edit(doc_id, "BMOVE", lambda h, d: cutting.lengthen(h, wid, v.get("length"), str(v.get("end") or "end")))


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
        if "stair_rule" in v:
            stairrules.choose(h, str(v["stair_rule"]))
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
        if str(v["path"]).lower().endswith((".stl", ".obj")):
            return edit(doc_id, "BOBJECTDEF", lambda h, d: objects.add_mesh(h, str(v.get("name") or ""), str(v["path"]), str(v.get("unit") or "mm"), str(v.get("ifc_class") or "IfcFurniture")))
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
        return export.write(export.payload(h, target, body.schema_name, body.mvd, body.mapping, key=identity.of(d.drawing)))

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
            if e["kind"] == "space" and e.get("loose"):
                problems.append({"id": e["id"], "problem": "the walls around this room do not close, or another room has them"})
        problems += overlaps.problems(h)
        for e in h["elements"].values():
            if e["kind"] == "ramp" and M.visible(h, e):
                problems += [{"id": e["id"], "problem": line, "stair": True} for line in ramps.warnings(e)]
        stairs = [e for e in h["elements"].values() if e["kind"] == "stair" and M.visible(h, e)]
        sh = solids.Shapes(h) if stairs else None
        for e in stairs:
            problems += [{"id": e["id"], "problem": line, "stair": True} for line in stairrules.warnings(h, e, sh)]
        return {"problems": problems, "elements": len(h["elements"]), "stair_rule": stairrules.rule_of(h), "stair_rules": stairrules.rows()}

    return read(doc_id, run)


@router.get("/docs/{doc_id}/building/stairs/{sid}/check")
def check_stair(doc_id: str, sid: str) -> dict:
    return read(doc_id, lambda h, d: {**stairrules.report(h, sid), "rules": stairrules.rows()})


@router.get("/docs/{doc_id}/building/snap")
def snap_features(doc_id: str, storey: str = "") -> dict:
    def run(h, d):
        pts, segs = [], []
        for e in h["elements"].values():
            if not M.visible(h, e) or (storey and e.get("storey") != storey):
                continue
            k = e["kind"]
            if k == "ramp":
                lay = ramps.layout(e, 0.0)
                pts += [{"at": [float(p[0]), float(p[1])], "kind": "corner", "id": e["id"]} for ring, _z in lay["landings"] for p in ring]
                pts += [{"at": [float(p[0]), float(p[1])], "kind": "end", "id": e["id"]} for p in (e["start"], lay["end"])]
            if k in ("wall", "beam", "curtain", "separator") and e.get("start") and e.get("end"):
                a, b = [float(v) for v in e["start"][:2]], [float(v) for v in e["end"][:2]]
                pts += [{"at": a, "kind": "end", "id": e["id"]}, {"at": b, "kind": "end", "id": e["id"]}]
                line = walls.axis(e) if k == "wall" else [a, b]
                segs += [{"a": list(p), "b": list(q), "kind": k, "id": e["id"], **({"t": e["thickness"]} if k == "wall" else {})} for p, q in zip(line, line[1:])]
            elif k in ("slab", "space", "roof", "mass", "ceiling", "opening") and e.get("outline"):
                ring = [[float(v) for v in p[:2]] for p in e["outline"]]
                pts += [{"at": p, "kind": "corner", "id": e["id"]} for p in ring]
                segs += [{"a": ring[i], "b": ring[(i + 1) % len(ring)], "kind": "edge", "id": e["id"]} for i in range(len(ring))]
            elif k == "column" and e.get("at"):
                pts.append({"at": [float(v) for v in e["at"][:2]], "kind": "column", "id": e["id"]})
            elif k == "stair":
                from app.building import shapes

                for ring, _z in shapes.stair_layout(e, 0.0)["treads"]:
                    pts += [{"at": [float(p[0]), float(p[1])], "kind": "corner", "id": e["id"]} for p in ring[:4]]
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
