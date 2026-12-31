import os
import uuid
from collections import OrderedDict
from typing import Any, Optional

import numpy as np
from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel

from app.bim import federation
from app.core import textfile
from app.core.outputs import OutputRefused, checked
from app.routers import civil
from app.routers.bim import _edit, _guard, _read
from app.services import bim
from app.site import align as A
from app.site import exchange
from app.site import follow as F
from app.site import grading as G
from app.site import store as S
from app.site import terrain as TR
from app.site import tin as T

router = APIRouter(tags=["site"])
router.include_router(civil.router)
MODEL_ID = "S"
_mesh_cache: "OrderedDict[tuple, dict]" = OrderedDict()


class Body(BaseModel):
    model_config = {"extra": "allow"}


class PathBody(BaseModel):
    path: str
    name: str = ""


class ShowBody(BaseModel):
    contours: Optional[bool] = None
    slopes: Optional[bool] = None
    bands: Optional[bool] = None
    contour: Optional[float] = None


class CorridorBody(BaseModel):
    alignment: str
    surface: str = ""
    assembly: dict[str, Any] = {}
    step: float = 5000.0


class RainBody(BaseModel):
    surface: str = ""
    cell: float = 1000.0
    pond: float = 50.0


class RouteBody(BaseModel):
    surface: str = ""
    start: list[float]
    end: list[float]
    max_slope: float = 15.0
    cell: float = 2000.0


class IfcBody(BaseModel):
    path: str
    link: bool = False


def _site(doc) -> dict:
    return S.header(doc.drawing)


def _surface(St: dict, sid: str) -> str:
    sid = sid or next(iter(St["surfaces"]), "")
    if sid not in St["surfaces"]:
        raise KeyError("Add a surface first." if not sid else "No surface %s." % sid)
    return sid


def summary_of(St: dict) -> dict:
    from app.site import geodesy as Z
    from app.site import pack
    from app.site import parking as K

    pts = list((St.get("points") or {}).values())
    water = St.get("water") or {}
    return {"schema": St["schema"], "clouds": [{**c, "missing": not S.cloud_stem(c)} for c in St["clouds"].values()], "surfaces": [{**S.summary_surface(s), "visible": not s.get("hidden"), "live": bool(s.get("live"))} for s in St["surfaces"].values()],
            "alignments": [{"id": k, "name": a["name"], "stations": A.stations(a), "elements": a["elements"], "profile": a["profile"], "start": a["start"], "bearing": a["bearing"]} for k, a in St["alignments"].items()],
            "corridors": [{"id": c["id"], "alignment": c["alignment"], "triangles": pack.count(c["mesh_t"]), "volumes": c.get("volumes"), "misses": c.get("misses", 0), "junction": bool(c.get("junction")), "regions": c.get("regions"), "targets": c.get("targets")} for c in St["corridors"].values()],
            "junctions": [{k: j[k] for k in ("id", "name", "main", "side", "radius", "blend", "steepest_percent", "misses")} for j in (St.get("junctions") or {}).values()],
            "offsets": [{k: o[k] for k in ("id", "alignment", "offset", "widen")} for o in (St.get("offsets") or {}).values()],
            "parcels": [{"id": p["id"], "name": p["name"], "number": p["number"], "kind": p.get("kind", "lot"), "front": bool(p.get("front")), "area_m2": round(civil.L.true_area(p), 2)} for p in (St.get("parcels") or {}).values()],
            "parking": [K.summary(p) for p in (St.get("parking") or {}).values()], "maps": [{k: m[k] for k in ("id", "name", "count")} for m in (St.get("maps") or {}).values()],
            "water": {"nodes": list((water.get("nodes") or {}).values()), "links": list((water.get("links") or {}).values()), "formula": water.get("formula", "hw"), "pattern": water.get("pattern") or []},
            "geo": Z.describe(St), "idf": St.get("idf"), "point_count": len(pts),
            "pads": list(St["pads"].values()), "structures": list(St["structures"].values()), "pipes": list(St["pipes"].values()),
            "routes": [{k: r[k] for k in ("id", "length_m", "cost")} for r in St["routes"].values()],
            "gradings": [{k: g[k] for k in ("id", "name", "surface", "closed", "cut_slope", "fill_slope", "fails")} for g in (St.get("gradings") or {}).values()],
            "points": pts[:2000],
            "rain": None if not St.get("rain") else {k: St["rain"][k] for k in ("cell", "pond_volume_m3")} | {"ponds": len(St["rain"]["ponds"]), "paths": len(St["rain"]["paths"])},
            "contour": St["contour"], "show": St["show"]}


