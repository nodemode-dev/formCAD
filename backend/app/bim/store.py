import copy
import uuid

SCHEMA = 1
HEADER = "BIM"
MAX_MODELS = 32
MAX_JOURNAL = 5000
AREAS = ("coordinate", "model", "sheets", "data", "review", "takeoff", "steel", "site", "concept", "systems", "perform")
GUID_SIGNS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_$"
OPS = ("pset", "attr", "delete", "georef", "place")
ATTRS = ("Name", "Description", "ObjectType", "Tag", "LongName")


class BimStoreError(ValueError):
    pass


def blank() -> dict:
    return {"schema": SCHEMA, "next": 1, "area": "model", "origin": None, "models": {}, "order": [], "bcf": None, "views": [], "ids": []}


def header(d) -> dict:
    raw = d.header.get(HEADER)
    base = blank()
    base["next"] += d.id_base or 0
    if isinstance(raw, dict):
        for k, v in copy.deepcopy(raw).items():
            base[k] = v
    for m in base["models"].values():
        m.setdefault("path", "")
    return base


def is_bim(d) -> bool:
    return isinstance(d.header.get(HEADER), dict)


def save(d, h: dict) -> None:
    d.set_header(HEADER, copy.deepcopy(h))


def ensure(d) -> dict:
    h = header(d)
    if not is_bim(d):
        save(d, h)
    elif int(h.get("schema", 1)) > SCHEMA:
        raise BimStoreError("This BIM project was written with schema %s by a newer FormCAD; this version reads schema %d." % (h.get("schema"), SCHEMA))
    return h


def model(h: dict, mid: str) -> dict:
    m = h["models"].get(mid)
    if m is None:
        raise KeyError("The project has no model %s." % mid)
    return m


def add_model(h: dict, path: str, name: str) -> dict:
    if len(h["models"]) >= MAX_MODELS:
        raise BimStoreError("A project federates at most %d models." % MAX_MODELS)
    if any(m["path"] == path for m in h["models"].values()):
        raise BimStoreError("That file is already in the project.")
    mid = "M%d" % h["next"]
    h["next"] += 1
    rec = {"id": mid, "name": name, "path": path, "visible": True, "opacity": 1.0, "journal": []}
    h["models"][mid] = rec
    h["order"].append(mid)
    return rec


def remove_model(h: dict, mid: str) -> dict:
    rec = model(h, mid)
    if rec["journal"]:
        raise BimStoreError("%s has %d unsaved edits; save or discard them before removing it." % (rec["name"], len(rec["journal"])))
    h["models"].pop(mid)
    h["order"] = [m for m in h["order"] if m != mid]
    return rec


def set_model(h: dict, mid: str, values: dict) -> dict:
    rec = model(h, mid)
    if "name" in values:
        name = str(values["name"] or "").strip()
        if not name or len(name) > 120:
            raise BimStoreError("A model name has 1 to 120 characters.")
        rec["name"] = name
    if "visible" in values:
        rec["visible"] = bool(values["visible"])
    if "opacity" in values:
        rec["opacity"] = max(0.1, min(float(values["opacity"]), 1.0))
    return rec


def push(h: dict, mid: str, entry: dict) -> dict:
    rec = model(h, mid)
    if entry.get("op") not in OPS:
        raise BimStoreError("Unknown edit %s." % entry.get("op"))
    if len(rec["journal"]) >= MAX_JOURNAL:
        raise BimStoreError("%s has %d unsaved edits; save the model first." % (rec["name"], MAX_JOURNAL))
    entry = dict(entry, uid=uuid.uuid4().hex[:12])
    rec["journal"].append(entry)
    return entry


def lasting_guid(key: str, eid: str) -> str:
    """The GlobalId the BIM worker gives an element of the project's building."""
    n = uuid.uuid5(uuid.NAMESPACE_URL, "formcad:%s:%s" % (key, eid)).int
    return "".join(GUID_SIGNS[(n >> (6 * k)) & 63] for k in range(21, -1, -1))


def set_area(h: dict, area: str) -> str:
    if area not in AREAS:
        raise BimStoreError("Unknown BIM area %s." % area)
    h["area"] = area
    return area
