import math

from app.building import model as M

TOL = 50.0


class PerformError(ValueError):
    pass


def _area(ring: list) -> float:
    return sum(ring[i][0] * ring[(i + 1) % len(ring)][1] - ring[(i + 1) % len(ring)][0] * ring[i][1] for i in range(len(ring))) / 2.0


def _ccw(ring: list) -> list:
    r = [list(map(float, p[:2])) for p in ring]
    return r if _area(r) > 0 else list(reversed(r))


def _inside(p, ring) -> bool:
    x, y = p
    c = False
    n = len(ring)
    for i in range(n):
        x1, y1 = ring[i]
        x2, y2 = ring[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / ((y2 - y1) or 1e-12) + x1:
            c = not c
    return c


def _on_segment(p, a, b, tol=TOL) -> float | None:
    ax, ay = a
    bx, by = b
    L = math.dist(a, b)
    if L < 1e-9:
        return None
    t = ((p[0] - ax) * (bx - ax) + (p[1] - ay) * (by - ay)) / (L * L)
    if t < -tol / L or t > 1 + tol / L:
        return None
    qx, qy = ax + (bx - ax) * t, ay + (by - ay) * t
    return t * L if math.dist(p, (qx, qy)) <= tol else None


def zones(h: dict) -> list:
    out = []
    storeys = {s["id"]: s for s in h["storeys"]}
    spaces = [e for e in h["elements"].values() if e["kind"] == "space" and M.visible(h, e)]
    if spaces:
        for e in spaces:
            out.append({"id": e["id"], "name": e["name"] or e["id"], "storey": e["storey"], "outline": _ccw(e["outline"]), "z0": M.base_z(h, e), "height": float(e["height"])})
    else:
        elev = sorted(s["elevation"] for s in h["storeys"])
        for e in h["elements"].values():
            if e["kind"] == "slab" and M.visible(h, e):
                s = storeys[e["storey"]]
                z0 = M.base_z(h, e)
                nxt = [v for v in elev if v > s["elevation"] + 1.0]
                height = (nxt[0] - s["elevation"]) if nxt else float(s["height"])
                out.append({"id": "Z" + e["id"], "name": "%s %s" % (s["name"], e["name"] or e["id"]), "storey": e["storey"], "outline": _ccw(e["outline"]), "z0": z0, "height": height})
    if not out:
        raise PerformError("Add spaces, or slabs on each storey, so the building has zones to analyse.")
    return out


def _wall_for(h: dict, a, b) -> dict | None:
    best = None
    for e in h["elements"].values():
        if e["kind"] != "wall" or not M.visible(h, e):
            continue
        sa, sb = _on_segment(a, e["start"], e["end"], TOL + e["thickness"]), _on_segment(b, e["start"], e["end"], TOL + e["thickness"])
        if sa is not None and sb is not None:
            if best is None or e.get("external") and not best.get("external"):
                best = e
    return best


def model(h: dict) -> dict:
    zs = zones(h)
    surfaces = []
    ground = min(s["elevation"] for s in h["storeys"])
    for z in zs:
        ring, z0, z1 = z["outline"], z["z0"], z["z0"] + z["height"]
        n = len(ring)
        for i in range(n):
            a, b = ring[i], ring[(i + 1) % n]
            if math.dist(a, b) < 1.0:
                continue
            mid = ((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0)
            nx, ny = (b[1] - a[1]) / math.dist(a, b), -(b[0] - a[0]) / math.dist(a, b)
            probe = (mid[0] + nx * 300.0, mid[1] + ny * 300.0)
            other = next((o for o in zs if o is not z and abs(o["z0"] - z0) < 1.0 and _inside(probe, o["outline"])), None)
            wall = _wall_for(h, a, b)
            kind = "InteriorWall" if other else ("UndergroundWall" if z1 <= ground + 1.0 else "ExteriorWall")
            poly = [[a[0], a[1], z1], [a[0], a[1], z0], [b[0], b[1], z0], [b[0], b[1], z1]]
            s = {"type": kind, "zone": z["id"], "other": other["id"] if other else None, "poly": poly, "wall": wall["id"] if wall else None, "openings": []}
            if wall and kind == "ExteriorWall":
                L = math.dist(a, b)
                for o in h["elements"].values():
                    if o["kind"] not in ("window", "door") or o.get("host") != wall["id"] or not M.visible(h, o):
                        continue
                    wa, wb = wall["start"], wall["end"]
                    wl = math.dist(wa, wb)
                    c = (wa[0] + (wb[0] - wa[0]) * o["at"] / wl, wa[1] + (wb[1] - wa[1]) * o["at"] / wl)
                    t = _on_segment(c, a, b, TOL + wall["thickness"])
                    if t is None:
                        continue
                    lo, hi = max(t - o["width"] / 2.0, 1.0), min(t + o["width"] / 2.0, L - 1.0)
                    zb = z0 + o["sill"]
                    zt = min(zb + o["height"], z1 - 1.0)
                    if hi - lo < 10 or zt - zb < 10:
                        continue
                    ux, uy = (b[0] - a[0]) / L, (b[1] - a[1]) / L
                    p = lambda d: (a[0] + ux * d, a[1] + uy * d)
                    s["openings"].append({"id": o["id"], "type": "FixedWindow" if o["kind"] == "window" else "NonSlidingDoor",
                                          "poly": [[*p(lo), zt], [*p(lo), zb], [*p(hi), zb], [*p(hi), zt]], "width": hi - lo, "height": zt - zb})
            surfaces.append(s)
        below = next((o for o in zs if o is not z and abs(o["z0"] + o["height"] - z0) < 1.0 and _inside(_centroid(ring), o["outline"])), None)
        above = next((o for o in zs if o is not z and abs(o["z0"] - z1) < 1.0 and _inside(_centroid(ring), o["outline"])), None)
        down = [[p[0], p[1], z0] for p in reversed(ring)]
        up = [[p[0], p[1], z1] for p in ring]
        surfaces.append({"type": "InteriorFloor" if below else ("SlabOnGrade" if z0 <= ground + 1.0 else "RaisedFloor"), "zone": z["id"], "other": below["id"] if below else None, "poly": down, "openings": []})
        surfaces.append({"type": "Ceiling" if above else "Roof", "zone": z["id"], "other": above["id"] if above else None, "poly": up, "openings": []})
    for z in zs:
        z["area"] = abs(_area(z["outline"]))
        z["volume"] = z["area"] * z["height"]
    return {"zones": zs, "surfaces": surfaces, "ground": ground}


def _centroid(ring: list) -> tuple:
    return (sum(p[0] for p in ring) / len(ring), sum(p[1] for p in ring) / len(ring))


def poly_area(poly: list) -> float:
    nx = ny = nz = 0.0
    n = len(poly)
    for i in range(n):
        x1, y1, z1 = poly[i]
        x2, y2, z2 = poly[(i + 1) % n]
        nx += (y1 - y2) * (z1 + z2)
        ny += (z1 - z2) * (x1 + x2)
        nz += (x1 - x2) * (y1 + y2)
    return math.sqrt(nx * nx + ny * ny + nz * nz) / 2.0
