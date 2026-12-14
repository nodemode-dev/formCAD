import copy
import math

import numpy as np

HEADER = "STRUCTURE"
G_ACC = 9.81e-3
MATERIALS = {
    "steel": {"E": 210000.0, "G": 81000.0, "rho": 7.85e-9, "fy": 355.0},
    "concrete": {"E": 33000.0, "G": 13750.0, "rho": 2.5e-9, "fy": 30.0},
    "timber": {"E": 11000.0, "G": 690.0, "rho": 0.45e-9, "fy": 24.0},
    "aluminium": {"E": 70000.0, "G": 26000.0, "rho": 2.7e-9, "fy": 160.0},
}
SUPPORTS = {"fixed": (1, 1, 1, 1, 1, 1), "pinned": (1, 1, 1, 0, 0, 0), "roller": (0, 0, 1, 0, 0, 0), "free": (0, 0, 0, 0, 0, 0)}
CASE_KINDS = ("dead", "live", "snow", "wind", "other")
MAX_MEMBERS = 20000


class StructureError(ValueError):
    pass


def blank() -> dict:
    return {"schema": 1, "tol": 60.0, "base": "fixed", "beam_ends": "fixed", "releases": {}, "supports": {}, "materials": {}, "cases": [], "combos": [], "results": None, "scale": 0.0}


def header(d) -> dict:
    raw = d.header.get(HEADER)
    out = blank()
    if isinstance(raw, dict):
        out.update(copy.deepcopy(raw))
    return out


def save(d, S: dict) -> None:
    d.set_header(HEADER, copy.deepcopy(S))


def material_of(S: dict, e: dict) -> tuple:
    mat = str(e.get("material") or "").lower()
    name = str(S["materials"].get(e["id"]) or (mat if mat.startswith(("concrete", "rc", "timber", "wood", "glulam", "alu")) else "") or e.get("grade") or mat).lower()
    if name.startswith(("s2", "s3", "s4", "a36", "a57", "a99", "steel", "q3")) or (e.get("profile", {}).get("kind") == "i" and not name):
        key = "steel"
    elif name.startswith(("c1", "c2", "c3", "c4", "c5", "concrete", "rc")):
        key = "concrete"
    elif name.startswith(("gl", "timber", "wood", "c16", "c24")):
        key = "timber"
    elif name.startswith(("al", "6061", "6063")):
        key = "aluminium"
    else:
        key = "steel" if e.get("profile", {}).get("kind") == "i" else "concrete"
    return key, MATERIALS[key]


def section(p: dict) -> dict:
    k = p.get("kind")
    if k in ("channel", "tee", "angle") or p.get("t"):
        from app.structure import design

        P = design.props(p)
        return {"A": float(P["A"]), "Iy": float(P["Iy"]), "Iz": float(P["Iz"]), "J": float(P["J"]), "d": p["d"], "w": p.get("w") or p["d"]}
    if k == "i":
        d, b, tw, tf = p["d"], p["w"], p.get("tw", 8.0), p.get("tf", 12.0)
        hw = d - 2 * tf
        A = 2 * b * tf + hw * tw
        Iy = (b * d ** 3 - (b - tw) * hw ** 3) / 12.0
        Iz = (2 * tf * b ** 3 + hw * tw ** 3) / 12.0
        J = (2 * b * tf ** 3 + hw * tw ** 3) / 3.0
    elif k == "circle":
        d = p["d"]
        A = math.pi * d * d / 4.0
        Iy = Iz = math.pi * d ** 4 / 64.0
        J = 2 * Iy
    else:
        b, d = p.get("w") or p["d"], p["d"]
        A = b * d
        Iy, Iz = b * d ** 3 / 12.0, d * b ** 3 / 12.0
        a, c = max(b, d), min(b, d)
        J = a * c ** 3 * (1 / 3.0 - 0.21 * (c / a) * (1 - c ** 4 / (12 * a ** 4)))
    return {"A": A, "Iy": Iy, "Iz": Iz, "J": J, "d": p["d"], "w": p.get("w") or p["d"]}


