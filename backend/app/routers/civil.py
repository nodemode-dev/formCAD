import os
from collections import OrderedDict

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel

from app.core import textfile
from app.core.outputs import OutputRefused, checked
from app.routers.bim import _guard
from app.site import align as A
from app.site import clouds as CL
from app.site import cogo as G
from app.site import corridor as C
from app.site import drainage as Dr
from app.site import fireflow as FF
from app.site import follow as F
from app.site import geodesy as Z
from app.site import hydrograph as HY
from app.site import junction as J
from app.site import mapio
from app.site import measure as M
from app.site import overlay
from app.site import parcels as L
from app.site import parking as K
from app.site import plan as P
from app.site import plansheets as PS
from app.site import pressure as W
from app.site import runoff
from app.site import store as S
from app.site import survey as V
from app.site import templates as RT
from app.site.tin import SiteError

router = APIRouter(tags=["civil"])
_lines: "OrderedDict[tuple, object]" = OrderedDict()


class Body(BaseModel):
    model_config = {"extra": "allow"}


def _need(v: dict, k: str, what: str = "") -> str:
    x = str(v.get(k) or "")
    if not x:
        raise SiteError("Pick %s first." % (what or k))
    return x


def corners(St, v, d):
    aid = _need(v, "id", "an alignment")
    al = St["alignments"].get(aid)
    if al is None:
        raise KeyError("No alignment %s." % aid)
    return {"id": aid, "corners": P.to_corners(al), "curves": A.curves(al), "span": list(P.span(al))}


def alignment_save(St, v, d):
    aid = str(v.get("id") or "")
    old = St["alignments"].get(aid)
    if aid and old is None:
        raise KeyError("No alignment %s." % aid)
    base = {k: old[k] for k in ("name", "station", "profile", "equations") if old and k in old}
    if old and not v.get("corners") and not v.get("elements"):
        base.update({k: old[k] for k in ("start", "bearing", "elements")})
        if old.get("corners"):
            base["corners"] = old["corners"]
    raw = {**base, **{k: x for k, x in v.items() if k != "id" and x is not None}}
    al = A.norm(raw)
    if raw.get("equations"):
        lo, hi = P.span(al)
        al["equations"] = [e for e in raw["equations"] if lo <= e["back"] <= hi]
    went = bool(old) and F.moved(old, al)
    given = al["profile"] if v.get("profile") is not None else None
    if raw.get("follow_ground"):
        al["every"] = float(raw.get("every") or 50000.0)
        al["profile"] = ground_profile(St, al, al["every"])
    elif old and old.get("every") and (given is None or F._same(old["profile"], given)):
        al["every"] = old["every"]
        if went:
            al["profile"] = on_ground(St, old, al)
    elif went and F.keeps(old, given):
        al["profile"] = F.profile({**old, "profile": given or old["profile"]}, al, lambda a, s: level_at(St, a, s))
    aid = aid or S.new_id(St, "AL")
    St["alignments"][aid] = al
    remade = refresh(St, aid)
    if went:
        F.sheets(d, St, aid, old)
    return {"id": aid, "stations": A.stations(al), "remade": remade}


def level_at(St, al, s):
    import numpy as np

    g = PS._ground(St, al, np.array([s]))
    return None if g is None or np.isnan(g[0]) else float(g[0])


def on_ground(St, old, al):
    try:
        return ground_profile(St, al, al["every"])
    except SiteError:
        return F.profile(old, al)


def ground_profile(St, al, every):
    import numpy as np

    lo, hi = P.span(al)
    n = max(1, int(round((hi - lo) / every)))
    s = np.linspace(lo, hi, n + 1)
    g = PS._ground(St, al, s)
    if g is None:
        raise SiteError("Make a surface first; the profile is read from it.")
    ok = ~np.isnan(g)
    if ok.sum() < 2:
        raise SiteError("The alignment lies off the surface.")
    pts = [[round(float(a), 1), round(float(b), 1)] for a, b in zip(s[ok], g[ok])]
    if pts[0][0] > lo + 1.0:
        pts.insert(0, [round(lo, 4), pts[0][1]])
    if pts[-1][0] < hi - 1.0:
        pts.append([round(hi, 4), pts[-1][1]])
    gap = min(b[0] - a[0] for a, b in zip(pts, pts[1:]))
    return [p if i in (0, len(pts) - 1) else [*p, round(gap * 0.6, 1)] for i, p in enumerate(pts)]


