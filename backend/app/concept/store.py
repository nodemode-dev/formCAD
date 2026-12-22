import copy
import math

import numpy as np

from app.concept.shape import ConceptError

SCHEMA = 1
HEADER = "CONCEPT"
STYLES = ("shaded", "white", "material")
ENTOURAGE = ("tree", "conifer", "bush", "person", "child", "seated", "car", "van", "bicycle", "bench", "lamp")
MAX_BOXES = 50
MAX_SCENES = 200
MAX_ITEMS = 2000


def blank() -> dict:
    return {"schema": SCHEMA, "next": 1, "sun": {"lat": 51.4779, "lon": 0.0, "date": "2026-06-21", "time": "12:00", "utc_offset": 1.0, "north": 0.0, "shadows": False},
            "style": "shaded", "edges": True, "scenes": [], "entourage": {}, "materials": {}, "guides": [], "sketches": [], "boxes": [], "photos": []}


def header(d) -> dict:
    raw = d.header.get(HEADER)
    base = blank()
    base["next"] += d.id_base or 0
    if isinstance(raw, dict):
        for k, v in copy.deepcopy(raw).items():
            base[k] = v
    if int(base.get("schema", 1)) > SCHEMA:
        raise ConceptError("This concept was written with schema %s by a newer FormCAD; this version reads schema %d." % (base["schema"], SCHEMA))
    return base


def save(d, C: dict) -> None:
    d.set_header(HEADER, copy.deepcopy(C))


def new_id(C: dict, prefix: str) -> str:
    n = "%s%d" % (prefix, C["next"])
    C["next"] += 1
    return n


def set_sun(C: dict, raw: dict) -> dict:
    from app.concept import sun

    s = dict(C["sun"])
    for k in ("lat", "lon", "utc_offset", "north"):
        if k in raw:
            s[k] = float(raw[k])
    for k in ("date", "time"):
        if k in raw:
            s[k] = str(raw[k])
    if "shadows" in raw:
        s["shadows"] = bool(raw["shadows"])
    if not -90 <= s["lat"] <= 90 or not -180 <= s["lon"] <= 180:
        raise ConceptError("Latitude is -90 to 90 and longitude -180 to 180 degrees.")
    sun.parse(s["date"], s["time"], s["utc_offset"])
    C["sun"] = s
    return s


def set_style(C: dict, raw: dict) -> dict:
    if "style" in raw:
        if raw["style"] not in STYLES:
            raise ConceptError("A style is shaded, white or material.")
        C["style"] = raw["style"]
    if "edges" in raw:
        C["edges"] = bool(raw["edges"])
    return {"style": C["style"], "edges": C["edges"]}


def add_scene(C: dict, raw: dict) -> dict:
    if len(C["scenes"]) >= MAX_SCENES:
        raise ConceptError("A project holds at most %d scenes." % MAX_SCENES)
    cam = raw.get("camera") or {}
    for k in ("position", "target"):
        v = cam.get(k)
        if not (isinstance(v, list) and len(v) == 3 and all(isinstance(x, (int, float)) and math.isfinite(x) for x in v)):
            raise ConceptError("A scene needs a camera with a position and a target.")
    sc = {"id": new_id(C, "SC"), "name": str(raw.get("name") or "Scene %d" % (len(C["scenes"]) + 1))[:60],
          "camera": {"position": [float(x) for x in cam["position"]], "target": [float(x) for x in cam["target"]], "projection": str(cam.get("projection") or "perspective"), "height": float(cam.get("height") or 10000.0)},
          "style": raw.get("style") if raw.get("style") in STYLES else C["style"], "edges": bool(raw.get("edges", C["edges"])), "sun": dict(C["sun"]), "explode": float(raw.get("explode") or 0.0),
          "box": next((b["id"] for b in C.get("boxes") or [] if b.get("on")), "")}
    C["scenes"].append(sc)
    return sc


def three(v, what: str) -> list:
    if not (isinstance(v, (list, tuple)) and len(v) >= 2 and all(isinstance(x, (int, float)) and math.isfinite(x) for x in v)):
        raise ConceptError("%s is a point with numbers." % what)
    return [float(v[0]), float(v[1]), float(v[2]) if len(v) > 2 else 0.0]


