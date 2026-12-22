import os
from collections import OrderedDict
from typing import Any, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.building import model as M
from app.concept import mesh as CM
from app.concept import shape, sketch, sun
from app.concept import store as CS
from app.core.outputs import checked
from app.routers.building import edit, read

router = APIRouter(tags=["concept"])
MODEL_ID = "C"
_cache: "OrderedDict[tuple, dict]" = OrderedDict()


class Body(BaseModel):
    model_config = {"extra": "allow"}


class PushBody(BaseModel):
    mass: str
    face: Any
    distance: float
    start: Optional[float] = None
    end: Optional[float] = None


class BuildBody(BaseModel):
    mass: str
    wall_thickness: float = 300.0
    slab_thickness: float = 250.0
    roof: str = "flat"


class StudyBody(BaseModel):
    times: list[str] = ["09:00", "15:00"]
    date: str = ""


class StrokeBody(BaseModel):
    points: list[list[float]]
    tolerance: float = 0.0


class PathBody(BaseModel):
    path: str
    name: str = ""


def _guard(path: str) -> None:
    from app.cmd import barred

    why = barred.path_refusal(path)
    if why:
        raise HTTPException(403, why)


def _concept(fn):
    def run(h, doc):
        C = CS.header(doc.drawing)
        out = fn(C, h, doc)
        CS.save(doc.drawing, C)
        return out

    return run


def _now(C: dict) -> dict:
    s = C["sun"]
    return sun.position(s["lat"], s["lon"], sun.parse(s["date"], s["time"], s["utc_offset"]))


def summary_of(C: dict, h: dict) -> dict:
    masses = [{"id": e["id"], "name": e["name"], "height": e["height"], "storeys": e["storeys"], "outline": e["outline"]} for e in h["elements"].values() if e["kind"] == "mass"]
    return {"schema": C["schema"], "sun": C["sun"], "position": _now(C), "style": C["style"], "edges": C["edges"], "scenes": C["scenes"], "entourage": list(C["entourage"].values()),
            "materials": list(C["materials"].values()), "guides": C["guides"], "masses": masses, "kinds": list(CS.ENTOURAGE), "styles": list(CS.STYLES)}


def has_concept(doc) -> bool:
    C = CS.header(doc.drawing)
    return bool(C["entourage"] or C["guides"] or C["sun"].get("shadows"))


def arrays(doc) -> dict:
    key = (doc.id, doc.rev)
    hit = _cache.get(key)
    if hit is None:
        C = CS.header(doc.drawing)
        h = M.header(doc.drawing)
        rings = []
        if C["sun"].get("shadows"):
            p = _now(C)
            rings = sun.shadows(CS.prisms(h), p["altitude"], p["azimuth"], 0.0, C["sun"].get("north", 0.0))
        hit = CM.build(C, rings)
        _cache[key] = hit
        while len(_cache) > 4:
            _cache.popitem(last=False)
    return hit


def native_summary(doc) -> Optional[dict]:
    if not has_concept(doc):
        return None
    return {"id": MODEL_ID, "name": "Concept", "path": "", "visible": True, "opacity": 1.0, "edits": 0, "exists": True, "native": True, "concept": True}


@router.get("/docs/{doc_id}/concept")
def concept_summary(doc_id: str) -> dict:
    return read(doc_id, lambda h, d: summary_of(CS.header(d.drawing), h))


@router.get("/docs/{doc_id}/concept/masses/{mid}/faces")
def faces(doc_id: str, mid: str) -> dict:
    return read(doc_id, lambda h, d: {"mass": mid, "faces": shape.faces(h, mid)})


@router.post("/docs/{doc_id}/concept/pushpull")
def push_pull(doc_id: str, body: PushBody) -> dict:
    if body.face != "top" and not str(body.face).isdecimal():
        raise HTTPException(400, 'A face of a mass is "top" or the number of a side.')
    face = body.face if body.face == "top" else int(body.face)
    return edit(doc_id, "PUSHPULL", lambda h, d: shape.push_pull(h, body.mass, face, body.distance, body.start, body.end))


@router.post("/docs/{doc_id}/concept/make-building")
def make_building(doc_id: str, body: BuildBody) -> dict:
    return edit(doc_id, "MAKEBUILDING", lambda h, d: shape.make_building(h, body.mass, body.wall_thickness, body.slab_thickness, body.roof))


@router.post("/docs/{doc_id}/concept/sun")
def set_sun(doc_id: str, body: Body) -> dict:
    return edit(doc_id, "SUN", _concept(lambda C, h, d: {"sun": CS.set_sun(C, body.model_extra or {}), "position": _now(C)}))


