import copy
import os
import time
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.core.outputs import checked
from app.perform import constructions, energy, energy_tools, envelope, gbxml, lifecycle, thermal
from app.routers.building import edit, read

router = APIRouter(tags=["perform"])
HEADER = "PERFORM"


class Body(BaseModel):
    model_config = {"extra": "allow"}


class PathBody(BaseModel):
    path: str


class RunBody(BaseModel):
    weather: str = ""
    heating: float = 20.0
    cooling: float = 24.0


def _guard(path: str) -> None:
    from app.core import reach

    why = reach.refusal(path)
    if why:
        raise HTTPException(403, why)


def settings(d) -> dict:
    base = {"lat": 0.0, "lon": 0.0, "postcode": "", "weather": "", "energyplus": "", "energy": None, "lifecycle": None, "lca_map": {}, "constructions": {}, "systems": {}, "zone_system": {}, "next": 1 + (d.id_base or 0)}
    raw = d.header.get(HEADER)
    if isinstance(raw, dict):
        base.update(copy.deepcopy(raw))
    base["energyplus"] = energy_tools.chosen()
    return base


def _save(d, s: dict) -> None:
    d.set_header(HEADER, copy.deepcopy({k: v for k, v in s.items() if k != "energyplus"}))


@router.get("/docs/{doc_id}/perform")
def perform_summary(doc_id: str) -> dict:
    def run(h, d):
        s = settings(d.drawing)
        more = {}
        try:
            full = thermal.model(h, s["constructions"])
            tm = gbxml.summary(full)
            first: dict = {}
            for x in full["surfaces"]:
                first.setdefault(x["con"], x["type"])
            more = {"built": [{"id": k, "name": v["name"], "from": v["from"], "surface": first.get(k, ""), "u": round(envelope.u_of(v, first.get(k, "")), 3), "layers": [{"material": r["name"], "thickness": round(r["thickness"] * 1000.0, 1)} for r in v["rows"]]} for k, v in full["constructions"].items()],
                    "zones": [{"id": z["id"], "name": z["name"], "storey": z["storey"], "system": s["zone_system"].get(z["id"], "")} for z in full["zones"]]}
        except thermal.PerformError as err:
            tm = {"error": str(err)}
        ep = energy.find(s.get("energyplus") or "")
        return {"settings": {k: s[k] for k in ("lat", "lon", "postcode", "weather", "energyplus")}, "thermal": tm, "energyplus": ep, "energy": s["energy"], "lifecycle": s["lifecycle"], "own": s["constructions"], "systems": list(s["systems"].values()), "system_types": energy.SYSTEMS, "surfaces": list(constructions.CONSTRUCTIONS)[:-1], **more}

    return read(doc_id, run)


@router.post("/docs/{doc_id}/perform/constructions/{surface}")
def set_construction(doc_id: str, surface: str, body: Body) -> dict:
    v = body.model_extra or {}

    def run(h, d):
        from app.building import types as TY

        if surface not in constructions.CONSTRUCTIONS or surface == "Door":
            raise KeyError("Surfaces are %s." % ", ".join(list(constructions.CONSTRUCTIONS)[:-1]))
        s = settings(d.drawing)
        rows = v.get("layers") or []
        if not rows:
            s["constructions"].pop(surface, None)
        else:
            s["constructions"][surface] = {"name": str(v.get("name") or surface)[:80], "layers": TY.layers(rows)}
        _save(d.drawing, s)
        return s["constructions"]

    return edit(doc_id, "PERFORMCON", run)


@router.post("/docs/{doc_id}/perform/systems")
def set_system(doc_id: str, body: Body) -> dict:
    v = body.model_extra or {}

    def num(k: str, lo: float, hi: float):
        if v.get(k) in (None, ""):
            return None
        x = float(v[k])
        if not lo <= x <= hi:
            raise thermal.PerformError("%s lies between %g and %g." % (k.capitalize(), lo, hi))
        return x

    def run(h, d):
        s = settings(d.drawing)
        sid = str(v.get("id") or "")
        if v.get("remove"):
            if s["systems"].pop(sid, None) is None:
                raise KeyError("No heating or cooling system %s." % sid)
            s["zone_system"] = {z: k for z, k in s["zone_system"].items() if k != sid}
            _save(d.drawing, s)
            return {"removed": sid}
        old = s["systems"].get(sid)
        if sid and old is None:
            raise KeyError("No heating or cooling system %s." % sid)
        kind = str(v.get("type") or (old or {}).get("type") or "ideal")
        if kind not in energy.SYSTEMS:
            raise thermal.PerformError("A system is one of %s." % ", ".join(energy.SYSTEMS))
        if not sid:
            sid = "HS%d" % s["next"]
            s["next"] += 1
        named = (old or {}).get("name")
        rec = {**(old or {}), "id": sid, "type": kind, "name": str(v.get("name") or (named if named not in energy.SYSTEMS.values() else "") or energy.SYSTEMS[kind])[:60]}
        for k, lo, hi in (("heating", 0.0, 40.0), ("cooling", 5.0, 60.0), ("cop", 0.5, 12.0), ("efficiency", 0.1, 1.2)):
            x = num(k, lo, hi)
            if x is not None:
                rec[k] = x
        if v.get("fuel"):
            if v["fuel"] not in ("NaturalGas", "Electricity", "Propane", "FuelOilNo1"):
                raise thermal.PerformError("A boiler burns NaturalGas, Propane or FuelOilNo1, or uses Electricity.")
            rec["fuel"] = v["fuel"]
        if rec.get("cooling", 24.0) <= rec.get("heating", 20.0):
            raise thermal.PerformError("Cooling starts above the heating temperature.")
        s["systems"][sid] = rec
        for z in v.get("zones") or []:
            s["zone_system"][str(z)] = sid
        _save(d.drawing, s)
        return rec

    return edit(doc_id, "PERFORMSYS", run)


