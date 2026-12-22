"""The exact geometry of a JT file: the older boundary form, wireframe curves, and the way to the Parasolid data."""

import numpy as np

from app.interchange.brep import model as B
from app.interchange.jt import packets as P
from app.interchange.jt.box import JtError

XT_MARK = b"PS\0\0"
MAX_ITEMS = 2_000_000


def head(c):
    """Past the head of the first object of a segment. Returns its type."""
    c.i32()
    kind = c.guid()
    c.u8()
    if c.major >= 9:
        c.i32()
    return kind


class Xt:
    """What a Parasolid segment holds: the data, or only the numbers of bodies that lie in another segment."""

    def __init__(self, c):
        data = bytes(c.b)
        at = data.find(XT_MARK, 0, 1 << 20)
        self.data = data[at:] if at >= 0 else None
        self.bodies = []
        head(c)
        try:
            if c.major >= 10:
                c.u8()
                below = c.u8()
                if below or at > 44:
                    if not below:
                        c.many("i", 3)
                        c.i32()
                    c.i32()
                    self.bodies = P.two(c).tolist()
        except JtError:
            self.bodies = []


def ints(c, how=P.LAG1):
    """A list as the boundary form stores it. Version 8 writes differences everywhere, later ones only where the reference says so."""
    if c.major < 9:
        return P.undo(P.one(c), P.LAG1 if how is None else how)
    v = P.two(c, plain=True)
    return v if how is None else P.undo(v, how)


def weights(c, dims, sizes, rational):
    """The weight of every pole, one where the file stores none."""
    total = c.i32()
    index = ints(c, P.STRIDE1 if c.major < 9 else P.LAG1)
    values = P.reals(c)
    if not 0 <= total <= MAX_ITEMS or len(index) != len(values):
        raise JtError("The weights of a curve or surface are damaged.")
    w = np.ones(total)
    if len(index):
        if index.min() < 0 or index.max() >= total:
            raise JtError("The weights of a curve or surface are damaged.")
        w[index] = values
    if total not in (0, int(sizes[dims == rational].sum())):
        raise JtError("The weights of a curve or surface are damaged.")
    return w if total else np.ones(int(sizes[dims == rational].sum()))


def knot_kinds(c):
    """Which items have knots of their own, by the four ways they are written."""
    out = {}
    flags = c.many("i", c.count(4))
    for kind, flag in enumerate(flags):
        if flag:
            for i in ints(c, P.STRIDE1 if c.major < 9 else P.LAG1).tolist():
                out[i] = kind
    return out


