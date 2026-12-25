import math

from app.building import model as M
from app.building import walls

WORDS = {"door": "door", "window": "window", "opening": "opening", "dormer": "dormer", "railing": "railing", "slab": "floor", "ceiling": "ceiling", "roof": "roof"}


def say(h: dict, text: str) -> None:
    said = h.setdefault("_said", [])
    if text not in said:
        said.append(text)


def name_of(e: dict) -> str:
    return "%s %s" % (WORDS.get(e["kind"], e["kind"]), e["id"])


def _same(a, b) -> bool:
    return math.dist(a, b) < 1e-6


def reversed_(old: dict, new: dict) -> bool:
    return _same(old["start"], new["end"]) and _same(old["end"], new["start"])


def changed(old: dict, new: dict) -> bool:
    return not (_same(old["start"], new["start"]) and _same(old["end"], new["end"]) and abs((old.get("bulge") or 0.0) - (new.get("bulge") or 0.0)) < 1e-9)


def _riding(old: dict, new: dict) -> bool:
    d = [[n[i] - o[i] for i in (0, 1)] for o, n in ((old["start"], new["start"]), (old["end"], new["end"]))]
    return math.dist(d[0], d[1]) < 1e-3 and abs((old.get("bulge") or 0.0) - (new.get("bulge") or 0.0)) < 1e-9


def along(old: dict, new: dict, at: float) -> float:
    """Where on the changed wall the place lies that was at this distance on the old one. A wall that only moved takes it along."""
    if _riding(old, new):
        return at
    p = walls.at(old, at)[0]
    d, s, _ = walls.nearest(new, p)
    if not (_same(old["start"], new["start"]) or _same(old["end"], new["end"]) or reversed_(old, new)):
        c, u, _ = walls.at(new, s)
        if abs((p[0] - c[0]) * u[0] + (p[1] - c[1]) * u[1]) > 1.0:
            return at
    return s


def _turned(old: dict, new: dict, child: dict) -> dict:
    if child["kind"] != "door" or not reversed_(old, new):
        return {}
    return {"side": "left" if child.get("side") == "right" else "right", "swing": {"left": "right", "right": "left"}.get(child.get("swing"), child.get("swing"))}


def shape(old: dict, new: dict) -> list:
    """The profile of a wall whose ends moved, its corners at the same places."""
    a, b = walls.length(old), walls.length(new)
    out = []
    for x, z in old["shape"]:
        s = (b if x > a - 1.0 else 0.0) if x > a - 1.0 or x < 1.0 else along(old, new, x)
        if reversed_(old, new) and (x < 1.0 or x > a - 1.0):
            s = b if x < 1.0 else 0.0
        out.append([min(max(s, 0.0), b), z])
    return out[::-1] if reversed_(old, new) else out


def children(h: dict, old: dict, new: dict) -> None:
    """Doors, windows and openings stay at their place in the world when their wall changes, as long as they fit."""
    moved = new["kind"] == "wall" and changed(old, new)
    for child in [c for c in h["elements"].values() if c.get("host") == new["id"]]:
        raw, want = child, None
        if moved and isinstance(child.get("at"), (int, float)):
            want = along(old, new, float(child["at"]))
            raw = {**child, "at": want, **_turned(old, new, child)}
        try:
            e = M.renew(h, child["id"], raw)
        except M.BuildingError as err:
            before = {**h, "elements": {**h["elements"], new["id"]: old}}
            try:
                M.normalise(before, child)
            except M.BuildingError:
                continue
            raise M.BuildingError("The %s would no longer fit in %s. Move, change or delete it first. %s" % (name_of(child), new["id"], err))
        if want is not None and abs(e["at"] - want) > 0.5:
            gone = math.dist(walls.at(old, float(child["at"]))[0], walls.at(new, e["at"])[0])
            say(h, "The %s no longer fits at its place. It moved %d mm to stay inside %s." % (name_of(e), round(gone), new["id"]))