def refresh(St, aid):
    from app.site.roads import offset_alignment

    for o in (St.get("offsets") or {}).values():
        if o["alignment"] == aid:
            o["points"] = offset_alignment(St["alignments"][aid], o["offset"], o.get("widen"))
    out = C.remake(St, aid)
    if out:
        J.follow(St)
    return out


def corridor_make(St, v, d):
    aid = _need(v, "alignment", "an alignment")
    if v.get("template") and not v.get("regions"):
        v = {**v, "regions": [{"template": v["template"]}]}
    if v.get("regions"):
        v = {**v, "regions": RT.regions(St, v["regions"])}
    if any(aid in (j["main"], j["side"]) for j in (St.get("junctions") or {}).values()):
        J._take_road(St, aid, {**v, "assembly": (v.get("regions") or [{}])[0].get("assembly") or C.simple_assembly(v.get("assembly") or {})})
        St["roads"][aid]["targets"] = v.get("targets") or []
        J.remake(St, aid)
        c = St["corridors"][St["roads"][aid]["corridor"]]
        return {"id": c["id"], "volumes": c["volumes"], "sections": len(C.sections_of(c)), "misses": c["misses"]}
    old = next((c["id"] for c in St["corridors"].values() if c["alignment"] == aid), "") if v.get("replace", True) else ""
    return C.make(St, v, str(v.get("id") or "") or old)


def corridor_finish(St, v, d):
    return J.finished(St, [str(i) for i in v.get("ids") or []], str(v.get("name") or ""))


def section(St, v, d):
    c = St["corridors"].get(_need(v, "id", "a corridor"))
    if c is None:
        raise KeyError("No corridor %s." % v["id"])
    rows = C.sections_of(c)
    x = float(v.get("station") or 0.0)
    i = int(v["index"]) if v.get("index") not in (None, "") else min(range(len(rows)), key=lambda k: abs(rows[k]["sta"] - x))
    i = max(0, min(i, len(rows) - 1))
    return {"index": i, "count": len(rows), "section": rows[i], "volumes": c["volumes"]}


def parcel_edit(St, v, d):
    p = L._get(St, _need(v, "id", "a parcel"))
    if v.get("name"):
        p["name"] = str(v["name"])[:60]
    if v.get("number"):
        p["number"] = int(v["number"])
    if v.get("outline"):
        q = L.make(St, v["outline"], p["name"], p["front"], p["kind"])
        p["ring"] = St["parcels"].pop(q["id"])["ring"]
    return L.describe(p)


def catch(St, v, d):
    s = St["structures"].get(_need(v, "structure", "a structure"))
    if s is None:
        raise KeyError("No structure %s." % v["structure"])
    if v.get("inlet") is not None:
        s["inlet"] = dict(v["inlet"]) or None
        if s["inlet"]:
            Dr.inlet(0.01, s["inlet"])
    if v.get("area_ha") not in (None, ""):
        a, c = float(v["area_ha"]), float(v.get("c") if v.get("c") not in (None, "") else 0.7)
        if a < 0 or not 0 <= c <= 1:
            raise SiteError("A catchment has an area of 0 or more hectares and a runoff coefficient from 0 to 1.")
        flow = float(v.get("flow_l_s") or 0.0)
        if flow < 0:
            raise SiteError("A steady flow is zero or more.")
        cn = v.get("cn")
        if cn not in (None, "") and not 1 <= float(cn) <= 100:
            raise SiteError("A curve number is from 1 to 100.")
        s["catchment"] = {"area_ha": a, "c": c, **({"cn": float(cn)} if cn not in (None, "") else {}),**({"tc_min": float(v["tc_min"])} if v.get("tc_min") not in (None, "") else {}), **({"flow_l_s": flow} if flow else {})}
    return s


def network_flow(St, v, d):
    from app.site import roads as R

    tail = v.get("tail_m")
    return R.design_network(St, float(v.get("intensity") or 50.0), float(v.get("n") or 0.013), network=str(v.get("network") or ""), rain=_rain(St, v) if v.get("years") else None, inlet_min=float(v.get("inlet_min") or 10.0), keep=True,
                            tail=float(tail) * 1000.0 if tail not in (None, "") else None)


