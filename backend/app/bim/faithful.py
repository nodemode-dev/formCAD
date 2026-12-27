"""Whether an element read from an IFC file as plain values is still the body the file shows. What is not gets its true top, or stays the body it was."""
import math

import numpy as np

from app.building import model as M
from app.building import solids

NEAR = 0.01
ROLLED = 0.08
LEAST = 1.0e6
MAX_STEPS = 400
SOLID = ("slab", "ceiling", "roof", "column", "beam")


def bodies(arrays: dict) -> dict:
    """{guid: (vertices, triangles)} of a linked model."""
    out: dict = {}
    t0 = [*arrays["tstart"].tolist(), len(arrays["tris"])]
    V = np.asarray(arrays["verts"], np.float64)
    for i, g in enumerate(arrays["guids"].tolist()):
        T = arrays["tris"][t0[i]:t0[i + 1]]
        if not len(T):
            continue
        used, inv = np.unique(T, return_inverse=True)
        v, t = V[used], inv.reshape(-1, 3)
        if g in out:
            v0, t1 = out[g]
            v, t = np.vstack([v0, v]), np.vstack([t1, t + len(v0)])
        out[g] = (v, t)
    return out


def volume(body: tuple) -> float:
    v, t = body
    v = v - v[0]
    a, b, c = (v[t[:, k]] for k in range(3))
    return abs(float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum())) / 6.0


def top_line(s: np.ndarray, z: np.ndarray, t: np.ndarray) -> list:
    """The highest line over a wall, as [(along, height)]; empty when it has too many steps to follow."""
    edges = np.unique(np.sort(np.vstack([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]]), axis=1), axis=0)
    s0, s1, z0, z1 = s[edges[:, 0]], s[edges[:, 1]], z[edges[:, 0]], z[edges[:, 1]]
    back = s0 > s1
    s0, s1, z0, z1 = np.where(back, s1, s0), np.where(back, s0, s1), np.where(back, z1, z0), np.where(back, z0, z1)
    stops = [float(s.min())]
    for x in np.sort(s):
        if x - stops[-1] > 0.5:
            stops.append(float(x))
    if len(stops) > MAX_STEPS:
        return []
    out: list = []
    for a, b in zip(stops, stops[1:]):
        for x in (a + 0.2, b - 0.2):
            on = (s0 <= x) & (s1 >= x) & (s1 - s0 > 1e-6)
            if on.any():
                k = (x - s0[on]) / (s1[on] - s0[on])
                out.append((a if x < (a + b) / 2.0 else b, float((z0[on] + (z1[on] - z0[on]) * k).max())))
    slim: list = []
    for p in out:
        if slim and abs(slim[-1][0] - p[0]) < 1e-9 and abs(slim[-1][1] - p[1]) < 1.0:
            continue
        while len(slim) > 1 and slim[-1][0] - slim[-2][0] > 1e-9 and p[0] - slim[-2][0] > 1e-9 and abs(slim[-2][1] + (p[1] - slim[-2][1]) * (slim[-1][0] - slim[-2][0]) / (p[0] - slim[-2][0]) - slim[-1][1]) < 1.0:
            slim.pop()
        slim.append(p)
    return slim


def _wall(rec: dict, base: float, body: tuple, cuts: list) -> str:
    """Gives a wall record the foot and the top of its body. The answer is why it cannot stay a wall, or nothing."""
    v, t = body
    found = volume(body)
    low = float(v[:, 2].min())
    shift = low - base
    thick, L = float(rec["thickness"]), math.dist(rec["start"], rec["end"])
    holes = sum(float(c["width"]) * float(c["height"]) for c in cuts)
    if abs(rec.get("bulge") or 0.0) > 1e-9:
        chord, turn = L, 4.0 * math.atan(abs(rec["bulge"]))
        face = chord / (2.0 * math.sin(turn / 2.0)) * turn * (float(v[:, 2].max()) - low)
        line = [(0.0, float(v[:, 2].max()))]
    else:
        u = np.array([(q - p) / L for p, q in zip(rec["start"], rec["end"])])
        d = v[:, :2] - np.asarray(rec["start"], float)
        n = np.array([-u[1], u[0]])
        across = d @ n
        side = (float(across.max()) + float(across.min())) / 2.0
        if abs(float(across.max() - across.min()) - thick) > max(2.0, 0.02 * thick):
            return "it has more than one thickness"
        if abs(side) > 0.5:
            rec["start"], rec["end"] = ([round(float(p[i] + n[i] * side), 3) for i in (0, 1)] for p in (rec["start"], rec["end"]))
        line = top_line(d @ u, v[:, 2], t)
        if len(line) < 2:
            return "its top has too many steps"
        face = sum((b[0] - a[0]) * ((a[1] + b[1]) / 2.0 - low) for a, b in zip(line, line[1:]))
    want = (face - holes) * thick
    mitre = thick * thick * (float(v[:, 2].max()) - low)
    if abs(want - found) > 0.02 * max(want, found) + mitre:
        return "it has openings or cuts a wall cannot show"
    if abs(shift) > 0.5:
        rec["offset"] = round(float(rec.get("offset") or 0.0) + shift, 3)
        for c in cuts:
            if c["kind"] == "window":
                c["sill"] = round(max(0.0, float(c.get("sill") or 0.0) - shift), 3)
    tall = max(p[1] for p in line) - low
    rec["height"] = round(tall, 3)
    if len(line) > 1 and any(abs(p[1] - low - tall) > 1.0 for p in line):
        at = lambda x: next((a[1] + (b[1] - a[1]) * (x - a[0]) / (b[0] - a[0]) for a, b in zip(line, line[1:]) if b[0] - a[0] > 1e-9 and a[0] <= x <= b[0]), line[0][1] if x < line[0][0] else line[-1][1]) - low
        ring = [[0.0, 0.0], [L, 0.0], [L, at(L)], *[[p[0], p[1] - low] for p in reversed(line) if 1.0 < p[0] < L - 1.0], [0.0, at(0.0)]]
        rec["shape"] = [[round(x, 3), round(z, 3)] for x, z in ring]
    return ""


