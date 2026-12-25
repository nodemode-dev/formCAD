import math

import numpy as np
import scipy.sparse as sp

STEP = 1e-40


class Tpl:
    __slots__ = ("key", "idx", "const")

    def __init__(self, key, idx, const=()):
        self.key = key
        self.idx = idx
        self.const = const


def _point(ent, part):
    o, k = ent.off, ent.kind
    if k == "point" and part in ("whole", "point"):
        return "d", [o, o + 1]
    if k == "line":
        if part == "start":
            return "d", [o, o + 1]
        if part == "end":
            return "d", [o + 2, o + 3]
        if part == "mid":
            return "m", [o, o + 1, o + 2, o + 3]
    if k in ("circle", "arc", "ellipse") and part == "center":
        return "d", [o, o + 1]
    if k == "arc" and part in ("start", "end"):
        return "a", [o, o + 1, o + 2, o + (3 if part == "start" else 4)]
    return None


def _forms(kind, idx):
    if kind == "d":
        return [[(idx[0], 1.0)], [(idx[1], 1.0)]]
    if kind == "m":
        return [[(idx[0], 0.5), (idx[2], 0.5)], [(idx[1], 0.5), (idx[3], 0.5)]]
    return None


def _minus(b, a):
    return list(b) + [(i, -v) for i, v in a]


def _line4(ent):
    o = ent.off
    return [o, o + 1, o + 2, o + 3]