def _rain(St, v):
    if v.get("intensity") not in (None, ""):
        i = float(v["intensity"])
        return lambda t: i
    return Dr.curve(St, v.get("years"), bool(v.get("fitted")))


def pond(St, v, d):
    raw = dict(v)
    pad = St["pads"].get(str(v.get("pad") or ""))
    if pad:
        raw.setdefault("outline", pad["outline"])
        raw.setdefault("depth_m", pad["depth"] / 1000.0)
        raw.setdefault("side_slope", pad.get("slope", 2.0))
    r = Dr.detention(raw, St)
    if pad is not None and v.get("keep", True):
        pad["routing"] = {k: r[k] for k in ("peak_in_l_s", "peak_out_l_s", "depth_m", "storage_m3", "overtops", "meets")}
    return r


def storm(St, v, d):
    from app.site import tin as T

    sid = str(v.get("surface") or overlay.shown_surface(St))
    if v.get("years") and v.get("intensity") in (None, "") and v.get("depth_mm") in (None, ""):
        v = {**v, "intensity": Dr.curve(St, v["years"])(float(v.get("minutes") or 60.0))}
    runoff.excess(v)
    r = T.rain(S.tin_of(St, sid), max(float(v.get("cell") or 1000.0), 250.0), max(float(v.get("pond") or 20.0), 1.0), v)
    St["rain"] = r
    return {k: x for k, x in r.items() if k not in ("ponds", "paths")} | {"ponds": len(r["ponds"]), "paths": len(r["paths"])}


def water_solve(St, v, d):
    w = W.net_of(St)
    r = W.report(w, W.solve(w, factor=float(v.get("factor") or 1.0)), float(v.get("factor") or 1.0), float(v.get("least_m") or 0.0))
    w["last"] = {"nodes": {n["id"]: n["pressure_m"] for n in r["nodes"]}, "links": {l["id"]: l["flow_l_s"] for l in r["links"]}}
    return r


def structure_pond(St, v, d):
    s = St["structures"].get(_need(v, "structure", "a structure"))
    if s is None:
        raise KeyError("No structure %s." % v["structure"])
    if v.get("clear"):
        s.pop("pond", None)
        return s
    spec = {k: v[k] for k in ("stages", "outline", "depth_m", "side_slope", "length_m", "width_m", "outlets") if v.get(k) not in (None, "")}
    Dr.stage_storage(spec)
    if not spec.get("outlets"):
        raise SiteError("Give the pond one outlet or more.")
    Dr.outflow(spec["outlets"], 1.0)
    s["pond"] = spec
    return s


def water_set(St, v, d):
    w = W.net_of(St)
    if v.get("formula") in ("hw", "dw"):
        if v["formula"] != w["formula"]:
            for l in w["links"].values():
                if l["kind"] == "pipe":
                    l["rough"] = 130.0 if v["formula"] == "hw" else 0.1
        w["formula"] = v["formula"]
    if v.get("pattern") is not None:
        p = [float(x) for x in v["pattern"]]
        if any(x < 0 for x in p) or len(p) > 288:
            raise SiteError("A demand pattern is a list of factors of zero or more, at most 288.")
        w["pattern"] = p
    w.pop("last", None)
    return {"formula": w["formula"], "pattern": w["pattern"]}


def _wet(fn):
    def run(St, v, d):
        W.net_of(St).pop("last", None)
        return fn(St, v)

    return run


def _survey_landxml(St, v, d, path):
    from app.site import exchange

    if os.path.getsize(path) > 512 * 1024 * 1024:
        raise SiteError("A LandXML file is at most 512 MB.")
    with open(path, encoding=textfile.encoding_of(path), errors="replace") as fh:
        text = fh.read()
    had, grounds = set(St.get("points") or {}), len(St["surfaces"])
    left = exchange.read_landxml(St, text, path)["left_out"]
    new =[i for i in St.get("points") or {} if i not in had]
    odd = V.odd(St, new)
    out = {"made": len(new), "first": new[0] if new else "", "points": len(St.get("points") or {}), "order": "landxml", "skipped": 0, "lines": 0, "geo": Z.describe(St), "odd": odd[:50], "left_out": left}
    if v.get("surface") and len(St["surfaces"]) == grounds and len(new) >= 3:
        out["surface"] = V.surface(St, d.id, {"leave_out": odd})
    return out


