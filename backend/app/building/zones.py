from app.building import model as M
from app.building import rooms

KINDS = ("occupancy", "thermal", "fire", "lighting", "rental", "security", "other")


def _normal(h: dict, raw: dict, old: dict | None = None) -> dict:
    name = str(raw.get("name", (old or {}).get("name")) or "").strip()[:80]
    if not name:
        raise M.BuildingError("A zone needs a name.")
    if any(z["name"].lower() == name.lower() and z["id"] != (old or {}).get("id") for z in h["zones"].values()):
        raise M.BuildingError("There is already a zone called %s." % name)
    kind = str(raw.get("kind", (old or {}).get("kind")) or "occupancy")
    if kind not in KINDS:
        raise M.BuildingError("A zone is one of %s." % ", ".join(KINDS))
    spaces = [str(s) for s in raw.get("spaces", (old or {}).get("spaces")) or []]
    for s in spaces:
        if M.get(h, s)["kind"] != "space":
            raise M.BuildingError("A zone holds rooms; %s is not a room." % s)
    return {"name": name, "kind": kind, "spaces": list(dict.fromkeys(spaces)), "color": int(M.num(raw.get("color", (old or {}).get("color", 0)) or 0, "colour", 0, 255))}


def add(h: dict, raw: dict) -> dict:
    z = _normal(h, raw)
    z["id"] = "Z%d" % h["next"]
    h["next"] += 1
    h["zones"][z["id"]] = z
    return z


def edit(h: dict, zid: str, raw: dict) -> dict:
    old = h["zones"].get(zid)
    if old is None:
        raise KeyError("The building has no zone %s." % zid)
    if raw.get("add") or raw.get("take"):
        have = [s for s in old["spaces"] if s not in (raw.get("take") or []) and s in h["elements"]]
        raw = {**raw, "spaces": have + [s for s in raw.get("add") or [] if s not in have]}
    z = _normal(h, raw, old)
    z["id"] = zid
    h["zones"][zid] = z
    return z


def remove(h: dict, zid: str) -> dict:
    if h["zones"].pop(zid, None) is None:
        raise KeyError("The building has no zone %s." % zid)
    return {"removed": zid}


def of(h: dict, sid: str, kind: str = "") -> list:
    return [z for z in (h.get("zones") or {}).values() if sid in z["spaces"] and (not kind or z["kind"] == kind)]


def summary(h: dict) -> list:
    out = []
    for z in h["zones"].values():
        here = [h["elements"][s] for s in z["spaces"] if s in h["elements"]]
        q = [rooms.measure(h, e) for e in here]
        out.append({**z, "spaces": [e["id"] for e in here], "rooms": len(here), "area_m2": round(sum(x["area_m2"] for x in q), 3), "volume_m3": round(sum(x["volume_m3"] for x in q), 3)})
    return sorted(out, key=lambda z: (z["kind"], z["name"]))
