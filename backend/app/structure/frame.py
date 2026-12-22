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
ANALYSES = ("first", "second", "buckling")
MAX_MEMBERS = 20000
PARTS: list = []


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
    grid: dict = {}

    def node(p) -> int:
        p = np.asarray(p, float)
        c = tuple(int(v) for v in np.floor(p / tol))
        best = -1
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    for i in grid.get((c[0] + dx, c[1] + dy, c[2] + dz), ()):
                        if (best < 0 or i < best) and np.linalg.norm(nodes[i] - p) <= tol:
                            best = i
        if best >= 0:
            return best
        nodes.append(p)
        grid.setdefault(c, []).append(len(nodes) - 1)
        return len(nodes) - 1

    snap = {}
    for j in ST.joints(h):
        ca, cb = ST.axis(h, h["elements"][j["column"]])
        top = float(cb[2])
        z = top if abs(j["at"][2] - top) < h["elements"][j["beam"]]["profile"]["d"] + 60.0 else j["at"][2]
        snap[(j["beam"], j["end"])] = np.array([ca[0], ca[1], z])
    for e in sorted(h["elements"].values(), key=lambda x: x["id"]):
        if e["kind"] not in ("column", "beam") or not M.visible(h, e) or not e.get("profile") or (e.get("fab") or {}).get("assembly"):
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
    zmin = min((n[2] for n in nodes), default=0.0)
    model = {"nodes": nodes, "members": members, "supports": {}, "zmin": zmin, "parts": {}}
    for P in PARTS:
        got = P.build(h, S, model, node)
        if got:
            model["parts"][P.NAME] = got
    part_supports = dict(model["supports"])
    links, drops = {}, {}
    for pt in model["parts"].values():
        if isinstance(pt, dict):
            for s_, m_ in (pt.get("links") or {}).items():
                if int(s_) != int(m_):
                    links.setdefault(int(s_), int(m_))
            drops.update(pt.get("drops") or {})
    NP = np.asarray(nodes, float).reshape(-1, 3)
    split = []
    for mi, m in enumerate(members):
        A, B = nodes[m["a"]], nodes[m["b"]]
        L = np.linalg.norm(B - A)
        t = (B - A) / L
        D = NP - A
        s_all = D @ t
        near = np.nonzero((s_all > tol - 1e-6) & (s_all < L - tol + 1e-6))[0]
        inner = []
        for i in near:
            if i in (m["a"], m["b"]) or (links and i in (links.get(m["a"]), links.get(m["b"]))):
                continue
            s = float(np.dot(NP[i] - A, t))
            if tol < s < L - tol and np.linalg.norm(A + t * s - NP[i]) <= tol:
                inner.append((s, int(i)))
        chain = [m["a"]] + [i for _, i in sorted(inner)] + [m["b"]]
        pos = [0.0] + [s for s, _ in sorted(inner)] + [float(L)]
        dr = drops.get(mi)
        for k, (i0, i1) in enumerate(zip(chain, chain[1:])):
            seg = dict(m, a=i0, b=i1, id=m["id"] if len(chain) == 2 else "%s.%d" % (m["id"], k + 1))
            seg["first"], seg["last"] = k == 0, k == len(chain) - 2
            if links or dr is not None:
                for end, i, s in (("a", i0, pos[k]), ("b", i1, pos[k + 1])):
                    tgt = links.get(i, i)
                    if tgt == i and dr is None:
                        continue
                    at = A + t * s + (np.asarray(dr[0], float) + (np.asarray(dr[1], float) - np.asarray(dr[0], float)) * (s / L) if dr is not None else 0.0)
                    off = at - nodes[tgt]
                    seg[end] = tgt
                    if float(np.linalg.norm(off)) > 1e-9:
                        seg["o" + end] = [float(v) for v in off]
                if seg["a"] == seg["b"]:
                    continue
            split.append(seg)
    supports = part_supports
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
    model.update(members=split, supports=supports, links=links)
    return model


def part(name: str):
    for P in PARTS:
        if P.NAME == name:
            return P
    return None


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


def _skew(r) -> np.ndarray:
    return np.array([[0.0, -r[2], r[1]], [r[2], 0.0, -r[0]], [-r[1], r[0], 0.0]])


def _ecc(oa, ob) -> np.ndarray:
    E = np.eye(12)
    E[0:3, 3:6] = -_skew(oa)
    E[6:9, 9:12] = -_skew(ob)
    return E


