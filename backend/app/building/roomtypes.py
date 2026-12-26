"""Room types: what a kind of room gets on its floor, its ceiling and its walls. The floor and ceiling of a room are made from
its type and kept: they follow the outline of the room, take each change of the type, and go when the room goes."""
from app.building import holding
from app.building import model as M

MADE = {"floor": "slab", "ceiling": "ceiling"}
TEXTS = ("department", "occupancy")
MOST = 500


def table(h: dict) -> dict:
    return h.setdefault("room_types", {})


def get(h: dict, tid: str) -> dict:
    t = table(h).get(str(tid)) or next((x for x in table(h).values() if x["name"].lower() == str(tid).lower()), None)
    if t is None:
        names = ", ".join(x["name"] for x in table(h).values())
        raise M.BuildingError("There is no room type %s. %s" % (tid, "The room types are %s." % names if names else "There is none yet."))
    return t


def _part(h: dict, what: str, raw) -> dict | None:
    if raw is None or raw is False or raw == "":
        return None
    if not isinstance(raw, dict):
        raise M.BuildingError("The %s of a room type is {type} or {thickness, material%s}." % (what, ", height" if what == "ceiling" else ""))
    allowed = ("type", "thickness", "material", *(("height",) if what == "ceiling" else ()))
    from app.building import params

    params.names(raw, allowed, "the %s of a room type" % what)
    out: dict = {}
    if raw.get("type"):
        from app.building import types

        t = types.get(h, raw["type"])
        if t["kind"] != MADE[what]:
            raise M.BuildingError("%s is a %s type, not for a %s." % (t["name"], t["kind"], what))
        out["type"] = t["id"]
    else:
        out["thickness"] = M.num(raw.get("thickness", 20.0 if what == "floor" else 12.5), "%s thickness" % what, 0.5, 2000)
        out["material"] = str(raw.get("material") or ("Timber" if what == "floor" else "Plasterboard"))[:60]
    if what == "ceiling":
        out["height"] = M.num(raw.get("height", 2500.0), "ceiling height", 500, 1e5)
    return out


def _normal(h: dict, raw: dict, old: dict | None = None) -> dict:
    from app.building import kinds, params

    params.names(raw, ("name", "floor", "ceiling", "finishes", *TEXTS), "a room type")
    v = {**(old or {}), **raw}
    name = str(v.get("name") or "").strip()[:80]
    if not name:
        raise M.BuildingError("A room type needs a name.")
    if any(t["name"].lower() == name.lower() and t["id"] != (old or {}).get("id") for t in table(h).values()):
        raise M.BuildingError("There is already a room type called %s." % name)
    out = {"name": name}
    for k in MADE:
        got = _part(h, k, v.get(k))
        if got:
            out[k] = got
    f = v.get("finishes") or {}
    if not isinstance(f, dict):
        raise M.BuildingError("finishes is {floor, base, wall, ceiling}.")
    params.names(f, kinds.FINISHES, "finishes")
    f = {k: str(x)[:80] for k, x in f.items() if x}
    if f:
        out["finishes"] = f
    for k in TEXTS:
        if v.get(k):
            out[k] = str(v[k])[:80]
    return out


def add(h: dict, raw: dict) -> dict:
    if len(table(h)) >= MOST:
        raise M.BuildingError("A building holds at most %d room types." % MOST)
    t = _normal(h, raw)
    t["id"] = "RT%d" % h["next"]
    h["next"] += 1
    table(h)[t["id"]] = t
    return t


def edit(h: dict, tid: str, raw: dict) -> dict:
    old = get(h, tid)
    t = _normal(h, raw, old)
    t["id"] = old["id"]
    table(h)[t["id"]] = t
    return t


def remove(h: dict, tid: str) -> dict:
    t = get(h, tid)
    used = [e for e in h["elements"].values() if e.get("room_type") == t["id"]]
    for e in used:
        e.pop("room_type")
    del table(h)[t["id"]]
    return {"removed": t["id"], "rooms": len(used)}


def give(h: dict, ids: list, tid: str) -> list:
    t = get(h, tid)["id"] if tid else ""
    done = []
    for i in ids:
        e = M.get(h, str(i))
        if e["kind"] != "space":
            raise M.BuildingError("%s is not a room." % i)
        e.pop("without", None)
        if t:
            e["room_type"] = t
        else:
            e.pop("room_type", None)
        done.append(e["id"])
    return done