def template(split, kind, refs, value, ctx, met=None):
    ents = [split(r) for r in refs]
    if kind == "regular":
        off = [e.off for e, _p in ents]
        cos, sin = math.cos(math.tau / len(off)), math.sin(math.tau / len(off)) * ctx["turn"]
        forms = []
        for a, b, c in zip(off, off[1:], off[2:]):
            forms.append([(c, 1.0), (b, -1.0 - cos), (a, cos), (b + 1, sin), (a + 1, -sin)])
            forms.append([(c + 1, 1.0), (b + 1, -1.0 - cos), (a + 1, cos), (b, -sin), (a, sin)])
        return Tpl("linear", forms, (0.0,) * len(forms))
    if kind == "distance" and len(ents) == 1 and ents[0][0].kind == "line" and ents[0][1] == "whole":
        ents = [(ents[0][0], "start"), (ents[0][0], "end")]
    pts = [_point(e, p) if e.kind == "point" or p != "whole" else None for e, p in ents]
    whole = [e if e.kind != "point" and p == "whole" else None for e, p in ents]
    if kind == "coincident" and len(ents) == 2:
        if pts[0] and pts[1]:
            fa, fb = _forms(*pts[0]), _forms(*pts[1])
            if fa and fb:
                return Tpl("linear", [_minus(fb[0], fa[0]), _minus(fb[1], fa[1])], (0.0, 0.0))
            return Tpl(("pp", pts[0][0], pts[1][0]), pts[0][1] + pts[1][1])
        p, c = (pts[0], whole[1]) if pts[0] else (pts[1], whole[0])
        if p and c is not None and c.kind == "line":
            return Tpl(("pl", p[0]), p[1] + _line4(c), (1.0, 0.0))
        if p and c is not None and c.kind in ("circle", "arc"):
            return Tpl(("pc", p[0]), p[1] + [c.off, c.off + 1, c.off + 2])
        return None
    if kind == "midpoint" and len(ents) == 2:
        p, c = (pts[1], whole[0]) if pts[0] is None else (pts[0], whole[1])
        if p and c is not None and c.kind == "line":
            fp, fm = _forms(*p), _forms("m", _line4(c))
            if fp:
                return Tpl("linear", [_minus(fp[0], fm[0]), _minus(fp[1], fm[1])], (0.0, 0.0))
        return None
    if kind == "concentric":
        a, b = ents[0][0].off, ents[1][0].off
        return Tpl("linear", [[(b, 1.0), (a, -1.0)], [(b + 1, 1.0), (a + 1, -1.0)]], (0.0, 0.0))
    if kind == "fix":
        if pts[0]:
            f = _forms(*pts[0])
            return Tpl("linear", f, tuple(ctx["pt"])) if f else None
        e = whole[0]
        if e is None:
            return None
        return Tpl("linear", [[(e.off + k, 1.0)] for k in range(e.n)], tuple(ctx["base"]))
    if kind in ("horizontal", "vertical"):
        ax = 1 if kind == "horizontal" else 0
        if len(ents) == 1:
            e = whole[0]
            if e is not None and e.kind == "line":
                return Tpl("linear", [[(e.off + 2 + ax, 1.0), (e.off + ax, -1.0)]], (0.0,))
            if e is not None and e.kind == "ellipse":
                return Tpl("linear", [[(e.off + 2 + ax, 1.0)]], (0.0,))
            return None
        if pts[0] and pts[1]:
            fa, fb = _forms(*pts[0]), _forms(*pts[1])
            if fa and fb:
                return Tpl("linear", [_minus(fb[ax], fa[ax])], (0.0,))
        return None
    if kind in ("hdistance", "vdistance"):
        ax = 0 if kind == "hdistance" else 1
        if len(ents) == 1 and whole[0] is not None and whole[0].kind == "line":
            o = _line4(whole[0])
            pts = [("d", o[:2]), ("d", o[2:])]
        if len(pts) == 2 and pts[0] and pts[1]:
            fa, fb = _forms(*pts[0]), _forms(*pts[1])
            if fa and fb:
                return Tpl("linear", [_minus(fb[ax], fa[ax])], (ctx["s"] * float(value),))
        return None
    if kind == "distance" and len(ents) == 2:
        if pts[0] and pts[1]:
            return Tpl(("dist", pts[0][0], pts[1][0]), pts[0][1] + pts[1][1], (float(value),))
        line, p = (whole[0], pts[1]) if whole[0] is not None and whole[0].kind == "line" else (whole[1], pts[0])
        if p and line is not None and line.kind == "line":
            return Tpl(("pl", p[0]), p[1] + _line4(line), (ctx["s"], float(value)))
        return None
    if kind in ("parallel", "perpendicular", "collinear") and all(e is not None and e.kind == "line" for e in whole):
        return Tpl((kind,), _line4(whole[0]) + _line4(whole[1]))
    if kind == "angle":
        v = math.radians(float(value))
        if len(whole) == 2 and all(e is not None and e.kind == "line" for e in whole):
            return Tpl(("angle",), _line4(whole[0]) + _line4(whole[1]), (v,))
        return None
    if kind == "equal":
        a, b = whole
        if a.kind == "line" and b.kind == "line":
            return Tpl(("equal",), _line4(a) + _line4(b))
        return Tpl("linear", [[(a.off + 2, 1.0), (b.off + 2, -1.0)]], (0.0,))
    if kind in ("radius", "diameter"):
        k = 1.0 if kind == "radius" else 2.0
        return Tpl("linear", [[(whole[0].off + 2, k)]], (float(value),))
    if kind in ("tangent", "smooth"):
        a, b = ents[0][0], ents[1][0]
        if b.kind == "line" and a.kind != "line":
            a, b = b, a
        if met is not None:
            if a.kind == "line" and met[0] in ("start", "end"):
                return Tpl(("tj",), _line4(a) + [b.off, b.off + 1], (0.0 if met[0] == "start" else 1.0,))
            return None
        if a.kind == "line" and b.kind in ("circle", "arc"):
            return Tpl(("tl",), _line4(a) + [b.off, b.off + 1, b.off + 2], (ctx["s"],))
        if a.kind in ("circle", "arc") and b.kind in ("circle", "arc"):
            m = ctx["mode"]
            ka, kb = (1.0, 1.0) if m == 0.0 else (m, -m)
            return Tpl(("tc",), [a.off, a.off + 1, a.off + 2, b.off, b.off + 1, b.off + 2], (ka, kb))
        return None
    if kind == "symmetric" and len(ents) == 3 and pts[0] and pts[1] and whole[2] is not None:
        return Tpl(("sym", pts[0][0], pts[1][0]), pts[0][1] + pts[1][1] + _line4(whole[2]))
    return None


WIDTH = {"d": 2, "m": 4, "a": 4}


def _pt(kind, v):
    if kind == "d":
        return v[0], v[1]
    if kind == "m":
        return 0.5 * (v[0] + v[2]), 0.5 * (v[1] + v[3])
    return v[0] + v[2] * np.cos(v[3]), v[1] + v[2] * np.sin(v[3])


def _len(dx, dy):
    s = np.sqrt(dx * dx + dy * dy)
    return np.where(np.abs(s) < 1e-12, 1e-12, s)


def _dir(v):
    dx, dy = v[2] - v[0], v[3] - v[1]
    return dx, dy, _len(dx, dy)


def _off(v, px, py):
    dx, dy, L = _dir(v)
    return (dx * (py - v[1]) - dy * (px - v[0])) / L