def build(h: dict, S: dict) -> dict:
    from app.building import model as M
    from app.building import steel as ST

    tol = float(S.get("tol") or 60.0)
    nodes, members = [], []

    def node(p) -> int:
        p = np.asarray(p, float)
        for i, n in enumerate(nodes):
            if np.linalg.norm(n - p) <= tol:
                return i
        nodes.append(p)
        return len(nodes) - 1

    snap = {}
    for j in ST.joints(h):
        ca, cb = ST.axis(h, h["elements"][j["column"]])
        top = float(cb[2])
        z = top if abs(j["at"][2] - top) < h["elements"][j["beam"]]["profile"]["d"] + 60.0 else j["at"][2]
        snap[(j["beam"], j["end"])] = np.array([ca[0], ca[1], z])
    for e in sorted(h["elements"].values(), key=lambda x: x["id"]):
        if e["kind"] not in ("column", "beam") or not M.visible(h, e) or not e.get("profile"):
            continue
        a, b = ST.axis(h, e)
        if e["kind"] == "beam":
            a = snap.get((e["id"], "start"), a)
            b = snap.get((e["id"], "end"), b)
        if np.linalg.norm(b - a) < 1.0:
            continue
        mat_key, mat = material_of(S, e)
        roll = math.radians(e.get("rotation", 0.0)) if e["kind"] == "column" else 0.0
        members.append({"id": e["id"], "kind": e["kind"], "a": node(a), "b": node(b), "sec": section(e["profile"]), "mat": mat, "mat_name": mat_key, "roll": roll,
                        "profile": e["profile"].get("name") or e["profile"]["kind"], "parent": e["id"]})
    if len(members) > MAX_MEMBERS:
        raise StructureError("The analytical model is limited to %d members." % MAX_MEMBERS)
    split = []
    for m in members:
        A, B = nodes[m["a"]], nodes[m["b"]]
        L = np.linalg.norm(B - A)
        t = (B - A) / L
        inner = []
        for i, p in enumerate(nodes):
            if i in (m["a"], m["b"]):
                continue
            s = float(np.dot(p - A, t))
            if tol < s < L - tol and np.linalg.norm(A + t * s - p) <= tol:
                inner.append((s, i))
        chain = [m["a"]] + [i for _, i in sorted(inner)] + [m["b"]]
        for k, (i0, i1) in enumerate(zip(chain, chain[1:])):
            seg = dict(m, a=i0, b=i1, id=m["id"] if len(chain) == 2 else "%s.%d" % (m["id"], k + 1))
            seg["first"], seg["last"] = k == 0, k == len(chain) - 2
            split.append(seg)
    zmin = min((n[2] for n in nodes), default=0.0)
    supports = {}
    for m in split:
        if m["kind"] == "column":
            for i in (m["a"], m["b"]):
                if abs(nodes[i][2] - zmin) <= tol:
                    supports[i] = S.get("base") or "fixed"
    for nid, kind in (S.get("supports") or {}).items():
        try:
            supports[int(nid)] = kind
        except ValueError:
            pass
    return {"nodes": nodes, "members": split, "supports": supports, "zmin": zmin}


def _axes(m: dict, A, B):
    x = (B - A) / np.linalg.norm(B - A)
    if abs(x[2]) > 0.999:
        y = np.array([math.cos(m.get("roll", 0.0)), math.sin(m.get("roll", 0.0)), 0.0])
        y = y - x * np.dot(y, x)
        y /= np.linalg.norm(y)
    else:
        y = np.cross([0.0, 0.0, 1.0], x)
        y /= np.linalg.norm(y)
    z = np.cross(x, y)
    return np.vstack([x, y, z])


def _k_local(E, G, A, Iy, Iz, J, L) -> np.ndarray:
    k = np.zeros((12, 12))
    a, t = E * A / L, G * J / L
    for i, j, v in ((0, 0, a), (0, 6, -a), (6, 6, a), (3, 3, t), (3, 9, -t), (9, 9, t)):
        k[i, j] = k[j, i] = v
    for (u, r, s), I in (((1, 5, 1), Iz), ((2, 4, -1), Iy)):
        c1, c2, c3, c4 = 12 * E * I / L ** 3, 6 * E * I / L ** 2, 4 * E * I / L, 2 * E * I / L
        u2, r2 = u + 6, r + 6
        ent = {(u, u): c1, (u, r): s * c2, (u, u2): -c1, (u, r2): s * c2, (r, r): c3, (r, u2): -s * c2, (r, r2): c4, (u2, u2): c1, (u2, r2): -s * c2, (r2, r2): c3}
        for (i, j), v in ent.items():
            k[i, j] = k[j, i] = v
    return k