def _other(rec: dict, elevation: float, body: tuple, holes: list) -> str:
    h = M.blank()
    h["storeys"] = [{**h["storeys"][0], "elevation": elevation}]
    raw = {k: v for k, v in rec.items() if k not in ("guid", "storey_guid", "host_guid", "type_guid", "near")}
    raw["storey"] = h["storeys"][0]["id"]
    e = M.add(h, raw)
    for o in holes:
        M.add(h, {"kind": "opening", "host": e["id"], "outline": o["outline"]})
    sh = solids.Shapes(h)
    e = h["elements"][e["id"]]
    mine, theirs = sh.box(e), [*body[0].min(axis=0).tolist(), *body[0].max(axis=0).tolist()]
    a, b = sh.volume(e), volume(body)
    p = e.get("profile") or {}
    # Rolled sections are drawn without their root fillets, round ones with 32 sides.
    near = ROLLED if p.get("t") or p.get("tw") else 1.5 * NEAR if p else NEAR
    if mine is None or abs(a - b) > near * max(a, b) + LEAST:
        return "its body is more than its section or outline"
    by = [q - p for p, q in zip(mine, theirs)]
    if max(map(abs, by)) <= 3.0:
        return ""
    if rec["kind"] not in ("column", "beam") or max(abs(by[k] - by[k + 3]) for k in range(3)) > 3.0:
        return "its body is more than its section or outline"
    # The section lies beside the line it is drawn on: the whole member moves to where its body is.
    for k in ("at", "start", "end"):
        if rec.get(k):
            rec[k] = [round(float(rec[k][i]) + (by[i] + by[i + 3]) / 2.0, 3) for i in (0, 1)]
    for k in ("offset",) if rec["kind"] == "column" else ("z", "z2"):
        rec[k] = round(float(rec.get(k) or 0.0) + (by[2] + by[5]) / 2.0, 3)
    return ""


def settle(got: dict, found: dict) -> list:
    """Corrects the records, and moves those that would change to the bodies: [{guid, class, name, reason}]."""
    level = {s["guid"]: float(s["elevation"]) for s in got["storeys"]}
    hosted: dict = {}
    for r in got["elements"]:
        if r.get("host_guid"):
            hosted.setdefault(r["host_guid"], []).append(r)
    kept, moved, gone = [], [], set()
    for r in got["elements"]:
        body = found.get(r.get("guid") or "")
        if r.get("host_guid") or body is None or r["kind"] not in ("wall", *SOLID) or volume(body) < 1.0:
            continue
        up = level.get(r.get("storey_guid") or "", min(level.values(), default=0.0))
        own = hosted.get(r["guid"], [])
        try:
            why = _wall(r, up + float(r.get("offset") or 0.0), body, own) if r["kind"] == "wall" else _other(r, up, body, own)
        except (M.BuildingError, ArithmeticError, KeyError) as err:
            why = str(err)
        if why:
            gone |= {r["guid"], *(o["guid"] for o in own)}
            moved.append((r, why))
            moved += [(o, "") for o in own if o["kind"] != "opening"]
    kept = [r for r in got["elements"] if r.get("guid") not in gone or r["kind"] == "opening" and r["host_guid"] not in gone]
    got["elements"] = kept
    names = {"wall": "IfcWall", "slab": "IfcSlab", "ceiling": "IfcCovering", "roof": "IfcRoof", "column": "IfcColumn", "beam": "IfcBeam", "door": "IfcDoor", "window": "IfcWindow"}
    return [{"guid": r["guid"], "class": names[r["kind"]], "name": r.get("name") or "", "storey_guid": r.get("storey_guid") or "", "material": r.get("material") or "", "reason": why} for r, why in moved]
