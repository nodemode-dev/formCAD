import json
import os
import re
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from app.building import detailing as DT
from app.building import model as M
from app.building import nc1 as NC
from app.building import rebar as RB
from app.building import steel as S
from app.core.outputs import OutputRefused, checked
from app.routers.building import FAILURES, _fail, edit, read

WORK = {
    "connections": "connection", "rule": "rule", "mesh": "mesh", "schedule/export": "schedule_export", "shape-codes": "shape_codes", "nc1": "nc1", "nc1/view": "nc1_view", "nc1/import": "nc1_import", "plates/dxf": "plates_dxf", "rebar/place": "rebar_place",
    "rebar/drawing": "rebar_drawing", "rebar/sets/{eid}/drag": "rebar_drag", "rebar/sets/{eid}": "rebar_change", "rebar/design": "rebar_design", "rebar/marks": "rebar_marks", "rebar/rules": "rebar_rules", "cuts": "cuts", "factors": "factors",
    "fabrication": "fabrication", "lists/export": "lists", "marks": "number", "cut-list": "cut_list", "part-sheets": "part_sheets", "set": "set_make", "set/issue": "set_issue", "sheet": "member_sheet", "package": "package", "assemblies": "assembly",
}


async def _named_right(request: Request) -> None:
    """Every value that is sent to a steel route has a name the route takes; a wrong one is refused before anything is done."""
    from app.building import steelnames

    if request.method not in ("POST", "PUT", "PATCH"):
        return
    tail = getattr(request.scope.get("route"), "path", "").partition("/building/steel/")[2]
    if tail not in WORK and tail != "autopilot":
        return
    try:
        v = json.loads(await request.body() or b"{}")
    except ValueError:
        return
    if not isinstance(v, dict):
        return
    try:
        if tail == "autopilot":
            steelnames.params.names(v, ("rules",), "the joints")
            steelnames.check("autopilot", v.get("rules") or {})
        else:
            steelnames.check(WORK[tail], v)
    except M.BuildingError as err:
        raise HTTPException(400, str(err))


router = APIRouter(tags=["steel"], dependencies=[Depends(_named_right)])


class Body(BaseModel):
    model_config = {"extra": "allow"}


class RuleBody(BaseModel):
    template: Optional[dict[str, Any]] = None
    like: str = ""
    column_profile: str = ""
    beam_profile: str = ""


class MeshBody(BaseModel):
    slab: str
    spacing: float = 200.0
    diameter: float = 12.0
    cover: float = 30.0
    layer: str = "bottom"
    trim: bool = False
    trim_bars: int = 0


class PathBody(BaseModel):
    path: str


class ListsBody(PathBody):
    stock: Optional[list[float]] = None
    saw: float = 5.0


class FactorBody(BaseModel):
    name: str = ""
    values: Optional[dict[str, Any]] = None


class PartsBody(BaseModel):
    paper: str = "A3"
    members: bool = True


class Nc1Body(BaseModel):
    folder: str
    ids: list[str] = []


class PackageBody(BaseModel):
    folder: str
    anyway: bool = False


class AutoBody(BaseModel):
    rules: Optional[dict[str, Any]] = None


class ViewBody(BaseModel):
    path: str = ""
    id: str = ""
    piece: str = ""


class TableBody(BaseModel):
    table: str


class ExportBody(BaseModel):
    path: str
    table: str = ""


def _guard(path: str) -> None:
    from app.core import reach

    why = reach.refusal(path)
    if why:
        raise HTTPException(403, why)


def _folder(path: str) -> None:
    try:
        os.makedirs(path, exist_ok=True)
    except OSError as err:
        raise S.SteelError("The folder %s cannot be made: %s." % (path, err.strerror or err))


@router.get("/steel/profiles")
def profiles() -> dict:
    from app.building import steelsections

    cat = S.catalogue()
    return {"profiles": [{"name": k, "family": steelsections.family(k), **{x: v[x] for x in ("kind", "d", "w", "mass", "own") if x in v}} for k, v in sorted(cat.items())]}


