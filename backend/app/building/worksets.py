"""Worksets: named parts of the building that can be hidden in the 3D view or closed to changes."""
from app.building import model as M

MOST = 100


def rows(h: dict) -> list:
    return h["options"].get("worksets") or [{"id": "WS1", "name": "Building", "visible": True, "locked": False}]


def _ready(h: dict) -> list:
    if not h["options"].get("worksets"):
        h["options"]["worksets"] = rows(h)
    return h["options"]["worksets"]


def of(h: dict, e: dict) -> str:
    return e.get("workset") or rows(h)[0]["id"]


def get(h: dict, ident: str) -> dict:
    for w in rows(h):
        if ident and ident.lower() in (w["id"].lower(), w["name"].lower()):
            return w
    raise M.BuildingError("There is no workset %s. The worksets are %s." % (ident, ", ".join(w["name"] for w in rows(h))))


def take(h: dict, raw: dict, e: dict) -> None:
    if raw.get("workset"):
        e["workset"] = get(h, str(raw["workset"]))["id"]


def hidden(h: dict) -> set:
    return {w["id"] for w in rows(h) if not w["visible"]}


def _name(h: dict, name, skip: str = "") -> str:
    name = str(name or "").strip()[:60]
    if not name:
        raise M.BuildingError("A workset needs a name.")
    if any(w["name"].lower() == name.lower() and w["id"] != skip for w in rows(h)):
        raise M.BuildingError("There is already a workset called %s." % name)
    return name


def add(h: dict, name: str) -> dict:
    ws = _ready(h)
    if len(ws) >= MOST:
        raise M.BuildingError("A building holds at most %d worksets." % MOST)
    w = {"id": "WS%d" % (max(int(x["id"][2:]) for x in ws) + 1), "name": _name(h, name), "visible": True, "locked": False}
    ws.append(w)
    return w


def edit(h: dict, ident: str, values: dict) -> dict:
    _ready(h)
    w = get(h, ident)
    if "name" in values:
        w["name"] = _name(h, values["name"], w["id"])
    for k in ("visible", "locked"):
        if k in values:
            w[k] = bool(values[k])
    if values.get("active"):
        h["options"]["workset"] = w["id"]
    return w


def remove(h: dict, ident: str) -> dict:
    ws = _ready(h)
    w = get(h, ident)
    if len(ws) == 1:
        raise M.BuildingError("A building keeps at least one workset.")
    into = next(x for x in ws if x is not w)["id"]
    moved = [e for e in h["elements"].values() if of(h, e) == w["id"]]
    ws.remove(w)
    for e in moved:
        e["workset"] = into
    if h["options"].get("workset") == w["id"]:
        h["options"]["workset"] = into
    return {"removed": w["id"], "into": into, "elements": len(moved)}


def give(h: dict, ids: list, ident: str) -> list:
    w = get(h, ident)["id"]
    _ready(h)
    for i in ids:
        M.get(h, str(i))["workset"] = w
    return [str(i) for i in ids]


def guard(before: dict, h: dict) -> None:
    """A closed workset holds: nothing in it is changed, added or removed by hand."""
    was = ((before.get("options") or {}).get("worksets")) or []
    shut = {w["id"]: w["name"] for w in was if w["locked"]} if was else {}
    if not shut:
        return
    first = was[0]["id"]
    old, new = before.get("elements") or {}, h["elements"]
    for i in {**old, **new}:
        a, b = old.get(i), new.get(i)
        if a == b:
            continue
        for e in (a, b):
            w = e and (e.get("workset") or first)
            if w in shut:
                raise M.BuildingError("%s is in the workset %s, which is closed to changes. Open it first." % (i, shut[w]))


def summary(h: dict) -> dict:
    n: dict = {}
    for e in h["elements"].values():
        w = of(h, e)
        n[w] = n.get(w, 0) + 1
    return {"active": h["options"].get("workset") or rows(h)[0]["id"], "list": [{**w, "elements": n.get(w["id"], 0)} for w in rows(h)]}
