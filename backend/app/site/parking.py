import math

import numpy as np
import pyclipper

from app.site.tin import SiteError

ANGLES = (0, 30, 45, 60, 90)
STANDARD = {"angle": 90.0, "stall_w": 2500.0, "stall_l": 5000.0, "aisle": 6000.0, "setback": 1000.0, "island_every": 0, "island_w": 2500.0, "ends": True, "accessible": 0, "accessible_w": 2500.0, "accessible_l": 5000.0, "access_aisle": 1500.0}


def _inset(ring, d: float) -> list:
    off = pyclipper.PyclipperOffset(5.0)
    off.AddPath([(int(round(x * 10)), int(round(y * 10))) for x, y in ring], pyclipper.JT_MITER, pyclipper.ET_CLOSEDPOLYGON)
    return [[(x / 10.0, y / 10.0) for x, y in r] for r in off.Execute(-d * 10.0)]


def _rows(depth: float, H: float, aisle: float, shift: float) -> list:
    out, y = [], shift
    single = depth + aisle
    while True:
        if y + depth + aisle + depth <= H + 1e-6:
            out += [("row", y, 1), ("aisle", y + depth, 0), ("row", y + depth + aisle, -1)]
            y += 2 * depth + aisle
        elif y + single <= H + 1e-6:
            out += [("row", y, 1), ("aisle", y + depth, 0)]
            break
        else:
            break
    return out


def _stall(x: float, y: float, side: int, w: float, L: float, ang: float, depth: float) -> list:
    if ang < 1e-6:
        y0, y1 = (y, y + depth) if side > 0 else (y + depth, y)
        return [(x, y1), (x + L, y1), (x + L, y0), (x, y0)]
    a = math.radians(ang)
    u, v = (w * math.sin(a), -w * math.cos(a)), (L * math.cos(a), L * math.sin(a))
    p = [(0.0, w * math.cos(a)), (u[0], 0.0), (u[0] + v[0], v[1]), (v[0], w * math.cos(a) + v[1])]
    if side > 0:
        return [(x + px, y + depth - py) for px, py in p]
    return [(x + px, y + py) for px, py in p]


