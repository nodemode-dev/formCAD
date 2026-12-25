import heapq
import math
import time

import numpy as np
import scipy.sparse as sp
import scipy.sparse.linalg as spl

from .batch import System

PIVOT_SHARE = 0.1
DOUBT_AT = 6
GROWTH = 120
SHRINK_TIME = 1.0
RANK_TOL = 1e-7
FWD_STEP = 1e-7
CTR_STEP = 1e-6
SPARSE_ROWS = 48


class Cons:
    __slots__ = ("id", "kind", "group", "refs", "value", "name", "rows", "vars", "fn", "ctx", "ents", "tpl")

    def __init__(self, cid, kind, group, refs, value, name, rows, vars_, fn, ctx, ents, tpl=None):
        self.tpl = tpl
        self.id = cid
        self.kind = kind
        self.group = group
        self.refs = refs
        self.value = value
        self.name = name
        self.rows = rows
        self.vars = vars_
        self.fn = fn
        self.ctx = ctx
        self.ents = ents


def local_jacobian(c, x, central):
    f0 = c.fn(x)
    idx = c.vars
    J = np.empty((f0.size, len(idx)))
    h0 = CTR_STEP if central else FWD_STEP
    for k, i in enumerate(idx):
        xi = x[i]
        h = h0 * max(1.0, abs(xi))
        x[i] = xi + h
        fp = c.fn(x)
        if central:
            x[i] = xi - h
            fm = c.fn(x)
            J[:, k] = (fp - fm) / (2.0 * h)
        else:
            J[:, k] = (fp - f0) / h
        x[i] = xi
    return f0, J


def assemble_sparse(cons, x, cmap, n, central=False):
    s = System(cons, cmap, n)
    v = x[np.fromiter(cmap, dtype=np.int64, count=n)]
    return s.residual(v, x), s.jacobian(v, x, local_jacobian, central)


def echelon(J, tol=RANK_TOL, width=0):
    J = J.tocsr()
    m, n = J.shape
    ip, ix, dv = J.indptr, J.indices, J.data
    crowd = np.bincount(ix, minlength=n).tolist()
    ip, ix, dv = ip.tolist(), ix.tolist(), dv.tolist()
    piv = {}
    rank_of = {}
    rows = []
    dependent = []
    for r in range(m):
        a, b = ip[r], ip[r + 1]
        row = {c: v for c, v in zip(ix[a:b], dv[a:b]) if v != 0.0}
        nr = math.sqrt(sum(v * v for v in row.values()))
        if nr <= 1e-12:
            dependent.append(r)
            continue
        for c in row:
            row[c] /= nr
        heap = [rank_of[c] for c in row if c in rank_of]
        heapq.heapify(heap)
        while heap:
            k = heapq.heappop(heap)
            pc, prow = rows[k]
            v = row.pop(pc, 0.0)
            if v == 0.0:
                continue
            for cc, pv in prow.items():
                if cc == pc:
                    continue
                old = row.get(cc)
                if old is None:
                    row[cc] = -v * pv
                    q = rank_of.get(cc)
                    if q is not None:
                        heapq.heappush(heap, q)
                else:
                    row[cc] = old - v * pv
        best, bc = 0.0, -1
        for c, v in row.items():
            if abs(v) > best:
                best, bc = abs(v), c
        if best <= tol:
            dependent.append(r)
            continue
        light = crowd[bc]
        for c, v in row.items():
            if crowd[c] < light and abs(v) >= PIVOT_SHARE * best:
                light, bc = crowd[c], c
        inv = 1.0 / row[bc]
        prow ={c: v * inv for c, v in row.items() if abs(v) > 1e-15 * best}
        prow[bc] = 1.0
        rank_of[bc] = len(rows)
        piv[bc] = prow
        rows.append((bc, prow))
    free = [c for c in range(n) if c not in piv]
    if not width:
        return len(rows), None, dependent, len(free)
    few = min(len(free), width)
    Z = np.zeros((n, few))
    if free:
        Z[free] = np.eye(few) if few == len(free) else np.random.default_rng(11).normal(size=(len(free), few))
        for pc, prow in reversed(rows):
            cc = [c for c in prow if c != pc]
            if cc:
                Z[pc] = -(np.array([prow[c] for c in cc]) @ Z[cc])
    return len(rows), Z, dependent, len(free)