def _tsub(el: dict, first: bool, last: bool) -> np.ndarray:
    if el.get("E") is None or (first and last):
        return el["T"]
    T = np.zeros((12, 12))
    for i in range(4):
        T[3 * i:3 * i + 3, 3 * i:3 * i + 3] = el["R"]
    E = np.eye(12)
    if first:
        E[0:3, 3:6] = el["E"][0:3, 3:6]
    if last:
        E[6:9, 9:12] = el["E"][6:9, 9:12]
    return T @ E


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
    owned = {s for pt in (model.get("parts") or {}).values() if isinstance(pt, dict) for s in (pt.get("slabs") or [])}
    for al in case.get("areas") or []:
        if al.get("roof") is not None:
            continue
        slabs = [e for e in h["elements"].values() if e["kind"] == "slab" and e["id"] not in owned and (not al.get("slab") or e["id"] == al["slab"])]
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
        ecc = None
        if "oa" in m or "ob" in m:
            oa, ob = np.asarray(m.get("oa") or [0.0] * 3, float), np.asarray(m.get("ob") or [0.0] * 3, float)
            A, B = A + oa, B + ob
            ecc = _ecc(oa, ob)
        L = float(np.linalg.norm(B - A))
        R3 = _axes(m, A, B)
        T = np.zeros((12, 12))
        for i in range(4):
            T[3 * i:3 * i + 3, 3 * i:3 * i + 3] = R3
        if ecc is not None:
            T = T @ ecc
        sec, mat = m["sec"], m["mat"]
        kl = _k_local(mat["E"], mat["G"], sec["A"], sec["Iy"], sec["Iz"], sec["J"], L)
        rel = _releases(S, m)
        kc, _ = _condense(kl, np.zeros(12), rel)
        kg = T.T @ kc @ T
        dofs = [6 * m["a"] + i for i in range(6)] + [6 * m["b"] + i for i in range(6)]
        d = np.asarray(dofs)
        nz = kg.ravel() != 0.0
        rows.append(np.repeat(d, 12)[nz])
        cols.append(np.tile(d, 12)[nz])
        vals.append(kg.ravel()[nz])
        elems.append({"L": L, "T": T, "R": R3, "kl": kl, "rel": rel, "dofs": dofs, "E": ecc})
    nframe = sum(len(r) for r in rows)
    for name, pt in (model.get("parts") or {}).items():
        r, c, v = part(name).stiffness(pt, model)
        rows.append(np.asarray(r, np.int64))
        cols.append(np.asarray(c, np.int64))
        vals.append(np.asarray(v, float))
    cat = lambda xs, t: np.concatenate(xs).astype(t) if xs else np.zeros(0, t)
    return {"n": n, "rows": cat(rows, np.int64), "cols": cat(cols, np.int64), "vals": cat(vals, float), "elems": elems, "nframe": nframe}


def _nodal(model: dict, case: dict, h: dict, S: dict, n: int) -> np.ndarray:
    F = np.zeros(6 * n)
    for nl in case.get("nodes") or []:
        i = int(nl["node"])
        if 0 <= i < n:
            F[6 * i:6 * i + 6] += np.asarray(list(nl.get("F") or [0] * 6) + [0] * 6, float)[:6]
    for name, pt in (model.get("parts") or {}).items():
        for dof, v in (part(name).loads(pt, model, case, h, S) or {}).items():
            if 0 <= int(dof) < 6 * n:
                F[int(dof)] += float(v)
    for s, m in (model.get("links") or {}).items():
        f = F[6 * s:6 * s + 6].copy()
        if np.any(f):
            F[6 * m:6 * m + 3] += f[:3]
            F[6 * m + 3:6 * m + 6] += f[3:] + np.cross(model["nodes"][s] - model["nodes"][m], f[:3])
            F[6 * s:6 * s + 6] = 0.0
    return F


def _tied(model: dict, U, reactions: dict) -> None:
    for name, pt in (model.get("parts") or {}).items():
        P = part(name)
        if hasattr(P, "reactions"):
            for i, r in (P.reactions(pt, model, U) or {}).items():
                reactions[int(i)] = (np.asarray(reactions.get(int(i), [0.0] * 6), float) + np.asarray(r, float)).tolist()
    W = U.reshape(-1, 6)
    for s, m in (model.get("links") or {}).items():
        W[s, 3:] = W[m, 3:]
        W[s, :3] = W[m, :3] + np.cross(W[m, 3:], model["nodes"][s] - model["nodes"][m])


def _fixed_mask(model: dict, n: int) -> np.ndarray:
    fixed = np.zeros(6 * n, bool)
    for i, kind in model["supports"].items():
        if 0 <= int(i) < n:
            for j, on in enumerate(SUPPORTS.get(kind, SUPPORTS["fixed"])):
                if on:
                    fixed[6 * int(i) + j] = True
    return fixed


