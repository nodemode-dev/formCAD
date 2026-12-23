import math

import numpy as np

from app.building import model as M

KINDS = ("stair", "ladder", "handrail")
TUBE = {"kind": "circle", "w": 42.4, "d": 42.4, "t": 3.2, "name": "CHS42.4X3.2"}
RUNG = {"kind": "circle", "w": 20.0, "d": 20.0, "name": "RD20"}


def _flat(w: float, t: float, upright: bool) -> dict:
    return {"kind": "rect", "w": t if upright else w, "d": w if upright else t, "name": "FL%gX%g" % (w, t)}


class Assembly:
    def __init__(self, h: dict, storey: str, prefix: str, offset: float, grade: str):
        used = {(e.get("fab") or {}).get("assembly") for e in h["elements"].values()}
        n = 1
        while "%s%d" % (prefix, n) in used:
            n += 1
        self.h, self.storey, self.mark, self.offset, self.grade = h, storey, "%s%d" % (prefix, n), offset, grade
        self.ids: list = []

    def _keep(self, e: dict, role: str) -> dict:
        e["fab"] = {"assembly": self.mark, "role": role}
        e["name"] = "%s %s" % (self.mark, role)
        self.ids.append(e["id"])
        return e

    def bar(self, a, b, profile, role: str, centre: bool = True) -> dict:
        a, b = np.asarray(a, float), np.asarray(b, float)
        if math.hypot(*(b - a)[:2]) < 1.0:
            lo, hi = sorted((a[2], b[2]))
            return self._keep(M.add(self.h, {"kind": "column", "storey": self.storey, "at": a[:2].tolist(), "offset": self.offset + lo, "height": hi - lo, "profile": profile, "grade": self.grade, "material": "Steel"}), role)
        e = M.add(self.h, {"kind": "beam", "storey": self.storey, "start": a[:2].tolist(), "end": b[:2].tolist(), "offset": self.offset, "z": 0.0, "z2": 0.0, "profile": profile, "grade": self.grade, "material": "Steel"})
        up = e["profile"]["d"] / 2.0 if centre else 0.0
        e["z"], e["z2"] = float(a[2] + up), float(b[2] + up)
        return self._keep(e, role)


def _rail(asm: Assembly, line: list, height: float, spacing: float, knee: bool = True) -> None:
    pts = [np.asarray(p, float) for p in line]
    up = np.array([0.0, 0.0, 1.0])
    for a, b in zip(pts, pts[1:]):
        asm.bar(a + up * height, b + up * height, TUBE, "handrail")
        if knee:
            asm.bar(a + up * height * 0.5, b + up * height * 0.5, TUBE, "knee rail")
    done: list = []
    for a, b in zip(pts, pts[1:]):
        run = float(np.linalg.norm((b - a)[:2]))
        n = max(1, math.ceil(run / spacing))
        for i in range(n + 1):
            p = a + (b - a) * (i / n)
            if all(np.linalg.norm(p - q) > 1.0 for q in done):
                done.append(p)
                asm.bar(p, p + up * (height - TUBE["d"] / 2.0), TUBE, "post")


def _storey(h: dict, o: dict) -> tuple:
    st = M.storey(h, o.get("storey") or h["storeys"][0]["id"])
    return st, M.num(o.get("offset", 0.0), "offset", -1e5, 1e5)


def stair(h: dict, o: dict) -> dict:
    st, off = _storey(h, o)
    at = M.pt(o.get("start"), "start")
    way = math.radians(M.num(o.get("direction", 0.0), "direction", -360, 360))
    width = M.num(o.get("width", 900.0), "width", 400, 4000)
    rise = M.num(o.get("rise", st["height"]), "rise", 300, 12000)
    n = int(M.num(o.get("risers", max(2, round(rise / 175.0))), "risers", 2, 80))
    going = M.num(o.get("going", 250.0), "going", 150, 500)
    step = rise / n
    if not 120.0 <= step <= 260.0:
        raise M.BuildingError("The steps would be %.0f mm high; use another number of risers." % step)
    asm = Assembly(h, st["id"], "SS",off, str(o.get("grade") or "S275"))
    d, s = np.array([math.cos(way), math.sin(way), 0.0]), np.array([-math.sin(way), math.cos(way), 0.0])
    p0 = np.array([at[0], at[1], 0.0])
    stringer = str(o.get("stringer") or "UPN200").upper()
    prof = M._profile(stringer)
    t = M.num(o.get("tread", 6.0), "tread thickness", 3, 40)
    run = going * (n - 1)
    slope = step / going
    lean = math.atan(slope)
    drop = prof["d"] / 2.0 / math.cos(lean) - 30.0 / math.cos(lean)
    half = width / 2.0
    for sg in (-1.0, 1.0):
        y = s * sg * (half + prof["w"] / 2.0)
        asm.bar(p0 + y + np.array([0, 0, step - drop]), p0 + d * run + y + np.array([0, 0, step + slope * run - drop]), stringer, "stringer")
    for i in range(1, n):
        x = going * (i - 0.5)
        c = p0 + d * x + np.array([0.0, 0.0, step * i - t / 2.0])
        asm.bar(c - s * half, c + s * half, _flat(going + 20.0, t, False), "tread")
    if o.get("rail", True):
        height = M.num(o.get("rail_height", 1000.0), "rail height", 600, 1500)
        for sg in ((-1.0, 1.0) if o.get("both_rails", True) else (1.0,)):
            y = s * sg * (half + prof["w"] / 2.0)
            _rail(asm, [p0 + y + np.array([0, 0, step]), p0 + d * run + y + np.array([0, 0, rise])], height, 1000.0)
    two = 2.0 * step + going
    notes = [] if 550.0 <= two <= 700.0 else ["2 x rise + going is %.0f mm; 550 to 700 is comfortable." % two]
    return {"mark": asm.mark, "ids": asm.ids, "risers": n, "rise_mm": round(step, 1), "going_mm": going, "run_mm": round(run), "slope_deg": round(math.degrees(lean), 1), "notes": notes}


