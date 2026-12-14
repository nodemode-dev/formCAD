import math

import numpy as np

from OCP.BRep import BRep_Tool
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.BRepTools import BRepTools
from OCP.GeomLProp import GeomLProp_SLProps
from OCP.TopAbs import TopAbs_FACE
from OCP.TopLoc import TopLoc_Location

import kernel_store as store
from kernel_match import basis_matrix, clamped_uniform, surface_from_arrays
from kernel_surf import TopoDS, finish, kind_edges, tolerances

MAX_POLES = 200
MAX_TRIANGLES = 60000


def _faces(p):
    shape = store.shape_of(p["id"])
    faces = [TopoDS.Face_s(f) for f in kind_edges(shape, TopAbs_FACE)]
    if p.get("index") is not None:
        i = int(p["index"])
        if not 0 <= i < len(faces):
            raise RuntimeError("The face index is outside the shape.")
        return shape, [faces[i]]
    return shape, faces


def _grid(surf, u0, u1, v0, v1, nu, nv):
    us = np.linspace(u0, u1, nu)
    vs = np.linspace(v0, v1, nv)
    G = np.zeros((nu, nv, 3))
    for i, u in enumerate(us):
        for j, v in enumerate(vs):
            q = surf.Value(float(u), float(v))
            G[i, j] = (q.X(), q.Y(), q.Z())
    return G


def rebuild(p):
    tol, ang = tolerances(p)
    shape, faces = _faces(p)
    if len(faces) != 1:
        raise RuntimeError("Rebuild one face at a time; name its index.")
    face = faces[0]
    surf = BRep_Tool.Surface_s(face)
    u0, u1, v0, v1 = BRepTools.UVBounds_s(face)
    pu, pv = int(p.get("degree_u", 3)), int(p.get("degree_v", 3))
    nu, nv = int(p.get("poles_u", 8)), int(p.get("poles_v", 8))
    if not (1 <= pu <= 9 and 1 <= pv <= 9 and pu < nu <= MAX_POLES and pv < nv <= MAX_POLES):
        raise RuntimeError("Degrees are 1 to 9 and each direction needs more poles than its degree, up to %d." % MAX_POLES)
    su, sv = max(4 * nu, 24), max(4 * nv, 24)
    S = _grid(surf, u0, u1, v0, v1, su, sv)
    U = clamped_uniform(nu, pu, nu - pu)
    V = clamped_uniform(nv, pv, nv - pv)
    s = np.linspace(0.0, 1.0, su)
    t = np.linspace(0.0, 1.0, sv)
    Bu = basis_matrix(U, pu, s)
    Bv = basis_matrix(V, pv, t)
    Pu = np.linalg.pinv(Bu)
    Pv = np.linalg.pinv(Bv)
    P = np.einsum("ia,abk,jb->ijk", Pu, S, Pv)
    new = surface_from_arrays(P, U, V, pu, pv)
    cu, cv = 2 * su + 1, 2 * sv + 1
    S2 = _grid(surf, u0, u1, v0, v1, cu, cv)
    R = np.einsum("ia,abk,jb->ijk", basis_matrix(U, pu, np.linspace(0, 1, cu)), P, basis_matrix(V, pv, np.linspace(0, 1, cv)))
    dev = np.linalg.norm(S2 - R, axis=2)
    trimmed = _trimmed(face, surf, u0, u1, v0, v1, tol)
    mk = BRepBuilderAPI_MakeFace(new, tol)
    if not mk.IsDone():
        raise RuntimeError("The rebuilt surface could not be made into a face.")
    rep = {"degree": [pu, pv], "poles": [nu, nv], "old_poles": _old_poles(surf), "max_deviation": float(dev.max()), "mean_deviation": float(dev.mean()), "trimmed": trimmed}
    return finish("rebuild", mk.Face(), tol, ang, rep)


def _old_poles(surf):
    try:
        return [int(surf.NbUPoles()), int(surf.NbVPoles())]
    except AttributeError:
        return None