def _recover_parts(model: dict, U, case: dict) -> dict:
    U = np.asarray(U, float).reshape(-1)
    return {name: part(name).recover(pt, model, U, case) for name, pt in (model.get("parts") or {}).items()}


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
    F += _nodal(model, case, h, S, n)
    fixed = _fixed_mask(model, n)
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
    if not np.all(np.isfinite(U)) or (len(U) and np.max(np.abs(U.reshape(-1, 6)[:, :3])) > 1e7):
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
    _tied(model, U, reactions)
    out = {"U": U.reshape(-1, 6).tolist(), "members": mem, "reactions": reactions, "load": float(-sum(F[2::6]))}
    if model.get("parts"):
        out["parts"] = _recover_parts(model, U, case)
    return out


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
    if res.get("sub"):
        s = len(res["sub"]) + 1
        l = L / s
        pts = np.vstack([u[:6], np.asarray(res["sub"], float).reshape(-1, 6), u[6:12]])
        j = np.minimum((xs / l).astype(int), s - 1)
        xl = xs - j * l
        q = xl / l
        P0, P1 = pts[j], pts[j + 1]
        g1, g2, g3, g4 = 1 - 3 * q ** 2 + 2 * q ** 3, l * (q - 2 * q ** 2 + q ** 3), 3 * q ** 2 - 2 * q ** 3, l * (q ** 3 - q ** 2)
        vy = g1 * P0[:, 1] + g2 * P0[:, 5] + g3 * P1[:, 1] + g4 * P1[:, 5] + wy * xl ** 2 * (l - xl) ** 2 / (24 * E * Iz)
        vz = g1 * P0[:, 2] - g2 * P0[:, 4] + g3 * P1[:, 2] - g4 * P1[:, 4] + wz * xl ** 2 * (l - xl) ** 2 / (24 * E * Iy)
        vx = P0[:, 0] + (P1[:, 0] - P0[:, 0]) * q
        My = My + N * (vz - u[2] - (u[8] - u[2]) * t)
        Mz = Mz + N * (vy - u[1] - (u[7] - u[1]) * t)
    return {"x": xs.tolist(), "N": N.tolist(), "Vy": Vy.tolist(), "Vz": Vz.tolist(), "T": T.tolist(), "My": My.tolist(), "Mz": Mz.tolist(), "local": [vx.tolist(), vy.tolist(), vz.tolist()]}


_GX, _GW = np.polynomial.legendre.leggauss(5)


def kg_local(l: float, sec: dict, f, w, x0: float = 0.0, coupling: bool = True) -> np.ndarray:
    f = np.asarray(f, float)
    wx, wy, wz = (float(v) for v in w)
    ipa = (sec["Iy"] + sec["Iz"]) / sec["A"]
    s = (_GX + 1.0) * l / 2.0
    x, t, c = x0 + s, s / l, _GW * l / 2.0
    N = -f[0] - wx * x
    if coupling:
        T = np.full(len(x), -f[3])
        Mz = -f[5] + f[1] * x + wy * x * x / 2.0
        My = -(f[4] + f[2] * x + wz * x * x / 2.0)
        Vy, Vz = -(f[1] + wy * x), -(f[2] + wz * x)
    z = np.zeros((len(x), 12))
    du, dv, dw, ddv, ddw, th, dth = (z.copy() for _ in range(7))
    du[:, 0], du[:, 6] = -1.0 / l, 1.0 / l
    d = ((6 * t * t - 6 * t) / l, 1 - 4 * t + 3 * t * t, (6 * t - 6 * t * t) / l, 3 * t * t - 2 * t)
    e = ((12 * t - 6) / l ** 2, (6 * t - 4) / l, (6 - 12 * t) / l ** 2, (6 * t - 2) / l)
    for col, sv, sw, j in ((1, 2, 1, 0), (5, 4, -1, 1), (7, 8, 1, 2), (11, 10, -1, 3)):
        dv[:, col], ddv[:, col] = d[j], e[j]
        dw[:, sv], ddw[:, sv] = sw * d[j], sw * e[j]
    th[:, 3], th[:, 9] = 1.0 - t, t
    dth[:, 3], dth[:, 9] = -1.0 / l, 1.0 / l
    q = lambda wgt, a, b: np.einsum("g,gi,gj->ij", c * wgt, a, b)
    kg = q(N, du, du) + q(N, dv, dv) + q(N, dw, dw) + ipa * q(N, dth, dth)
    if coupling:
        half = -q(My, dv, dth) - q(Mz, dw, dth) + q(Vy, dw, th) - q(Vz, dv, th) + q(T / 2.0, ddv, dw) - q(T / 2.0, ddw, dv)
        kg += half + half.T
    return kg


def _hinged(T, rel: list) -> np.ndarray:
    A = np.zeros((12, 12 + len(rel)))
    A[:, :12] = T
    for j, r in enumerate(rel):
        A[r, 12 + j] = 1.0
    return A


