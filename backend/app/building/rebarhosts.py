import math

import numpy as np

from app.building import model as M
from app.building import rebar as RB
from app.building import steel as S

UP = np.array([0.0, 0.0, 1.0])
SIZES = (10.0, 12.0, 16.0, 20.0, 25.0, 32.0)


def _loose(e: dict, what: str) -> dict:
    e["fab"] = {**(e.get("fab") or {}), "free": True, "what": what}
    return e


def _add(h: dict, host: dict, bars: list, d: float, cov: dict, mark: str, role: str, what: str = "", lapped: bool = True, also: tuple = (), bent: bool = False) -> dict:
    e = RB._add(h, host, [[np.asarray(p, float).tolist() for p in b] for b in bars], d, cov, "%s-%s" % (host["id"], mark), role, lapped, also, bent)
    return _loose(e, what) if what else e


def _spaced(lo: float, hi: float, s: float) -> list:
    n = max(1, int(math.ceil((hi - lo) / s - 1e-6)))
    return [lo + (hi - lo) * i / n for i in range(n + 1)]


def flights(h: dict, e: dict) -> tuple:
    r, g, w = e["rise"] / e["risers"], e["going"], e["width"]
    a = math.radians(e["direction"])
    d = np.array([math.cos(a), math.sin(a), 0.0])
    s = np.array([e["start"][0], e["start"][1], M.base_z(h, e)])
    shape = e.get("shape", "straight")
    if shape == "spiral":
        raise RB.RebarError("Bars go in straight, L and U stairs; a spiral stair is placed bar by bar.")
    if shape == "straight":
        return [(s, d, 0, e["risers"])], []
    n = np.array([-d[1], d[0], 0.0]) * (1.0 if e.get("turn", "left") == "left" else -1.0)
    n1 = e["risers"] // 2
    end1 = s + d * (g * n1)
    zl = r * n1
    if shape == "l":
        c = end1 + d * (w / 2.0)
        return [(s, d, 0, n1), (end1 + d * (w / 2.0) + n * (w / 2.0), n, n1, e["risers"] - n1)], [(c + UP * zl, d, n, w, w)]
    c = end1 + d * (w / 2.0) + n * (w / 2.0)
    return [(s, d, 0, n1), (end1 + n * w, -d, n1, e["risers"] - n1)], [(c + UP * zl, d, n, w, 2.0 * w)]


