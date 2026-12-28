import copy

from app.bodies import refgeo
from app.part import registry
from app.part.registry import PartError

SOURCE = "refgeo"
FLAT = ("plane", "cs")


def name_in(spec) -> str:
    return str(spec.get("name") or spec.get("ref") or "")


def record(d, name) -> dict:
    try:
        rec = refgeo.Resolver(d).record(str(name))
    except refgeo.RefError as err:
        have = [r["name"] for r in refgeo.records(d) if r["kind"] in FLAT]
        t = d.tables.get(refgeo.TABLE)
        known = t is not None and t.get(str(name)) is not None
        raise PartError(str(err) if known or not have else "%s The planes here are %s." % (err, ", ".join(have)))
    if rec["kind"] not in FLAT:
        raise PartError("%s is not a plane." % rec["name"])
    return rec


def reference(d, raw) -> dict:
    """A feature's reference to a plane, with the source that knows how to place it."""
    out = copy.deepcopy(raw)
    source = out.get("source") or (out.get("kind") if out.get("kind") in registry.PLANE_SOURCES else SOURCE)
    if source not in registry.PLANE_SOURCES:
        raise PartError("Unknown plane source %s." % source)
    out.update(kind="plane", source=source)
    if source == SOURCE:
        if not name_in(out):
            raise PartError("Name the reference plane.")
        out["name"] = record(d, name_in(out))["name"]
        out.pop("ref", None)
    return out


def held(step, name) -> dict:
    """Where a plane lies for this feature: on the part as it is before it."""
    from app.bodies import planehistory

    try:
        rec = planehistory.seen_by(step).record(str(name))
    except refgeo.RefError:
        rec = record(step.d, name)
    if rec["kind"] not in FLAT:
        raise PartError("%s is not a plane." % rec["name"])
    return rec["geometry"]


def refgeo_plane(step, spec):
    if not name_in(spec):
        raise PartError("Name the reference plane.")
    g = held(step, name_in(spec))
    s = step.mm
    return {"origin": [c * s for c in g["origin"]], "x": list(g["x"]), "y": list(g["y"]), "z": list(g["z"])}


registry.register_plane_source(SOURCE, refgeo_plane)