def survey_import(St, v, d):
    path = _need(v, "path", "a survey file")
    _guard(path)
    if not os.path.isfile(path):
        raise SiteError("There is no file at %s." % path)
    if path.lower().endswith(".xml"):
        return _survey_landxml(St, v, d, path)
    import numpy as np

    g = St.get("geo")
    f = V.read_file(path, str(v.get("order") or "auto"), str(v.get("unit") or ""), (g["crs"].get("unit") or 1.0) if g else 1.0)
    pts, lines = f["points"], f["lines"]
    feet = abs(f["unit"] - 0.3048) < 1e-5
    w = (g["crs"].get("unit") or 1.0) if g else f["unit"] if feet else 1.0
    mid = np.median(np.array([[p["x"], p["y"]] for p in pts] or [q[:2] for l in lines for q in l]), axis=0) / 1000.0 / w
    far = float(np.abs(mid).max()) * w > 1e4
    if g is None and (far or feet):
        St["geo"] = g = {"crs": {"code": "", "name": "Grid of the survey", "method": "local", "datum": "", "unit": w}, "origin": [round(float(mid[0]), -1), round(float(mid[1]), -1), 0.0] if far else [0.0, 0.0, 0.0], "rotation": 0.0, "scale": 1.0}
    if g and float(np.hypot(*(mid - g["origin"][:2]))) < float(np.hypot(*mid)):
        onto = lambda q: Z.from_map(g, np.asarray(q, float) / 1000.0 / [w, w, 1.0])
        if pts:
            for p, x in zip(pts, onto([[p["x"], p["y"], p["z"]] for p in pts]).tolist()):
                p["x"], p["y"], p["z"] = x
        lines = [onto(l).tolist() for l in lines]
    had = set(St.get("points") or {})
    r = V.add(St, pts)
    odd = V.odd(St, [i for i in St["points"] if i not in had])
    out = {**r, "order": f["order"], "unit_m": f["unit"], "skipped": f["skipped"], "lines": len(lines), "geo": Z.describe(St), "odd": odd[:50]}
    if f.get("book"):
        out["book"] = f["book"]
    if v.get("surface") and not (f.get("book") and len(St["points"]) < 3):
        out["surface"] = V.surface(St, d.id, {"breaklines": lines, "leave_out": odd})
    return out


def group_remove(St, v, d):
    if V._state(St)["groups"].pop(_need(v, "id", "a group"), None) is None:
        raise KeyError("No point group %s." % v["id"])
    return {"removed": v["id"]}


def points_clear(St, v, d):
    gid = str(v.get("group") or "")
    ids = V.members(St, V._state(St)["groups"][gid]) if gid in V._state(St)["groups"] else list(St.get("points") or {})
    for i in ids:
        St["points"].pop(i, None)
    return {"removed": len(ids)}


def codes(St, v, d):
    c = V._state(St)["codes"]
    for k in c:
        if v.get(k):
            c[k] = str(v[k]).strip().upper()[:12]
    if len(set(c.values())) != len(c):
        raise SiteError("Each field code word has one meaning.")
    return c


def geo_find(St, v, d):
    g = St.get("geo")
    if not g or g["crs"]["method"] == "local":
        raise SiteError("Pick the map grid of the site first.")
    w = Z.lookup("4326")
    if v.get("lat") not in (None, ""):
        e, n = Z.convert(w, g["crs"], float(v["lon"]), float(v["lat"]))
        x = Z.from_map(g, [[float(e), float(n)]])[0]
        return {"x": float(x[0]), "y": float(x[1]), "east": float(e), "north": float(n), "lon": float(v["lon"]), "lat": float(v["lat"])}
    m = Z.to_map(g, [[float(v.get("x") or 0.0), float(v.get("y") or 0.0)]])[0]
    lon, lat = Z.convert(g["crs"], w, m[0], m[1])
    return {"x": float(v.get("x") or 0.0), "y": float(v.get("y") or 0.0), "east": float(m[0]), "north": float(m[1]), "lon": float(lon), "lat": float(lat)}