def stair(h: dict, host: dict, o: dict) -> list:
    R = RB.rules(h)
    cov = RB.covers(o.get("cover"), 25.0)
    dm, dd = float(o.get("bar_d", 12.0)), float(o.get("link_d", 10.0))
    sm, sd = float(o.get("spacing", 150.0)), float(o.get("spacing_across", 200.0))
    waist = M.num(o.get("waist", 160.0), "waist", 90, 500)
    if not 50.0 <= sm <= 400.0 or not 50.0 <= sd <= 400.0:
        raise RB.RebarError("Stair bars are 50 to 400 mm apart.")
    legs, landings = flights(h, host)
    g, r, w = host["going"], host["rise"] / host["risers"], host["width"]
    lean = math.atan2(r, g)
    c, s = math.cos(lean), math.sin(lean)
    anch = R["anchorage"] * dm
    inset = cov["bottom"] + dm / 2.0
    if waist < cov["bottom"] + cov["top"] + 2.0 * dm + dd:
        raise RB.RebarError("The waist is too thin for that cover and those bars.")
    main, across, steps, top = [], [], [], []
    for p0, d, first, count in legs:
        side = np.array([-d[1], d[0], 0.0])
        soffit = lambda x, off: r / g * x - (waist - off) / c
        base = first * r
        run = g * count
        z_floor = (cov["bottom"] + dm / 2.0) if first == 0 else -r + inset
        x0 = max((z_floor + (waist - inset) / c) * g / r, 0.0)
        z_end = r * count - (cov["top"] + dm / 2.0)
        x1 = min((z_end + (waist - inset) / c) * g / r, run + anch * c)
        rows = _spaced(-w / 2.0 + cov["sides"] + dm / 2.0, w / 2.0 - cov["sides"] - dm / 2.0, sm)
        for y in rows:
            q = p0 + side * y + UP * base
            foot = [q + d * (x0 - min(anch, 500.0)) + UP * z_floor] if first == 0 else [q + d * (x0 - anch) + UP * z_floor]
            main.append(foot + [q + d * x0 + UP * z_floor, q + d * x1 + UP * soffit(x1, inset), q + d * (x1 + anch) + UP * soffit(x1, inset)])
            zt = -(cov["top"] + dm / 2.0) / c
            xt = 0.7 * run
            top.append([q + d * xt + UP * (r / g * xt + zt), q + d * run + UP * (r * count + zt), q + d * (run + anch) + UP * (r * count + zt)])
        lay = inset + dm / 2.0 + dd / 2.0
        L = (x1 - x0) / c
        for t in _spaced(dd, L - dd, sd):
            x = x0 + t * c
            q = p0 + d * x + UP * (base + soffit(x, lay))
            across.append([q - side * (w / 2.0 - cov["sides"]), q + side * (w / 2.0 - cov["sides"])])
        if o.get("step_bars", True):
            for k in range(count):
                z = base + r * (k + 1) - cov["top"] - dd / 2.0
                x = g * k + cov["sides"] + dd / 2.0
                for y in rows[:: max(1, int(round(2.0 * sd / sm)))]:
                    q = p0 + side * y
                    steps.append([q + d * x + UP * (z - r - 0.35 * waist), q + d * x + UP * z, q + d * (x + g + 0.4 * waist) + UP * z])
                q = p0 + d * (x + dd) + UP * (z - dd)
                across.append([q - side * (w / 2.0 - cov["sides"]), q + side * (w / 2.0 - cov["sides"])])
    flats = []
    for mid, d, n, a, b in landings:
        z = mid + UP * (-r + cov["bottom"] + dm / 2.0)
        flats += [[z + n * y - d * (a / 2.0 - cov["ends"]), z + n * y + d * (a / 2.0 - cov["ends"])] for y in _spaced(-b / 2.0 + cov["sides"], b / 2.0 - cov["sides"], sm)]
        flats += [[z + UP * dm + d * x - n * (b / 2.0 - cov["ends"]), z + UP * dm + d * x + n * (b / 2.0 - cov["ends"])] for x in _spaced(-a / 2.0 + cov["sides"], a / 2.0 - cov["sides"], sm)]
    made = [_add(h, host, main, dm, cov, "M", "MAIN"), _add(h, host, across, dd, cov, "D", "MAIN"), _add(h, host, top, dm, cov, "T", "MAIN")]
    if steps:
        made.append(_add(h, host, steps, dd, cov, "S", "EDGE"))
    if flats:
        made.append(_add(h, host, flats, dm, cov, "L", "MAIN"))
    return made


def corbel_design(F: float, H: float, ac: float, hc: float, d: float, b: float, fck: float, fyk: float = 500.0, gc: float = 1.5, gs: float = 1.15, acc: float = 1.0, k1: float = 1.0) -> dict:
    fcd, fyd = acc * fck / gc, fyk / gs
    nu = 1.0 - fck / 250.0
    limit = k1 * nu * fcd
    x1 = F / (b * limit)
    a = ac + x1 / 2.0
    left = d * d - 2.0 * x1 * a
    if left <= (0.35 * d) ** 2:
        raise RB.RebarError("The corbel is too small for that load; make it deeper or wider.")
    y1 = d - math.sqrt(left)
    z = min(d - y1 / 2.0, 0.8 * d)
    lean = F * a / z
    ft = lean + H
    flat = ac <= 0.5 * hc
    split = max(0.0, (2.0 * z / a - 1.0) / (3.0 + F / lean)) * lean
    return {"z": z, "x1": x1, "y1": y1, "a": a, "tie": ft, "As": ft / fyd, "links": max(0.25 * ft, split) / fyd if flat else 0.5 * F / fyd, "link_way": "flat" if flat else "upright", "shear_ratio": F / (0.5 * b * d * 0.6 * nu * fcd)}