def _inside(poly: list, ring: np.ndarray, holes: list) -> bool:
    pts = poly + [((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0) for a, b in zip(poly, poly[1:] + poly[:1])]
    from app.site.terrain import _inside as inside

    q = np.asarray(pts)
    c = q.mean(axis=0)
    if not inside(c + (q - c) * 0.999, ring).all():
        return False
    path = [(int(round(x * 10)), int(round(y * 10))) for x, y in poly]
    for h in holes:
        pc = pyclipper.Pyclipper()
        pc.AddPath(path, pyclipper.PT_SUBJECT, True)
        pc.AddPath([(int(round(x * 10)), int(round(y * 10))) for x, y in h], pyclipper.PT_CLIP, True)
        if sum(abs(pyclipper.Area(r)) for r in pc.Execute(pyclipper.CT_INTERSECTION, pyclipper.PFT_NONZERO, pyclipper.PFT_NONZERO)) > 1000.0:
            return False
    return True


def _lay(ring: np.ndarray, holes: list, o: dict, ang: float, entry) -> dict:
    a = math.radians(ang)
    w, L, aisle = o["stall_w"], o["stall_l"], o["aisle"]
    depth = w if ang < 1e-6 else L * math.sin(a) + w * math.cos(a)
    pitch = L if ang < 1e-6 else w / math.sin(a)
    lo, hi = ring.min(axis=0), ring.max(axis=0)
    W, H = hi - lo
    best = None
    ends = aisle if o["ends"] else 0.0
    spare = (H - depth - aisle) if H > depth + aisle else 0.0
    module = 2 * depth + aisle
    shifts = sorted({0.0, max((H % module) / 2.0, 0.0), aisle if spare > 0 else 0.0})
    for sy in shifts:
        stalls, isl = [], []
        for kind, y, side in _rows(depth, H, aisle, sy):
            if kind != "row":
                continue
            if not o["island_every"]:
                x = ends
                k = 0
                while x + pitch <= W - ends + 1e-6:
                    p = _stall(lo[0] + x, lo[1] + y, side, w, L, ang, depth)
                    if _inside(p, ring, holes):
                        stalls.append({"poly": p, "row": (round(y, 1), side), "x": x})
                        x += pitch
                    else:
                        x += pitch / 5.0
                continue
            x, k = ends, 0
            while x + pitch <= W - ends + 1e-6:
                if k == o["island_every"]:
                    p = [(lo[0] + x, lo[1] + y), (lo[0] + x + o["island_w"], lo[1] + y), (lo[0] + x + o["island_w"], lo[1] + y + depth), (lo[0] + x, lo[1] + y + depth)]
                    if _inside(p, ring, holes):
                        isl.append(p)
                    x += o["island_w"]
                    k = 0
                    continue
                p = _stall(lo[0] + x, lo[1] + y, side, w, L, ang, depth)
                if _inside(p, ring, holes):
                    stalls.append({"poly": p, "row": (round(y, 1), side), "x": x})
                    k += 1
                    x += pitch
                else:
                    k = 0
                    x += pitch / 5.0
        if best is None or len(stalls) > len(best["stalls"]):
            best = {"stalls": stalls, "islands": isl, "depth": depth, "pitch": pitch}
    return best


def _accessible(lay: dict, ring: np.ndarray, holes: list, o: dict, ang: float, entry) -> tuple:
    n = int(o["accessible"])
    if not n or not lay["stalls"]:
        return [], []
    w, L, g = o["accessible_w"], o["accessible_l"], o["access_aisle"]
    a = math.radians(ang if ang > 1 else 90.0)
    lo = ring.min(axis=0)
    rows = {}
    for s in lay["stalls"]:
        rows.setdefault(s["row"], []).append(s)
    near = lambda s: math.dist(np.mean(s["poly"], axis=0), entry)
    order = sorted(rows, key=lambda r: min(near(s) for s in rows[r]))
    acc, gaps = [], []
    for r in order:
        if len(acc) >= n:
            break
        y, side = r
        x0 = min(s["x"] for s in rows[r])
        x1 = max(s["x"] for s in rows[r]) + lay["pitch"]
        c = min(rows[r], key=near)["x"] + lay["pitch"] / 2.0
        left = n - len(acc)
        best = None
        for m in range(left, 0, -1):
            seq = []
            for i in range(m):
                seq.append(("s", w / math.sin(a)))
                if i % 2 == 0:
                    seq.append(("g", g / math.sin(a)))
            tot = sum(v for _, v in seq)
            if tot > x1 - x0 + 1e-6:
                continue
            x = min(max(c - tot / 2.0, x0), x1 - tot)
            x = x0 + round((x - x0) / lay["pitch"]) * lay["pitch"]
            x = min(x, x1 - tot)
            got = []
            for kind, v in seq:
                width = w if kind == "s" else g
                p = _stall(lo[0] + x, lo[1] + y, side, width, L if ang > 1 else o["stall_l"], ang if ang > 1 else 0.0, lay["depth"])
                got.append((kind, p, x, v))
                x += v
            if all(_inside(p, ring, holes) for _, p, _, _ in got):
                best = got
                break
        if not best:
            continue
        a0, a1 = best[0][2], best[-1][2] + best[-1][3]
        lay["stalls"] = [s for s in lay["stalls"] if s["row"] != r or s["x"] + lay["pitch"] <= a0 + 1.0 or s["x"] >= a1 - 1.0]
        acc += [p for k, p, _, _ in best if k == "s"]
        gaps += [p for k, p, _, _ in best if k == "g"]
    return acc, gaps


def layout(raw: dict) -> dict:
    o = dict(STANDARD)
    for k in STANDARD:
        if raw.get(k) not in (None, ""):
            o[k] = bool(raw[k]) if k == "ends" else int(float(raw[k])) if k in ("island_every", "accessible") else float(raw[k])
    ring = [(float(p[0]), float(p[1])) for p in raw.get("outline") or []]
    if len(ring) < 3:
        raise SiteError("A parking area has an outline of three corners or more.")
    if o["angle"] not in ANGLES:
        raise SiteError("Stalls stand at 0, 30, 45, 60 or 90 degrees.")
    if min(o["stall_w"], o["stall_l"], o["aisle"], o["accessible_w"], o["accessible_l"]) < 500.0 or o["access_aisle"] < 0 or o["setback"] < 0 or o["accessible"] < 0 or o["island_every"] < 0:
        raise SiteError("Stalls and aisles are at least 0.5 m wide.")
    r = np.asarray(ring)
    gross = 0.5 * abs(float(np.dot(r[:, 0] - r[0, 0], np.roll(r[:, 1] - r[0, 1], -1)) - np.dot(r[:, 1] - r[0, 1], np.roll(r[:, 0] - r[0, 0], -1))))
    if gross / (o["stall_w"] * o["stall_l"]) > 20000:
        raise SiteError("That area holds more than 20,000 stalls; lay it out in parts.")
    entry = np.asarray(raw.get("entrance") or ring[0], float)
    if raw.get("bearing") not in (None, ""):
        dirs = [math.radians(90.0 - float(raw["bearing"]))]
    else:
        e = np.roll(r, -1, axis=0) - r
        k = np.argsort(-np.hypot(e[:, 0], e[:, 1]))[:3]
        dirs = []
        for i in k:
            t = math.atan2(e[i, 1], e[i, 0])
            for q in (t, t + math.pi / 2):
                q = q % math.pi
                if all(abs(math.remainder(q - x, math.pi)) > 0.01 for x in dirs):
                    dirs.append(q)
    holes = [[(float(p[0]), float(p[1])) for p in h] for h in raw.get("keep_out") or []]
    best = None
    for t in dirs:
        R = np.array([[math.cos(t), math.sin(t)], [-math.sin(t), math.cos(t)]])
        for part in _inset(ring, o["setback"]):
            q = np.asarray(part) @ R.T
            lay = _lay(q, [(np.asarray(h) @ R.T).tolist() for h in holes], o, o["angle"], R @ entry)
            if best is None or len(lay["stalls"]) > len(best[0]["stalls"]):
                best = (lay, q, R, t)
    if best is None or not best[0]["stalls"]:
        raise SiteError("No row of stalls with its aisle fits inside that outline.")
    lay, q, R, t = best
    acc, gaps = _accessible(lay, q, [(np.asarray(h) @ R.T).tolist() for h in holes], o, o["angle"], R @ entry)
    back = lambda p: [[round(float(x), 2), round(float(y), 2)] for x, y in np.asarray(p) @ R]
    n = len(lay["stalls"]) + len(acc)
    return {"options": o, "outline": [list(p) for p in ring], "keep_out": [[list(p) for p in h] for h in holes], "entrance": entry.tolist(), "bearing": round((90.0 - math.degrees(t)) % 180.0, 4),
            "stalls": [back(s["poly"]) for s in lay["stalls"]], "accessible": [back(p) for p in acc], "access_aisles": [back(p) for p in gaps], "islands": [back(p) for p in lay["islands"]],
            "count": n, "standard": len(lay["stalls"]), "accessible_count": len(acc), "area_m2": round(gross / 1e6, 2), "m2_per_stall": round(gross / 1e6 / n, 2), "short": max(int(o["accessible"]) - len(acc), 0)}


def add(St: dict, raw: dict, pid: str = "") -> dict:
    from app.site.store import new_id

    rec = layout(raw)
    pid = pid or new_id(St, "PK")
    St.setdefault("parking", {})[pid] = {"id": pid, "name": str(raw.get("name") or "Parking %s" % pid[2:])[:60], "level": raw.get("level"), "ask": {k: raw[k] for k in ("bearing",) if raw.get(k) not in (None, "")}, **rec}
    return summary(St["parking"][pid])


def edit(St: dict, pid: str, raw: dict) -> dict:
    p = (St.get("parking") or {}).get(pid)
    if p is None:
        raise KeyError("No parking area %s." % pid)
    return add(St, {**p["options"], **p.get("ask", {}), "outline": p["outline"], "keep_out": p["keep_out"], "entrance": p["entrance"], "name": p["name"], "level": p.get("level"), **raw}, pid)


def summary(p: dict) -> dict:
    return {k: p[k] for k in ("id", "name", "count", "standard", "accessible_count", "area_m2", "m2_per_stall", "short", "options", "outline", "bearing")} | {"islands": len(p["islands"])}
