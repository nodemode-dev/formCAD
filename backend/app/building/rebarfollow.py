import copy
import hashlib

from app.building import model as M

GEOMETRY = ("kind", "start", "end", "at", "z", "z2", "height", "profile", "rotation", "thickness", "outline", "bulge", "direction", "rise", "risers", "going", "width", "shape", "turn", "sill")


def stand(h: dict, ids: list) -> str:
    """The shape and place of the concrete the bars were made for."""
    out = []
    for i in ids:
        e = h["elements"].get(i)
        if e is None:
            return ""
        z = M.base_z(h, e)
        out.append(({k: e[k] for k in GEOMETRY if k in e}, round(z, 3), round(M.top_z(h, e, e["height"]), 3) if isinstance(e.get("height"), (int, float)) else 0.0))
    return hashlib.md5(repr(out).encode()).hexdigest()[:16]


def _with(h: dict, e: dict, by: dict) -> list:
    return list(dict.fromkeys(i for i in (e["host"], by["for"], by["o"].get("other")) if i))


def noted(h: dict, host_id: str, how: str, o: dict, made: list) -> list:
    """Keeps with each set how it was made, so that it can be made again when its concrete changes."""
    for e in made:
        if e["kind"] == "rebar" and e["host"] in h["elements"] and h["elements"][e["host"]]["kind"] != "freeform":
            by = {"for": host_id, "how": how, "o": copy.deepcopy(o), "in": e["host"]}
            e["fab"] = {**(e.get("fab") or {}), "by": by, "as": stand(h, _with(h, e, by))}
    return made


def stale(h: dict, e: dict) -> bool:
    fab = e.get("fab") or {}
    by = fab.get("by")
    if not by or not fab.get("as") or e.get("host") not in h["elements"]:
        return False
    return fab["as"] != stand(h, _with(h, e, by))


def _again(h: dict, e: dict, by: dict, name: str) -> list | None:
    from app.building import rebar as RB
    from app.building import steel as S

    room = {**h, "elements": {k: copy.copy(v) for k, v in h["elements"].items() if v["kind"] != "rebar"}}
    try:
        made = S.mesh_for(room, by["for"], **by["o"]) if by["how"] == "mesh" else RB.place(room, by["for"], copy.deepcopy(by["o"]))
    except (ValueError, KeyError, TypeError):
        return None
    return next((x["bars"] for x in made if x["kind"] == "rebar" and x["host"] == e["host"] and (x.get("fab") or {}).get("set") == name), None)


def refresh(h: dict, raw: dict) -> dict:
    """The set as its concrete now wants it. A set that was changed by hand stays as it is."""
    fab = raw.get("fab") or {}
    by = fab.get("by")
    if not by or raw.get("host") not in h["elements"]:
        return raw
    if by["in"] != raw["host"]:
        if by["for"] != by["in"] or by["o"].get("other") or by["o"].get("piles"):
            raw["fab"] = {k: v for k, v in fab.items() if k not in ("by", "as")}
            return raw
        by = {**by, "for": raw["host"], "in": raw["host"]}
        fab = {**fab, "by": by}
    now = stand(h, _with(h, raw, by))
    if fab.get("as") == now or fab.get("hand"):
        return raw
    bars = _again(h, raw, by, fab.get("set", ""))
    if bars:
        raw["bars"], raw["bar_marks"], raw["fab"] = bars, [], {**fab, "as": now}
    return raw


def follow(h: dict) -> dict:
    """Makes every set again whose concrete has changed since."""
    done, left = [], []
    for e in [x for x in h["elements"].values() if x["kind"] == "rebar" and stale(h, x)]:
        refresh(h, e)
        (left if stale(h, e) else done).append(e["id"])
    return {"sets": done, "left": left}


def by_hand(e: dict) -> None:
    if (e.get("fab") or {}).get("by"):
        e["fab"] = {**e["fab"], "hand": True}