def corbel(h: dict, col: dict, o: dict) -> list:
    if col["kind"] != "column" or col["profile"]["kind"] != "rect":
        raise RB.RebarError("A corbel goes on a rectangular concrete column.")
    R = RB.rules(h)
    cov = RB.covers(o.get("cover"), 30.0)
    F = M.num(o.get("load", 300.0), "corbel load", 1, 5000) * 1000.0
    H = M.num(o.get("pull", 0.2 * F / 1000.0), "horizontal load", 0, 5000) * 1000.0
    out = M.num(o.get("reach", 300.0), "corbel reach", 100, 1500)
    deep = M.num(o.get("depth", 400.0), "corbel depth", 150, 2500)
    tip = M.num(o.get("tip", 0.5 * deep), "depth at the tip", 80, deep)
    a = M.num(o.get("distance", 0.6 * out), "distance of the load from the column", 20, out - 40.0)
    fck = M.num(o.get("fck", 30.0), "concrete strength", 12, 100)
    turn = M.num(o.get("side", 0), "side", 0, 3)
    base = M.base_z(h, col)
    top = M.num(o.get("top", col["height"] - 600.0), "top of the corbel", deep, col["height"])
    ang = math.radians(col.get("rotation", 0.0)) + turn * math.pi / 2.0
    n = np.array([math.cos(ang), math.sin(ang), 0.0])
    u = np.array([-n[1], n[0], 0.0])
    p = col["profile"]
    thick, wide = (p["w"], p["d"]) if int(turn) % 2 == 0 else (p["d"], p["w"])
    face = np.array([col["at"][0], col["at"][1], base + top]) + n * (thick / 2.0)
    b = wide
    link = float(o.get("link_d", 8.0))
    dt = float(o.get("bar_d", 0.0))
    d = deep - cov["top"] - link - (dt or 16.0) / 2.0
    D = corbel_design(F, H, a, deep, d, b, fck)
    best = None
    for size in ((dt,) if dt else SIZES):
        loops = max(1, math.ceil(D["As"] / (2.0 * math.pi * size * size / 4.0)))
        room = b - 2.0 * (cov["sides"] + link) - size
        if room / (2 * loops - 1) >= size + max(size, 25.0) or dt:
            best = (size, loops)
            break
    if best is None:
        raise RB.RebarError("The tie does not fit across the corbel; make it wider.")
    dt, loops = best
    corner = lambda x, z: face + n * x + UP * z
    ring = [corner(0, 0), corner(out, 0), corner(out, -tip), corner(0, -deep)]
    verts = [(q + u * s * b / 2.0).tolist() for s in (-1.0, 1.0) for q in ring]
    tris = [[0, 1, 2], [0, 2, 3], [4, 6, 5], [4, 7, 6]] + [t for i in range(4) for t in ([i, i + 4, (i + 1) % 4], [(i + 1) % 4, i + 4, (i + 1) % 4 + 4])]
    vol = sum(np.dot(np.asarray(verts[i]), np.cross(verts[j], verts[k])) for i, j, k in tris)
    if vol < 0:
        tris = [t[::-1] for t in tris]
    body = M.add(h, {"kind": "freeform", "storey": col["storey"], "name": "Corbel on %s" % col["id"], "mesh": {"verts": verts, "tris": tris}, "ifc_class": "IfcBeam", "source": "corbel %s" % col["id"], "wrap": False, "material": "Concrete"})
    zt = -cov["top"] - link - dt / 2.0
    xe = out - cov["ends"] - dt / 2.0
    back = min(R["anchorage"] * dt, thick - cov["sides"] - dt)
    down = max(R["anchorage"] * dt - back, 0.0)
    ties = []
    half = b / 2.0 - cov["sides"] - link - dt / 2.0
    step = 2.0 * half / max(2 * loops - 1, 1)
    for k in range(loops):
        ya = half - k * step
        arms = [[corner(-back, zt) + u * s * ya] + ([corner(-back, zt) + u * s * ya - UP * down] if down > 5.0 * dt else []) for s in (-1.0, 1.0)]
        ties.append(arms[0][::-1] + [corner(xe, zt) - u * ya, corner(xe, zt) + u * ya] + arms[1])
    made = [_add(h, body, ties, dt, cov, "T", "MAIN", "corbel tie", False)]
    area = 2.0 * math.pi * link * link / 4.0
    links = []
    ys = b / 2.0 - cov["sides"] - link / 2.0
    if D["link_way"] == "flat":
        count = max(2, math.ceil(D["links"] / area))
        for z in _spaced(zt - dt / 2.0 - 40.0, zt - 0.66 * d, (0.66 * d - dt / 2.0 - 40.0) / max(count - 1, 1) + 1e-6):
            tipx = min(xe, out * (1.0 - max(0.0, (-z + cov["bottom"] + link - tip) / max(deep - tip, 1e-6))) - cov["ends"]) if -z + cov["bottom"] + link > tip else xe
            bx = -(thick - cov["sides"] - link / 2.0)
            links.append([corner(bx, z) - u * ys, corner(tipx, z) - u * ys, corner(tipx, z) + u * ys, corner(bx, z) + u * ys, corner(bx, z) - u * ys])
    else:
        count = max(2, math.ceil(D["links"] / area))
        for x in _spaced(cov["ends"] + link, xe - dt, (xe - dt - cov["ends"] - link) / max(count - 1, 1) + 1e-6):
            zb = -(deep - (deep - tip) * x / out) + cov["bottom"] + link / 2.0
            zz = -cov["top"] - link / 2.0
            links.append([corner(x, zz) - u * ys, corner(x, zz) + u * ys, corner(x, zb) + u * ys, corner(x, zb) - u * ys, corner(x, zz) - u * ys])
    made.append(_add(h, body, links, link, cov, "L", "LIGATURE", "corbel links", False))
    made[0]["psets"]["FormCAD_Corbel"] = {"Tie force kN": round(D["tie"] / 1000.0, 1), "Tie steel mm2": round(D["As"], 1), "Lever arm mm": round(D["z"], 1), "Link steel mm2": round(D["links"], 1), "Shear ratio": round(D["shear_ratio"], 3)}
    return [body] + made