def _fixed_end(w_local, L) -> np.ndarray:
    wx, wy, wz = w_local
    f = np.zeros(12)
    f[0] = f[6] = wx * L / 2.0
    f[1] = f[7] = wy * L / 2.0
    f[5], f[11] = wy * L * L / 12.0, -wy * L * L / 12.0
    f[2] = f[8] = wz * L / 2.0
    f[4], f[10] = -wz * L * L / 12.0, wz * L * L / 12.0
    return f


def _condense(k: np.ndarray, f: np.ndarray, rel: list) -> tuple:
    if not rel:
        return k, f
    keep = [i for i in range(12) if i not in rel]
    krr = k[np.ix_(rel, rel)]
    kkr = k[np.ix_(keep, rel)]
    inv = np.linalg.inv(krr)
    kc = np.zeros_like(k)
    kc[np.ix_(keep, keep)] = k[np.ix_(keep, keep)] - kkr @ inv @ kkr.T
    fc = np.zeros_like(f)
    fc[keep] = f[keep] - kkr @ inv @ f[rel]
    return kc, fc


def _releases(S: dict, m: dict) -> list:
    own = (S.get("releases") or {}).get(m["parent"]) or {}
    default = S.get("beam_ends") or "fixed"
    out = []
    for end, off, flag in (("start", 0, m.get("first", True)), ("end", 6, m.get("last", True))):
        kind = own.get(end) or (default if m["kind"] == "beam" and flag else "fixed")
        if kind == "pinned":
            out += [off + 4, off + 5]
    return out


def tributary(h: dict, model: dict, slab: dict) -> list:
    from app.building import model as M

    ring = np.asarray(slab.get("outline") or [], float)
    if len(ring) < 3:
        return []
    z = M.base_z(h, slab) + float(slab.get("z", 0.0))

    def inside(p):
        x, y = p
        c = False
        for i in range(len(ring)):
            (x0, y0), (x1, y1) = ring[i][:2], ring[(i + 1) % len(ring)][:2]
            if (y0 > y) != (y1 > y) and x < (x1 - x0) * (y - y0) / ((y1 - y0) or 1e-12) + x0:
                c = not c
        return c

    def on_edge(p, tol=60.0):
        for i in range(len(ring)):
            a, b = ring[i][:2], ring[(i + 1) % len(ring)][:2]
            d = b - a
            t = max(0.0, min(1.0, float(np.dot(p - a, d) / (np.dot(d, d) or 1.0))))
            if np.linalg.norm(a + t * d - p) <= tol:
                return True
        return False

    N = model["nodes"]
    cand = []
    for k, m in enumerate(model["members"]):
        if m["kind"] != "beam":
            continue
        A, B = N[m["a"]], N[m["b"]]
        if abs((A[2] + B[2]) / 2.0 - (z - m["sec"]["d"] / 2.0)) > m["sec"]["d"] + 400.0:
            continue
        mid = (A[:2] + B[:2]) / 2.0
        if (inside(mid) or on_edge(mid)) and (inside(A[:2]) or on_edge(A[:2])) and (inside(B[:2]) or on_edge(B[:2])):
            cand.append(k)
    if not cand:
        return []
    lo, hi = ring[:, :2].min(axis=0), ring[:, :2].max(axis=0)
    cell = max(float(np.max(hi - lo)) / 150.0, 50.0)
    xs = np.arange(lo[0] + cell / 2, hi[0], cell)
    ys = np.arange(lo[1] + cell / 2, hi[1], cell)
    X, Y = np.meshgrid(xs, ys)
    P = np.c_[X.ravel(), Y.ravel()]
    x, y = P[:, 0], P[:, 1]
    keep = np.zeros(len(P), bool)
    for i in range(len(ring)):
        (x0, y0), (x1, y1) = ring[i][:2], ring[(i + 1) % len(ring)][:2]
        keep ^= ((y0 > y) != (y1 > y)) & (x < (x1 - x0) * (y - y0) / ((y1 - y0) or 1e-12) + x0)
    P = P[keep]
    if not len(P):
        return []
    dist = np.empty((len(cand), len(P)))
    for r, k in enumerate(cand):
        m = model["members"][k]
        A, B = N[m["a"]][:2], N[m["b"]][:2]
        d = B - A
        t = np.clip(((P - A) @ d) / float(d @ d), 0.0, 1.0)
        dist[r] = np.linalg.norm(A + t[:, None] * d - P, axis=1)
    owner = np.argmin(dist, axis=0)
    counts = np.bincount(owner, minlength=len(cand)).astype(float)
    area = 0.5 * abs(float(np.dot(ring[:, 0], np.roll(ring[:, 1], -1)) - np.dot(ring[:, 1], np.roll(ring[:, 0], -1))))
    counts *= area / max(float(counts.sum()), 1.0)
    out = []
    for r, k in enumerate(cand):
        m = model["members"][k]
        L = float(np.linalg.norm(N[m["b"]][:2] - N[m["a"]][:2]))
        if counts[r] > 0 and L > 0:
            out.append((k, float(counts[r]) / L))
    return out


