import copy
import os
import time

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
    base = {"lat": 0.0, "lon": 0.0, "postcode": "", "weather": "", "energyplus": "", "energy": None, "lifecycle": None}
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
            raise thermal.PerformError("EnergyPlus is not installed where FormCAD can find it. Install it, or give its path in the Perform panel.")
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


@router.post("/docs/{doc_id}/perform/lifecycle")
def run_lifecycle(doc_id: str, body: PathBody) -> dict:
    _guard(body.path)
    if not os.path.isfile(body.path):
        raise HTTPException(404, "No factor table at %s." % body.path)

    def run(h, d):
        res = lifecycle.assess(h, lifecycle.read_factors(body.path))
        res["table"] = os.path.basename(body.path)
        s = settings(d.drawing)
        s["lifecycle"] = res
        _save(d.drawing, s)
        return res

    return edit(doc_id, "LIFECYCLE", run)


@router.get("/docs/{doc_id}/perform/quantities")
def perform_quantities(doc_id: str) -> dict:
    return read(doc_id, lambda h, d: {"rows": lifecycle.quantities(h)})
