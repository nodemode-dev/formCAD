import re

from app.building import data
from app.building import model as M

WORDS = {
    "wall": "wall", "walls": "wall", "slab": "slab", "slabs": "slab", "floor": "slab", "floors": "slab", "roof": "roof", "roofs": "roof",
    "column": "column", "columns": "column", "beam": "beam", "beams": "beam", "stair": "stair", "stairs": "stair", "staircase": "stair",
    "railing": "railing", "railings": "railing", "curtain": "curtain", "door": "door", "doors": "door", "window": "window", "windows": "window",
    "space": "space", "spaces": "space", "room": "space", "rooms": "space", "mass": "mass", "masses": "mass", "object": "object", "objects": "object",
    "furniture": "object", "freeform": "freeform",
}
STATUS = {"new": "new", "existing": "existing", "demolished": "demolish", "demolish": "demolish", "temporary": "temporary"}
COMPARE = {
    "wider": ("width", ">"), "narrower": ("width", "<"), "taller": ("height", ">"), "higher": ("height", ">"), "lower": ("height", "<"), "shorter": ("length", "<"),
    "longer": ("length", ">"), "thicker": ("thickness", ">"), "thinner": ("thickness", "<"), "larger": ("area", ">"), "bigger": ("area", ">"), "smaller": ("area", "<"),
    "over": (None, ">"), "above": (None, ">"), "under": (None, "<"), "below": (None, "<"), "more": (None, ">"), "less": (None, "<"),
}
UNIT = {"mm": 1.0, "cm": 10.0, "m": 1000.0, "m2": 1e6, "sqm": 1e6, "m3": 1e9}
NUM = re.compile(r"(\d+(?:\.\d+)?)\s*(m2|sqm|m3|mm|cm|m)?\b")


def parse(text: str) -> dict:
    t = " " + re.sub(r"[^a-z0-9.\s]", " ", str(text or "").lower()) + " "
    out: dict = {"kinds": [], "status": [], "external": None, "storey": "", "tests": [], "name": ""}
    words = t.split()
    for w in words:
        if w in WORDS and WORDS[w] not in out["kinds"]:
            out["kinds"].append(WORDS[w])
        if w in STATUS and STATUS[w] not in out["status"]:
            out["status"].append(STATUS[w])
    if " external " in t or " exterior " in t or " outside " in t:
        out["external"] = True
    if " internal " in t or " interior " in t or " inside " in t:
        out["external"] = False
    m = re.search(r"\b(?:on|at|in)\s+(?:the\s+)?((?:level|storey|floor)\s+[a-z0-9]+|[a-z0-9]+\s+(?:level|storey|floor))", t)
    if m:
        out["storey"] = m.group(1).strip()
    m = re.search(r"\bnamed\s+([a-z0-9 ]+?)(?:\s+(?:on|with|wider|taller|larger|that|and)\b|\s*$)", t)
    if m:
        out["name"] = m.group(1).strip()
    for i, w in enumerate(words):
        if w not in COMPARE:
            continue
        prop, op = COMPARE[w]
        rest = " ".join(words[i + 1:i + 4])
        n = NUM.search(rest)
        if not n:
            continue
        unit = n.group(2) or ""
        value = float(n.group(1)) * UNIT.get(unit, 1.0)
        if prop is None:
            prop = "area" if unit in ("m2", "sqm") else "volume" if unit == "m3" else "width"
        if prop == "area" and not unit:
            value *= 1e6
        out["tests"].append((prop, op, value))
    return out


def _outside(h: dict, e: dict, edge) -> bool | None:
    """Whether a wall, door, window or curtain wall is an outside one, as the IFC export says it; None for all else."""
    if e["kind"] == "wall":
        return bool(e.get("external"))
    if e["kind"] == "curtain":
        return bool(e.get("external")) or edge.open_air(e)
    host = h["elements"].get(e.get("host") or "") if e["kind"] in M.HOSTED else None
    return None if host is None else bool(host.get("external")) or edge.open_air(host, float(e["at"]))


def run(h: dict, text: str) -> dict:
    q = parse(text)
    if not (q["kinds"] or q["status"] or q["tests"] or q["external"] is not None or q["storey"] or q["name"]):
        raise data.DataError("Name what to find: a kind of element (walls, doors, rooms), a status, a storey or a size such as wider than 900.")
    sid = ""
    if q["storey"]:
        want = q["storey"].replace("storey", "level").replace("floor", "level")
        for s in h["storeys"]:
            nm = s["name"].lower().replace("storey", "level").replace("floor", "level")
            if nm == want or s["id"].lower() == want.split()[-1] or nm.endswith(" " + want.split()[-1]) and want.split()[0] in ("level",):
                sid = s["id"]
                break
        if not sid:
            raise data.DataError("No storey matches %s." % q["storey"])
    hits = []
    from app.building import export

    edge = export.Edge(h)
    for e in sorted(h["elements"].values(), key=lambda x: x["id"]):
        if not M.visible(h, e):
            continue
        if q["kinds"] and e["kind"] not in q["kinds"]:
            continue
        if q["status"] and e.get("status", "new") not in q["status"]:
            continue
        if q["external"] is not None and _outside(h, e, edge) is not q["external"]:
            continue
        if sid and e["storey"] != sid:
            continue
        if q["name"] and q["name"] not in (e.get("name") or "").lower():
            continue
        ok = True
        if q["tests"]:
            vals = {**{k: v for k, v in e.items() if isinstance(v, (int, float)) and not isinstance(v, bool)}, **data.measure(h, e)}
            for prop, op, value in q["tests"]:
                v = vals.get(prop)
                if v is None or not ((v > value) if op == ">" else (v < value)):
                    ok = False
                    break
        if ok:
            hits.append(e["id"])
    words = []
    if q["status"]:
        words.append("/".join(q["status"]))
    if q["external"] is not None:
        words.append("external" if q["external"] else "internal")
    words.append(", ".join(q["kinds"]) if q["kinds"] else "elements")
    if sid:
        words.append("on " + M.storey(h, sid)["name"])
    for prop, op, value in q["tests"]:
        shown = "%g m2" % (value / 1e6) if prop == "area" else "%g m3" % (value / 1e9) if prop == "volume" else "%g mm" % value
        words.append("%s %s %s" % (prop, "over" if op == ">" else "under", shown))
    if q["name"]:
        words.append("named " + q["name"])
    return {"ids": hits, "count": len(hits), "understood": " ".join(words)}