def _subdivide(model: dict, K: dict, s: int) -> tuple:
    n = K["n"]
    nx = 6 * (n + len(K["elems"]) * (s - 1))
    nxt = n
    subs = []
    for m, el in zip(model["members"], K["elems"]):
        chain = [m["a"]] + list(range(nxt, nxt + s - 1)) + [m["b"]]
        nxt += s - 1
        seq = []
        for j in range(s):
            rel = [q for q in el["rel"] if (q < 6 and j == 0) or (q >= 6 and j == s - 1)]
            A = _hinged(_tsub(el, j == 0, j == s - 1), rel)
            gd = np.asarray([6 * chain[j] + i for i in range(6)] + [6 * chain[j + 1] + i for i in range(6)] + list(range(nx, nx + len(rel))))
            nx += len(rel)
            seq.append((gd, A))
        subs.append(seq)
    return subs, nx


def _gather(items, size: int, K: dict = None):
    import scipy.sparse as sp

    rows, cols, vals = [], [], []
    for gd, A, k in items:
        ke = A.T @ k @ A
        rows.append(np.repeat(gd, len(gd)))
        cols.append(np.tile(gd, len(gd)))
        vals.append(ke.ravel())
    if K is not None and len(K["rows"]) > K["nframe"]:
        rows.append(K["rows"][K["nframe"]:])
        cols.append(K["cols"][K["nframe"]:])
        vals.append(K["vals"][K["nframe"]:])
    if not rows:
        return sp.csr_matrix((size, size))
    return sp.coo_matrix((np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))), shape=(size, size)).tocsr()


def _part_geometric(model: dict, U, size: int) -> tuple:
    import scipy.sparse as sp

    G = sp.csr_matrix((size, size))
    linear = []
    for name, pt in (model.get("parts") or {}).items():
        P = part(name)
        if not hasattr(P, "geometric"):
            linear.append(name)
            continue
        r, c, v = P.geometric(pt, model, np.asarray(U, float)[:6 * len(model["nodes"])])
        if len(v):
            G = G + sp.coo_matrix((np.asarray(v, float), (np.asarray(r, np.int64), np.asarray(c, np.int64))), shape=(size, size)).tocsr()
    return G, linear


def _factor(A):
    import scipy.sparse.linalg as sla

    lu = sla.splu(A.tocsc(), permc_spec="MMD_AT_PLUS_A", diag_pivot_thresh=0.0, options={"SymmetricMode": True})
    if not np.array_equal(lu.perm_r, lu.perm_c):
        return lu, None
    piv = lu.U.diagonal()
    return lu, int(np.sum(piv < -1e-12 * float(np.max(np.abs(piv)) or 1.0)))


def _combo_case(S: dict, cb: dict) -> dict:
    return {"id": cb["id"], "name": cb.get("name", cb["id"]), "kind": "combination", "factors": dict(cb["factors"]), "cases": [c for c in S["cases"] if c["id"] in cb["factors"]]}


def _factors(S: dict, rid: str) -> tuple:
    for c in S["cases"]:
        if c["id"] == rid:
            return {rid: 1.0}, c
    for cb in S["combos"]:
        if cb["id"] == rid:
            return dict(cb["factors"]), _combo_case(S, cb)
    return None, None


def _peaks(model: dict, K: dict, r: dict) -> tuple:
    U = np.asarray(r["U"], float).reshape(-1, 6)
    d = float(np.max(np.linalg.norm(U[:, :3], axis=1))) if len(U) else 0.0
    mm = 0.0
    for m, mr, el in zip(model["members"], r["members"], K["elems"]):
        dg = diagram(m, mr, el["L"])
        mm = max(mm, float(np.max(np.abs(dg["My"]))), float(np.max(np.abs(dg["Mz"]))))
    return d, mm


def _coupled(S: dict, model: dict, torsion: bool) -> list:
    held = (S.get("design") or {}).get("members") or {}
    return [bool(torsion) and float((held.get(m["parent"]) or {}).get("klt", 1.0)) != 0.0 for m in model["members"]]