def trimmers(h: dict, op: dict, o: dict) -> list:
    wall = h["elements"].get(op.get("host") or "")
    if wall is None or wall["kind"] != "wall" or abs(wall.get("bulge", 0.0)) > 1e-9:
        raise RB.RebarError("Trimming bars go round a door or a window in a straight wall.")
    R = RB.rules(h)
    cov = RB.covers(o.get("cover"), 30.0)
    d = float(o.get("bar_d", 16.0))
    n = int(o.get("bars", 2))
    if not 1 <= n <= 6:
        raise RB.RebarError("Put 1 to 6 bars on each side of the opening.")
    a, b = np.array([*wall["start"], 0.0]), np.array([*wall["end"], 0.0])
    L = float(np.linalg.norm(b - a))
    t = (b - a) / L
    nrm = np.array([-t[1], t[0], 0.0])
    z0 = M.base_z(h, wall)
    H = M.top_z(h, wall, wall["height"]) - z0
    x0, x1 = op["at"] - op["width"] / 2.0, op["at"] + op["width"] / 2.0
    s0, s1 = op["sill"], op["sill"] + op["height"]
    out = R["anchorage"] * d
    ye = wall["thickness"] / 2.0 - cov["sides"] - float(o.get("mesh_d", 10.0)) * 2.0 - d / 2.0
    if ye < d:
        raise RB.RebarError("The wall is too thin for trimming bars at that cover.")
    P = lambda x, y, z: a + t * x + nrm * y + UP * (z0 + z)
    gap = max(2.0 * d, 50.0)
    c = cov["ends"] + d / 2.0
    lo, hi = lambda v: max(v, c), lambda v, m: min(v, m - c)
    bars, slant = [], []
    for y in (-ye, ye):
        for k in range(n):
            off = c + k * gap
            for x in (x0 - off, x1 + off):
                if c <= x <= L - c:
                    bars.append([P(x, y, lo(s0 - out)), P(x, y, hi(s1 + out, H))])
            for z in ([s0 - off] if s0 > c else []) + [s1 + off]:
                if c <= z <= H - c:
                    bars.append([P(lo(x0 - out), y, z), P(hi(x1 + out, L), y, z)])
        if o.get("diagonal", True):
            q = 0.5 * out / math.sqrt(2.0)
            for x, z, sx, sz in ((x0, s0, -1, -1), (x1, s0, 1, -1), (x0, s1, -1, 1), (x1, s1, 1, 1)):
                if sz < 0 and s0 <= c:
                    continue
                m = (x + sx * c * 1.5, z + sz * c * 1.5)
                e0, e1 = (m[0] - sx * q, m[1] + sz * q), (m[0] + sx * q, m[1] - sz * q)
                if all(c <= v[0] <= L - c and c <= v[1] <= H - c for v in (e0, e1)):
                    slant.append([P(e0[0], y - math.copysign(d, y), e0[1]), P(e1[0], y - math.copysign(d, y), e1[1])])
    made = [_add(h, wall, bars, d, cov, "%s-TR" % op["id"], "EDGE")]
    if slant:
        made.append(_add(h, wall, slant, d, cov, "%s-DG" % op["id"], "EDGE"))
    return made