def combinations(J, dependent):
    J = J.tocsr()
    nr = np.sqrt(np.asarray(J.multiply(J).sum(axis=1)).ravel())
    live = nr > 1e-12
    Jn = (sp.diags(np.where(live, 1.0 / np.where(live, nr, 1.0), 0.0)) @ J).tocsr()
    dep = set(dependent)
    kept = np.array([i for i in range(J.shape[0]) if i not in dep], dtype=np.int64)
    todo = [r for r in sorted(dependent) if live[r]]
    out = {r: (np.zeros(0, dtype=np.int64), np.zeros(0)) for r in dependent}
    if not len(kept) or not todo:
        return out, nr
    B = Jn[kept]
    try:
        lu = spl.splu((B @ B.T).tocsc())
        exact = lu.solve
    except RuntimeError:
        exact = None
    for r in todo:
        want = Jn[r].toarray().ravel()
        if exact is None:
            coef = spl.lsqr(B.T, want, atol=1e-14, btol=1e-14, iter_lim=20 * len(kept))[0]
        else:
            coef = exact(B @ want)
            for _ in range(2):
                coef = coef + exact(B @ (want - B.T @ coef))
        used = np.nonzero(np.abs(coef) > 1e-6)[0]
        out[r] = (kept[used], coef[used])
    return out, nr


def dependent_sparse(J, dependent, owners):
    combos, _nr = combinations(J, dependent)
    out = {}
    for r in sorted(dependent):
        out.setdefault(owners[r], []).append(sorted({owners[i] for i in combos[r][0]}))
    return out


def ranks(stack):
    s = np.linalg.svd(stack, compute_uv=False)
    top = s[:, 0]
    return np.where(top > 1e-9, np.sum(s > RANK_TOL * top[:, None], axis=1), 0)


def cores(cons, x0, weights, limit=6):
    if not cons:
        return []
    cols = sorted({int(i) for c in cons for i in c.vars})
    cmap = {c: k for k, c in enumerate(cols)}
    F, J = assemble_sparse(cons, x0.copy(), cmap, len(cols), central=True)
    _r, _z, dependent, _f = echelon(J)
    if not dependent:
        return []
    combos, nr = combinations(J, dependent)
    owner = [c for c in cons for _ in range(c.rows)]
    scale = max(1.0, float(np.max(np.abs(x0[cols]))))
    found = []
    seen = set()
    for r, (rows, coef) in sorted(combos.items()):
        gap = F[r] - nr[r] * float(np.sum(coef * F[rows] / nr[rows])) if len(rows) else F[r]
        if abs(gap) <= 1e-8 * scale * max(nr[r], 1e-12):
            continue
        ids = {owner[i].id for i in rows} | {owner[r].id}
        key = frozenset(ids)
        if key in seen:
            continue
        seen.add(key)
        part = around(cons, ids, x0, weights)
        if part:
            found.append(part)
            if len(found) >= limit:
                break
    return found


def around(cons, ids, x0, weights):
    part = [c for c in cons if c.id in ids]
    if infeasible(part, x0, weights):
        return part
    ents = {e for c in part for e in c.ents}
    size = 0
    for _ in range(4):
        part = [c for c in cons if ents.issuperset(c.ents)]
        if len(part) > GROWTH:
            return None
        if len(part) > size and infeasible(part, x0, weights):
            break
        size = len(part)
        ents |= {e for c in cons if not ents.isdisjoint(c.ents) for e in c.ents}
    else:
        return None
    t0 = time.perf_counter()
    for c in [c for c in part if c.id not in ids] + [c for c in part if c.id in ids]:
        if time.perf_counter() - t0 > SHRINK_TIME:
            break
        rest = [k for k in part if k.id != c.id]
        if rest and infeasible(rest, x0, weights):
            part = rest
    return part


def infeasible(cons, x0, w) -> bool:
    if solve_system(cons, x0, w, max_it=60)[0]:
        return False
    rng = np.random.default_rng(7)
    scale = max(1.0, float(np.max(np.abs(x0)))) if x0.size else 1.0
    for _ in range(2):
        start = x0 + rng.normal(0.0, 0.03 * scale, x0.shape)
        if solve_system(cons, start, w, max_it=60)[0]:
            return False
    return True


def assemble(cons, x, cmap, n, central=False):
    m = sum(c.rows for c in cons)
    F = np.empty(m)
    J = np.zeros((m, n))
    r = 0
    for c in cons:
        f, Jl = local_jacobian(c, x, central)
        F[r:r + c.rows] = f
        cols = [cmap[i] for i in c.vars]
        J[r:r + c.rows, cols] = Jl
        r += c.rows
    return F, J


def residual(cons, x):
    if not cons:
        return np.zeros(0)
    return np.concatenate([c.fn(x) for c in cons])