def _eval(key, v, c):
    k = key[0]
    if k in ("pp", "dist", "sym"):
        n = WIDTH[key[1]]
        m = n + WIDTH[key[2]]
        ax, ay = _pt(key[1], v[:n])
        bx, by = _pt(key[2], v[n:m])
        if k == "pp":
            return [bx - ax, by - ay]
        if k == "dist":
            return [_len(bx - ax, by - ay) - c[0]]
        line = v[m:]
        dx, dy, L = _dir(line)
        return [((bx - ax) * dx + (by - ay) * dy) / L, _off(line, 0.5 * (ax + bx), 0.5 * (ay + by))]
    if k == "pl":
        n = WIDTH[key[1]]
        px, py = _pt(key[1], v[:n])
        return [c[0] * _off(v[n:], px, py) - c[1]]
    if k == "pc":
        n = WIDTH[key[1]]
        px, py = _pt(key[1], v[:n])
        return [_len(px - v[n], py - v[n + 1]) - v[n + 2]]
    if k == "tl":
        return [_off(v[:4], v[4], v[5]) - c[0] * v[6]]
    if k == "tj":
        dx, dy, L = _dir(v)
        return [(dx * (v[0] + c[0] * dx - v[4]) + dy * (v[1] + c[0] * dy - v[5])) / L]
    if k == "tc":
        return [_len(v[3] - v[0], v[4] - v[1]) - (c[0] * v[2] + c[1] * v[5])]
    ax, ay, la = _dir(v[:4])
    bx, by, lb = _dir(v[4:])
    if k == "equal":
        return [la - lb]
    cr, dt = ax * by - ay * bx, ax * bx + ay * by
    if k == "parallel":
        return [cr / (la * lb)]
    if k == "perpendicular":
        return [dt / (la * lb)]
    if k == "collinear":
        return [cr / (la * lb), _off(v[:4], v[4], v[5])]
    base = np.arctan2(np.real(cr), np.real(dt)) - c[0]
    base = np.arctan2(np.sin(base), np.cos(base))
    if np.iscomplexobj(cr) or np.iscomplexobj(dt):
        r2 = np.maximum(np.real(cr) ** 2 + np.real(dt) ** 2, 1e-300)
        return [base + 1j * (np.real(dt) * np.imag(cr) - np.real(cr) * np.imag(dt)) / r2]
    return [base]


ROWS = {"pp": 2, "sym": 2, "collinear": 2}


class System:
    def __init__(self, cons, cmap, n):
        self.cons = cons
        self.n = n
        lr, lc, lv, lb, lrow = [], [], [], [], []
        groups = {}
        self.loose = []
        r = 0
        for c in cons:
            t = c.tpl
            if t is None:
                self.loose.append((c, r, [cmap[i] for i in c.vars]))
            elif t.key == "linear":
                for q, (form, b) in enumerate(zip(t.idx, t.const)):
                    for i, k in form:
                        lr.append(r + q)
                        lc.append(cmap[i])
                        lv.append(k)
                    lb.append(b)
                    lrow.append(r + q)
            else:
                g = groups.setdefault(t.key, ([], [], []))
                g[0].append(r)
                g[1].append([cmap[i] for i in t.idx])
                g[2].append(t.const)
            r += c.rows
        self.m = r
        self.A = sp.csr_matrix((lv, (lr, lc)), shape=(r, n)) if lr else None
        self.b = np.zeros(r)
        self.b[lrow] = lb
        self.lin = (np.array(lr, dtype=np.int64), np.array(lc, dtype=np.int64), np.array(lv, dtype=float))
        self.groups = [(k, np.array(g[0], dtype=np.int64), np.array(g[1], dtype=np.int64).T, np.array(g[2], dtype=float).T) for k, g in groups.items()]

    def residual(self, x, full):
        F = self.A @ x - self.b if self.A is not None else np.zeros(self.m)
        for key, rows, idx, const in self.groups:
            for q, f in enumerate(_eval(key, [x[i] for i in idx], const)):
                F[rows + q] = f
        for c, r, _cols in self.loose:
            F[r:r + c.rows] = c.fn(full)
        return F

    def jacobian(self, x, full, local, central):
        ri, ci, vv = [self.lin[0]], [self.lin[1]], [self.lin[2]]
        for key, rows, idx, const in self.groups:
            v = [x[i] for i in idx]
            for j in range(len(idx)):
                w = list(v)
                w[j] = v[j] + 1j * STEP
                for q, f in enumerate(_eval(key, w, const)):
                    ri.append(rows + q)
                    ci.append(idx[j])
                    vv.append(np.imag(f) / STEP if np.iscomplexobj(f) else np.zeros(len(rows)))
        for c, r, cols in self.loose:
            _f, J = local(c, full, central)
            k = len(cols)
            ri.append(np.repeat(np.arange(r, r + c.rows), k))
            ci.append(np.tile(np.array(cols, dtype=np.int64), c.rows))
            vv.append(J.ravel())
        J = sp.csr_matrix((np.concatenate(vv), (np.concatenate(ri), np.concatenate(ci))), shape=(self.m, self.n))
        J.eliminate_zeros()
        return J
