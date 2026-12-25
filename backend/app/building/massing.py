import math

from app.building import model as M


def from_programme(h: dict, programme: list, storeys: int, at=(0.0, 0.0), ratio: float = 1.5, storey: str = "", circulation: float = 0.15) -> dict:
    rooms = [{"name": str(r.get("name") or "Room")[:60], "area": M.num(r.get("area"), "room area", 0.1, 1e7)} for r in programme or []]
    if not rooms:
        raise M.BuildingError("A programme lists at least one room with its area in square metres.")
    storeys = int(M.num(storeys, "storeys", 1, 200))
    ratio = M.num(ratio, "ratio", 0.2, 5.0)
    total = sum(r["area"] for r in rooms) * (1.0 + M.num(circulation, "circulation", 0.0, 1.0))
    per = total / storeys * 1e6
    w = math.sqrt(per * ratio)
    d = per / w
    x, y = float(at[0]), float(at[1])
    base = M.storey(h, storey or h["storeys"][0]["id"])
    height = base["height"] * storeys
    return M.add(h, {"kind": "mass", "storey": base["id"], "outline": [[x, y], [x + w, y], [x + w, y + d], [x, y + d]], "height": height, "storeys": storeys,
                     "programme": rooms, "name": "Mass %.0f m2" % total})


def to_building(h: dict, mid: str, wall_thickness: float = 300.0, slab_thickness: float = 250.0, roof: str = "flat") -> dict:
    m = M.get(h, mid)
    if m["kind"] != "mass":
        raise M.BuildingError("%s is not a mass." % mid)
    base = M.storey(h, m["storey"])
    each = m["height"] / m["storeys"]
    levels = [base]
    for i in range(1, m["storeys"] + 1):
        elev = base["elevation"] + each * i
        found = next((s for s in h["storeys"] if abs(s["elevation"] - elev) < 1.0), None)
        if found is None:
            found = M.add_storey(h, "Level %d" % (M.storey_index(h, base["id"]) + i), elev, each)
        levels.append(found)
    made = {"walls": [], "slabs": [], "roof": None}
    ring = m["outline"]
    for i in range(m["storeys"]):
        lv = levels[i]
        slab = M.add(h, {"kind": "slab", "storey": lv["id"], "outline": ring, "thickness": slab_thickness})
        made["slabs"].append(slab["id"])
        bound = []
        for k in range(len(ring)):
            a, b = ring[k], ring[(k + 1) % len(ring)]
            made["walls"].append(M.add(h, {"kind": "wall", "storey": lv["id"], "start": a, "end": b, "thickness": wall_thickness, "height": each, "external": True})["id"])
            bound.append({"w": made["walls"][-1], "f": 0, "o": 0.0, "d": 1})
        slab["bound"] = bound
    made["roof"] = M.add(h, {"kind": "roof", "storey": levels[-1]["id"], "outline": ring, "bound": bound,"roof": roof, "slope": 0 if roof == "flat" else 25, "thickness": slab_thickness})["id"]
    del h["elements"][mid]
    return made