@router.post("/docs/{doc_id}/building/steel/connections")
def add_connection(doc_id: str, body: Body) -> dict:
    def run(h, d):
        cn = M.add(h, {**(body.model_extra or {}), "kind": "connection"})
        return {**cn, "copes": DT.cut_for(h, cn)}

    return edit(doc_id, "BCONNECT", run)


@router.post("/docs/{doc_id}/building/steel/rule")
def rule(doc_id: str, body: RuleBody) -> dict:
    def run(h, d):
        tpl = dict(body.template or {})
        if body.like:
            src = M.get(h, body.like)
            if src["kind"] != "connection":
                raise S.SteelError("Copy from a connection.")
            tpl = {"type": src["type"], "bolts": src["bolts"], "plate": src["plate"], "weld": src["weld"]}
        if not tpl:
            raise S.SteelError("Give a template connection, or the id of one to copy to similar joints.")
        tpl["when"] = {"column_profile": body.column_profile, "beam_profile": body.beam_profile}
        made = S.apply_rule(h, tpl)
        return {"made": [m["id"] for m in made], "joints": len(S.joints(h))}

    return edit(doc_id, "BCONNECTRULE", run)


@router.post("/docs/{doc_id}/building/steel/mesh")
def mesh(doc_id: str, body: MeshBody) -> dict:
    if body.layer not in ("bottom", "top"):
        raise HTTPException(400, "A mesh layer is bottom or top.")
    return edit(doc_id, "BREBAR", lambda h, d: [e["id"] for e in S.mesh_for(h, body.slab, body.spacing, body.diameter, body.cover, body.layer, body.trim, body.trim_bars)])


@router.post("/docs/{doc_id}/building/steel/rebar/cut-openings")
def rebar_cut_openings(doc_id: str) -> dict:
    from app.building import rebarvoids

    return edit(doc_id, "BREBAR", lambda h, d: rebarvoids.recut(h))


@router.post("/docs/{doc_id}/building/steel/rebar/follow")
def rebar_follow(doc_id: str) -> dict:
    from app.building import rebarfollow

    return edit(doc_id, "BREBAR", lambda h, d: rebarfollow.follow(h))


@router.get("/rebar/shape-tables")
def shape_tables() -> dict:
    return {"default": S.DEFAULT_TABLE, "classes": list(S.SHAPE_CLASSES),
            "tables": [{k: t.get(k) for k in ("id", "name", "status", "note", "source", "classes")} for t in S.shape_tables().values()]}


@router.post("/rebar/shape-tables/import")
def shape_table_import(body: PathBody) -> dict:
    _guard(body.path)
    try:
        return S.import_shape_table(body.path)
    except S.SteelError as err:
        raise HTTPException(400, str(err))


@router.delete("/rebar/shape-tables/{tid}")
def shape_table_remove(tid: str) -> dict:
    try:
        S.remove_shape_table(tid)
    except S.SteelError as err:
        raise HTTPException(404, str(err))
    return {"removed": tid}


@router.post("/docs/{doc_id}/building/steel/shape-codes")
def set_shape_codes(doc_id: str, body: TableBody) -> dict:
    if body.table not in S.shape_tables():
        raise HTTPException(404, "No shape code table %s." % body.table)

    def run(h, d):
        h["project"]["shape_codes"] = body.table
        return body.table

    return edit(doc_id, "BPROJECT", run)


@router.get("/docs/{doc_id}/building/steel/schedule")
def schedule(doc_id: str, table: str = "") -> dict:
    return read(doc_id, lambda h, d: {**S.bending_schedule(h, table), "model_total_m": round(S.model_rebar_length(h), 3), "cover": S.cover_check(h), "congestion": S.congestion(h)})