def _member_loads(h: dict, S: dict, model: dict, case: dict) -> dict:
    loads = {k: np.zeros(3) for k in range(len(model["members"]))}
    if case.get("self_weight"):
        for k, m in enumerate(model["members"]):
            loads[k] += np.array([0.0, 0.0, -m["sec"]["A"] * m["mat"]["rho"] * 1000.0 * G_ACC * 1000.0])
    byid = {}
    for k, m in enumerate(model["members"]):
        byid.setdefault(m["parent"], []).append(k)
    for ml in case.get("members") or []:
        for k in byid.get(str(ml.get("member")), []):
            loads[k] += np.asarray(ml.get("w") or [0, 0, 0], float)
    for al in case.get("areas") or []:
        slabs = [e for e in h["elements"].values() if e["kind"] == "slab" and (not al.get("slab") or e["id"] == al["slab"])]
        q = float(al.get("q", 0.0)) * 1e-3
        for sl in slabs:
            for k, width in tributary(h, model, sl):
                loads[k] += np.array([0.0, 0.0, -q * width])
    return loads


def assemble(h: dict, S: dict, model: dict) -> dict:
    N, ms = model["nodes"], model["members"]
    n = len(N)
    rows, cols, vals = [], [], []
    elems = []
    for k, m in enumerate(ms):
        A, B = N[m["a"]], N[m["b"]]
        L = float(np.linalg.norm(B - A))
        R3 = _axes(m, A, B)
        T = np.zeros((12, 12))
        for i in range(4):
            T[3 * i:3 * i + 3, 3 * i:3 * i + 3] = R3
        sec, mat = m["sec"], m["mat"]
        kl = _k_local(mat["E"], mat["G"], sec["A"], sec["Iy"], sec["Iz"], sec["J"], L)
        rel = _releases(S, m)
        kc, _ = _condense(kl, np.zeros(12), rel)
        kg = T.T @ kc @ T
        dofs = [6 * m["a"] + i for i in range(6)] + [6 * m["b"] + i for i in range(6)]
        for i in range(12):
            for j in range(12):
                if kg[i, j] != 0.0:
                    rows.append(dofs[i])
                    cols.append(dofs[j])
                    vals.append(kg[i, j])
        elems.append({"L": L, "T": T, "R": R3, "kl": kl, "rel": rel, "dofs": dofs})
    return {"n": n, "rows": rows, "cols": cols, "vals": vals, "elems": elems}