def has_site(doc) -> bool:
    St = doc.drawing.header.get(S.HEADER) or {}
    return any(St.get(k) for k in ("surfaces", "corridors", "structures", "pads", "routes", "gradings"))


def arrays(doc) -> dict:
    raw = doc.drawing.header.get(S.HEADER)
    hit = _mesh_cache.get(doc.id)
    if hit is None or hit[0] is not raw:
        hit = (raw, {**S.mesh(_site(doc)), "stamp": uuid.uuid4().hex})
        _mesh_cache[doc.id] = hit
        while len(_mesh_cache) > 4:
            _mesh_cache.popitem(last=False)
    return hit[1]


def _anchor(St: dict) -> list:
    out = [[*a["start"], (a.get("profile") or [[0, 0.0]])[0][1]] for a in St["alignments"].values()]
    out += [[p["x"], p["y"], p["z"]] for p in list((St.get("points") or {}).values())[:1000]]
    out += [[*p["ring"][0], 0.0] for p in (St.get("parcels") or {}).values()] + [[*p["outline"][0], 0.0] for p in (St.get("parking") or {}).values()]
    out += [q for c in St["clouds"].values() for q in c.get("bbox") or []]
    return out + [[*n["at"], n["z"]] for n in ((St.get("water") or {}).get("nodes") or {}).values()]


def _change(doc_id: str, label: str, fn):
    def run(h, doc):
        St = _site(doc)
        out = fn(St, doc, h)
        S.save(doc.drawing, St)
        F.sections(doc, St)
        if h.get("origin") is None:
            a = S.mesh(St)
            if not len(a["verts"]):
                a = {**a, "verts": np.asarray(_anchor(St), float).reshape(-1, 3)}
            if len(a["verts"]):
                federation.ensure_origin(h, a)
        return out

    try:
        return _edit(doc_id, label, run)
    except T.SiteError as err:
        raise HTTPException(400, str(err))


def _get(doc_id: str, fn):
    try:
        return _read(doc_id, lambda h, doc: fn(_site(doc), doc, h))
    except T.SiteError as err:
        raise HTTPException(400, str(err))


@router.get("/docs/{doc_id}/site")
def site_summary(doc_id: str) -> dict:
    return _get(doc_id, lambda St, d, h: {**summary_of(St), "stamp": civil._cached(d, "stamp", lambda: uuid.uuid4().hex)})


@router.post("/docs/{doc_id}/site/clouds")
def add_cloud(doc_id: str, body: PathBody) -> dict:
    _guard(body.path)
    return _change(doc_id, "SITECLOUD", lambda St, d, h: S.add_cloud(St, d.id, body.path, body.name))


@router.get("/docs/{doc_id}/site/clouds/{cid}/points")
def cloud_points(doc_id: str, cid: str) -> Response:
    def run(St, doc, h):
        p = S.cloud_points(St, cid)
        o = np.asarray(h["origin"] or p.min(axis=0), float)
        z = p[:, 2]
        t = np.clip((z - z.min()) / max(float(z.max() - z.min()), 1e-9), 0.0, 1.0)
        return np.column_stack([(p - o), t]).astype(np.float32).tobytes()

    return Response(content=_get(doc_id, run), media_type="application/octet-stream", headers={"Cache-Control": "no-store"})