@router.post("/docs/{doc_id}/building/steel/schedule/export")
def schedule_export(doc_id: str, body: ExportBody) -> dict:
    try:
        target = checked(body.path, (".csv", ".xlsx"), ".xlsx")
    except OutputRefused as err:
        raise HTTPException(400, str(err))
    _guard(target)

    def run(h, d):
        from app.review import store as RS

        s = S.bending_schedule(h, body.table)
        head = ["Member", "Bar mark", "Type and size", "Number", "Length m", "Shape code", "Total m", "Mass kg", "Longer than stock"] + ["%s mm" % k for k in s["letters"]]
        rows = [head] + [[r["member"], r["mark"], r["size_name"], r["number"], r["length_m"], r["shape"], r["total_m"], r["mass_kg"], "yes" if r["long"] else "", *(r["dims"].get(k, "") for k in s["letters"])] for r in s["rows"]]
        rows.append(["", "Total", "", sum(r["number"] for r in s["rows"]), "", "", s["total_m"], s["mass_kg"], ""])
        rows += [["", "Size H%d" % g["size"], "", g["number"], "", "", g["total_m"], g["mass_kg"], ""] for g in s["by_size"]]
        rows += [["", "Couplers H%d" % c["size"], "", c["number"], "", "", "", "", ""] for c in s["couplers"]]
        rows[len(s["rows"]) + 1].append(s["length_rule"])
        RS.write_rows(target, rows, "Bending schedule")
        return {"path": target, "rows": len(s["rows"]), "total_m": s["total_m"]}

    return read(doc_id, run)


@router.post("/docs/{doc_id}/building/steel/nc1")
def nc1(doc_id: str, body: Nc1Body) -> dict:
    folder = os.path.abspath(os.path.expanduser(body.folder.strip()))
    _guard(folder)
    if not body.folder.strip() or not os.path.isdir(os.path.dirname(folder) or "/"):
        raise HTTPException(400, "Give a folder whose parent exists.")

    def run(h, d):
        _folder(folder)
        files, left = [], []
        for name, txt in NC.pieces(h, body.ids, h["project"].get("name") or "FormCAD", left):
            path = checked(os.path.join(folder, re.sub(r"[^A-Za-z0-9._-]", "_", name) + ".nc1"), (".nc1",))
            with open(path, "w", encoding="ascii", errors="replace") as fh:
                fh.write(txt)
            files.append(path)
        if not files:
            raise S.SteelError("; ".join("%s: %s" % (x["piece"], x["why"]) for x in left[:3]) or "No catalogue steel members or connections to write.")
        return {"folder": folder, "files": files, "left": left, "problems": DT.problems(h)[:20]}

    return read(doc_id, run)


@router.post("/docs/{doc_id}/building/steel/rebar/place")
def rebar_place(doc_id: str, body: Body) -> dict:
    v = dict(body.model_extra or {})
    host = str(v.pop("host", "") or "")
    return edit(doc_id, "BREBAR", lambda h, d: [e["id"] for e in RB.place(h, host, v)])


@router.post("/docs/{doc_id}/building/steel/rebar/drawing")
def rebar_drawing(doc_id: str, body: Body) -> dict:
    from app.building import rebarviews
    from app.routers import sheets as sheet_routes

    v = body.model_extra or {}
    return sheet_routes.edit(doc_id, "BREBARSHEET", lambda h, S: rebarviews.on_sheet(h, S, str(v.get("host") or ""), str(v.get("paper") or "")))


@router.get("/docs/{doc_id}/building/steel/rebar/sets/{eid}")
def rebar_grips(doc_id: str, eid: str) -> dict:
    from app.building import rebaredit

    return read(doc_id, lambda h, d: rebaredit.grips(h, eid))


@router.post("/docs/{doc_id}/building/steel/rebar/sets/{eid}/drag")
def rebar_drag(doc_id: str, eid: str, body: Body) -> dict:
    from app.building import rebaredit

    v = body.model_extra or {}
    return edit(doc_id, "BREBAREDIT", lambda h, d: rebaredit.drag(h, eid, str(v.get("grip") or "move"), v.get("by") or [0, 0, 0]))


@router.patch("/docs/{doc_id}/building/steel/rebar/sets/{eid}")
def rebar_change(doc_id: str, eid: str, body: Body) -> dict:
    from app.building import rebaredit

    v = body.model_extra or {}
    return edit(doc_id, "BREBAREDIT", lambda h, d: rebaredit.change(h, eid, v.get("spacing"), v.get("diameter")))


