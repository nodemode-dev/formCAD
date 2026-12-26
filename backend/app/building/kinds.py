import math

from app.building import model as M
from app.building import walls

SPANNING = ("slab", "roof", "ceiling")
FINISHES = ("floor", "base", "wall", "ceiling")


def wall_more(h: dict, raw: dict, e: dict) -> None:
    if raw.get("unjoined"):
        e["unjoined"] = True
    a = raw.get("attach")
    if a:
        out = {}
        for k in ("top", "base"):
            t = h["elements"].get(str(a.get(k) or ""))
            if a.get(k) and (t is None or t["kind"] not in SPANNING):
                raise M.BuildingError("A wall attaches to a roof, a slab or a ceiling.")
            if t is not None:
                out[k] = t["id"]
        if out:
            e["attach"] = out
    ring = raw.get("shape")
    if ring:
        got = M.poly(ring, "wall profile")
        L = walls.length(e)
        if any(p[0] < -1.0 or p[0] > L + 1.0 for p in got):
            raise M.BuildingError("The profile runs from 0 to %d mm along the wall." % round(L))
        if any(p[1] < -1e-6 for p in got):
            raise M.BuildingError("The profile starts at the wall's base, at height 0.")
        e["shape"] = got
    if raw.get("slant"):
        from app.building import slant

        slant.take(raw, e)


def roof_more(h: dict, raw: dict, e: dict) -> None:
    rows = raw.get("edges") or []
    out = []
    for r in rows[:len(e["outline"])]:
        if not isinstance(r, dict):
            out.append(None)
            continue
        rec = {}
        if r.get("gable"):
            rec["gable"] = True
        elif r.get("slope") not in (None, ""):
            rec["slope"] = M.num(r["slope"], "edge slope", 1, 80)
        out.append(rec or None)
    if any(out):
        e["edges"] = out
    if e["roof"] in ("hip", "gable") and e["slope"] > 0:
        from app.building import shapes

        if not any(s is not None for s in shapes.slopes(e)):
            raise M.BuildingError("A roof keeps at least one sloping edge.")


def ceiling(h: dict, raw: dict, e: dict) -> None:
    e["outline"] = M.poly(raw.get("outline"), "outline")
    e["height"] = M.num(raw.get("height", max(2100.0, M.storey(h, e["storey"])["height"] - 400.0)), "ceiling height", 1, 1e5)
    layered(h, raw, e, 20.0, "Plasterboard")
    e["tile"] = M.num(raw.get("tile", 0.0), "tile size", 0, 5000)
    _tied(h, raw, e)


def _tied(h: dict, raw: dict, e: dict) -> None:
    from app.building import edges

    edges.keep(h, raw, e)


def layered(h: dict, raw: dict, e: dict, thickness: float, material: str) -> None:
    from app.building import types

    e["layers"] = types.layers(raw.get("layers"))
    if e["layers"]:
        e["thickness"] = sum(l["thickness"] for l in e["layers"])
    else:
        e.pop("layers")
        e["thickness"] = M.num(raw.get("thickness", thickness), "thickness", 0 if e["kind"] == "slab" else 1, 1e5)
    e["material"] = str(raw.get("material") or (e["layers"][0]["material"] if e.get("layers") else material))[:60]


def span_of(h: dict, host: dict) -> float:
    L = walls.length(host)
    b = abs(float(host.get("bulge") or 0.0))
    if b > 1e-9:
        chord = math.dist(host["start"], host["end"])
        r = chord / (2.0 * math.sin(2.0 * math.atan(b)))
        return min(L, 1.6 * r)
    return L


def opening(h: dict, raw: dict, e: dict) -> None:
    e["material"] = ""
    hid = str(raw.get("host") or "")
    if not hid:
        e["outline"] = M.poly(raw.get("outline"), "outline")
        e["height"] = M.num(raw.get("height", M.storey(h, e["storey"])["height"]), "height", 1, 1e6)
        _tied(h, raw, e)
        return
    host =h["elements"].get(hid)
    if host is None or host["kind"] not in (*SPANNING, "wall"):
        raise M.BuildingError("An opening goes through a wall, a slab, a roof or a ceiling.")
    e["host"] = hid
    e["storey"] = host["storey"]
    if host["kind"] == "wall":
        in_wall(h, raw, e, host, 1000.0, 1000.0, 500.0)
        return
    e["outline"] = M.poly(raw.get("outline"), "outline")
    _tied(h, raw, e)


def in_wall(h: dict, raw: dict, e: dict, host: dict, width: float, height: float, sill: float) -> None:
    L = walls.length(host)
    tall = max([host["height"]] + [p[1] for p in host.get("shape") or []])
    if host.get("top"):
        tall = max(tall, M.top_z(h, host, tall) - M.base_z(h, host))
    if (host.get("attach") or {}).get("top"):
        tall = max(tall, 1.0e5)
    e["width"] = M.num(raw.get("width", width), "width", 50, span_of(h, host))
    e["height"] = M.num(raw.get("height", height), "height", 50, tall)
    e["sill"] = M.num(raw.get("sill", sill), "sill", 0, tall - e["height"])
    e["at"] = min(max(M.num(raw.get("at", L / 2), "at", 0.0, L), e["width"] / 2), L - e["width"] / 2)
    e["form"] = str(raw.get("form") or "rect")
    if e["form"] not in ("rect", "arch", "round"):
        raise M.BuildingError("An opening is rect, arch or round.")
    if e["form"] == "rect":
        e.pop("form")


