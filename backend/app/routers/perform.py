import copy
import os
import time
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.core.outputs import checked
from app.perform import energy, gbxml, lifecycle, thermal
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
    from app.cmd import barred

    why = barred.path_refusal(path)
    if why:
        raise HTTPException(403, why)


def settings(d) -> dict:
    base = {"lat": 0.0, "lon": 0.0, "postcode": "", "weather": "", "energyplus": "", "energy": None, "lifecycle": None, "lca_map": {}}
    raw = d.header.get(HEADER)
    if isinstance(raw, dict):
        base.update(copy.deepcopy(raw))
    return base


def _save(d, s: dict) -> None:
    d.set_header(HEADER, copy.deepcopy(s))


@router.get("/docs/{doc_id}/perform")
def perform_summary(doc_id: str) -> dict:
    def run(h, d):
        s = settings(d.drawing)
        try:
            tm = gbxml.summary(thermal.model(h))
        except thermal.PerformError as err:
            tm = {"error": str(err)}
        ep = energy.find(s.get("energyplus") or "")
        return {"settings": {k: s[k] for k in ("lat", "lon", "postcode", "weather", "energyplus")}, "thermal": tm, "energyplus": ep, "energy": s["energy"], "lifecycle": s["lifecycle"]}

    return read(doc_id, run)


@router.post("/docs/{doc_id}/perform/settings")
def perform_settings(doc_id: str, body: Body) -> dict:
    def run(h, d):
        s = settings(d.drawing)
        raw = body.model_extra or {}
        for k in ("lat", "lon"):
            if k in raw:
                s[k] = float(raw[k])
        for k in ("postcode", "weather", "energyplus"):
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
        s = settings(d.drawing)
        tm = thermal.model(h)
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
            raise thermal.PerformError("EnergyPlus is not installed where FormCAD can find it. Install it from the Perform panel, or give the path of your own installation there.")
        if not ep["supported"]:
            raise thermal.PerformError("EnergyPlus %s is older than 9.6, which this export needs." % ep["version"])
        weather = body.weather or s.get("weather") or ""
        return ep, weather, energy.idf(thermal.model(h), ep["major_minor"], setpoints=(body.heating, body.cooling))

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