def solve_sparse(cons, x0, weights, tol_rel=1e-10, max_it=200, doubt=None):
    cols = np.array(sorted({i for c in cons for i in c.vars.tolist()}), dtype=np.int64)
    n = len(cols)
    s = System(cons, {c: k for k, c in enumerate(cols.tolist())}, n)
    full = x0.copy()
    x = full[cols]
    tol = tol_rel * max(1.0, float(np.max(np.abs(x))))
    winv = 1.0 / weights[cols]
    W = sp.diags(winv)
    F = s.residual(x, full)
    nf = float(np.max(np.abs(F)))
    lam = 1e-8
    it = 0
    stall = 0
    eye = sp.identity(s.m, format="csc")
    while it < max_it and nf > tol:
        if doubt is not None and it == DOUBT_AT and doubt():
            return False, full, it, nf
        it += 1
        J = s.jacobian(x, full, local_jacobian, False)
        A = (J @ W @ J.T).tocsc()
        f2 = float(F @ F)
        accepted = False
        while lam < 1e12:
            try:
                y = spl.splu(A + lam * eye, permc_spec="MMD_AT_PLUS_A", diag_pivot_thresh=0.1, options={"SymmetricMode": True}).solve(F)
            except RuntimeError:
                lam *= 10.0
                continue
            if not np.all(np.isfinite(y)):
                lam *= 10.0
                continue
            xt = x - winv * (J.T @ y)
            ft = full.copy()
            ft[cols] = xt
            Ft = s.residual(xt, ft)
            if float(Ft @ Ft) < f2:
                x, full, F = xt, ft, Ft
                lam = max(lam * 0.1, 1e-12)
                accepted = True
                break
            lam *= 10.0
        if not accepted:
            break
        nn = float(np.max(np.abs(F)))
        stall = stall + 1 if nn > 0.999 * nf else 0
        nf = nn
        if stall >= 8:
            break
    return nf <= tol * 10.0, full, it, nf


def solve_system(cons, x0, weights, tol_rel=1e-10, max_it=200, doubt=None):
    m = sum(c.rows for c in cons)
    if m > SPARSE_ROWS:
        return solve_sparse(cons, x0, weights, tol_rel, max_it, doubt)
    cols = sorted({int(i) for c in cons for i in c.vars})
    cmap = {c: k for k, c in enumerate(cols)}
    n = len(cols)
    x = x0.copy()
    if m == 0:
        return True, x, 0, 0.0
    scale = max(1.0, float(np.max(np.abs(x[cols]))))
    tol = tol_rel * scale
    winv = 1.0 / weights[cols]
    s = System(cons, cmap, n)

    def slopes():
        return s.residual(x[cols], x), s.jacobian(x[cols], x, local_jacobian, True).toarray()

    F, J = slopes()
    nf = float(np.max(np.abs(F)))
    lam = 1e-8
    it = 0
    stall = 0
    eye = np.eye(m)
    while it < max_it and nf > tol:
        it += 1
        A = (J * winv) @ J.T
        f2 = float(F @ F)
        accepted = False
        while lam < 1e12:
            try:
                y = np.linalg.solve(A + lam * eye, F)
            except np.linalg.LinAlgError:
                lam *= 10.0
                continue
            if not np.all(np.isfinite(y)):
                lam *= 10.0
                continue
            xt = x.copy()
            xt[cols] -= winv * (J.T @ y)
            Ft = residual(cons, xt)
            if float(Ft @ Ft) < f2:
                x = xt
                lam = max(lam * 0.1, 1e-12)
                accepted = True
                break
            lam *= 10.0
        if not accepted:
            break
        F, J = slopes()
        nn = float(np.max(np.abs(F)))
        stall = stall + 1 if nn > 0.999 * nf else 0
        nf = nn
        if stall >= 8:
            break
    return nf <= tol * 10.0, x, it, nf


def normalize_rows(J):
    nr = np.linalg.norm(J, axis=1)
    out = J.copy()
    live = nr > 1e-12
    out[live] /= nr[live][:, None]
    return out, live


def numeric_rank(J):
    if J.size == 0:
        return 0
    s = np.linalg.svd(J, compute_uv=False)
    if s.size == 0 or s[0] <= 1e-12:
        return 0
    return int(np.sum(s > RANK_TOL * s[0]))


def null_basis(J, n):
    if J.shape[0] == 0:
        return np.eye(n)
    _, s, Vt = np.linalg.svd(J, full_matrices=True)
    rank = int(np.sum(s > RANK_TOL * s[0])) if s.size and s[0] > 1e-12 else 0
    return Vt[rank:].T


def dependent_rows(Jn, live, owners):
    basis = []
    kept = []
    kept_owner = []
    out = {}
    for r in range(Jn.shape[0]):
        row = Jn[r]
        if not live[r]:
            out.setdefault(owners[r], []).append([])
            continue
        v = row.copy()
        for _ in range(2):
            for b in basis:
                v -= (v @ b) * b
        if np.linalg.norm(v) > RANK_TOL:
            basis.append(v / np.linalg.norm(v))
            kept.append(row)
            kept_owner.append(owners[r])
        else:
            B = np.array(kept)
            coef = np.linalg.lstsq(B.T, row, rcond=None)[0] if len(kept) else np.zeros(0)
            names = sorted({kept_owner[i] for i in range(len(kept)) if abs(coef[i]) > 1e-6})
            out.setdefault(owners[r], []).append(names)
    return out