def solve_case(h: dict, S: dict, model: dict, K: dict, case: dict) -> dict:
    import scipy.sparse as sp
    import scipy.sparse.linalg as sla

    n = K["n"]
    F = np.zeros(6 * n)
    loads = _member_loads(h, S, model, case)
    feq = []
    for k, el in enumerate(K["elems"]):
        wl = el["R"] @ loads[k]
        f0 = _fixed_end(wl, el["L"])
        _, fc = _condense(el["kl"], f0, el["rel"])
        feq.append((wl, fc))
        F[el["dofs"]] += el["T"].T @ fc
    for nl in case.get("nodes") or []:
        i = int(nl["node"])
        if 0 <= i < n:
            F[6 * i:6 * i + 6] += np.asarray(list(nl.get("F") or [0] * 6) + [0] * 6, float)[:6]
    fixed = np.zeros(6 * n, bool)
    for i, kind in model["supports"].items():
        for j, on in enumerate(SUPPORTS.get(kind, SUPPORTS["fixed"])):
            if on:
                fixed[6 * i + j] = True
    Kg = sp.coo_matrix((K["vals"], (K["rows"], K["cols"])), shape=(6 * n, 6 * n)).tocsr()
    diag = np.asarray(Kg.diagonal())
    free = ~fixed & (diag > 0)
    U = np.zeros(6 * n)
    if free.any():
        Kff = Kg[free][:, free]
        try:
            lu = sla.splu((Kff + sp.diags(diag[free] * 1e-10)).tocsc())
            U[free] = lu.solve(F[free])
            probe = np.zeros(6 * n)
            probe[np.r_[0:6 * n:6, 1:6 * n:6, 2:6 * n:6]] = 1.0
            if np.max(np.abs(lu.solve(probe[free]))) > 1e6:
                raise StructureError("The frame is a mechanism: it can move without resistance. Fix the column bases, make some beam ends rigid or add bracing.")
        except RuntimeError as err:
            raise StructureError("The frame cannot be solved: %s" % err)
    resid = Kg @ U - F
    if not np.all(np.isfinite(U)) or np.max(np.abs(U[:: 6])) > 1e7:
        raise StructureError("The frame is a mechanism: add supports, fix beam ends or brace it.")
    mem = []
    for k, el in enumerate(K["elems"]):
        ul = el["T"] @ U[el["dofs"]]
        f = el["kl"] @ ul - _fixed_end(feq[k][0], el["L"])
        if el["rel"]:
            keep = [i for i in range(12) if i not in el["rel"]]
            rel = el["rel"]
            krr = el["kl"][np.ix_(rel, rel)]
            f0 = _fixed_end(feq[k][0], el["L"])
            ur = np.linalg.solve(krr, f0[rel] - el["kl"][np.ix_(rel, keep)] @ ul[keep])
            ul = ul.copy()
            ul[rel] = ur
            f = el["kl"] @ ul - f0
        mem.append({"u": ul.tolist(), "f": f.tolist(), "w": feq[k][0].tolist()})
    reactions = {}
    for i in model["supports"]:
        r = resid[6 * i:6 * i + 6]
        reactions[i] = r.tolist()
    return {"U": U.reshape(-1, 6).tolist(), "members": mem, "reactions": reactions, "load": float(-sum(F[2::6]))}


def combine(parts: dict, factors: dict) -> dict:
    out = None
    for cid, fac in factors.items():
        r = parts.get(cid)
        if r is None:
            continue
        if out is None:
            out = {"U": (np.asarray(r["U"]) * fac).tolist(), "members": [{"u": (np.asarray(m["u"]) * fac).tolist(), "f": (np.asarray(m["f"]) * fac).tolist(), "w": (np.asarray(m["w"]) * fac).tolist()} for m in r["members"]],
                   "reactions": {k: (np.asarray(v) * fac).tolist() for k, v in r["reactions"].items()}, "load": r["load"] * fac}
        else:
            out["U"] = (np.asarray(out["U"]) + np.asarray(r["U"]) * fac).tolist()
            for a, b in zip(out["members"], r["members"]):
                for key in ("u", "f", "w"):
                    a[key] = (np.asarray(a[key]) + np.asarray(b[key]) * fac).tolist()
            for k, v in r["reactions"].items():
                out["reactions"][k] = (np.asarray(out["reactions"].get(k, [0] * 6)) + np.asarray(v) * fac).tolist()
            out["load"] += r["load"] * fac
    return out