def second_order(h: dict, S: dict, model: dict, K: dict, results: dict, torsion: bool = False, tol: float = 1e-6, itmax: int = 50, segments: int = 4) -> dict:
    import scipy.sparse as sp

    n = K["n"]
    s = max(1, min(int(segments), 16))
    cpl = _coupled(S, model, torsion)
    subs, nx = _subdivide(model, K, s)
    kls = []
    for m, el in zip(model["members"], K["elems"]):
        sec, mat = m["sec"], m["mat"]
        kls.append((el["L"] / s, el["kl"] if s == 1 else _k_local(mat["E"], mat["G"], sec["A"], sec["Iy"], sec["Iz"], sec["J"], el["L"] / s)))
    flat = [(k, gd, A) for k, seq in enumerate(subs) for gd, A in seq]
    Klin = _gather([(gd, A, kls[k][1]) for k, gd, A in flat], nx, K)
    fixed = np.r_[_fixed_mask(model, n), np.zeros(nx - 6 * n, bool)]
    diag = np.asarray(Klin.diagonal())
    free = ~fixed & (diag > 0)
    Kff = Klin[free][:, free] + sp.diags(diag[free] * 1e-10)
    pre = {}
    for c in S["cases"]:
        loads = _member_loads(h, S, model, c)
        W = np.array([el["R"] @ loads[k] for k, el in enumerate(K["elems"])]).reshape(-1, 3)
        pre[c["id"]] = (W, _nodal(model, c, h, S, n))
    out = {}
    linear_parts = []

    def forces(U, W, kgs=None):
        mem = []
        for i, (k, gd, A) in enumerate(flat):
            l, kl = kls[k]
            ul = A @ U[gd]
            f = kl @ ul - _fixed_end(W[k], l)
            if kgs is not None:
                d = kgs[i] @ ul
                f[[4, 5, 10, 11]] += d[[4, 5, 10, 11]]
                f[1] += (d[5] + d[11]) / l
                f[7] -= (d[5] + d[11]) / l
                f[2] -= (d[4] + d[10]) / l
                f[8] += (d[4] + d[10]) / l
            mem.append((ul, f))
        return mem

    def members(mem, W):
        rows = []
        for k, el in enumerate(K["elems"]):
            per = mem[k * s:(k + 1) * s]
            if s == 1:
                rows.append({"u": per[0][0].tolist(), "f": per[0][1].tolist(), "w": W[k].tolist()})
                continue
            L, wy, wz = el["L"], W[k][1], W[k][2]
            ul = np.r_[per[0][0][:6], per[-1][0][6:12]]
            f = np.r_[per[0][1][:6], per[-1][1][6:12]]
            f[1] = (f[11] + f[5] - wy * L * L / 2.0) / L
            f[7] = -f[1] - wy * L
            f[2] = (-f[10] - f[4] - wz * L * L / 2.0) / L
            f[8] = -f[2] - wz * L
            rows.append({"u": ul.tolist(), "f": f.tolist(), "w": W[k].tolist(), "sub": [p[0][:6].tolist() for p in per[1:]]})
        return rows

    for rid, r in list(results.items()):
        factors, case = _factors(S, rid)
        if r is None or factors is None:
            continue
        W = np.zeros((len(K["elems"]), 3))
        Fx = np.zeros(nx)
        for cid, fac in factors.items():
            if cid in pre:
                W = W + pre[cid][0] * fac
                Fx[:6 * n] += pre[cid][1] * fac
        for k, gd, A in flat:
            Fx[gd] += A.T @ _fixed_end(W[k], kls[k][0])
        U = np.zeros(nx)
        if free.any():
            U[free] = _factor(Kff)[0].solve(Fx[free])
        info = {"iterations": 0, "converged": False, "amplification": {"displacement": 1.0, "moment": 1.0}, "message": ""}
        G = sp.csr_matrix((nx, nx))
        kgs = None
        for it in range(1, itmax + 1):
            info["iterations"] = it
            mem = forces(U, W, kgs)
            kgs = [kg_local(kls[k][0], model["members"][k]["sec"], f, W[k], 0.0, cpl[k]) for (k, _, _), (_, f) in zip(flat, mem)]
            G = _gather([(gd, A, kg) for (_, gd, A), kg in zip(flat, kgs)], nx)
            Gp, linear_parts = _part_geometric(model, U, nx)
            G = G + Gp
            Un = np.zeros(nx)
            neg = 0
            if free.any():
                lu, neg = _factor(Kff + G[free][:, free])
                Un[free] = lu.solve(Fx[free])
            big = np.linalg.norm(Un) > 1e4 * max(np.linalg.norm(U), 1e-12)
            if (neg or 0) > 0 or not np.all(np.isfinite(Un)) or big or (neg is None and float(Un @ Fx) < 0):
                info["message"] = "Under %s the compression exceeds the elastic critical load: the structure is unstable and the second-order analysis does not converge. The results shown for it are first order." % rid
                break
            change = float(np.linalg.norm(Un - U) / max(np.linalg.norm(Un), 1e-30))
            U = Un
            if change < tol:
                info["converged"] = True
                break
        else:
            info["message"] = "The second-order analysis of %s did not settle within %d iterations; the results shown for it are first order." % (rid, itmax)
        if not info["converged"]:
            out[rid] = info
            continue
        mem = forces(U, W, kgs)
        R = (Klin + G) @ U - Fx
        reactions = {i: R[6 * i:6 * i + 6].tolist() for i in model["supports"]}
        U6 = U[:6 * n].copy()
        _tied(model, U6, reactions)
        res = {"U": U6.reshape(-1, 6).tolist(), "members": members(mem, W), "reactions": reactions, "load": float(-sum(Fx[:6 * (n + len(K["elems"]) * (s - 1))][2::6]))}
        if model.get("parts"):
            res["parts"] = _recover_parts(model, U[:6 * n], case)
        d1, m1 = _peaks(model, K, r)
        d2, m2 = _peaks(model, K, res)
        info["amplification"] = {"displacement": round(d2 / d1, 4) if d1 > 1e-9 else 1.0, "moment": round(m2 / m1, 4) if m1 > 1e-6 else 1.0}
        if linear_parts:
            info["linear_parts"] = linear_parts
        results[rid] = res
        out[rid] = info
    return out