@router.delete("/docs/{doc_id}/site/{kind}/{oid}")
def remove(doc_id: str, kind: str, oid: str) -> dict:
    if kind not in ("clouds", "surfaces", "alignments", "corridors", "pads", "structures", "pipes", "routes", "gradings", "points", "parcels", "parking", "maps", "offsets", "junctions"):
        raise HTTPException(404, "No such site collection.")

    def run(St, d, h):
        if kind == "junctions":
            out = civil.J.remove(St, oid)
            civil.J.follow(St)
            return out
        St.setdefault(kind, {})
        if oid not in St[kind]:
            raise KeyError("No %s %s." % (kind[:-1], oid))
        if kind == "alignments":
            used = [j["id"] for j in (St.get("junctions") or {}).values() if oid in (j["main"], j["side"])]
            if used:
                raise T.SiteError("Alignment %s belongs to junction %s; remove the junction first." % (oid, used[0]))
            for cid in [k for k, c in St["corridors"].items() if c["alignment"] == oid]:
                del St["corridors"][cid]
            for k in [k for k, o in (St.get("offsets") or {}).items() if o["alignment"] == oid]:
                del St["offsets"][k]
        if kind == "corridors" and St[kind][oid].get("junction"):
            raise T.SiteError("Corridor %s is part of a junction; remove the junction first." % oid)
        gone = St[kind].pop(oid)
        if kind == "surfaces" and gone.get("live") in St["surfaces"]:
            St["surfaces"][gone["live"]]["hidden"] = False
        if kind in ("alignments", "corridors"):
            civil.J.follow(St)
        if kind == "structures":
            for pid in [p for p, v in St["pipes"].items() if oid in (v["from"], v["to"])]:
                del St["pipes"][pid]
        return {"removed": oid}

    return _change(doc_id, "SITEDEL", run)


@router.post("/docs/{doc_id}/site/surfaces")
def add_surface(doc_id: str, body: Body) -> dict:
    raw = body.model_extra or {}
    if raw.get("path"):
        _guard(str(raw["path"]))
    return _change(doc_id, "SITETIN", lambda St, d, h: S.add_surface(St, d.id, raw))


@router.get("/docs/{doc_id}/site/surfaces/{sid}/contours")
def contours(doc_id: str, sid: str, interval: float = 1000.0) -> dict:
    return _get(doc_id, lambda St, d, h: {"surface": sid, "interval": interval, "levels": T.contours(S.tin_of(St, sid), interval)})