def ladder(h: dict, o: dict) -> dict:
    st, off = _storey(h, o)
    at = M.pt(o.get("start"), "start")
    way = math.radians(M.num(o.get("direction", 0.0), "direction", -360, 360))
    rise = M.num(o.get("rise", st["height"]), "rise", 1000, 30000)
    width = M.num(o.get("width", 450.0), "width", 300, 800)
    gap = M.num(o.get("going", 280.0), "rung spacing", 225, 300)
    above = M.num(o.get("above", 1100.0), "height above the landing", 0, 2000)
    asm = Assembly(h, st["id"], "LD", off, str(o.get("grade") or "S275"))
    d, s = np.array([math.cos(way), math.sin(way), 0.0]), np.array([-math.sin(way), math.cos(way), 0.0])
    p0 = np.array([at[0], at[1], 0.0])
    turn = math.degrees(way)
    flat = {"kind": "rect", "w": 65.0, "d": 12.0, "name": "FL65X12"}
    for sg in (-1.0, 1.0):
        q = p0 + s * sg * (width / 2.0 + 6.0)
        e = asm.bar(q, q + np.array([0, 0, rise + above]), flat, "stringer")
        e["rotation"] = round((turn + 180.0) % 360.0 - 180.0, 6)
    n = int(rise // gap)
    first = rise - n * gap
    first += gap if first < 100.0 else 0.0
    zs = [first + i * gap for i in range(n + 1) if first + i * gap <= rise + 1.0]
    for z in zs:
        c = p0 + np.array([0, 0, z - RUNG["d"] / 2.0])
        asm.bar(c - s * (width / 2.0), c + s * (width / 2.0), RUNG, "rung")
    hoops = 0
    if o.get("cage", rise > 3000.0):
        r = 350.0
        z = 2300.0
        ring = [p0 + d * (r * 1.0 + r * math.cos(a) * -1.0) + s * r * math.sin(a) for a in np.linspace(math.radians(50.0), math.radians(310.0), 9)]
        while z <= rise + above:
            for a, b in zip(ring, ring[1:]):
                asm.bar(a + np.array([0, 0, z]), b + np.array([0, 0, z]), _flat(50.0, 6.0, True), "hoop")
            hoops += 1
            z += 1000.0
    return {"mark": asm.mark, "ids": asm.ids, "rungs": len(zs), "hoops": hoops, "notes": []}


def handrail(h: dict, o: dict) -> dict:
    st, off = _storey(h, o)
    path = M.poly(o.get("path"), "path", closed=False)
    zs = o.get("levels") or [0.0] * len(path)
    if len(zs) != len(path):
        raise M.BuildingError("Give one level for each point of the path, or none.")
    asm = Assembly(h, st["id"], "HR", off, str(o.get("grade") or "S275"))
    _rail(asm, [[p[0], p[1], M.num(z, "level")] for p, z in zip(path, zs)], M.num(o.get("rail_height", 1100.0), "rail height", 600, 1500), M.num(o.get("post_spacing", 1500.0), "post spacing", 300, 3000))
    return {"mark": asm.mark, "ids": asm.ids, "notes": []}


def place(h: dict, o: dict) -> dict:
    kind = str(o.get("kind") or "stair")
    if kind not in KINDS:
        raise M.BuildingError("Choose a stair, a ladder or a handrail.")
    return {"stair": stair, "ladder": ladder, "handrail": handrail}[kind](h, o)


def remove(h: dict, mark: str) -> list:
    ids = [e["id"] for e in h["elements"].values() if (e.get("fab") or {}).get("assembly") == mark]
    if not ids:
        raise KeyError("No steel assembly %s." % mark)
    return M.remove(h, ids)