def buckling(h: dict, S: dict, model: dict, K: dict, r: dict, modes: int = 4, segments: int = 4, label: str = "", torsion: bool = False) -> dict:
    import scipy.sparse as sp
    import scipy.sparse.linalg as sla

    n = K["n"]
    cpl = _coupled(S, model, torsion)
    s = max(1, min(int(segments), 16))
    modes = max(1, min(int(modes), 20))
    items_k, items_g, subs = [], [], []
    seqs, nx = _subdivide(model, K, s)
    for k, (m, el, seq) in enumerate(zip(model["members"], K["elems"], seqs)):
        l = el["L"] / s
        sec, mat = m["sec"], m["mat"]
        kl = _k_local(mat["E"], mat["G"], sec["A"], sec["Iy"], sec["Iz"], sec["J"], l)
        f, w = r["members"][k]["f"], r["members"][k]["w"]
        for j, (gd, A) in enumerate(seq):
            items_k.append((gd, A, kl))
            items_g.append((gd, A, kg_local(l, sec, f, w, j * l, cpl[k])))
        subs.append((seq, l))
    Klin = _gather(items_k, nx, K)
    G = _gather(items_g, nx)
    Gp, linear = _part_geometric(model, np.asarray(r["U"], float).reshape(-1), nx)
    G = G + Gp
    fixed = np.r_[_fixed_mask(model, n), np.zeros(nx - 6 * n, bool)]
    diag = np.asarray(Klin.diagonal())
    free = np.nonzero(~fixed & (diag > 0))[0]
    if not len(free) or not G.nnz or float(abs(G).max()) == 0.0:
        raise StructureError("No member carries axial force under %s, so there is no buckling load to find." % label)
    Kf = (Klin[free][:, free] + sp.diags(diag[free] * 1e-10)).tocsc()
    Gf = (-G[free][:, free]).tocsc()
    nf = len(free)
    if nf < 3:
        raise StructureError("The model is too small for a buckling analysis.")
    inv = lambda A: sla.LinearOperator(A.shape, matvec=sla.splu(A.tocsc(), permc_spec="MMD_AT_PLUS_A", diag_pivot_thresh=0.001, options={"SymmetricMode": True}).solve, dtype=float)
    try:
        mu = sla.eigsh(Gf, k=1, M=Kf, Minv=inv(Kf), which="LA", tol=1e-3, return_eigenvectors=False)
    except sla.ArpackNoConvergence:
        raise StructureError("The buckling analysis did not converge for %s." % label)
    if float(np.max(mu)) <= 0:
        raise StructureError("Under %s no load factor makes the structure buckle: the axial forces are tension or too small." % label)
    sigma = 0.5 / float(np.max(mu))
    vals = vecs = None
    want = min(modes + 4, nf - 1)
    shifted = inv(Kf - sigma * Gf)
    for _ in range(3):
        try:
            vals, vecs = sla.eigsh(Kf, k=want, M=Gf, sigma=sigma, which="LM", mode="buckling", OPinv=shifted)
        except (sla.ArpackNoConvergence, RuntimeError) as err:
            raise StructureError("The buckling analysis did not converge for %s: %s" % (label, err))
        if int(np.sum(vals > 0)) >= modes or want >= nf - 1:
            break
        want = min(2 * want, nf - 1)
    order = [i for i in np.argsort(vals) if vals[i] > 0][:modes]
    if not order:
        raise StructureError("Under %s no load factor makes the structure buckle." % label)
    shapes, kinds, pshapes = [], [], []
    pn = sorted({int(v) for pt in (model.get("parts") or {}).values() if isinstance(pt, dict) for v in np.asarray(pt.get("vnode", []), int).tolist()})
    for i in order:
        phi = np.zeros(nx)
        phi[free] = vecs[:, i]
        per = []
        for (seq, l), el in zip(subs, K["elems"]):
            pts = []
            for t in np.linspace(0.0, 1.0, 11):
                x = t * el["L"]
                j = min(int(x / l), len(seq) - 1)
                xi = (x - j * l) / l
                gd, A = seq[j]
                u = A @ phi[gd]
                h1, h2, h3, h4 = 1 - 3 * xi ** 2 + 2 * xi ** 3, l * (xi - 2 * xi ** 2 + xi ** 3), 3 * xi ** 2 - 2 * xi ** 3, l * (xi ** 3 - xi ** 2)
                loc = np.array([u[0] + (u[6] - u[0]) * xi, h1 * u[1] + h2 * u[5] + h3 * u[7] + h4 * u[11], h1 * u[2] - h2 * u[4] + h3 * u[8] - h4 * u[10]])
                pts.append(el["R"].T @ loc)
            per.append(np.asarray(pts))
        top = max((float(np.max(np.linalg.norm(p, axis=1))) for p in per), default=0.0) or float(np.max(np.abs(phi[:6 * n]))) or 1.0
        ends = max((float(max(np.linalg.norm(p[0]), np.linalg.norm(p[-1]))) for p in per), default=top)
        kind = "global" if ends >= 0.5 * top else "member"
        if pn:
            Ut = phi[:6 * n].reshape(-1, 6)[pn, :3]
            pm = float(np.max(np.linalg.norm(Ut, axis=1)))
            if not per or pm > top:
                kind = "panel" if per and max(top, ends) < 0.5 * pm else kind
                top = pm if not per else max(top, pm)
            pshapes.append(np.round(Ut / top, 4).tolist())
        kinds.append(kind)
        shapes.append([np.round(p / top, 4).tolist() for p in per])
    out = {"case": label, "factors": [round(float(vals[i]), 4) for i in order], "kinds": kinds, "modes": len(order), "segments": s, "torsion": bool(torsion),
           "global_factor": next((round(float(vals[i]), 4) for i, kd in zip(order, kinds) if kd == "global"), None), "shapes": shapes}
    if pn:
        out["part_nodes"], out["part_shapes"] = pn, pshapes
    if linear:
        out["linear_parts"] = linear
    return out


