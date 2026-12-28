"""How much of a concrete cross-section is steel: the bars that pass through it, counted at several places along the member."""
import math

import numpy as np

from app.building import model as M
from app.building import steel as S

PLACES = (0.071, 0.163, 0.257, 0.348, 0.443, 0.537, 0.633, 0.728, 0.824, 0.919)
STEEP = math.cos(math.radians(50.0))
LIMITS = {"beam": (2.0, 4.0), "column": (3.0, 6.0), "wall": (2.0, 4.0), "slab": (1.0, 2.0)}


def _runs(sets: list) -> tuple:
    a, b, area = [], [], []
    for e in sets:
        one = math.pi * e["diameter"] ** 2 / 4.0
        for bar in e["bars"]:
            for p, q in zip(bar, bar[1:]):
                a.append(p)
                b.append(q)
                area.append(one)
    return np.asarray(a, float).reshape(-1, 3), np.asarray(b, float).reshape(-1, 3), np.asarray(area, float)


def _through(runs: tuple, at: np.ndarray, way: np.ndarray, x: float) -> float:
    a, b, area = runs
    u, v = (a - at) @ way, (b - at) @ way
    long = np.linalg.norm(b - a, axis=1)
    crossing = ((u <= x) & (x < v) | (v <= x) & (x < u)) & (np.abs(v - u) >= STEEP * np.maximum(long, 1e-9))
    return float(area[crossing].sum())


def _cuts(h: dict, e: dict) -> list:
    """Planes through the host as (point, direction, distance, area of the concrete there)."""
    out = []
    if e["kind"] in ("beam", "column"):
        a, b = S.axis(h, e)
        L = float(np.linalg.norm(b - a))
        way, full = (b - a) / (L or 1.0), S.area(S.full(e["profile"]))
        return [(a, way, x * L, full) for x in PLACES]
    if e["kind"] == "wall":
        a = np.array([*e["start"][:2], M.base_z(h, e)], float)
        run = np.array([e["end"][0] - e["start"][0], e["end"][1] - e["start"][1], 0.0])
        L = float(np.linalg.norm(run))
        high = float(M.top_z(h, e, float(e.get("height") or 0.0))) - float(a[2])
        up = np.array([0.0, 0.0, 1.0])
        return [(a, up, x * high, L * e["thickness"]) for x in PLACES] + [(a, run / (L or 1.0), x * L, high * e["thickness"]) for x in PLACES]
    if e["kind"] == "slab":
        for k, direction in ((0, "y"), (1, "x")):
            lo, hi = min(p[k] for p in e["outline"]), max(p[k] for p in e["outline"])
            way = np.eye(3)[k]
            for x in PLACES:
                c = lo + x * (hi - lo)
                wide = sum(q - p for p, q in S._chords(e["outline"], c, direction))
                if wide > 1.0:
                    out.append((np.zeros(3), way, c, wide * e["thickness"]))
    return out


def by_host(h: dict) -> dict:
    """The densest cross-section of every host that holds bars. Bars that lie across the member, such as links, are not in it."""
    sets: dict = {}
    for e in h["elements"].values():
        if e["kind"] == "rebar" and M.visible(h, e) and e.get("host") in h["elements"]:
            sets.setdefault(e["host"], []).append(e)
    out = {}
    for hid, held in sets.items():
        host = h["elements"][hid]
        if host["kind"] not in LIMITS:
            continue
        runs = _runs(held)
        best = max(((_through(runs, at, way, x) / area, _through(runs, at, way, x), area) for at, way, x, area in _cuts(h, host) if area > 1.0), default=None)
        if best is None:
            continue
        part, steel, area = best
        some, much = LIMITS[host["kind"]]
        ratio = part * 100.0
        out[hid] = {"ratio_percent": round(ratio, 3), "level": "high" if ratio > much else "medium" if ratio > some else "low", "steel_mm2": round(steel), "section_mm2": round(area), "sets": sorted(e["id"] for e in held)}
    return out


def by_set(h: dict) -> dict:
    return {eid: {k: v for k, v in r.items() if k != "sets"} | {"host": hid} for hid, r in by_host(h).items() for eid in r["sets"]}