@router.post("/docs/{doc_id}/building/steel/rebar/design")
def rebar_design(doc_id: str, body: Body) -> dict:
    from app.building import rebardesign
    from app.structure import frame as F

    v = body.model_extra or {}
    return edit(doc_id, "BREBARDESIGN", lambda h, d: rebardesign.place(h, F.header(d.drawing), list(v.get("members") or []), str(v.get("result") or "")))


@router.post("/docs/{doc_id}/building/steel/rebar/marks")
def rebar_marks(doc_id: str, body: Body) -> dict:
    return edit(doc_id, "BREBARMARK", lambda h, d: RB.auto_marks(h, str((body.model_extra or {}).get("prefix") or "")))


@router.get("/docs/{doc_id}/building/steel/rebar/rules")
def rebar_rules(doc_id: str) -> dict:
    return read(doc_id, lambda h, d: RB.rules(h))


@router.put("/docs/{doc_id}/building/steel/rebar/rules")
def rebar_set_rules(doc_id: str, body: Body) -> dict:
    return edit(doc_id, "BREBARRULES", lambda h, d: RB.set_rules(h, body.model_extra or {}))


@router.get("/docs/{doc_id}/building/steel/rebar/checks")
def rebar_checks(doc_id: str) -> dict:
    return read(doc_id, lambda h, d: {"rules": RB.rule_check(h), "cover": RB.cover_check(h)})


@router.post("/docs/{doc_id}/building/steel/cuts")
def member_cuts(doc_id: str, body: Body) -> dict:
    v = body.model_extra or {}

    def run(h, d):
        e = M.get(h, str(v.get("member") or ""))
        if e["kind"] not in ("column", "beam"):
            raise S.SteelError("Cuts go on a column or a beam.")
        cur = list(e.get("cuts") or [])
        if v.get("clear"):
            cur = [c for c in cur if c["type"] == "drill" and v["clear"] != "all"]
        if isinstance(v.get("cuts"), list):
            cur = v["cuts"]
        if isinstance(v.get("add"), dict):
            cur.append(v["add"])
        e["cuts"] = DT.norm_cuts(cur)
        return {"member": e["id"], "cuts": e["cuts"]}

    return edit(doc_id, "BCUTS", run)


@router.get("/steel/connection-types")
def connection_types() -> dict:
    return {"types": [{"id": t, "label": DT.LABELS[t], "members": 1 if t in DT.SINGLE else 2} for t in DT.TYPES], "cuts": list(DT.CUTS), "rules": DT.DEFAULT_RULES}


@router.post("/docs/{doc_id}/building/steel/autopilot")
def autopilot(doc_id: str, body: AutoBody) -> dict:
    return edit(doc_id, "BAUTOCONNECT", lambda h, d: DT.autopilot(h, body.rules))


@router.get("/docs/{doc_id}/building/steel/checks")
def checks(doc_id: str) -> dict:
    def run(h, d):
        rows = DT.checks(h)
        return {"rows": rows, "failing": sum(1 for r in rows if not r["ok"]), "connections": sum(1 for e in h["elements"].values() if e["kind"] == "connection")}

    return read(doc_id, run)


@router.get("/docs/{doc_id}/building/steel/strength")
def strength_checks(doc_id: str) -> dict:
    from app.building import strength

    def run(h, d):
        rows = strength.all_rows(h)
        f = strength.factors(h)
        return {"rows": rows, "failing": sum(1 for r in rows if not r["ok"]), "basis": "EN 1993-1-8 design resistances with the factors named here, from the design forces entered on each connection", "basis_id": "en1993_1_8_named_factors",
                "factors": f, "left_out": strength.left_out(h)}

    return read(doc_id, run)


@router.get("/steel/connection-factors")
def connection_factors() -> dict:
    from app.building import strength

    return {"recommended": strength.RECOMMENDED, "sets": [{"name": k, "values": v} for k, v in strength.factor_sets().items()],
            "fields": [{"id": k, "label": strength.WORDS[k], "min": strength.LIMITS[k][0], "max": strength.LIMITS[k][1]} for k in strength.FACTORS]}


@router.put("/steel/connection-factors")
def save_connection_factors(body: FactorBody) -> dict:
    from app.building import strength

    try:
        return strength.save_factors(body.name, body.values or {})
    except M.BuildingError as err:
        raise HTTPException(400, str(err))