def diagram(m: dict, res: dict, L: float, n: int = 21) -> dict:
    f = np.asarray(res["f"])
    wx, wy, wz = res["w"]
    xs = np.linspace(0.0, L, n)
    N = -f[0] - wx * xs
    Vy = f[1] + wy * xs
    Vz = f[2] + wz * xs
    T = -f[3] + 0 * xs
    Mz = -f[5] + f[1] * xs + wy * xs * xs / 2.0
    My = f[4] + f[2] * xs + wz * xs * xs / 2.0
    E, Iy, Iz = m["mat"]["E"], m["sec"]["Iy"], m["sec"]["Iz"]
    u = np.asarray(res["u"])
    t = xs / L
    h1, h2, h3, h4 = 1 - 3 * t ** 2 + 2 * t ** 3, L * (t - 2 * t ** 2 + t ** 3), 3 * t ** 2 - 2 * t ** 3, L * (t ** 3 - t ** 2)
    vy = h1 * u[1] + h2 * u[5] + h3 * u[7] + h4 * u[11] + wy * xs ** 2 * (L - xs) ** 2 / (24 * E * Iz)
    vz = h1 * u[2] - h2 * u[4] + h3 * u[8] - h4 * u[10] + wz * xs ** 2 * (L - xs) ** 2 / (24 * E * Iy)
    vx = u[0] + (u[6] - u[0]) * t
    return {"x": xs.tolist(), "N": N.tolist(), "Vy": Vy.tolist(), "Vz": Vz.tolist(), "T": T.tolist(), "My": My.tolist(), "Mz": Mz.tolist(), "local": [vx.tolist(), vy.tolist(), vz.tolist()]}


def solve(h: dict, S: dict) -> dict:
    model = build(h, S)
    if not model["members"]:
        raise StructureError("The building has no columns or beams with a profile to analyse.")
    if not S["cases"]:
        raise StructureError("Add a load case first.")
    K = assemble(h, S, model)
    parts = {c["id"]: solve_case(h, S, model, K, c) for c in S["cases"]}
    results = {}
    for c in S["cases"]:
        results[c["id"]] = parts[c["id"]]
    for cb in S["combos"]:
        results[cb["id"]] = combine(parts, cb["factors"])
    summary = {}
    shapes = {}
    for rid, r in results.items():
        if r is None:
            continue
        rows = []
        shapes[rid] = []
        for m, mr, el in zip(model["members"], r["members"], K["elems"]):
            dg = diagram(m, mr, el["L"])
            loc = np.asarray(dg["local"])[:, ::2]
            shapes[rid].append(np.round((el["R"].T @ loc).T, 4).tolist())
            span_def = float(np.max(np.hypot(dg["local"][1], dg["local"][2]) - 0.0))
            rel_def = float(np.max(np.hypot(np.asarray(dg["local"][1]) - np.linspace(dg["local"][1][0], dg["local"][1][-1], len(dg["x"])),
                                            np.asarray(dg["local"][2]) - np.linspace(dg["local"][2][0], dg["local"][2][-1], len(dg["x"])))))
            Mmax = float(max(np.max(np.abs(dg["My"])), np.max(np.abs(dg["Mz"]))))
            Nmax = float(np.max(np.abs(dg["N"])))
            sec = m["sec"]
            stress = Nmax / sec["A"] + max(np.max(np.abs(dg["My"])) * sec["d"] / 2.0 / sec["Iy"], np.max(np.abs(dg["Mz"])) * sec["w"] / 2.0 / sec["Iz"])
            rows.append({"member": m["id"], "parent": m["parent"], "kind": m["kind"], "length": round(el["L"], 1), "N_kN": round(Nmax / 1000.0, 2), "M_kNm": round(Mmax / 1e6, 2),
                         "deflection_mm": round(rel_def, 2), "span_ratio": round(el["L"] / rel_def) if rel_def > 1e-6 else None, "stress_MPa": round(float(stress), 1),
                         "ratio": round(float(stress) / m["mat"]["fy"], 3), "displacement_mm": round(span_def, 2)})
        U = np.asarray(r["U"])
        summary[rid] = {"max_displacement_mm": round(float(np.max(np.linalg.norm(U[:, :3], axis=1))), 2) if len(U) else 0.0, "vertical_reactions_kN": round(sum(v[2] for v in r["reactions"].values()) / 1000.0, 2),
                        "vertical_load_kN": round(r["load"] / 1000.0, 2), "members": rows}
    S["results"] = {"nodes": [n.tolist() for n in model["nodes"]], "members": [{"id": m["id"], "parent": m["parent"], "a": m["a"], "b": m["b"], "kind": m["kind"]} for m in model["members"]],
                    "supports": {str(k): v for k, v in model["supports"].items()}, "summary": summary, "raw": {rid: {"U": r["U"], "members": r["members"]} for rid, r in results.items() if r}, "shapes": shapes}
    return {"nodes": len(model["nodes"]), "members": len(model["members"]), "supports": len(model["supports"]), "results": {k: {kk: vv for kk, vv in v.items() if kk != "members"} for k, v in summary.items()}}


