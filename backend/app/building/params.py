"""The names a building element takes. A name that is not one of them is refused, with the one that was probably meant."""
import difflib

from app.building import model as M

COMMON = ("kind", "id", "storey", "name", "status", "phase", "demolished", "workset", "classification", "psets", "option", "keynote", "offset", "top", "description", "grid", "near", "seq", "expr", "history", "fab", "guid", "own")
LAID = ("type", "layers", "thickness", "material")
HOLE = ("host", "at", "width", "height", "sill", "form")
OWN = {
    "wall": ("start", "end", "bulge", *LAID, "height", "external", "priority", "unjoined", "attach", "shape", "slant"),
    "slab": ("outline", *LAID, "bound"),
    "roof": ("outline", *LAID, "bound", "roof", "slope", "edge", "edges"),
    "ceiling": ("outline", *LAID, "bound", "height", "tile"),
    "column": ("mark", "at", "type", "profile", "height", "rotation", "material", "grade", "cuts"),
    "beam": ("mark", "start", "end", "z", "z2", "type", "profile", "material", "grade", "cuts"),
    "stair": ("start", "direction", "type", "width", "rise", "risers", "going", "shape", "turn", "material", "waist", "winders", "first", "radius"),
    "ramp": ("start", "direction", "width", "rise", "slope", "shape", "turn", "flight", "landing", "thickness", "material"),
    "railing": ("type", "host", "side", "path", "height", "spacing", "infill", "material"),
    "curtain": ("start", "end", "type", "height", "rows", "cols", "mullion", "material", "panels"),
    "door": (*HOLE, "type", "swing", "side", "frame", "leaves", "cols", "rows", "material", "look", "external"),
    "window": (*HOLE, "type", "swing", "frame", "leaves", "cols", "rows", "material", "look", "external"),
    "space": ("outline", "holes", "height", "thickness", "number", "finishes", "department", "occupancy", "follow", "loose", "room_type"),
    "separator": ("start", "end"),
    "mass": ("outline", "height", "thickness", "storeys", "programme"),
    "object": ("definition", "at", "rotation", "params", "ifc_class", "material"),
    "freeform": ("mesh", "ifc_class", "source", "material", "paint", "wrap", "wrap_cell", "wrapped"),
    "opening": (*HOLE, "outline", "bound", "through"),
    "dormer": ("host", "at", "width", "height", "wall", "thickness", "eave", "roof", "slope", "window", "material"),
}
MEANT = {"length": "start and end", "x": "at", "y": "at", "position": "at", "points": "outline", "level": "storey", "floor": "storey", "angle": "direction or rotation", "wall": "host", "depth": "thickness", "elevation": "offset", "sill_height": "sill"}


def names(raw: dict, allowed, what: str) -> None:
    bad = [str(k) for k in raw if k not in allowed]
    if not bad:
        return
    k = bad[0]
    near = difflib.get_close_matches(k.lower(), allowed, 1, 0.7)
    also = near[0] if near else MEANT.get(k.lower(), "") if all(w in allowed for w in MEANT.get(k.lower(), "").split(" and ")) else ""
    raise M.BuildingError("%s is not a value of %s.%s The values are %s." % (k, what, " Did you mean %s?" % also if also else "", ", ".join(sorted(allowed))))


def of(kind: str) -> tuple | None:
    """The names a kind takes, or None for a kind that is made by a tool of its own."""
    return (*COMMON, *OWN[kind]) if kind in OWN else None


def check(kind, raw: dict) -> None:
    allowed = of(str(kind or ""))
    if allowed is not None:
        names(raw, allowed, "a %s" % kind)


def check_type(kind, raw: dict) -> None:
    from app.building import types

    if kind in types.DRIVEN:
        names(raw, ("kind", "name", "id", "guid", "psets", "classification", "external", *types.DRIVEN[kind], *types.TEXTS, *types.NUMBERS, "used", "with_own", "u_calc"), "a %s type" % kind)


def table() -> dict:
    return {k: sorted(of(k)) for k in OWN}