@router.delete("/steel/connection-factors")
def drop_connection_factors(name: str) -> dict:
    from app.building import strength

    try:
        strength.drop_factors(name)
    except KeyError as err:
        raise HTTPException(404, str(err.args[0]))
    return {"removed": name}


@router.post("/docs/{doc_id}/building/steel/factors")
def use_connection_factors(doc_id: str, body: FactorBody) -> dict:
    from app.building import strength

    return edit(doc_id, "BFACTORS", lambda h, d: strength.use_factors(h, body.name, body.values))


@router.get("/docs/{doc_id}/building/steel/fabrication")
def fabrication_settings(doc_id: str) -> dict:
    return read(doc_id, lambda h, d: {"project": NC.fab_defaults(h), "marking": list(NC.MARKING)})


@router.post("/docs/{doc_id}/building/steel/fabrication")
def set_fabrication(doc_id: str, body: Body) -> dict:
    v = dict(body.model_extra or {})
    ids = [str(x) for x in v.pop("ids", None) or []]
    return edit(doc_id, "BFABRICATION", lambda h, d: NC.set_fab(h, ids, v))


@router.get("/docs/{doc_id}/building/steel/lists")
def steel_lists(doc_id: str) -> dict:
    from app.building import fabrication

    return read(doc_id, lambda h, d: fabrication.lists(h))


@router.post("/docs/{doc_id}/building/steel/lists/export")
def steel_lists_export(doc_id: str, body: ListsBody) -> dict:
    from app.building import fabrication
    from app.doc import xlsxwrite

    try:
        target = checked(body.path, (".xlsx",), ".xlsx")
    except OutputRefused as err:
        raise HTTPException(400, str(err))
    _guard(target)

    def run(h, d):
        xlsxwrite.write(target, fabrication.tables(h, body.stock, body.saw))
        return {"path": target, "totals": fabrication.lists(h)["totals"]}

    return read(doc_id, run)


@router.post("/docs/{doc_id}/building/steel/marks")
def number_parts(doc_id: str, body: Body) -> dict:
    from app.building import steelmarks

    v = body.model_extra or {}
    if v.get("member"):
        return edit(doc_id, "BSTEELMARK", lambda h, d: steelmarks.set_mark(h, str(v["member"]), str(v.get("mark") or "")))
    if v.get("remove"):
        return edit(doc_id, "BSTEELMARK", lambda h, d: steelmarks.forget(h))
    return edit(doc_id, "BSTEELMARK", lambda h, d: steelmarks.number(h, bool(v.get("again"))))


@router.get("/docs/{doc_id}/building/steel/marks")
def part_marks(doc_id: str) -> dict:
    from app.building import steelmarks

    def run(h, d):
        N = steelmarks.numbers(h)
        return {"numbered": N["numbered"], "changed": N["changed"], "refused": N["refused"], "parts":[{"mark": g["mark"], "what": g["what"], "size": g["size"], "count": g["count"], "names": [w["name"] for w in g["where"]]} for g in N["parts"]],
                "assemblies": [{k: g[k] for k in ("mark", "main", "parts", "count", "ids")} for g in N["assemblies"]]}

    return read(doc_id, run)


@router.post("/docs/{doc_id}/building/steel/cut-list")
def cut_list(doc_id: str, body: Body) -> dict:
    from app.building import fabrication

    v = body.model_extra or {}
    return read(doc_id, lambda h, d: fabrication.cutting(h, v.get("stock"), v.get("saw", 5.0)))


@router.post("/docs/{doc_id}/building/steel/part-sheets")
def part_sheets(doc_id: str, body: PartsBody) -> dict:
    from app.building import fabrication
    from app.routers import sheets as sheet_routes

    return sheet_routes.edit(doc_id, "BPARTSHEETS", lambda h, S: fabrication.part_sheets(h, S, body.paper, body.members))


def _set(fn):
    """Runs on the building and its sheets as one step that is undone as one step."""
    from app.building import designer
    from app.building import sheets as SH

    def run(h, d):
        S_ = SH.header(d.drawing)
        designer.DOC.set(d)
        out = fn(h, S_)
        SH.save(d.drawing, S_)
        return out

    return run