def geo_list(St, v, d):
    lon, lat = v.get("lon"), v.get("lat")
    at = [float(lon), float(lat)] if lon not in (None, "") and lat not in (None, "") else None
    words = str(v.get("search") or "")
    if at is None and not words.strip():
        at = Z.describe(St).get("lonlat")
    return {**Z.CT.search(words, *(at or (None, None)), limit=min(int(v.get("limit") or 200), 1000)), "ellipsoids": list({**Z.ELL, **Z.CT.ellipsoids()}), "place": at}


def map_import(St, v, d):
    _guard(_need(v, "path", "a map file"))
    if not os.path.isfile(str(v["path"])):
        raise SiteError("There is no file at %s." % v["path"])
    return mapio.bring_in(St, d.id, v)


def _out(path: str, kinds: tuple) -> str:
    _guard(path)
    try:
        return checked(path, kinds, kinds[0])
    except OutputRefused as err:
        raise SiteError(str(err))


def map_export(St, v, d):
    return mapio.give_out(St, v, _out(_need(v, "path", "where to save"), (".geojson", ".json", ".shp", ".tif", ".tiff")))


def traverse_report(St, v, d):
    path = _out(_need(v, "path", "where to save"), (".txt",))
    r = V.traverse(v)
    with open(path + ".part", "w", encoding="utf-8") as fh:
        fh.write(V.report_text(r, str(v.get("name") or "Traverse")))
    os.replace(path + ".part", path)
    return {"path": path}