@router.post("/docs/{doc_id}/perform/zones")
def set_zones(doc_id: str, body: Body) -> dict:
    v = body.model_extra or {}

    def run(h, d):
        s = settings(d.drawing)
        sid = str(v.get("system") or "")
        if sid and sid not in s["systems"]:
            raise KeyError("No heating or cooling system %s." % sid)
        for z in v.get("zones") or []:
            if sid:
                s["zone_system"][str(z)] = sid
            else:
                s["zone_system"].pop(str(z), None)
        _save(d.drawing, s)
        return s["zone_system"]

    return edit(doc_id, "PERFORMZONE", run)


@router.post("/docs/{doc_id}/perform/heat")
def heat(doc_id: str, body: Body) -> dict:
    v = body.model_extra or {}

    def run(h, d):
        s = settings(d.drawing)
        tm = thermal.model(h, s["constructions"])
        kept = {}
        for z in tm["zones"]:
            plant = s["systems"].get(s["zone_system"].get(z["id"], ""))
            kept[z["id"]] = None if plant and plant["type"] == "none" else float((plant or {}).get("heating") or v.get("inside") or 20.0)
        return envelope.balance(tm, float(v.get("outside", -5.0)), kept, float(v.get("changes", 0.3)), float(v.get("ground", 10.0)))

    return read(doc_id, run)


@router.post("/docs/{doc_id}/perform/idf")
def write_idf(doc_id: str, body: Body) -> dict:
    v = body.model_extra or {}
    _guard(str(v.get("path") or ""))

    def run(h, d):
        target = checked(str(v.get("path") or ""), (".idf",), ".idf")
        _guard(target)
        s = settings(d.drawing)
        out = energy.idf(thermal.model(h, s["constructions"]), str(v.get("version") or "24.1"), (h.get("project") or {}).get("name") or "FormCAD building", systems=s["systems"], zone_system=s["zone_system"])
        with open(target + ".part", "w", encoding="utf-8") as fh:
            fh.write(out)
        os.replace(target + ".part", target)
        return {"path": target, "bytes": len(out)}

    return read(doc_id, run)


@router.post("/docs/{doc_id}/perform/settings")
def perform_settings(doc_id: str, body: Body) -> dict:
    raw = body.model_extra or {}
    if "energyplus" in raw:
        from app.core import guard

        if guard.CALLER.get():
            raise HTTPException(403, "The EnergyPlus program is chosen by a person in the FormCAD window, because it is started on this computer.")
        energy_tools.choose(str(raw["energyplus"] or "")[:400])
    if raw.get("weather"):
        _guard(str(raw["weather"]))

    def run(h, d):
        s = settings(d.drawing)
        for k in ("lat", "lon"):
            if k in raw:
                s[k] = float(raw[k])
        for k in ("postcode", "weather"):
            if k in raw:
                s[k] = str(raw[k] or "")[:400]
        if not -90 <= s["lat"] <= 90 or not -180 <= s["lon"] <= 180:
            raise thermal.PerformError("Latitude is -90 to 90 and longitude -180 to 180 degrees.")
        _save(d.drawing, s)
        return {k: s[k] for k in ("lat", "lon", "postcode", "weather", "energyplus")}

    return edit(doc_id, "PERFORMSET", run)