def corner(h: dict, wall: dict, other: dict, o: dict) -> list:
    if other["kind"] != "wall" or any(abs(w.get("bulge", 0.0)) > 1e-9 for w in (wall, other)):
        raise RB.RebarError("Corner bars join two straight walls.")
    R = RB.rules(h)
    cov = RB.covers(o.get("cover"), 30.0)
    d, s = float(o.get("bar_d", 10.0)), float(o.get("spacing", 200.0))
    A, B = [np.array(wall[k], float) for k in ("start", "end")], [np.array(other[k], float) for k in ("start", "end")]
    ta, tb = (A[1] - A[0]) / np.linalg.norm(A[1] - A[0]), (B[1] - B[0]) / np.linalg.norm(B[1] - B[0])
    det = ta[0] * -tb[1] + ta[1] * tb[0]
    if abs(det) < 0.1:
        raise RB.RebarError("Those walls run the same way; corner bars need a corner.")
    w = B[0] - A[0]
    X = A[0] + ta * ((w[0] * -tb[1] + w[1] * tb[0]) / det)

    def way(P, t, thick):
        far = max(P, key=lambda q: float(np.linalg.norm(q - X)))
        near = min(P, key=lambda q: float(np.linalg.norm(q - X)))
        if np.linalg.norm(near - X) > thick + 300.0 and not (np.dot(P[0] - X, P[1] - X) < 0):
            raise RB.RebarError("Those walls do not meet.")
        v = (far - X) / (np.linalg.norm(far - X) or 1.0)
        return v, float(np.dot(P[0] - X, P[1] - X)) < -(300.0 * float(np.linalg.norm(far - X)))

    ua, thru_a = way(A, ta, other["thickness"])
    ub, thru_b = way(B, tb, wall["thickness"])
    lap = R["lap"] * d
    z0 = max(M.base_z(h, wall), M.base_z(h, other))
    z1 = min(M.top_z(h, wall, wall["height"]), M.top_z(h, other, other["height"]))
    if z1 - z0 < 200.0:
        raise RB.RebarError("Those walls do not stand beside each other.")
    ia, ib = wall["thickness"] / 2.0 - cov["sides"] - d / 2.0, other["thickness"] / 2.0 - cov["sides"] - d / 2.0
    k = 1.0 / abs(det)
    bars = []
    three = lambda q, z: np.array([q[0], q[1], z])

    def ell(va, vb, outer: bool, z: float):
        sg = -1.0 if outer else 1.0
        bend = X + (vb * sg * ia + va * sg * ib) * k
        return [three(bend + va * lap, z), three(bend, z), three(bend + vb * lap, z)]

    for i, z in enumerate(_spaced(z0 + cov["bottom"], z1 - cov["top"], s)):
        if thru_a or thru_b:
            along, into, far, near, thick = (ua, ub, ia, ib, wall["thickness"]) if thru_a else (ub, ua, ib, ia, other["thickness"])
            for sg, dz in ((1.0, 0.0), (-1.0, d)):
                bend = X - into * far - along * sg * near
                bars.append([three(bend + into * (thick + lap), z + dz), three(bend, z + dz), three(bend + along * sg * lap, z + dz)])
        else:
            bars.append(ell(ua, ub, True, z))
            bars.append(ell(ua, ub, False, z + d))
    return [_add(h, wall, bars, d, cov, "%s-C" % other["id"], "EDGE", "corner bars", also=(other,), bent=True)]