def table_export(St, v, d):
    import csv

    path = _out(_need(v, "path", "where to save"), (".csv",))
    t = PS.table(St, {"table": str(v.get("table") or "parcels"), "of": str(v.get("of") or "")})
    with open(path + ".part", "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(t["columns"])
        w.writerows(t["rows"])
    os.replace(path + ".part", path)
    return {"path": path, "rows": len(t["rows"])}


def surface_show(St, v, d):
    s = St["surfaces"].get(_need(v, "id", "a surface"))
    if s is None:
        raise KeyError("No surface %s." % v["id"])
    s["hidden"] = not bool(v.get("visible", True))
    return {"id": v["id"], "visible": not s["hidden"]}


def tc(St, v, d):
    r = _rain(St, v) if (v.get("intensity") or St.get("idf")) else None
    return Dr.concentration(v.get("path") or [], r, float(v.get("least_min") or 5.0))


def _tin(St, sid, what):
    if not sid:
        raise SiteError("Pick %s first." % what)
    return S.tin_of(St, sid)


def _zone(St, v):
    if not v.get("parcel"):
        return v.get("inside") or None
    return L._get(St, str(v["parcel"]))["ring"]


def surface_compare(St, v, d):
    a, b = str(v.get("base") or ""), str(v.get("top") or "")
    ta, tb = _tin(St, a, "the ground before"), _tin(St, b, "the ground after")
    if a == b:
        raise SiteError("Pick two different surfaces.")
    return {"base": a, "top": b, **M.between(ta, tb, _zone(St, v))}


def surface_report(St, v, d):
    sid = str(v.get("id") or overlay.shown_surface(St))
    return {"id": sid, **M.report(_tin(St, sid, "a surface"), _zone(St, v), v.get("limits") or M.SLOPES, int(v.get("bands") or 8))}


def spots(St, v, d):
    if not v.get("points"):
        raise SiteError("Pick a point first.")
    return M.spots(St, str(v.get("surface") or overlay.shown_surface(St)), v["points"])


def spots_keep(St, v, d):
    rows = [r for r in spots(St, v, d)["spots"] if r["z"] is not None]
    if not rows:
        raise SiteError("There is no ground at that place.")
    return V.add(St, [{"name": "", "code": "SPOT", "x": r["x"], "y": r["y"], "z": r["z"]} for r in rows])


def parcel_legal(St, v, d):
    r = G.legal(St, v)
    if v.get("path"):
        path = _out(str(v["path"]), (".txt",))
        with open(path + ".part", "w", encoding="utf-8") as fh:
            fh.write(r["text"] + "\n" + r["seal"] + "\n")
        os.replace(path + ".part", path)
        r["path"] = path
    return r


def cloud_find(St, v, d):
    path = _need(v, "path", "the file the points came from")
    _guard(path)
    return S.cloud_find(St, _need(v, "id", "a point cloud"), path)


READS = {
    "cloud_look": lambda St, v, d: {"path": S.cloud_look(St, _need(v, "id", "a point cloud"), os.path.dirname(d.path or ""))},
    "surface_compare": surface_compare, "surface_report": surface_report, "spots": spots, "closure": lambda St, v, d: G.closure(v), "parcel_legal": parcel_legal, "network_flow": network_flow,
    "corners": corners, "section": section, "parcel_table": lambda St, v, d: L.table(St, str(v.get("style") or "quadrant")), "parking_try": lambda St, v, d: {k: x for k, x in K.layout(v).items() if k not in ("stalls", "accessible", "access_aisles", "islands", "outline", "keep_out")},
    "tc": tc, "intensity": lambda St, v, d: {"mm_h": round(_rain(St, v)(float(v.get("minutes") or 10.0)), 3)}, "inlets": lambda St, v, d: Dr.inlets(St, _rain(St, v), float(v.get("inlet_min") or 10.0)), "inlet_try": lambda St, v, d: Dr.inlet(float(v.get("flow_l_s") or 0.0) / 1000.0, v),
    "water_day": lambda St, v, d: W.day(W.net_of(St), float(v.get("hours") or 24.0), float(v.get("step") or 1.0), float(v.get("least_m") or 0.0)), "survey": lambda St, v, d: V.overview(St), "traverse": lambda St, v, d: V.traverse(v), "traverse_report": traverse_report,
    "water_fire": lambda St, v, d: FF.fire(W.net_of(St), v), "hydrant_test": lambda St, v, d: FF.hydrant(v), "storm_route": lambda St, v, d: HY.route(St, v),
    "closure_live": lambda St, v, d: G.live(v), "road_templates": lambda St, v, d: {"templates": RT.listed(St)}, "geo_list": geo_list, "geo_find": geo_find, "map_export": map_export, "table": lambda St, v, d: PS.table(St, {"table": str(v.get("table") or "parcels"), "of": str(v.get("of") or "")}), "table_export": table_export,
    "storm_loss": lambda St, v, d: {k: round(x, 3) for k, x in runoff.excess(v).items()},
}
EDITS = {
    "cloud_find": ("SITECLOUD", cloud_find),
    "alignment_save": ("SITEALIGN", alignment_save), "corridor_make": ("SITECORR", corridor_make), "corridor_finish": ("SITEFINISH", corridor_finish), "junction": ("SITEJUNCTION", lambda St, v, d: J.add(St, v)), "junction_remove": ("SITEDEL", lambda St, v, d: J.remove(St, _need(v, "id", "a junction"))),
    "surface_show": ("SITESHOW", surface_show), "spots_keep": ("SITESURVEY", spots_keep), "parcel_courses": ("SITEPARCEL", lambda St, v, d: G.parcel(St, v)),
    "parcel_add": ("SITEPARCEL", lambda St, v, d: L.describe(L.make(St, v.get("outline") or [], str(v.get("name") or "")))), "parcel_lines": ("SITEPARCEL", lambda St, v, d: L.from_lines(St, v)), "parcel_front": ("SITEPARCEL", lambda St, v, d: L.set_front(St, _need(v, "id", "a parcel"), v.get("at") or [0, 0])),
    "parcel_subdivide": ("SITEPARCEL", lambda St, v, d: L.subdivide(St, _need(v, "id", "a parcel"), v)), "parcel_split": ("SITEPARCEL", lambda St, v, d: L.split(St, _need(v, "id", "a parcel"), v)), "parcel_edit": ("SITEPARCEL", parcel_edit),
    "parking": ("SITEPARKING", lambda St, v, d: K.edit(St, str(v["id"]), {k: x for k, x in v.items() if k != "id"}) if v.get("id") else K.add(St, v)),
    "structure_pond": ("SITEPOND", structure_pond), "road_template_save": ("SITECORR", lambda St, v, d: RT.keep(St, v)), "road_template_remove": ("SITECORR", lambda St, v, d: RT.drop(St, _need(v, "id", "a template"))),
    "idf": ("SITERAINFALL", lambda St, v, d: Dr.set_idf(St, v)), "catchment": ("SITENET", catch), "pond": ("SITEPOND", pond), "storm": ("SITERAIN", storm),
    "water_node": ("SITEWATER", _wet(W.add_node)), "water_link": ("SITEWATER", _wet(W.add_link)), "water_remove": ("SITEWATER", _wet(lambda St, v: W.remove(St, _need(v, "id", "a node or pipe")))), "water_set": ("SITEWATER", water_set), "water_solve": ("SITEWATER", water_solve),
    "survey_import": ("SITESURVEY", survey_import), "group": ("SITESURVEY", lambda St, v, d: V.set_group(St, v)), "group_remove": ("SITESURVEY", group_remove), "points_clear": ("SITESURVEY", points_clear), "styles": ("SITESURVEY", lambda St, v, d: {"styles": V.set_styles(St, v.get("rows") or [])}),
    "codes": ("SITESURVEY", codes), "survey_surface": ("SITETIN", lambda St, v, d: V.surface(St, d.id, v)), "traverse_save": ("SITESURVEY", lambda St, v, d: V.save_traverse(St, v)), "geo": ("SITEGEO", lambda St, v, d: Z.set_geo(St, v)), "map_import": ("SITEMAP", map_import),
}
ROADS = ("corridor_make","junction", "junction_remove")


def _ground(St, out: dict, start: bool) -> dict:
    return {**out, "ground": J.follow(St, start)}


SHEETS = {"sheets_along": PS.along, "sheets_across": PS.across, "sheets_tables": PS.tables}


@router.post("/docs/{doc_id}/site/do/{op}")
def do(doc_id: str, op: str, body: Body) -> dict:
    from app.routers import sheets as RS
    from app.routers.site import _change, _get

    v = body.model_extra or {}
    try:
        if op in READS:
            return {"result": _get(doc_id, lambda St, d, h: READS[op](St, v, d))}
        if op in EDITS:
            label, fn = EDITS[op]
            return _change(doc_id, label, (lambda St, d, h: _ground(St, fn(St, v, d), bool(v.get("finish")))) if op in ROADS else lambda St, d, h: fn(St, v, d))
        if op in SHEETS:
            return RS.edit(doc_id, "BSHEET", lambda h, S_: SHEETS[op](h, S_, RS.SH.site_of(S_), v))
    except (TypeError, AttributeError, IndexError) as err:
        raise HTTPException(400, "The values given to %s are not of the kind it takes: %s" % (op, err))
    raise HTTPException(404, "The site has no operation %s; it has %s." % (op, ", ".join(sorted([*READS, *EDITS, *SHEETS]))))


def _cached(doc, what: str, fn):
    raw = doc.drawing.header.get(S.HEADER)
    key = (doc.id, what)
    hit = _lines.get(key)
    if hit is None or hit[0] is not raw:
        hit = (raw, fn())
        _lines[key] = hit
        while len(_lines) > 8:
            _lines.popitem(last=False)
    return hit[1]


@router.get("/docs/{doc_id}/site/lines")
def lines(doc_id: str) -> dict:
    from app.routers.site import _get

    return _get(doc_id, lambda St, d, h: _cached(d, "lines", lambda: overlay.build(St, h["origin"])))


@router.get("/docs/{doc_id}/site/contours.bin")
def contour_lines(doc_id: str) -> Response:
    from app.routers.site import _get

    return Response(content=_get(doc_id, lambda St, d, h: _cached(d, "contours", lambda: overlay.contours(St, h["origin"]))), media_type="application/octet-stream", headers={"Cache-Control": "no-store"})


def _stem(St, d, cid: str) -> str:
    return S.cloud_place(St, cid)


@router.get("/docs/{doc_id}/site/clouds/{cid}/lod")
def cloud_index(doc_id: str, cid: str) -> dict:
    from app.routers.site import _get

    def run(St, d, h):
        i = CL.index(_stem(St, d, cid))
        o = h["origin"] or [0.0, 0.0, 0.0]
        return {**i, "min": [a - b for a, b in zip(i["min"], o)], "z": [z - o[2] for z in i["z"]]}

    return _get(doc_id, run)


@router.get("/docs/{doc_id}/site/clouds/{cid}/part")
def cloud_part(doc_id: str, cid: str, start: int, count: int) -> Response:
    from app.routers.site import _get

    return Response(content=_get(doc_id, lambda St, d, h: CL.piece(_stem(St, d, cid), start, count)), media_type="application/octet-stream", headers={"Cache-Control": "no-store"})