def _finishes(room: dict, t: dict, was: dict | None) -> None:
    """The room takes the finishes of its type; a finish given to the room by hand stays."""
    f = dict(room.get("finishes") or {})
    for k in {**((was or {}).get("finishes") or {}), **(t.get("finishes") or {})}:
        if f.get(k) in (None, "", ((was or {}).get("finishes") or {}).get(k)):
            f[k] = (t.get("finishes") or {}).get(k)
    f = {k: v for k, v in f.items() if v}
    if f:
        room["finishes"] = f
    else:
        room.pop("finishes", None)
    for k in TEXTS:
        if room.get(k) in (None, "", (was or {}).get(k)):
            if t.get(k):
                room[k] = t[k]
            else:
                room.pop(k, None)


def _thick(h: dict, part: dict) -> float:
    t = h["types"].get(part.get("type") or "")
    return float(t["thickness"]) if t else part["thickness"]


def _wanted(h: dict, room: dict, what: str, part: dict) -> dict:
    v = {"kind": MADE[what], "storey": room["storey"], "outline": room["outline"], "bound": None, "name": "%s %s" % (what.capitalize(), room.get("number") or room["name"]),
         **{k: room.get(k) for k in ("status", "phase", "demolished", "workset", "option") if room.get(k)}}
    v.update({"type": part["type"], "own": []} if part.get("type") else {"type": None, "layers": None, "thickness": part["thickness"], "material": part["material"]})
    if what == "ceiling":
        v.update(height=part["height"], offset=room.get("offset") or 0.0)
    else:
        v["offset"] = (room.get("offset") or 0.0) + _thick(h, part)
    return v


def _holes(h: dict, host: dict, room: dict) -> None:
    want = room.get("holes") or []
    mine = [o for o in h["elements"].values() if o.get("room") == room["id"] and o.get("host") == host["id"]]
    if [o["outline"] for o in mine] == want:
        return
    for o in mine:
        del h["elements"][o["id"]]
    for q in want:
        M.add(h, {"kind": "opening", "host": host["id"], "outline": q})["room"] = room["id"]


def follow(before: dict, h: dict) -> None:
    kinds = {v: k for k, v in MADE.items()}
    made: dict = {}
    for e in list(h["elements"].values()):
        if e.get("room") and e["kind"] in kinds:
            made[(e["room"], kinds[e["kind"]])] = e
    old = (before or {}).get("elements") or {}
    types = h.get("room_types") or {}
    if not made and not types:
        return
    had = {(e["room"], kinds[e["kind"]]) for e in old.values() if e.get("room") and e["kind"] in kinds}
    gone = [e["id"] for (rid, _what), e in made.items() if rid not in h["elements"] or not h["elements"][rid].get("room_type")]
    if gone:
        M.remove(h, gone)
        holding.say(h, "%d floors and ceilings that room types had made went with their rooms." % len(gone))
    for room in [e for e in h["elements"].values() if e["kind"] == "space" and e.get("room_type")]:
        t = types.get(room["room_type"])
        if t is None:
            room.pop("room_type")
            continue
        was_room = old.get(room["id"]) or {}
        _finishes(room, t, ((before or {}).get("room_types") or {}).get(was_room.get("room_type") or ""))
        for what in MADE:
            e, part = made.get((room["id"], what)), t.get(what)
            if e is not None and e["id"] not in h["elements"]:
                e = None
            if part is None:
                if e is not None:
                    M.remove(h, [e["id"]])
                continue
            if e is None:
                if (room["id"], what) in had and was_room.get("room_type") == t["id"] and room.get("without") == was_room.get("without") and what not in (room.get("without") or []):
                    room["without"] = [*(room.get("without") or []), what]
                    holding.say(h, "%s stays without its %s. Give it the room type again to get it back." % (room["name"], what))
                if what in (room.get("without") or []):
                    continue
                e = M.add(h, {k: v for k, v in _wanted(h, room, what, part).items() if v is not None})
                e["room"] = room["id"]
            else:
                want = _wanted(h, room, what, part)
                change = {k: v for k, v in want.items() if (e.get(k) or None) != (v or None)}
                if change:
                    e = M.renew(h, e["id"], {**e, **change})
            _holes(h, e, room)


def summary(h: dict) -> list:
    out = []
    for t in sorted((h.get("room_types") or {}).values(), key=lambda t: t["name"].lower()):
        here = [e for e in h["elements"].values() if e.get("room_type") == t["id"]]
        out.append({**t, "rooms": len(here), "area_m2": round(sum(_area(e) for e in here), 3)})
    return out


def _area(e: dict) -> float:
    return (abs(M.area(e["outline"])) - sum(abs(M.area(q)) for q in e.get("holes") or [])) / 1e6
