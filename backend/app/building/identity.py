"""The lasting name of a project's building, from which IFC ids are made. It is kept in the project, so every reopened file, copy and Save As is the same building."""
import json
import re
import uuid
import weakref

FIELD = "uid"
_made: "weakref.WeakKeyDictionary" = weakref.WeakKeyDictionary()
GUID = re.compile(r"[0-3][0-9A-Za-z_$]{21}\Z")
COUNTED = re.compile(r"(\D*)(\d*)")


def _derived(raw: dict) -> str:
    """For files from before the name was kept: made from what the file holds, so that it is the same at every opening."""
    text = json.dumps({k: v for k, v in raw.items() if k not in (FIELD, "_said")}, sort_keys=True, separators=(",", ":"), default=str)
    return uuid.uuid5(uuid.NAMESPACE_URL, "formcad-building:" + text).hex


def _born(d) -> str:
    if d not in _made:
        _made[d] = uuid.uuid4().hex
    return _made[d]


def of(d) -> str:
    """The project's id. Reading it changes nothing in the drawing."""
    from app.building import model as M

    raw = d.header.get(M.HEADER)
    if isinstance(raw, dict):
        if raw.get(FIELD):
            return str(raw[FIELD])
        if raw.get("elements"):
            return _derived(raw)
    return _born(d)


def lasting(doc) -> str:
    """The id for a project that may have no building yet. If the project holds none, it is written into it, which marks the project as changed."""
    from app.building import model as M

    d = doc.drawing
    raw = d.header.get(M.HEADER)
    if not isinstance(raw, dict) or not (raw.get(FIELD) or raw.get("elements")):
        with doc.lock, doc.transaction("PROJECTID"):
            M.save(d, M.header(d))
    return of(d)


def keep(d, h: dict) -> None:
    """Called with every change of the building: the id goes into the project once and stays."""
    if not h.get(FIELD):
        h[FIELD] = of(d)
    _made[d] = h[FIELD]


def _order(eid: str) -> tuple:
    a, n = COUNTED.match(eid).groups()
    return a, int(n or 0), eid


def own(h: dict) -> dict:
    """The IFC ids that elements came with, by element id. Each is given once, to the element made first."""
    rows = [(i, ((h["elements"][i].get("psets") or {}).get("Identity") or {}).get("IfcGlobalId")) for i in sorted(h["elements"], key=_order)]
    out, seen = {}, set()
    for i, g in rows:
        if isinstance(g, str) and GUID.match(g) and g not in seen:
            seen.add(g)
            out[i] = g
    return out


def fresh(raw: dict) -> dict:
    """A copied element is a new one: it leaves the IFC id of the first behind."""
    sets = raw.get("psets") or {}
    if "IfcGlobalId" in (sets.get("Identity") or {}):
        rest = {k: v for k, v in sets["Identity"].items() if k != "IfcGlobalId"}
        raw["psets"] = {k: v for k, v in {**sets, "Identity": rest}.items() if k != "Identity" or v}
    return raw


def renew(d) -> None:
    """For a project started from a template: another building than the template's."""
    from app.building import model as M

    raw = d.header.get(M.HEADER)
    if isinstance(raw, dict):
        _made[d] = uuid.uuid4().hex
        d.set_header(M.HEADER, {**raw, FIELD: _made[d]})