def knots_of(kinds, degrees, counts, values):
    out, at = [], 0
    for i, (p, n) in enumerate(zip(degrees.tolist(), counts.tolist())):
        if not 1 <= p <= 25 or not p < n <= MAX_ITEMS:
            raise JtError("A curve or surface has a degree out of range.")
        inner = n - p - 1
        kind = kinds.get(i)
        if kind is None:
            if p < 3 and inner:
                each = np.arange(1, inner // p + 1) / (inner // p + 1)
                mid = np.repeat(each, p)
            else:
                mid = np.zeros(0)
            if len(mid) != inner:
                raise JtError("The knots of a curve or surface are damaged.")
            out.append(np.concatenate([np.zeros(p + 1), mid, np.ones(p + 1)]))
            continue
        paired = kind in (0, 1)
        need = (inner // 2 if paired else inner) + (2 if kind in (1, 3) else 0)
        v = values[at:at + need]
        at += need
        if len(v) != need:
            raise JtError("The knots of a curve or surface are damaged.")
        a, b, mid = (0.0, 1.0, v) if kind in (0, 2) else (v[0], v[-1], v[1:-1])
        out.append(np.concatenate([np.full(p + 1, a), np.repeat(mid, 2) if paired else mid, np.full(p + 1, b)]))
    if at != len(values):
        raise JtError("The knots of a curve or surface are damaged.")
    return out


def curves(c, n, space):
    """Packed spline curves. Returns degree, poles, weights and knots of each; space is 2 or 3."""
    kinds = knot_kinds(c)
    ints(c, None)
    degrees, counts, dims = ints(c, None), ints(c, None), ints(c, None)
    ints(c, None)
    if not len(degrees) == len(counts) == len(dims) == n or np.any(counts < 0) or int(counts.sum()) > MAX_ITEMS:
        raise JtError("The curves of a shape are damaged.")
    w = weights(c, dims, counts, space + 1)
    poles = P.reals(c)
    knots = knots_of(kinds, degrees, counts, P.reals(c))
    if len(poles) != space * int(counts.sum()):
        raise JtError("The curves of a shape are damaged.")
    out, at, wat = [], 0, 0
    for i in range(n):
        k = int(counts[i])
        pts = poles[at:at + space * k].reshape(k, space)
        at += space * k
        ww = None
        if dims[i] == space + 1:
            ww = w[wat:wat + k]
            wat += k
        out.append((int(degrees[i]), pts, ww, knots[i]))
    return out


def wires(c, scale):
    """The curves of a wireframe segment, as splines in millimetres."""
    head(c)
    c.version() if c.major >= 9 else c.i32()
    n_edges, n_curves = c.i32(), c.i32()
    if not (0 <= n_edges <= MAX_ITEMS and 0 <= n_curves <= MAX_ITEMS):
        raise JtError("The curves of a shape are damaged.")
    if n_edges:
        used = ints(c, None)
        ints(c, None)
    else:
        used = np.zeros(0, dtype=np.int64)
    if not n_curves:
        return []
    made = curves(c, n_curves, 3)
    if len(used) and (used.min() < 0 or used.max() >= n_curves):
        raise JtError("The curves of a shape are damaged.")
    return [B.bspline(p, pts * scale, w, u) for p, pts, w, u in (made[i] for i in used.tolist())]


def skip_flat(c):
    """The curves in the parameters of the surfaces; the edges in space say the same."""
    domain, boxes, sides = c.many("i", 3)
    if domain:
        ints(c)
    if boxes:
        ints(c)
        P.reals(c)
    if sides:
        ints(c)
        ints(c)
    knot_kinds(c)
    for _ in range(5):
        ints(c, None)
    c.i32()
    ints(c, P.STRIDE1 if c.major < 9 else P.LAG1)
    for _ in range(3):
        P.reals(c)


def surfaces(c, n, scale):
    ku, kv = knot_kinds(c), knot_kinds(c)
    ints(c, None)
    du, dv, nu, nv, dims = (ints(c, None) for _ in range(5))
    ints(c, None)
    if any(len(x) != n for x in (du, dv, nu, nv, dims)) or np.any(nu < 1) or np.any(nv < 1) or np.any(nu > MAX_ITEMS) or np.any(nv > MAX_ITEMS):
        raise JtError("The surfaces of a solid are damaged.")
    sizes = nu * nv
    if int(sizes.sum()) > MAX_ITEMS:
        raise JtError("The surfaces of a solid are damaged.")
    w = weights(c, dims, sizes, 4)
    poles = P.reals(c)
    if len(poles) != 3 * int(sizes.sum()):
        raise JtError("The surfaces of a solid are damaged.")
    u, v = knots_of(ku, du, nu, P.reals(c)), knots_of(kv, dv, nv, P.reals(c))
    out, at, wat = [], 0, 0
    for i in range(n):
        k = int(sizes[i])
        pts = poles[at:at + 3 * k].reshape(int(nv[i]), int(nu[i]), 3).swapaxes(0, 1) * scale
        at += 3 * k
        ww = None
        if dims[i] == 4:
            ww = w[wat:wat + k].reshape(int(nv[i]), int(nu[i])).T
            wat += k
        out.append(B.patch(int(du[i]), int(dv[i]), pts, ww, u[i], v[i]))
    return out


def ends(g):
    return g["poles"][0], g["poles"][-1]


def boundary(c, scale):
    """The solids and sheets of an older boundary segment."""
    head(c)
    if c.major >= 9:
        c.version()
    else:
        c.many("i", 2)
    n_reg, n_sh, n_face, n_loop, n_co, n_edge, n_vert, n_surf, n_flat, n_curve, n_point = counts = c.many("i", 11)
    if any(not 0 <= x <= MAX_ITEMS for x in counts):
        raise JtError("The solid of a part is damaged.")
    c.many("d", 4) if c.major < 9 else None
    if not n_reg or not n_face or not n_co or not n_edge:
        return []
    reg0, reg1, _ = ints(c), ints(c), ints(c)
    sh0, sh1, _, _ = ints(c), ints(c), ints(c), ints(c, P.XOR1)
    f0, f1, fs, _, frev = ints(c), ints(c), ints(c), ints(c), ints(c, P.XOR1)
    l0, l1, _, _ = ints(c), ints(c), ints(c), ints(c, P.XOR1)
    ce, _, _, crev = ints(c), ints(c), ints(c), ints(c, P.XOR1)
    _, _, em, _ = ints(c), ints(c), ints(c), ints(c)
    if n_vert:
        ints(c)
        ints(c)
    if not (len(f0) == len(f1) == len(fs) == len(frev) == n_face and len(l0) == len(l1) == n_loop and len(ce) == len(crev) == n_co and len(em) == n_edge and len(sh0) == len(sh1) == n_sh and len(reg0) == len(reg1) == n_reg):
        raise JtError("The solid of a part is damaged.")
    surf = surfaces(c, n_surf, scale) if n_surf else []
    if n_flat:
        skip_flat(c)
    made = curves(c, n_curve, 3) if n_curve else []
    geo = [B.bspline(p, pts * scale, w, u) for p, pts, w, u in made]
    return assemble(surf, geo, reg0, reg1, sh0, sh1, f0, f1, fs, frev, l0, l1, ce, crev, em)


def pieces(faces):
    """Faces that hang together by their edges."""
    home = list(range(len(faces)))

    def find(i):
        while home[i] != i:
            home[i] = home[home[i]]
            i = home[i]
        return i

    seen = {}
    for i, f in enumerate(faces):
        for lp in f.loops:
            for e, _ in lp.edges:
                j = seen.setdefault(id(e), i)
                home[find(i)] = find(j)
    out = {}
    for i, f in enumerate(faces):
        out.setdefault(find(i), []).append(f)
    return list(out.values())


def assemble(surf, geo, reg0, reg1, sh0, sh1, f0, f1, fs, frev, l0, l1, ce, crev, em):
    """Faces, edges and points tied together. The file has no points; ends that meet within a hair are one point."""
    size = max((float(np.abs(g["poles"]).max()) for g in geo), default=1.0)
    near = max(1e-4, 1e-6 * size)
    spots, cells = [], {}

    def spot(p):
        key = tuple(int(x) for x in np.floor(p / near))
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    for v in cells.get((key[0] + dx, key[1] + dy, key[2] + dz), ()):
                        if float(np.linalg.norm(v.p - p)) <= near:
                            return v
        v = B.Vertex(p)
        cells.setdefault(key, []).append(v)
        spots.append(v)
        return v

    edges = []
    for i in em.tolist():
        if not 0 <= i < len(geo):
            raise JtError("The solid of a part is damaged.")
        a, b = ends(geo[i])
        edges.append(B.Edge(spot(a), spot(b), geo[i]))
    uses = np.bincount(ce[(ce >= 0) & (ce < len(edges))], minlength=len(edges))
    faces = []
    for k in range(len(f0)):
        if not 0 <= fs[k] < len(surf):
            raise JtError("The solid of a part is damaged.")
        loops = []
        for j in range(max(0, int(f0[k])), min(len(l0), int(f1[k]) + 1)):
            ring = []
            for q in range(max(0, int(l0[j])), min(len(ce), int(l1[j]) + 1)):
                if not 0 <= ce[q] < len(edges):
                    raise JtError("The solid of a part is damaged.")
                ring.append((edges[int(ce[q])], not crev[q]))
            if ring:
                loops.append(B.Loop(ring))
        faces.append(B.Face(surf[int(fs[k])], not frev[k], loops))
    out = []
    for r in range(len(reg0)):
        shells = []
        for s in range(max(0, int(reg0[r])), min(len(sh0), int(reg1[r]) + 1)):
            shells += pieces(faces[max(0, int(sh0[s])):int(sh1[s]) + 1] if sh1[s] >= 0 else [])
        for own in shells:
            used = {id(e) for f in own for lp in f.loops for e, _ in lp.edges}
            closed = all(uses[i] == 2 for i, e in enumerate(edges) if id(e) in used)
            body = B.Body()
            if closed:
                body.lumps.append([B.Shell(own, True)])
            else:
                body.sheets.append(B.Shell(own, False))
            out.append(body)
    return out