@router.post("/docs/{doc_id}/concept/sun/study")
def sun_study(doc_id: str, body: StudyBody) -> dict:
    def run(h, d):
        C = CS.header(d.drawing)
        s = C["sun"]
        out = []
        for t in body.times[:24]:
            p = sun.position(s["lat"], s["lon"], sun.parse(body.date or s["date"], t, s["utc_offset"]))
            rings = sun.shadows(CS.prisms(h), p["altitude"], p["azimuth"], 0.0, s.get("north", 0.0))
            out.append({"time": t, **p, "shadows": len(rings), "ring_points": sum(len(r["ring"]) for r in rings), "rings": rings})
        return {"date": body.date or s["date"], "lat": s["lat"], "lon": s["lon"], "steps": out}

    return read(doc_id, run)


@router.post("/docs/{doc_id}/concept/style")
def set_style(doc_id: str, body: Body) -> dict:
    return edit(doc_id, "CSTYLE", _concept(lambda C, h, d: CS.set_style(C, body.model_extra or {})))


@router.post("/docs/{doc_id}/concept/scenes")
def add_scene(doc_id: str, body: Body) -> dict:
    return edit(doc_id, "SCENE", _concept(lambda C, h, d: CS.add_scene(C, body.model_extra or {})))


@router.delete("/docs/{doc_id}/concept/scenes/{sid}")
def remove_scene(doc_id: str, sid: str) -> dict:
    def run(C, h, d):
        before = len(C["scenes"])
        C["scenes"] = [s for s in C["scenes"] if s["id"] != sid]
        if len(C["scenes"]) == before:
            raise KeyError("No scene %s." % sid)
        return {"removed": sid}

    return edit(doc_id, "SCENE", _concept(run))


@router.post("/docs/{doc_id}/concept/entourage")
def add_entourage(doc_id: str, body: Body) -> dict:
    return edit(doc_id, "ENTOURAGE", _concept(lambda C, h, d: CS.add_entourage(C, body.model_extra or {})))


@router.delete("/docs/{doc_id}/concept/entourage/{eid}")
def remove_entourage(doc_id: str, eid: str) -> dict:
    def run(C, h, d):
        if C["entourage"].pop(eid, None) is None:
            raise KeyError("No entourage item %s." % eid)
        return {"removed": eid}

    return edit(doc_id, "ENTOURAGE", _concept(run))


@router.post("/docs/{doc_id}/concept/guides")
def add_guide(doc_id: str, body: Body) -> dict:
    return edit(doc_id, "GUIDE", _concept(lambda C, h, d: CS.add_guide(C, body.model_extra or {})))


@router.delete("/docs/{doc_id}/concept/guides")
def clear_guides(doc_id: str) -> dict:
    def run(C, h, d):
        n = len(C["guides"])
        C["guides"] = []
        return {"removed": n}

    return edit(doc_id, "GUIDE", _concept(run))


@router.post("/docs/{doc_id}/concept/sketch")
def fit_stroke(doc_id: str, body: StrokeBody) -> dict:
    def run(C, h, d):
        shp = sketch.fit(body.points, body.tolerance)
        tips = sketch.suggest(shp, C["sketches"][-5:])
        C["sketches"] = (C["sketches"] + [shp])[-20:]
        return {"shape": shp, "suggestions": tips}

    return edit(doc_id, "SKETCH", _concept(run))


@router.post("/docs/{doc_id}/concept/materials")
def photo_material(doc_id: str, body: PathBody) -> dict:
    _guard(body.path)
    if not os.path.isfile(body.path):
        raise HTTPException(404, "No photo at %s." % body.path)

    def run(C, h, d):
        from app.concept import photo
        from app.core import config

        m = photo.make(body.path, os.path.join(str(config.data_dir()), "materials"), body.name)
        mid = CS.new_id(C, "MT")
        C["materials"][mid] = {"id": mid, **m}
        return C["materials"][mid]

    return edit(doc_id, "MATERIAL", _concept(run))


@router.post("/docs/{doc_id}/concept/dae")
def export_dae(doc_id: str, body: PathBody) -> dict:
    _guard(body.path)

    def run(h, d):
        from app.building import service as bservice
        from app.routers import site as rsite

        target = checked(body.path, (".dae",), ".dae")
        _guard(target)
        parts = []
        if bservice.has_geometry(h):
            parts.append(("Building", bservice.arrays(d.id, h)[1]))
        if rsite.has_site(d):
            parts.append(("Site", rsite.arrays(d)))
        c = arrays(d)
        if len(c["verts"]):
            parts.append(("Concept", c))
        if not parts:
            raise ValueError("There is nothing to export yet.")
        text = CM.dae(parts)
        with open(target + ".part", "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(target + ".part", target)
        return {"path": target, "parts": [p[0] for p in parts], "elements": sum(len(p[1]["tstart"]) for p in parts)}

    return read(doc_id, run)