def _trimmed(face, surf, u0, u1, v0, v1, tol):
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps

    g = GProp_GProps()
    BRepGProp.SurfaceProperties_s(face, g)
    full = BRepBuilderAPI_MakeFace(surf, u0, u1, v0, v1, tol).Face()
    g2 = GProp_GProps()
    BRepGProp.SurfaceProperties_s(full, g2)
    return abs(g.Mass() - g2.Mass()) > 1e-6 * max(g2.Mass(), 1e-9)


def _mesh(faces, deflection, angular):
    verts, tris = [], []
    key: dict = {}
    for fi, face in enumerate(faces):
        BRepMesh_IncrementalMesh(face, float(deflection), False, float(angular), True)
        loc = TopLoc_Location()
        tri = BRep_Tool.Triangulation_s(face, loc)
        if tri is None:
            continue
        trsf = loc.Transformation()
        local = []
        for i in range(1, tri.NbNodes() + 1):
            q = tri.Node(i).Transformed(trsf)
            k = (round(q.X(), 6), round(q.Y(), 6), round(q.Z(), 6))
            other = [v for f, v in key.get(k, []) if f != fi]
            if other:
                local.append(other[0])
                continue
            key.setdefault(k, []).append((fi, len(verts)))
            local.append(len(verts))
            verts.append((q.X(), q.Y(), q.Z()))
        rev = face.Orientation() == 1
        for i in range(1, tri.NbTriangles() + 1):
            a, b, c = tri.Triangle(i).Get()
            t = [local[a - 1], local[b - 1], local[c - 1]]
            if rev:
                t = [t[0], t[2], t[1]]
            if len(set(t)) == 3:
                tris.append(t)
    if len(tris) > MAX_TRIANGLES:
        raise RuntimeError("The surface meshes to more than %d triangles; use a coarser deflection." % MAX_TRIANGLES)
    return np.asarray(verts, float), np.asarray(tris, int)


def _gauss(faces, n=9):
    worst = 0.0
    for face in faces:
        surf = BRep_Tool.Surface_s(face)
        u0, u1, v0, v1 = BRepTools.UVBounds_s(face)
        for u in np.linspace(u0, u1, n):
            for v in np.linspace(v0, v1, n):
                pr = GeomLProp_SLProps(surf, float(u), float(v), 2, 1e-9)
                if pr.IsCurvatureDefined():
                    worst = max(worst, abs(pr.GaussianCurvature()))
    return worst


def _connected(T) -> bool:
    parent = {}

    def find(a):
        while parent.setdefault(a, a) != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a
    for t in T:
        for k in (1, 2):
            ra, rb = find(t[0]), find(t[k])
            if ra != rb:
                parent[ra] = rb
    return len({find(v) for t in T for v in t}) == 1


def _lscm(V, T):
    from scipy.sparse import coo_matrix
    from scipy.sparse.linalg import lsqr

    n = len(V)
    rows, cols, vals = [], [], []
    r = 0
    for t in T:
        P = V[t]
        e1 = P[1] - P[0]
        e2 = P[2] - P[0]
        x1 = float(np.linalg.norm(e1))
        if x1 < 1e-12:
            continue
        ex = e1 / x1
        nz = np.cross(e1, e2)
        if np.linalg.norm(nz) < 1e-14:
            continue
        ey = np.cross(nz / np.linalg.norm(nz), ex)
        q = [(0.0, 0.0), (x1, 0.0), (float(e2 @ ex), float(e2 @ ey))]
        area = abs(q[1][0] * q[2][1]) / 2.0
        w = 1.0 / math.sqrt(2.0 * area) if area > 0 else 0.0
        W = [(q[2][0] - q[1][0], q[2][1] - q[1][1]), (q[0][0] - q[2][0], q[0][1] - q[2][1]), (q[1][0] - q[0][0], q[1][1] - q[0][1])]
        for j in range(3):
            wr, wi = W[j][0] * w, W[j][1] * w
            vi = t[j]
            rows += [r, r, r + 1, r + 1]
            cols += [vi, n + vi, vi, n + vi]
            vals += [wr, -wi, wi, wr]
        r += 2
    A = coo_matrix((vals, (rows, cols)), shape=(r, 2 * n)).tocsc()
    d = np.linalg.norm(V[:, None, :] - V[None, :min(n, 400), :], axis=2) if n <= 400 else None
    if d is not None:
        i0, j0 = np.unravel_index(np.argmax(d), d.shape)
    else:
        i0 = int(np.argmin(V[:, 0]))
        j0 = int(np.argmax(np.linalg.norm(V - V[i0], axis=1)))
    L = float(np.linalg.norm(V[j0] - V[i0]))
    pins = {i0: (0.0, 0.0), j0: (L, 0.0)}
    keep = [c for c in range(2 * n) if (c % n) not in pins]
    b = np.zeros(r)
    for v, (x, y) in pins.items():
        b -= A[:, v].toarray().ravel() * x + A[:, n + v].toarray().ravel() * y
    sol = lsqr(A[:, keep], b, atol=1e-12, btol=1e-12, iter_lim=20000)[0]
    full = np.zeros(2 * n)
    full[keep] = sol
    for v, (x, y) in pins.items():
        full[v], full[n + v] = x, y
    return np.stack([full[:n], full[n:]], axis=1)