@router.post("/docs/{doc_id}/building/steel/set")
def drawing_set(doc_id: str, body: Body) -> dict:
    from app.building import steelset

    v = body.model_extra or {}
    return edit(doc_id, "BSTEELSET", _set(lambda h, S_: steelset.make(h, S_, str(v.get("paper") or ""), bool(v.get("parts", True)))))


@router.post("/docs/{doc_id}/building/steel/sheet")
def member_sheet(doc_id: str, body: Body) -> dict:
    from app.building import steelset

    v = body.model_extra or {}
    return edit(doc_id, "BSTEELSHEET", _set(lambda h, S_: steelset.one(h, S_, str(v.get("member") or ""), str(v.get("type") or "assembly"))))


@router.get("/docs/{doc_id}/building/steel/set")
def drawing_set_status(doc_id: str) -> dict:
    from app.building import designer, steelset
    from app.building import sheets as SH

    def run(h, d):
        designer.DOC.set(d)
        return steelset.status(h, SH.header(d.drawing))

    return read(doc_id, run)


@router.post("/docs/{doc_id}/building/steel/set/issue")
def drawing_set_issue(doc_id: str, body: Body) -> dict:
    from app.building import steelset

    v = body.model_extra or {}
    return edit(doc_id, "BSTEELISSUE", _set(lambda h, S_: steelset.issue(h, S_, str(v.get("text") or ""), str(v.get("by") or ""), str(v.get("date") or ""), bool(v.get("anyway")))))


@router.post("/docs/{doc_id}/building/steel/package")
def shop_package(doc_id: str, body: PackageBody) -> dict:
    from app.building import designer, steelset
    from app.building import sheets as SH

    folder = os.path.abspath(os.path.expanduser(body.folder.strip()))
    _guard(folder)
    if not body.folder.strip() or not os.path.isdir(os.path.dirname(folder) or "/"):
        raise HTTPException(400, "Give a folder whose parent exists.")

    def run(h, d):
        designer.DOC.set(d)
        return steelset.package(h, SH.header(d.drawing), folder, body.anyway)

    return read(doc_id, run)


@router.post("/docs/{doc_id}/building/steel/assemblies")
def add_assembly(doc_id: str, body: Body) -> dict:
    from app.building import steelstairs

    return edit(doc_id, "BSTEELSTAIR", lambda h, d: steelstairs.place(h, body.model_extra or {}))


@router.delete("/docs/{doc_id}/building/steel/assemblies/{mark}")
def remove_assembly(doc_id: str, mark: str) -> dict:
    from app.building import steelstairs

    return edit(doc_id, "BSTEELSTAIR", lambda h, d: steelstairs.remove(h, mark))


@router.get("/docs/{doc_id}/building/steel/connections/{cid}")
def connection_parts(doc_id: str, cid: str) -> dict:
    def run(h, d):
        cn = M.get(h, cid)
        if cn["kind"] != "connection":
            raise S.SteelError("%s is not a connection." % cid)
        P = DT.all_parts(h).get(cid) or DT.parts(h, cn)
        plates = [{"name": p["name"], "size": "PL%g x %d x %d" % (p["t"], round(p["w"]), round(p["h"])), "holes": len(p["holes"]), "mass_kg": round(DT.plate_mass(p), 2), "shaped": bool(p["outline"])} for p in P["plates"]]
        angles = [{"name": a["name"], "size": "L%gx%gx%g x %d" % (a["la"], a["lb"], a["t"], round(a["L"])), "holes": len(a["holes_a"]) + len(a["holes_b"])} for a in P["angles"]]
        welds = [{"part": w["part"], "on": w["on"], "symbol": "%s z%g%s" % (w["kind"], w["a"], " both sides" if w["both"] else ""), "length_mm": round(w["length"])} for w in P["welds"]]
        return {"id": cid, "type": cn["type"], "label": DT.LABELS[cn["type"]], "plates": plates, "angles": angles, "bolts": DT.bolt_list(h, cn), "welds": welds, "set": {k: cn[k] for k in ("type", "members", "end", "bolts", "plate", "weld")},
                "holes": {k: len(v) for k, v in P["holes"].items()}, "trims": P["trims"]}

    return read(doc_id, run)