def member_detail(h: dict, S: dict, rid: str, mid: str) -> dict:
    res = S.get("results") or {}
    if rid not in (res.get("raw") or {}):
        raise KeyError("No results for %s; solve first." % rid)
    model = build(h, S)
    K = assemble(h, S, model)
    for k, m in enumerate(model["members"]):
        if m["id"] == mid or m["parent"] == mid:
            mr = res["raw"][rid]["members"][k]
            dg = diagram(m, mr, K["elems"][k]["L"])
            return {"member": m["id"], "case": rid, "length": K["elems"][k]["L"], "diagram": {key: [round(v, 3) for v in dg[key]] for key in ("x", "N", "Vy", "Vz", "T", "My", "Mz")},
                    "end_forces": mr["f"]}
    raise KeyError("No member %s." % mid)


def mesh(S: dict, rid: str = "", scale: float = 0.0) -> dict:
    res = S.get("results") or {}
    empty = {"verts": np.zeros((0, 3)), "tris": np.zeros((0, 3), np.uint32), "tstart": np.zeros(0, np.int64), "colours": np.zeros((0, 4), np.float32), "ids": np.zeros(0, np.int64),
             "guids": np.array([]), "classes": np.array([])}
    raw = res.get("raw") or {}
    if not raw:
        return empty
    rid = rid if rid in raw else next(iter(raw))
    N = np.asarray(res["nodes"], float)
    rows = {r["member"]: r for r in res["summary"][rid]["members"]}
    span = float(np.max(np.ptp(N, axis=0))) if len(N) else 1.0
    shp = [np.asarray(s, float) for s in (res.get("shapes") or {}).get(rid) or []]
    if len(shp) != len(res["members"]):
        return empty
    umax = max((float(np.max(np.linalg.norm(s, axis=1))) for s in shp), default=0.0)
    k = scale or (0.03 * span / umax if umax > 1e-9 else 1.0)
    verts, tris, t0, cols, ids, guids, classes = [], [], [], [], [], [], []
    nv = nt = 0
    for i, m in enumerate(res["members"]):
        A, B = N[m["a"]], N[m["b"]]
        x = (B - A) / (np.linalg.norm(B - A) or 1.0)
        y = np.cross([0, 0, 1.0], x) if abs(x[2]) < 0.999 else np.array([1.0, 0, 0])
        y /= np.linalg.norm(y)
        z = np.cross(x, y)
        t = np.linspace(0, 1, len(shp[i]))
        pts = [A + (B - A) * tt + k * shp[i][j] for j, tt in enumerate(t)]
        ratio = (rows.get(m["id"]) or {}).get("ratio") or 0.0
        c = min(1.0, ratio)
        colour = (0.2 + 0.8 * c, 0.75 * (1 - c) + 0.15, 0.3 * (1 - c), 1.0)
        r = max(20.0, span / 400.0)
        v, tr = [], []
        for j, p in enumerate(pts):
            for q in range(6):
                a = 2 * math.pi * q / 6
                v.append(p + r * (math.cos(a) * y + math.sin(a) * z))
        for j in range(len(pts) - 1):
            for q in range(6):
                a0, a1 = j * 6 + q, j * 6 + (q + 1) % 6
                tr += [[a0, a1, a1 + 6], [a0, a1 + 6, a0 + 6]]
        verts.append(np.asarray(v))
        tris.append(np.asarray(tr) + nv)
        t0.append(nt)
        cols.append(colour)
        ids.append(i + 1)
        guids.append("A-" + m["id"])
        classes.append("IfcStructuralCurveMember")
        nv += len(v)
        nt += len(tr)
    return {"verts": np.concatenate(verts), "tris": np.concatenate(tris).astype(np.uint32), "tstart": np.asarray(t0, np.int64), "colours": np.asarray(cols, np.float32),
            "ids": np.asarray(ids, np.int64), "guids": np.asarray(guids), "classes": np.asarray(classes)}