def set_box(C: dict, raw: dict) -> dict:
    lo, hi = three(raw.get("min"), "The low corner"), three(raw.get("max"), "The high corner")
    lo, hi = [min(a, b) for a, b in zip(lo, hi)], [max(a, b) for a, b in zip(lo, hi)]
    if any(b - a < 1e-6 for a, b in zip(lo, hi)):
        raise ConceptError("A section box needs a length, a width and a height.")
    box = next((b for b in C["boxes"] if b["id"] == raw.get("id")), None)
    if box is None:
        if len(C["boxes"]) >= MAX_BOXES:
            raise ConceptError("A model holds at most %d section boxes." % MAX_BOXES)
        box = {"id": new_id(C, "SB"), "name": str(raw.get("name") or "Section box %d" % (len(C["boxes"]) + 1))[:60], "on": True}
        C["boxes"].append(box)
    if raw.get("name"):
        box["name"] = str(raw["name"])[:60]
    box.update(min=lo, max=hi)
    show_box(C, box["id"] if raw.get("on", True) else "")
    return box


def show_box(C: dict, bid: str) -> None:
    if bid and not any(b["id"] == bid for b in C["boxes"]):
        raise ConceptError("There is no section box %s." % bid)
    for b in C["boxes"]:
        b["on"] = b["id"] == bid


def light(C: dict) -> dict:
    from app.concept import sun

    s = C["sun"]
    p = sun.position(s["lat"], s["lon"], sun.parse(s["date"], s["time"], s["utc_offset"]))
    return {**s, "altitude": p["altitude"], "azimuth": p["azimuth"], "direction": sun.direction(p["altitude"], p["azimuth"], float(s.get("north") or 0.0))}


def add_entourage(C: dict, raw: dict) -> dict:
    kind = str(raw.get("kind") or "")
    if kind not in ENTOURAGE:
        raise ConceptError("Choose one of: %s." % ", ".join(ENTOURAGE))
    if len(C["entourage"]) >= MAX_ITEMS:
        raise ConceptError("A project holds at most %d entourage items." % MAX_ITEMS)
    at = raw.get("at") or [0, 0, 0]
    e = {"id": new_id(C, "EN"), "kind": kind, "at": [float(at[0]), float(at[1]), float(at[2]) if len(at) > 2 else 0.0], "rotation": float(raw.get("rotation") or 0.0), "scale": float(raw.get("scale") or 1.0)}
    if not 0.2 <= e["scale"] <= 5:
        raise ConceptError("Entourage scale is 0.2 to 5.")
    C["entourage"][e["id"]] = e
    return e


def add_guide(C: dict, raw: dict) -> dict:
    a, b = raw.get("from"), raw.get("to")
    if not (isinstance(a, list) and isinstance(b, list) and len(a) >= 2 and len(b) >= 2):
        raise ConceptError("A guide runs from one point to another.")
    a3 = [float(a[0]), float(a[1]), float(a[2]) if len(a) > 2 else 0.0]
    b3 = [float(b[0]), float(b[1]), float(b[2]) if len(b) > 2 else 0.0]
    g = {"id": new_id(C, "GD"), "from": a3, "to": b3, "length": round(math.dist(a3, b3), 3)}
    C["guides"].append(g)
    del C["guides"][:-200]
    return g


def prisms(h: dict) -> list:
    from app.building import model as M

    out = []
    for e in h["elements"].values():
        if not M.visible(h, e):
            continue
        if e["kind"] == "mass":
            z0 = M.base_z(h, e)
            out.append({"id": e["id"], "outline": e["outline"], "z0": z0, "z1": z0 + e["height"]})
        elif e["kind"] == "wall":
            a, b = np.asarray(e["start"], float), np.asarray(e["end"], float)
            d = b - a
            L = float(np.linalg.norm(d))
            if L < 1:
                continue
            n = np.array([-d[1], d[0]]) / L * e["thickness"] / 2.0
            z0 = M.base_z(h, e)
            out.append({"id": e["id"], "outline": [(a - n).tolist(), (b - n).tolist(), (b + n).tolist(), (a + n).tolist()], "z0": z0, "z1": z0 + e["height"]})
        elif e["kind"] in ("slab", "roof") and e.get("outline"):
            z0 = M.base_z(h, e)
            out.append({"id": e["id"], "outline": e["outline"], "z0": z0 - e.get("thickness", 200), "z1": z0})
    return out