def _default_case(S: dict, results: dict) -> str:
    best, rid = -1.0, ""
    for c in list(S["combos"]) + list(S["cases"]):
        r = results.get(c["id"])
        if r is not None and abs(r["load"]) > best:
            best, rid = abs(r["load"]), c["id"]
    return rid


def _part_summary(r: dict) -> dict:
    return {name: {"elements": rec.get("elements"), "max": rec.get("max")} for name, rec in (r.get("parts") or {}).items() if isinstance(rec, dict)}


def solve(h: dict, S: dict, analysis: str = "first", modes: int = 4, case: str = "", segments: int = 4, torsion: bool = False) -> dict:
    if analysis not in ANALYSES:
        raise StructureError("The analysis is first, second or buckling.")
    model = build(h, S)
    if not model["members"] and not model.get("parts"):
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
        if results[cb["id"]] is not None and model.get("parts"):
            results[cb["id"]]["parts"] = _recover_parts(model, results[cb["id"]]["U"], _combo_case(S, cb))
    second, buck = {}, None
    if analysis == "second":
        second = second_order(h, S, model, K, results, torsion, segments=segments)
    elif analysis == "buckling":
        rid = case or _default_case(S, results)
        if results.get(rid) is None:
            raise StructureError("There is no load case or combination %s to take the axial forces from." % (rid or "with loads"))
        buck = buckling(h, S, model, K, results[rid], modes, segments, rid, torsion)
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
        if r.get("parts"):
            summary[rid]["parts"] = _part_summary(r)
    raw = {}
    for rid, r in results.items():
        if r:
            raw[rid] = {"U": r["U"], "members": r["members"]}
            if r.get("parts"):
                raw[rid]["parts"] = r["parts"]
    S["results"] = {"nodes": [n.tolist() for n in model["nodes"]], "members": [dict({"id": m["id"], "parent": m["parent"], "a": m["a"], "b": m["b"], "kind": m["kind"]}, **{k: m[k] for k in ("oa", "ob") if k in m}) for m in model["members"]],
                    "supports": {str(k): v for k, v in model["supports"].items()}, "summary": summary, "raw": raw, "shapes": shapes, "analysis": analysis}
    out = {"nodes": len(model["nodes"]), "members": len(model["members"]), "supports": len(model["supports"]), "results": {k: {kk: vv for kk, vv in v.items() if kk != "members"} for k, v in summary.items()},
           "analysis": analysis}
    if analysis == "second":
        S["results"]["second"] = second
        bad = [v["message"] for v in second.values() if not v["converged"]]
        out["second"] = {"iterations": max((v["iterations"] for v in second.values()), default=0), "converged": not bad,
                         "amplification": {k: max((v["amplification"][k] for v in second.values() if v["converged"]), default=1.0) for k in ("displacement", "moment")},
                         "message": " ".join(bad), "cases": second, "segments": max(1, min(int(segments), 16))}
    if buck is not None:
        S["results"]["buckling"] = buck
        out["buckling"] = {k: v for k, v in buck.items() if k != "shapes"}
    return out