def starters(h: dict, slab: dict, col: dict, o: dict) -> list:
    if col["kind"] != "column" or col["profile"]["kind"] != "rect":
        raise RB.RebarError("Starter bars go under a rectangular concrete column.")
    R = RB.rules(h)
    cov = RB.covers(o.get("cover"), 50.0)
    d = float(o.get("starter_d", o.get("bar_d", 16.0)))
    link = float(o.get("link_d", 8.0))
    per = int(o.get("per_face", 3))
    ccov = float(o.get("column_cover", 40.0))
    a = np.array([col["at"][0], col["at"][1], 0.0])
    ang = math.radians(col.get("rotation", 0.0))
    side, up = np.array([math.cos(ang), math.sin(ang), 0.0]), np.array([-math.sin(ang), math.cos(ang), 0.0])
    p = col["profile"]
    top = M.base_z(h, slab)
    zb = top - slab["thickness"] + cov["bottom"] + 2.0 * float(o.get("mat_d", 16.0)) + d / 2.0
    yi, zi = p["w"] / 2.0 - ccov - link - d / 2.0, p["d"] / 2.0 - ccov - link - d / 2.0
    ring = set()
    for i in range(per):
        f = -1.0 + 2.0 * i / (per - 1)
        for y, z in ((f * yi, -zi), (f * yi, zi), (-yi, f * zi), (yi, f * zi)):
            ring.add((round(y, 3), round(z, 3)))
    foot = max(R["anchorage"] * d - (top - zb), 12.0 * d)
    lap = R["lap"] * d if not RB.coupled(R, d) else RB.SLEEVE_AT
    bars = []
    for y, z in sorted(ring):
        q = a + side * y + up * z
        out = side * math.copysign(1.0, y) if abs(y) >= abs(z) else up * math.copysign(1.0, z)
        bars.append([q + out * foot + UP * zb, q + UP * zb, q + UP * (M.base_z(h, col) + lap)])
    return [_add(h, slab, bars, d, cov, "%s-ST" % col["id"], "MAIN", "starter bars", False)]