def _arap(V, T, X, iterations=20):
    from scipy.sparse import coo_matrix
    from scipy.sparse.linalg import splu

    n = len(V)
    loc, cots = [], []
    for t in T:
        P = V[t]
        e1, e2 = P[1] - P[0], P[2] - P[0]
        x1 = float(np.linalg.norm(e1))
        nz = np.cross(e1, e2)
        if x1 < 1e-12 or np.linalg.norm(nz) < 1e-14:
            loc.append(None)
            cots.append((0.0, 0.0, 0.0))
            continue
        ex = e1 / x1
        ey = np.cross(nz / np.linalg.norm(nz), ex)
        q = np.array([[0.0, 0.0], [x1, 0.0], [float(e2 @ ex), float(e2 @ ey)]])
        loc.append(q)
        c = []
        for k in range(3):
            a, b = q[(k + 1) % 3] - q[k], q[(k + 2) % 3] - q[k]
            cr = abs(a[0] * b[1] - a[1] * b[0])
            c.append(float(a @ b) / cr if cr > 1e-14 else 0.0)
        cots.append(tuple(max(v, 1e-6) for v in c))
    rows, cols, vals = [], [], []
    for t, c in zip(T, cots):
        for k in range(3):
            i, j = t[(k + 1) % 3], t[(k + 2) % 3]
            w = c[k] / 2.0
            rows += [i, j, i, j]
            cols += [i, j, j, i]
            vals += [w, w, -w, -w]
    rows.append(0)
    cols.append(0)
    vals.append(1e6)
    Lap = coo_matrix((vals, (rows, cols)), shape=(n, n)).tocsc()
    solve = splu(Lap)
    U = X.copy()
    for _ in range(iterations):
        B = np.zeros((n, 2))
        for t, q, c in zip(T, loc, cots):
            if q is None:
                continue
            S = np.zeros((2, 2))
            for k in range(3):
                a, b = (k + 1) % 3, (k + 2) % 3
                S += c[k] * np.outer(U[t[a]] - U[t[b]], q[a] - q[b])
            u_, _, vt = np.linalg.svd(S)
            R = u_ @ vt
            if np.linalg.det(R) < 0:
                u_[:, 1] = -u_[:, 1]
                R = u_ @ vt
            for k in range(3):
                a, b = (k + 1) % 3, (k + 2) % 3
                d = c[k] / 2.0 * (R @ (q[a] - q[b]))
                B[t[a]] += d
                B[t[b]] -= d
        B[0] += 1e6 * U[0]
        U = np.stack([solve.solve(B[:, 0]), solve.solve(B[:, 1])], axis=1)
    return U