@router.post("/docs/{doc_id}/perform/gbxml")
def export_gbxml(doc_id: str, body: PathBody) -> dict:
    _guard(body.path)

    def run(h, d):
        target = checked(body.path, (".xml",), ".xml")
        _guard(target)
        s = settings(d.drawing)
        tm = thermal.model(h, s["constructions"])
        text = gbxml.export(h, tm, (h.get("project") or {}).get("name") or "FormCAD building", s["lat"], s["lon"], s["postcode"])
        with open(target + ".part", "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(target + ".part", target)
        return {"path": target, "version": gbxml.VERSION, **gbxml.summary(tm)}

    return read(doc_id, run)


@router.post("/docs/{doc_id}/perform/energy")
def run_energy(doc_id: str, body: RunBody) -> dict:
    def prep(h, d):
        s = settings(d.drawing)
        ep = energy.find(s.get("energyplus") or "")
        if not ep.get("path"):
            raise thermal.PerformError(ep.get("failed") or "EnergyPlus is not installed where FormCAD can find it. Install it from the Perform panel, or give the path of your own installation there.")
        if not ep["supported"]:
            raise thermal.PerformError("EnergyPlus %s is older than 9.6, which this export needs." % ep["version"])
        weather = body.weather or s.get("weather") or ""
        return ep, weather, energy.idf(thermal.model(h, s["constructions"]), ep["major_minor"], setpoints=(body.heating, body.cooling), systems=s["systems"], zone_system=s["zone_system"])

    ep, weather, text = read(doc_id, prep)
    if weather:
        _guard(weather)
    from app.core import config

    folder = os.path.join(str(config.data_dir()), "energy", "%s-%d" % (doc_id[:12], int(time.time())))
    try:
        res = energy.run(ep["path"], text, weather, folder)
    except thermal.PerformError as err:
        raise HTTPException(422, str(err))
    res.update({"weather": os.path.basename(weather), "energyplus": ep["version"], "heating_setpoint": body.heating, "cooling_setpoint": body.cooling})

    def store(h, d):
        s = settings(d.drawing)
        s["energy"] = res
        if weather:
            s["weather"] = weather
        _save(d.drawing, s)
        return res

    return edit(doc_id, "ENERGYRUN", store)


@router.get("/interchange/energyplus")
def energyplus_status() -> dict:
    from app.perform import energy_tools

    return energy_tools.status()


@router.post("/interchange/energyplus/install")
def energyplus_install() -> dict:
    from app.perform import energy_tools

    return energy_tools.start_install()


@router.delete("/interchange/energyplus")
def energyplus_remove() -> dict:
    from app.perform import energy_tools

    return energy_tools.remove()


class LifecycleBody(BaseModel):
    path: str = ""


class MapBody(BaseModel):
    material: str
    factor: Optional[str] = None


class ImportBody(BaseModel):
    path: str
    kind: str


@router.post("/docs/{doc_id}/perform/lifecycle")
def run_lifecycle(doc_id: str, body: LifecycleBody) -> dict:
    owner = None
    if body.path:
        _guard(body.path)
        if not os.path.isfile(body.path):
            raise HTTPException(404, "No factor table at %s." % body.path)
        owner = lifecycle.read_factors(body.path)

    def run(h, d):
        s = settings(d.drawing)
        res = lifecycle.assess_mapped(h, s.get("lca_map") or {}, owner)
        res["table"] = os.path.basename(body.path) if body.path else ""
        s["lifecycle"] = res
        _save(d.drawing, s)
        return res

    return edit(doc_id, "LIFECYCLE", run)


@router.get("/docs/{doc_id}/perform/materials")
def perform_materials(doc_id: str) -> dict:
    from app.perform import factors

    def run(h, d):
        mp = settings(d.drawing).get("lca_map") or {}
        out = []
        for m in lifecycle.materials(h):
            cur = factors.get(mp[m["material"]]) if mp.get(m["material"]) else None
            out.append({**m, "factor": cur, "suggestions": [] if cur else lifecycle.suggest(m["material"])})
        return {"materials": out}

    return read(doc_id, run)


@router.post("/docs/{doc_id}/perform/materials")
def map_material(doc_id: str, body: MapBody) -> dict:
    from app.perform import factors

    if body.factor and not factors.get(body.factor):
        raise HTTPException(404, "No factor %s in the library." % body.factor)

    def run(h, d):
        s = settings(d.drawing)
        mp = dict(s.get("lca_map") or {})
        if body.factor:
            mp[body.material[:60]] = body.factor
        else:
            mp.pop(body.material, None)
        s["lca_map"] = mp
        _save(d.drawing, s)
        return {"material": body.material, "factor": body.factor}

    return edit(doc_id, "LCAMAP", run)


@router.get("/lca/sources")
def lca_sources() -> dict:
    from app.perform import factors

    return {"sources": factors.sources()}


@router.get("/lca/search")
def lca_search(q: str = "", source: str = "", unit: str = "", limit: int = 50) -> dict:
    from app.perform import factors

    return {"results": factors.search(q, source, unit, limit)}


@router.post("/lca/import")
def lca_import(body: ImportBody) -> dict:
    from app.perform import factors

    _guard(body.path)
    if not os.path.isfile(body.path):
        raise HTTPException(404, "No file at %s." % body.path)
    try:
        if body.kind == "openepd":
            return factors.import_openepd(body.path)
        if body.kind == "clf":
            return factors.import_table(body.path, "clf")
    except (thermal.PerformError, ValueError) as err:
        raise HTTPException(400, str(err))
    raise HTTPException(400, "kind is clf or openepd.")


@router.get("/docs/{doc_id}/perform/quantities")
def perform_quantities(doc_id: str) -> dict:
    return read(doc_id, lambda h, d: {"rows": lifecycle.quantities(h)})