def buckling_summary(S: dict) -> dict:
    b = (S.get("results") or {}).get("buckling")
    return {k: v for k, v in b.items() if k != "shapes"} if b else None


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
    if len(shp) != len(res["members"]) or not shp:
        return empty
    umax = max((float(np.max(np.linalg.norm(s, axis=1))) for s in shp), default=0.0)
    k = scale or (0.03 * span / umax if umax > 1e-9 else 1.0)
    return _tubes(N, res["members"], shp, [(rows.get(m["id"]) or {}).get("ratio") or 0.0 for m in res["members"]], k, span)


def buckling_mesh(S: dict, rid: str, mode: int, scale: float = 0.0) -> dict:
    res = S.get("results") or {}
    b = res.get("buckling")
    if not b or (rid and rid != b["case"]):
        raise KeyError("No buckling analysis for %s; solve with the buckling analysis first." % (rid or "this model"))
    if not 1 <= mode <= len(b["shapes"]):
        raise KeyError("Mode %d is not among the %d buckling modes found." % (mode, len(b["shapes"])))
    N = np.asarray(res["nodes"], float)
    shp = [np.asarray(s, float) for s in b["shapes"][mode - 1]]
    surf = None
    if b.get("part_shapes"):
        for name, rec in ((res.get("raw") or {}).get(b["case"], {}).get("parts") or {}).items():
            if isinstance(rec, dict) and rec.get("indices") and rec.get("vnode"):
                surf = (name, rec)
                break
    if (not shp or len(shp) != len(res["members"])) and surf is None:
        raise KeyError("The buckling mode has no frame members to draw.")
    span = float(np.max(np.ptp(N, axis=0))) if len(N) else 1.0
    k = scale or 0.06 * span
    out = None
    if shp and len(shp) == len(res["members"]):
        out = _tubes(N, res["members"], shp, [float(np.max(np.linalg.norm(s, axis=1))) for s in shp], k, span)
    if surf is not None:
        name, rec = surf
        D = np.zeros((len(N), 3))
        D[np.asarray(b["part_nodes"], int)] = np.asarray(b["part_shapes"][mode - 1], float)
        d = D[np.asarray(rec["vnode"], int)]
        c = min(1.0, float(np.max(np.linalg.norm(d, axis=1))) if len(d) else 0.0)
        part_mesh = {"verts": np.asarray(rec["positions"], float).reshape(-1, 3) + k * d, "tris": np.asarray(rec["indices"], np.uint32).reshape(-1, 3), "tstart": np.zeros(1, np.int64),
                     "colours": np.asarray([(0.2 + 0.8 * c, 0.75 * (1 - c) + 0.15, 0.3 * (1 - c), 1.0)], np.float32), "ids": np.asarray([len(res["members"]) + 1], np.int64),
                     "guids": np.asarray(["A-" + name]), "classes": np.asarray(["IfcStructuralSurfaceMember"])}
        if out is None:
            return part_mesh
        nt = len(out["tris"])
        out = {"verts": np.concatenate([out["verts"], part_mesh["verts"]]), "tris": np.concatenate([out["tris"], part_mesh["tris"] + np.uint32(len(out["verts"]))]),
               "tstart": np.concatenate([out["tstart"], part_mesh["tstart"] + nt]), "colours": np.concatenate([out["colours"], part_mesh["colours"]]),
               "ids": np.concatenate([out["ids"], part_mesh["ids"]]), "guids": np.concatenate([out["guids"], part_mesh["guids"]]), "classes": np.concatenate([out["classes"], part_mesh["classes"]])}
    return out


def _tubes(N, members: list, shp: list, level: list, k: float, span: float) -> dict:
    verts, tris, t0, cols, ids, guids, classes = [], [], [], [], [], [], []
    nv = nt = 0
    for i, m in enumerate(members):
        A, B = N[m["a"]], N[m["b"]]
        if "oa" in m or "ob" in m:
            A, B = A + np.asarray(m.get("oa") or [0.0] * 3), B + np.asarray(m.get("ob") or [0.0] * 3)
        x = (B - A) / (np.linalg.norm(B - A) or 1.0)
        y = np.cross([0, 0, 1.0], x) if abs(x[2]) < 0.999 else np.array([1.0, 0, 0])
        y /= np.linalg.norm(y)
        z = np.cross(x, y)
        t = np.linspace(0, 1, len(shp[i]))
        pts = [A + (B - A) * tt + k * shp[i][j] for j, tt in enumerate(t)]
        c = min(1.0, level[i])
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