def pile_cap(h: dict, slab: dict, piles: list, o: dict) -> list:
    pts = [np.array(M.pt(p, "pile"), float) for p in piles]
    if not 2 <= len(pts) <= 40:
        raise RB.RebarError("A pile cap stands on 2 to 40 piles; give their places as [x, y].")
    R = RB.rules(h)
    cov = RB.covers(o.get("cover"), 75.0)
    D = M.num(o.get("pile", 450.0), "pile diameter", 100, 3000)
    dd = slab["thickness"]
    embed = M.num(o.get("embed", 75.0), "pile embedment", 0, 300)
    db = float(o.get("bar_d", 20.0))
    load = M.num(o.get("load", 0.0), "column load", 0, 1e5)
    top = M.base_z(h, slab)
    zb = top - dd + max(cov["bottom"], embed + 25.0) + db / 2.0
    deff = top - zb
    mid = np.mean(pts, axis=0)
    fyd = 500.0 / 1.15
    made, note = [], {}
    poly = [[float(p[0]), float(p[1])] for p in slab["outline"]]
    lines = {"x": {}, "y": {}}
    for p in pts:
        for way, k in (("x", 1), ("y", 0)):
            key = next((q for q in lines[way] if abs(q - p[k]) < D / 2.0), round(float(p[k]), 1))
            lines[way].setdefault(key, []).append(p)
    layer = 0
    for way, k in (("x", 0), ("y", 1)):
        bars = []
        rows = {c: ps for c, ps in lines[way].items() if len(ps) > 1}
        for c, ps in sorted(rows.items()):
            arm = max(abs(float(p[k] - mid[k])) for p in ps)
            T = load * 1000.0 / len(pts) * arm / (0.9 * deff) * (sum(1 for p in ps if p[k] > mid[k] + 1.0) or 1)
            need = max(T / fyd, 0.0013 * (D + 2.0 * 150.0) * deff)
            n = max(3, math.ceil(need / (math.pi * db * db / 4.0)))
            note["%s line at %.0f" % (way, c)] = "%d H%g for %.0f kN" % (n, db, T / 1000.0)
            for v in np.linspace(c - D / 2.0, c + D / 2.0, n):
                for p0, p1 in S._chords(poly, float(v), way):
                    q0, q1 = p0 + cov["ends"] + db / 2.0, p1 - cov["ends"] - db / 2.0
                    if q1 - q0 < 4.0 * db:
                        continue
                    z = zb + layer * db
                    up = min(R["anchorage"] * db, deff - layer * db - cov["top"] - db / 2.0)
                    a, b = ([q0, v, z], [q1, v, z]) if way == "x" else ([v, q0, z], [v, q1, z])
                    bars.append([[a[0], a[1], z + up], a, b, [b[0], b[1], z + up]])
        if bars:
            made.append(_add(h, slab, bars, db, cov, "P%s" % way.upper(), "MAIN"))
            layer += 1
    ds = float(o.get("side_d", 12.0))
    ring = _inset(poly, cov["sides"] + ds / 2.0)
    zs = _spaced(zb + 3.0 * db, top - cov["top"] - ds, float(o.get("side_spacing", 250.0)))
    hoops = [[[*q, z] for q in ring] + [[*ring[0], z]] for z in zs]
    made.append(_add(h, slab, hoops, ds, cov, "SB", "RING", "side bars", False))
    if o.get("top", True):
        made += RB.footing_mat(h, slab, {"bar_d": float(o.get("top_d", 12.0)), "spacing": float(o.get("top_spacing", 200.0)), "bend_up": False, "layers": ("top",), "cover": cov})
    if load:
        made[0]["psets"]["FormCAD_PileCap"] = {**note, "Lever arm mm": round(0.9 * deff), "Pile load kN": round(load / len(pts), 1)}
    return made


def _inset(poly: list, c: float) -> list:
    import pyclipper

    off = pyclipper.PyclipperOffset()
    off.AddPath([(int(round(x * 10)), int(round(y * 10))) for x, y in poly], pyclipper.JT_MITER, pyclipper.ET_CLOSEDPOLYGON)
    got = off.Execute(-c * 10)
    if not got:
        raise RB.RebarError("The cap is too small for that cover.")
    return [[x / 10.0, y / 10.0] for x, y in got[0]]