def _boundary(T, X):
    count: dict = {}
    for t in T:
        for k in range(3):
            a, b = t[k], t[(k + 1) % 3]
            key = (min(a, b), max(a, b))
            count[key] = count.get(key, 0) + 1
            count.setdefault(("dir", key), (a, b))
    nxt = {}
    for key, c in count.items():
        if key[0] == "dir" or c != 1:
            continue
        a, b = count[("dir", key)]
        nxt[a] = b
    loops = []
    seen = set()
    for s in list(nxt):
        if s in seen:
            continue
        loop = [s]
        seen.add(s)
        cur = nxt[s]
        while cur != s and cur in nxt and cur not in seen and len(loop) < len(nxt) + 1:
            loop.append(cur)
            seen.add(cur)
            cur = nxt[cur]
        if len(loop) >= 3:
            loops.append([[float(X[i, 0]), float(X[i, 1])] for i in loop + [loop[0]]])
    loops.sort(key=lambda lp: -abs(_area2(lp)))
    return loops


def _area2(lp):
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(lp, lp[1:])) / 2.0


def unroll(p):
    tol, ang = tolerances(p)
    shape, faces = _faces(p)
    if not faces:
        raise RuntimeError("The shape has no faces to unroll.")
    defl = float(p.get("deflection", 0.0)) or max(tol * 50.0, 0.05)
    V, T = _mesh(faces, defl, 0.2)
    if len(T) == 0:
        raise RuntimeError("The surface did not mesh.")
    k = _gauss(faces)
    method = str(p.get("method", "auto"))
    if method not in ("auto", "unroll", "flatten"):
        raise RuntimeError("The method is auto, unroll or flatten.")
    developable = k < float(p.get("gauss_tol", 1e-6))
    use = ("unroll" if developable else "flatten") if method == "auto" else method
    if use == "unroll" and not developable:
        raise RuntimeError("The surface is not developable (Gaussian curvature up to %.3g); flatten it instead." % k)
    if not _connected(T):
        raise RuntimeError("The surface is not one connected piece; unroll its faces one at a time.")
    X = _lscm(V, T)
    if not developable:
        a3_ = sum(float(np.linalg.norm(np.cross(V[t[1]] - V[t[0]], V[t[2]] - V[t[0]]))) / 2.0 for t in T)
        a2_ = sum(abs((X[t[1], 0] - X[t[0], 0]) * (X[t[2], 1] - X[t[0], 1]) - (X[t[1], 1] - X[t[0], 1]) * (X[t[2], 0] - X[t[0], 0])) / 2.0 for t in T)
        X = _arap(V, T, X * math.sqrt(a3_ / a2_) if a2_ > 0 else X)
    e3, e2 = [], []
    for t in T:
        for kk in range(3):
            a, b = t[kk], t[(kk + 1) % 3]
            e3.append(float(np.linalg.norm(V[a] - V[b])))
            e2.append(float(np.linalg.norm(X[a] - X[b])))
    e3, e2 = np.asarray(e3), np.asarray(e2)
    strain = np.abs(e2 - e3) / np.maximum(e3, 1e-12)
    a3 = sum(float(np.linalg.norm(np.cross(V[t[1]] - V[t[0]], V[t[2]] - V[t[0]]))) / 2.0 for t in T)
    a2 = sum(abs((X[t[1], 0] - X[t[0], 0]) * (X[t[2], 1] - X[t[0], 1]) - (X[t[1], 1] - X[t[0], 1]) * (X[t[2], 0] - X[t[0], 0])) / 2.0 for t in T)
    if a2 > 0:
        X = X * math.sqrt(a3 / a2)
        e2 = e2 * math.sqrt(a3 / a2)
        strain = np.abs(e2 - e3) / np.maximum(e3, 1e-12)
        a2 = a3
    c = X.mean(axis=0)
    _, vecs = np.linalg.eigh(np.cov((X - c).T))
    rot = vecs[:, ::-1].copy()
    if np.linalg.det(rot) < 0:
        rot[:, 1] = -rot[:, 1]
    X = (X - c) @ rot
    X = X - X.min(axis=0)
    return {"method": use, "developable": bool(developable), "max_gauss_curvature": float(k), "loops": _boundary(T, X), "triangles": int(len(T)),
            "area_3d": float(a3), "area_2d": float(a2), "max_strain": float(strain.max()), "mean_strain": float(strain.mean()), "deflection": defl}


METHODS = {"surf_rebuild": rebuild, "surf_unroll": unroll}