@router.post("/docs/{doc_id}/building/steel/nc1/import")
def nc1_import(doc_id: str, body: Body) -> dict:
    from app.building import ncread

    v = body.model_extra or {}
    paths = v.get("paths") or ([v["path"]] if v.get("path") else [])
    if not isinstance(paths, list) or not paths:
        raise HTTPException(400, "Name the NC1 files, or a folder that holds them.")
    try:
        files = ncread.read_files(paths, _guard)
    except (NC.Nc1Error, OSError) as err:
        raise HTTPException(400, str(err))
    return edit(doc_id, "BNC1IN", lambda h, d: ncread.bring(h, files, str(v.get("storey") or ""), v.get("at"), bool(v.get("copies", True))))


@router.post("/docs/{doc_id}/building/steel/nc1/view")
def nc1_view(doc_id: str, body: ViewBody) -> dict:
    if body.path:
        p = os.path.abspath(os.path.expanduser(body.path.strip()))
        _guard(p)
        if not os.path.isfile(p) or os.path.getsize(p) > 4 << 20:
            raise HTTPException(400, "Give an NC1 file of at most 4 MB.")
        with open(p, encoding="latin-1") as fh:
            txt = fh.read()
        try:
            parsed = NC.parse(txt)
        except NC.Nc1Error as err:
            raise HTTPException(400, str(err))
        return {"svg": NC.svg(parsed), "summary": NC.summary(parsed), "source": p}

    def run(h, d):
        from app.building import steelmarks

        piece = steelmarks.numbers(h)["of"].get(body.piece, body.piece)
        got = [t for n, t in NC.pieces(h, [body.id] if body.id else None, h["project"].get("name") or "FormCAD") if not piece or n == piece]
        if not got:
            raise S.SteelError("No NC1 piece for %s." % (body.piece or body.id or "the model"))
        parsed = NC.parse(got[0])
        return {"svg": NC.svg(parsed), "summary": NC.summary(parsed), "text": got[0], "pieces": len(got)}

    return read(doc_id, run)


@router.post("/docs/{doc_id}/building/steel/plates/dxf")
def plates_dxf(doc_id: str, body: Nc1Body) -> dict:
    folder = os.path.abspath(os.path.expanduser(body.folder.strip()))
    _guard(folder)
    if not body.folder.strip() or not os.path.isdir(os.path.dirname(folder) or "/"):
        raise HTTPException(400, "Give a folder whose parent exists.")

    def run(h, d):
        _folder(folder)
        files = []
        for cid, P in sorted(DT.all_parts(h).items()):
            if body.ids and cid not in body.ids:
                continue
            for pl in P["plates"]:
                path = checked(os.path.join(folder, re.sub(r"[^A-Za-z0-9._-]", "_", pl["name"]) + ".dxf"), (".dxf",))
                files.append(NC.plate_dxf(pl, path))
        if not files:
            raise S.SteelError("No connection plates to write.")
        return {"folder": folder, "files": files}

    return read(doc_id, run)


@router.post("/docs/{doc_id}/building/steel/sequence")
def sequence(doc_id: str) -> dict:
    return edit(doc_id, "BSEQUENCE", lambda h, d: {"steps": S.sequence(h)})


@router.get("/docs/{doc_id}/building/steel/analytical")
def analytical(doc_id: str) -> dict:
    return read(doc_id, lambda h, d: S.analytical(h))


@router.post("/docs/{doc_id}/building/steel/analytical/export")
def analytical_export(doc_id: str, body: PathBody) -> dict:
    try:
        target = checked(body.path, (".json",), ".json")
    except OutputRefused as err:
        raise HTTPException(400, str(err))
    _guard(target)

    def run(h, d):
        a = S.analytical(h)
        with open(target, "w", encoding="utf-8") as fh:
            json.dump({"format": "formcad-analytical", "version": 1, **a}, fh, indent=1)
        return {"path": target, "nodes": len(a["nodes"]), "members": len(a["members"])}

    return read(doc_id, run)