def dormer(h: dict, raw: dict, e: dict) -> None:
    host = h["elements"].get(str(raw.get("host") or ""))
    if host is None or host["kind"] != "roof":
        raise M.BuildingError("A dormer stands on a roof; give host, the roof's id.")
    e["host"], e["storey"] = host["id"], host["storey"]
    e["at"] = M.pt(raw.get("at"), "at")
    e["width"] = M.num(raw.get("width", 1800), "width", 600, 20000)
    e["height"] = M.num(raw.get("height", 1500), "front height", 300, 10000)
    e["wall"] = M.num(raw.get("wall", 150), "wall thickness", 20, 1000)
    e["thickness"] = M.num(raw.get("thickness", 120), "roof thickness", 10, 1000)
    e["eave"] = M.num(raw.get("eave", 150), "eave", 0, 1500)
    e["roof"] = str(raw.get("roof") or "gable")
    if e["roof"] not in ("gable", "flat"):
        raise M.BuildingError("A dormer's roof is gable or flat.")
    e["slope"] = M.num(raw.get("slope", 30), "slope", 5, 70)
    w = raw.get("window")
    if w is None:
        w = {"width": e["width"] * 0.6, "height": e["height"] * 0.55, "sill": 100.0}
    if w:
        e["window"] = {"width": M.num(w.get("width", 900), "window width", 100, e["width"]), "height": M.num(w.get("height", 900), "window height", 100, e["height"]), "sill": M.num(w.get("sill", 100), "window sill", 0, e["height"])}
    e["material"] = str(raw.get("material") or host.get("material") or "Roof covering")[:60]
    from app.building import shapes

    if shapes.dormer(host, e, M.base_z(h, host))["solid"].is_empty():
        raise M.BuildingError("The dormer does not stand clear of the roof; make it taller or move it down the slope.")


def space_more(h: dict, raw: dict, e: dict) -> None:
    f = raw.get("finishes") or {}
    if not isinstance(f, dict):
        raise M.BuildingError("finishes is {floor, base, wall, ceiling}.")
    got = {k: str(f[k])[:80] for k in FINISHES if f.get(k)}
    if got:
        e["finishes"] = got
    for k in ("department", "occupancy"):
        if raw.get(k):
            e[k] = str(raw[k])[:80]
    if raw.get("follow"):
        e["follow"] = M.pt(raw["follow"], "follow") if isinstance(raw["follow"], (list, tuple)) else None
        if e["follow"] is None:
            e.pop("follow")
    if raw.get("loose"):
        e["loose"] = True
    if raw.get("room_type"):
        from app.building import roomtypes

        e["room_type"] = roomtypes.get(h, raw["room_type"])["id"]
        gone = [k for k in roomtypes.MADE if k in (raw.get("without") or [])]
        if gone:
            e["without"] = gone
    if raw.get("holes"):
        e["holes"] = [M.poly(r, "hole") for r in raw["holes"]][:50]


def railing_more(h: dict, raw: dict, e: dict) -> None:
    host = h["elements"].get(str(raw.get("host") or ""))
    if raw.get("host"):
        if host is None or host["kind"] not in ("stair", "ramp"):
            raise M.BuildingError("A railing is hosted by a stair or a ramp, or follows its own path.")
        e["host"], e["storey"] = host["id"], host["storey"]
        e["side"] = "right" if raw.get("side") == "right" else "left"
        if host.get("shape") == "spiral":
            e["side"] = "right" if host.get("turn", "left") == "left" else "left"
    else:
        e["path"] = M.poly(raw.get("path"), "path", closed=False)
    e["spacing"] = M.num(raw.get("spacing", 1000), "post spacing", 100, 10000)
    e["infill"] = str(raw.get("infill") or "none")
    if e["infill"] not in ("none", "balusters", "rails", "glass"):
        raise M.BuildingError("A railing's infill is none, balusters, rails or glass.")
    e["material"] = str(raw.get("material") or "Steel")[:60]


def stair_more(h: dict, raw: dict, e: dict) -> None:
    e["material"] = str(raw.get("material") or "Concrete")[:60]
    if raw.get("waist"):
        e["waist"] = M.num(raw["waist"], "waist", 0, 2000)
    if e["shape"] in ("winder", "uwinder"):
        e["winders"] = int(M.num(raw.get("winders", 3), "winders", 2, 6))
        turns = 2 if e["shape"] == "uwinder" else 1
        if e["risers"] < e["winders"] * turns + 2:
            raise M.BuildingError("A stair with %d winders needs %d risers or more." % (e["winders"] * turns, e["winders"] * turns + 2))
    if raw.get("first"):
        e["first"] = int(M.num(raw["first"], "risers before the turn", 1, e["risers"] - 1))
