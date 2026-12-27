import copy
import hashlib

from app.building import model as M

GEOMETRY = ("kind", "start", "end", "at", "z", "z2", "height", "profile", "rotation", "thickness", "outline", "bulge", "direction", "rise", "risers", "going", "width", "shape", "turn", "sill")


POINTS = ("start", "end", "at", "outline")


def _less(v, p):
    if isinstance(v, (list, tuple)) and v and isinstance(v[0], (int, float)):
        return [round(float(v[0]) - p[0], 3) + 0.0, round(float(v[1]) - p[1], 3) + 0.0, *v[2:]]
    return [_less(q, p) for q in v] if isinstance(v, (list, tuple)) else v


def _place(h: dict, e: dict) -> list:
    v = next((e[k] for k in POINTS if isinstance(e.get(k), (list, tuple))), [0.0, 0.0])
    while isinstance(v[0], (list, tuple)):
        v = v[0]
    return [round(float(v[0]), 4), round(float(v[1]), 4), round(M.base_z(h, e), 4)]


def stand(h: dict, ids: list) -> dict:
    """The form of the concrete the bars were made for, and where it stands."""
    out, at = [], [0.0, 0.0, 0.0]
    for i in ids:
        e = h["elements"].get(i)
        if e is None:
            return {"form": "", "at": at}
        if i == ids[0]:
            at = _place(h, e)
        high = round(M.top_z(h, e, e["height"]) - at[2], 3) if isinstance(e.get("height"), (int, float)) else 0.0
        out.append(({k: _less(e[k], at) if k in POINTS else e[k] for k in GEOMETRY if k in e}, round(M.base_z(h, e) - at[2], 3), high))
    return {"form": hashlib.md5(repr(out).encode()).hexdigest()[:16], "at": at}


def _shift(bars: list, a: list, b: list) -> list:
    d = [q - p for p, q in zip(a, b)]
    return [[[round(c + v, 3) for c, v in zip(p, d)] for p in bar] for bar in bars]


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
    old = h["elements"].get(raw.get("id") or "")
    if old is not None and old is not raw and old.get("bars") != raw.get("bars"):
        fab = raw["fab"] = {**fab, "hand": True}
    moved = by["in"] != raw["host"]
    if moved:
        if by["for"] != by["in"] or by["o"].get("other") or by["o"].get("piles"):
            raw["fab"] = {k: v for k, v in fab.items() if k not in ("by", "as")}
            return raw
        by = {**by, "for": raw["host"], "in": raw["host"]}
        fab = raw["fab"] = {**fab, "by": by}
    now, was = stand(h, _with(h, raw, by)), fab.get("as")
    if was == now or not was:
        return raw
    if was["form"] == now["form"]:
        if not moved:
            raw["bars"] = _shift(raw["bars"], was["at"], now["at"])
        raw["fab"] = {**fab, "as": now}
        return raw
    if fab.get("hand"):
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
    from app.building import rebar

    rebar.remark(h)
    return {"sets": done, "left": left}


def by_hand(e: dict) -> None:
    if (e.get("fab") or {}).get("by"):
        e["fab"] = {**e["fab"], "hand": True}