@router.get("/docs/{doc_id}/site/surfaces/{sid}/slopes")
def slopes(doc_id: str, sid: str) -> dict:
    def run(St, d, h):
        tin = S.tin_of(St, sid)
        return {"surface": sid, "arrows": T.slopes(tin, max(1, len(tin["tris"]) // 400))}

    return _get(doc_id, run)


@router.post("/docs/{doc_id}/site/show")
def show(doc_id: str, body: ShowBody) -> dict:
    def run(St, d, h):
        for k in ("contours", "slopes", "bands"):
            v = getattr(body, k)
            if v is not None:
                St["show"][k] = bool(v)
        if body.contour is not None:
            if not 10.0 <= body.contour <= 100000.0:
                raise T.SiteError("A contour interval is 10 mm to 100 m.")
            St["contour"] = float(body.contour)
        return {"show": St["show"], "contour": St["contour"]}

    return _change(doc_id, "SITESHOW", run)


@router.post("/docs/{doc_id}/site/alignments")
def add_alignment(doc_id: str, body: Body) -> dict:
    def run(St, d, h):
        al = A.norm(body.model_extra or {})
        aid = S.new_id(St, "AL")
        St["alignments"][aid] = al
        return {"id": aid, "stations": A.stations(al)}

    return _change(doc_id, "SITEALIGN", run)


@router.put("/docs/{doc_id}/site/alignments/{aid}")
def set_alignment(doc_id: str, aid: str, body: Body) -> dict:
    def run(St, d, h):
        return civil.alignment_save(St, {**(body.model_extra or {}), "id": aid}, d)

    return _change(doc_id, "SITEALIGN", run)


@router.get("/docs/{doc_id}/site/alignments/{aid}")
def alignment(doc_id: str, aid: str, step: float = 5000.0, surface: str = "") -> dict:
    def run(St, d, h):
        al = St["alignments"].get(aid)
        if al is None:
            raise KeyError("No alignment %s." % aid)
        tin = S.tin_of(St, surface or next(iter(St["surfaces"]))) if (surface or St["surfaces"]) else None
        pts = A.walk(al, max(step, 500.0))
        return {"id": aid, "stations": A.stations(al), "grades": A.grades(al), "curves": A.curves(al), "axis": [[p["sta"], p["x"], p["y"]] for p in pts], "profile": A.ground_profile(al, tin, max(step, 500.0))}

    return _get(doc_id, run)


@router.post("/docs/{doc_id}/site/corridors")
def add_corridor(doc_id: str, body: CorridorBody) -> dict:
    def run(St, d, h):
        return civil.C.make(St, {"alignment": body.alignment, "surface": body.surface, "assembly": body.assembly, "step": body.step})

    return _change(doc_id, "SITECORR", run)


class RoadBody(BaseModel):
    model_config = {"extra": "allow"}


def _al(St: dict, aid: str) -> dict:
    al = St["alignments"].get(aid)
    if al is None:
        raise KeyError("No alignment %s." % aid)
    return al


@router.post("/docs/{doc_id}/site/alignments/{aid}/check")
def alignment_check(doc_id: str, aid: str, body: RoadBody) -> dict:
    from app.site import roads as R

    v = body.model_extra or {}
    return _get(doc_id, lambda St, d, h: R.design_check(_al(St, aid), float(v.get("speed", 80)), float(v.get("e_max", 8.0)), float(v.get("friction", 0.15)), float(v.get("jerk", 0.3)), float(v.get("max_grade", 8.0))))


@router.post("/docs/{doc_id}/site/alignments/{aid}/equations")
def alignment_equations(doc_id: str, aid: str, body: RoadBody) -> dict:
    from app.site import roads as R

    v = body.model_extra or {}
    return _change(doc_id, "SITEALIGN", lambda St, d, h: R.set_equations(_al(St, aid), list(v.get("equations") or [])))


@router.post("/docs/{doc_id}/site/alignments/{aid}/offset")
def alignment_offset(doc_id: str, aid: str, body: RoadBody) -> dict:
    from app.site import roads as R

    v = body.model_extra or {}

    def run(St, d, h):
        pts = R.offset_alignment(_al(St, aid), float(v.get("offset", 0.0)), v.get("widen"))
        oid = S.new_id(St, "OF")
        St.setdefault("offsets", {})[oid] = {"id": oid, "alignment": aid, "offset": float(v.get("offset", 0.0)), "widen": v.get("widen"), "points": pts}
        return {"id": oid, "points": len(pts), "end": pts[-1]}

    return _change(doc_id, "SITEALIGN", run)


@router.post("/docs/{doc_id}/site/corridors/regions")
def add_corridor_regions(doc_id: str, body: RoadBody) -> dict:
    v = body.model_extra or {}
    if not v.get("regions"):
        raise HTTPException(400, "A corridor needs at least one region with an assembly.")
    return _change(doc_id, "SITECORR", lambda St, d, h: civil.C.make(St, v))


@router.get("/docs/{doc_id}/site/corridors/{cid}/sections")
def corridor_sections(doc_id: str, cid: str) -> dict:
    def run(St, d, h):
        c = St["corridors"].get(cid)
        if c is None:
            raise KeyError("No corridor %s." % cid)
        return {"id": cid, "sections": civil.C.sections_of(c), "volumes": c.get("volumes")}

    return _get(doc_id, run)


@router.post("/docs/{doc_id}/site/structures/{sid}/catchment")
def structure_catchment(doc_id: str, sid: str, body: RoadBody) -> dict:
    v = body.model_extra or {}

    def run(St, d, h):
        s = St["structures"].get(sid)
        if s is None:
            raise KeyError("No structure %s." % sid)
        area, c = float(v.get("area_ha", 0.0)), float(v.get("c", 0.0))
        if area < 0 or not 0 <= c <= 1:
            raise T.SiteError("A catchment has an area of 0 or more hectares and a runoff coefficient from 0 to 1.")
        s["catchment"] = {"area_ha": area, "c": c}
        return s

    return _change(doc_id, "SITENET", run)


@router.post("/docs/{doc_id}/site/network/design")
def network_design(doc_id: str, body: RoadBody) -> dict:
    from app.site import roads as R

    v = body.model_extra or {}
    return _change(doc_id, "SITENET", lambda St, d, h: R.design_network(St, float(v.get("intensity") or 50.0),float(v.get("n", 0.013)), float(v.get("min_cover", 900.0)),
                                                                          float(v.get("min_slope", 0.5)), float(v.get("vmin", 0.6)), float(v.get("vmax", 3.0)), str(v.get("network") or ""),
                                                                          civil.Dr.curve(St, v["years"], bool(v.get("fitted"))) if v.get("years") else None, float(v.get("inlet_min") or 10.0),
                                                                          tail=float(v["tail_m"]) * 1000.0 if v.get("tail_m") not in (None, "") else None))


@router.post("/docs/{doc_id}/site/pads")
def add_pad(doc_id: str, body: Body) -> dict:
    return _change(doc_id, "SITEPAD", lambda St, d, h: S.add_pad(St, body.model_extra or {}))


@router.get("/docs/{doc_id}/site/pads/{pid}/volume")
def pad_volume(doc_id: str, pid: str) -> dict:
    return _get(doc_id, lambda St, d, h: S.pad_volume(St, pid))


@router.post("/docs/{doc_id}/site/pads/{pid}/balance")
def pad_balance(doc_id: str, pid: str, body: Body) -> dict:
    v = body.model_extra or {}
    return _change(doc_id, "SITEPADBAL", lambda St, d, h: TR.balance_pad(St, pid, float(v.get("target", 0.0))))


@router.post("/docs/{doc_id}/site/surfaces/{sid}/edit")
def surface_edit(doc_id: str, sid: str, body: Body) -> dict:
    def run(St, d, h):
        out = TR.edit_surface(St, sid, body.model_extra or {})
        civil.J.reground(St, sid)
        return out

    return _change(doc_id, "SITETINEDIT", run)


@router.post("/docs/{doc_id}/site/gradings")
def add_grading(doc_id: str, body: Body) -> dict:
    return _change(doc_id, "SITEGRADE", lambda St, d, h: G.grade(St, body.model_extra or {}))


@router.get("/docs/{doc_id}/site/gradings/{gid}/volume")
def grading_volume(doc_id: str, gid: str, cell: float = 0.0) -> dict:
    return _get(doc_id, lambda St, d, h: G.volumes(St, gid, cell))


@router.post("/docs/{doc_id}/site/gradings/{gid}/balance")
def grading_balance(doc_id: str, gid: str, body: Body) -> dict:
    v = body.model_extra or {}
    return _change(doc_id, "SITEGRADEBAL", lambda St, d, h: G.balance(St, gid, float(v.get("target", 0.0))))


@router.post("/docs/{doc_id}/site/gradings/{gid}/paste")
def grading_paste(doc_id: str, gid: str, body: Body) -> dict:
    v = body.model_extra or {}
    return _change(doc_id, "SITEGRADEPASTE", lambda St, d, h: G.paste(St, gid, str(v.get("name") or "")))


@router.get("/docs/{doc_id}/site/corridors/{cid}/masshaul")
def corridor_mass_haul(doc_id: str, cid: str, shrink: float = 0.9) -> dict:
    def run(St, d, h):
        c = St["corridors"].get(cid)
        if c is None:
            raise KeyError("No corridor %s." % cid)
        return TR.mass_haul(c, shrink)

    return _get(doc_id, run)


@router.post("/docs/{doc_id}/site/points")
def add_points(doc_id: str, body: Body) -> dict:
    return _change(doc_id, "SITEPTS", lambda St, d, h: TR.add_points(St, body.model_extra or {}))


@router.post("/docs/{doc_id}/site/structures")
def add_structure(doc_id: str, body: Body) -> dict:
    def made(St, d, h):
        row = S.add_structure(St, body.model_extra or {})
        if row["invert"] >= row["rim"]:
            raise T.SiteError("The invert, %.0f mm, lies at or above the rim, %.0f mm." % (row["invert"], row["rim"]))
        if row["diameter"] <= 0:
            raise T.SiteError("The diameter is more than zero.")
        return row

    return _change(doc_id, "SITEMH", made)


@router.post("/docs/{doc_id}/site/pipes")
def add_pipe(doc_id: str, body: Body) -> dict:
    return _change(doc_id, "SITEPIPE", lambda St, d, h: S.add_pipe(St, body.model_extra or {}))


@router.get("/docs/{doc_id}/site/network/check")
def network_check(doc_id: str, min_slope: float = 0.5, min_cover: float = 900.0) -> dict:
    return _get(doc_id, lambda St, d, h: {"issues": S.network_check(St, min_slope, min_cover)})


@router.post("/docs/{doc_id}/site/rain")
def rain(doc_id: str, body: RainBody) -> dict:
    def run(St, d, h):
        r = T.rain(S.tin_of(St, _surface(St, body.surface)), max(body.cell, 250.0), max(body.pond, 1.0))
        St["rain"] = r
        return {k: r[k] for k in ("cell", "pond_volume_m3")} | {"ponds": len(r["ponds"]), "paths": len(r["paths"])}

    return _change(doc_id, "SITERAIN", run)


@router.delete("/docs/{doc_id}/site/rain")
def clear_rain(doc_id: str) -> dict:
    def run(St, d, h):
        St["rain"] = None
        return {"rain": None}

    return _change(doc_id, "SITERAIN", run)


@router.post("/docs/{doc_id}/site/routes")
def add_route(doc_id: str, body: RouteBody) -> dict:
    def run(St, d, h):
        r = T.route(S.tin_of(St, _surface(St, body.surface)), body.start, body.end, max(body.cell, 250.0), body.max_slope)
        rid = S.new_id(St, "RT")
        St["routes"][rid] = {"id": rid, **r}
        return {"id": rid, "length_m": r["length_m"], "cost": r["cost"], "points": len(r["points"])}

    return _change(doc_id, "SITEROUTE", run)


@router.post("/docs/{doc_id}/site/landxml/export")
def landxml_export(doc_id: str, body: PathBody) -> dict:
    _guard(body.path)

    def run(St, d, h):
        target = checked(body.path, (".xml",), ".xml")
        _guard(target)
        text = exchange.landxml(St)
        tmp = target + ".part"
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp, target)
        return {"path": target, "alignments": len(St["alignments"]), "surfaces": len(St["surfaces"])}

    try:
        return _get(doc_id, run)
    except OutputRefused as err:
        raise HTTPException(400, str(err))


@router.post("/docs/{doc_id}/site/landxml/import")
def landxml_import(doc_id: str, body: PathBody) -> dict:
    _guard(body.path)
    if os.path.getsize(body.path) > 512 * 1024 * 1024:
        raise HTTPException(400, "A LandXML file is at most 512 MB.")
    with open(body.path, encoding=textfile.encoding_of(body.path), errors="replace") as fh:
        text = fh.read()
    return _change(doc_id, "SITELANDXML", lambda St, d, h: exchange.read_landxml(St, text, body.path))


@router.post("/docs/{doc_id}/site/ifc")
def ifc_export(doc_id: str, body: IfcBody) -> dict:
    _guard(body.path)

    from app.building import identity

    def payload(St, d, h):
        return {"out": body.path, "key": identity.lasting(d),"name": d.name if hasattr(d, "name") else "FormCAD site", **exchange.ifc(St)}

    params = _get(doc_id, payload)
    if not params["surfaces"] and not params["alignments"]:
        raise HTTPException(400, "Add a surface or an alignment before exporting.")
    try:
        target = checked(body.path, (".ifc", ".ifczip"), ".ifc")
        _guard(target)
        out = bim.call("site_ifc", {**params, "out": target})
    except OutputRefused as err:
        raise HTTPException(400, str(err))
    except bim.BimError as err:
        raise HTTPException(503, str(err))
    if body.link:
        from app.routers.bim import PathBody as BimPath
        from app.routers.bim import add_model

        add_model(doc_id, BimPath(path=target, name=os.path.splitext(os.path.basename(target))[0]))
    return out


def native_summary(doc) -> Optional[dict]:
    if not has_site(doc):
        return None
    St = _site(doc)
    return {"id": MODEL_ID, "name": "Site", "path": "", "visible": St.get("visible", True), "opacity": 1.0, "edits": 0, "exists": True, "native": True, "site": True}
