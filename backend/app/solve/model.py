import math
import time

import numpy as np

from . import constraints as K
from . import numeric as N
from .batch import System, template
from .errors import SolverFault

PARAMS = {"point": 2, "line": 4, "circle": 3, "arc": 5, "ellipse": 5, "param": 1}
ELLIPSE_ARC = 7
STEP_LEAST = 1.0 / 256.0


class Ent:
    __slots__ = ("id", "kind", "off", "n", "meta")

    def __init__(self, eid, kind, off, n, meta=None):
        self.id = eid
        self.kind = kind
        self.off = off
        self.n = n
        self.meta = meta


class Report:
    def __init__(self):
        self.ok = True
        self.refused = False
        self.status = "unconstrained"
        self.dof = 0
        self.entities = {}
        self.redundant = []
        self.conflicts = []
        self.cores = []
        self.constraint = None
        self.iterations = 0
        self.moved = 0.0
        self.ms = 0.0
        self.message = ""

    def to_dict(self):
        return dict(self.__dict__)


class Sketch:
    def __init__(self):
        self._x = []
        self.ents = {}
        self.cons = {}
        self._eid = 1
        self._cid = 1
        self._count = {}
        self.weights = {}
        self.pweights = {}
        self.aux = {}
        self._reuse = []
        self._taken = []
        self.joints = {}
        self.path = []

    def _keep(self, c):
        self.cons[c.id] = c
        if c.kind == "coincident":
            self._join(c)

    def _join(self, c):
        (ea, pa), (eb, pb) = (K.split_ref(self, r) for r in c.refs)
        if not {ea.kind, eb.kind} & {"arc", "circle"} or not {pa, pb} <= {"start", "end", "whole"} or pa == pb == "whole":
            return
        if "point" in (ea.kind, eb.kind) or (ea.id, eb.id) in self.joints or (eb.id, ea.id) in self.joints:
            return
        self.joints[(ea.id, eb.id)] = (pa, pb)
        self._retouch(ea.id, eb.id)

    def _retouch(self, a, b):
        for t in [t for t in self.cons.values() if t.kind in ("tangent", "smooth") and set(t.ents) == {a, b}]:
            self.cons[t.id] = self._make(t.kind, t.refs, t.value, t.name, t.ctx, t.id)

    def _forget(self, cid):
        c = self.cons.pop(cid)
        if c.kind != "coincident":
            return
        ends = [K.split_ref(self, r)[0].id for r in c.refs]
        gone = [k for k in (tuple(ends), tuple(ends[::-1])) if self.joints.pop(k, None) is not None]
        if gone:
            for k in [k for k in self.cons.values() if k.kind == "coincident" and set(k.ents) == set(ends)]:
                self._join(k)
            self._retouch(*ends)

    def xarray(self):
        return np.array(self._x, dtype=float)

    def _alloc(self, kind, vals, meta=None):
        eid = self._eid
        self._eid += 1
        self.ents[eid] = Ent(eid, kind, len(self._x), len(vals), meta)
        self._x.extend(float(v) for v in vals)
        return eid

    def add_spline(self, degree, knots, ctrl, weights=None, closed=False):
        p = int(degree)
        pts = [(float(q[0]), float(q[1])) for q in ctrl]
        nc = len(pts)
        if p < 1 or nc < p + 1 or len(knots) != nc + p + 1:
            raise SolverFault("the spline has an invalid knot vector")
        wrap = 0
        if closed and nc > 2 * p:
            tail = pts[nc - p:]
            if all(abs(a[0] - b[0]) <= 1e-9 and abs(a[1] - b[1]) <= 1e-9 for a, b in zip(tail, pts[:p])):
                wrap = p
        uniq = nc - wrap
        w = [float(v) for v in weights] if weights and len(weights) == nc and any(abs(float(v) - 1.0) > 1e-12 for v in weights) else None
        meta = K.SplineMeta(p, [float(k) for k in knots], w, uniq, nc, bool(closed and wrap))
        return self._alloc("spline", [c for q in pts[:uniq] for c in q], meta)

    def aux_param(self, value):
        if self._reuse:
            eid = self._reuse.pop(0)
            self._x[self.ents[eid].off] = float(value)
        else:
            eid = self._alloc("param", [value])
        self._taken.append(eid)
        return self.ents[eid]

    def _drop_aux(self, cid):
        for eid in self.aux.pop(cid, []):
            self.ents.pop(eid, None)

    def add_point(self, x, y):
        return self._alloc("point", [x, y])

    def add_line(self, x1, y1, x2, y2):
        return self._alloc("line", [x1, y1, x2, y2])

    def add_circle(self, cx, cy, r):
        return self._alloc("circle", [cx, cy, r])

    def add_arc(self, cx, cy, r, a0, a1):
        return self._alloc("arc", [cx, cy, r, a0, a1])

    def add_ellipse(self, cx, cy, mx, my, ratio, a0=None, a1=None):
        vals = [cx, cy, mx, my, ratio]
        if a0 is not None:
            vals += [a0, a1]
        return self._alloc("ellipse", vals)

    def values(self, eid):
        e = self.ents[eid]
        return list(self._x[e.off:e.off + e.n])

    def set_values(self, eid, vals):
        e = self.ents[eid]
        if len(vals) != e.n:
            raise SolverFault("wrong parameter count")
        self._x[e.off:e.off + e.n] = [float(v) for v in vals]

    def set_weight(self, eid, w):
        self.weights[eid] = float(w)

    def set_param_weight(self, eid, index, w):
        self.pweights[self.ents[eid].off + index] = float(w)

    def _weights(self):
        w = np.ones(len(self._x))
        for eid, v in self.weights.items():
            e = self.ents[eid]
            w[e.off:e.off + e.n] = v
        for i, v in self.pweights.items():
            w[i] = v
        return w

    def _make(self, kind, refs, value, name, ctx, cid):
        if kind in K.GEOMETRIC:
            group = "geometric"
        elif kind in K.DIMENSIONAL:
            group = "dimensional"
        else:
            raise SolverFault("unknown constraint kind '%s'" % kind)
        refs = list(refs)
        self._reuse = [e for e in self.aux.get(cid, []) if e in self.ents]
        self._taken = []
        ok = False
        try:
            fn, vars_, rows, ents = K.build(self, kind, refs, value, ctx)
            ok = True
        finally:
            taken, spare = self._taken, self._reuse
            self._reuse, self._taken = [], []
            for eid in spare + ([] if ok and cid else taken):
                self.ents.pop(eid, None)
            if ok and cid and taken:
                self.aux[cid] = taken
            else:
                self.aux.pop(cid, None)
        if group == "dimensional" and name is None:
            pre = K.PREFIX[kind]
            self._count[pre] = self._count.get(pre, 0) + 1
            name = "%s%d" % (pre, self._count[pre])
        met = None
        if kind in ("tangent", "smooth"):
            a, b = (K.split_ref(self, r)[0] for r in refs)
            met = K._met(self, b, a) if b.kind == "line" and a.kind != "line" else K._met(self, a, b)
        tpl = template(lambda r: K.split_ref(self, r), kind, refs, value, ctx, met)
        return N.Cons(cid, kind, group, refs, value, name, rows, np.array(vars_, dtype=int), fn, ctx, ents, tpl)

    def _label(self, c):
        return {"id": c.id, "kind": c.kind, "name": c.name}

    def restore(self, cid, kind, refs, value=None, name=None, ctx=None):
        c = self._make(kind, refs, value, name, dict(ctx or {}), cid)
        self._keep(c)
        self._cid = max(self._cid, cid + 1)
        return c

    def measure(self, kind, refs, ctx=None):
        probe = 1.0
        c = self._make(kind, refs, probe, "probe", dict(ctx or {}), 0)
        x = self.xarray()
        r = float(c.fn(x)[0])
        if kind == "angle":
            return math.degrees(K._wrap(r + math.radians(probe)))
        if kind in ("hdistance", "vdistance"):
            return abs(r + c.ctx.get("s", 1.0) * probe)
        return r + probe

    def add(self, kind, refs, value=None, name=None, force=False, cid=None, ctx=None):
        cid = self._cid if cid is None else cid
        c = self._make(kind, refs, value, name, dict(ctx or {}), cid)
        self._cid = max(self._cid, cid) + 1
        self._keep(c)
        before = list(self._x)
        rep = self.solve()
        rep.constraint = self._label(c)
        if rep.ok and not rep.redundant:
            return rep
        if force and rep.ok:
            return rep
        self._x = before
        self._forget(cid)
        self._drop_aux(cid)
        if c.name and c.group == "dimensional":
            pre = K.PREFIX[kind]
            self._count[pre] -= 1
        self._cid = cid
        rep.refused = True
        rep.ok = False
        if not rep.message:
            rep.message = "constraint %s refused as over-constraining" % kind
        return rep

    def remove(self, cid):
        if cid not in self.cons:
            raise SolverFault("unknown constraint")
        self._forget(cid)
        self._drop_aux(cid)

    def set_value(self, cid, value, analyse=True):
        old = self.cons[cid]
        c = self._make(old.kind, old.refs, value, old.name, old.ctx, cid)
        self.cons[cid] = c
        rep = self.solve(analyse)
        if not rep.ok:
            self.cons[cid] = old
            rep.refused = True
        return rep

    def _components(self):
        parent = {}

        def find(a):
            while parent[a] != a:
                parent[a] = parent[parent[a]]
                a = parent[a]
            return a

        for eid in self.ents:
            parent[eid] = eid
        for c in self.cons.values():
            for e in c.ents[1:]:
                parent[find(e)] = find(c.ents[0])
        comps = {}
        for eid in self.ents:
            comps.setdefault(find(eid), [[], []])[0].append(eid)
        for c in self.cons.values():
            if c.ents:
                comps[find(c.ents[0])][1].append(c)
        return list(comps.values())

    def _probe_conflicts(self, cons, x0, w):
        base = N.residual(cons, x0)
        r = 0
        mag = []
        for c in cons:
            mag.append((float(np.max(np.abs(base[r:r + c.rows]))), c))
            r += c.rows
        mag.sort(key=lambda t: -t[0])
        found = []
        t0 = time.perf_counter()
        for _, c in mag[:48]:
            if found and time.perf_counter() - t0 > 0.75:
                break
            rest = [d for d in cons if d.id != c.id]
            ok, _, _, _ = N.solve_system(rest, x0, w, max_it=30)
            if ok:
                found.append(c)
        return found

    def _analyse_wide(self, x, rep):
        cons = [c for c in self.cons.values() if c.ents]
        ents = list(self.ents.values())
        cols = np.concatenate([np.arange(e.off, e.off + e.n) for e in ents])
        cmap = {c: k for k, c in enumerate(cols.tolist())}
        owners = [c.id for c in cons for _ in range(c.rows)]
        _, J = N.assemble_sparse(cons, x.copy(), cmap, len(cols), central=True)
        _, Z, dependent, free = N.echelon(J, width=max(8, max(e.n for e in ents)) + 4)
        deps = N.dependent_sparse(J, dependent, owners) if dependent else {}
        rep.dof += free
        touched = self._note_redundant(deps, {c.id: c for c in cons}, rep)
        used = {e for c in cons for e in c.ents}
        sizes = {}
        k = 0
        for e in ents:
            sizes.setdefault(e.n, []).append((e.id, k))
            k += e.n
        dof = {}
        for n, rows in sizes.items():
            if free:
                at = np.array([k for _, k in rows])[:, None] + np.arange(n)[None, :]
                dof.update(zip((i for i, _ in rows), N.ranks(Z[at]).tolist()))
        for e in ents:
            d = dof.get(e.id, 0)
            rep.entities[e.id] = {"kind": e.kind, "dof": d, "status": "over" if e.id in touched else "unconstrained" if e.id not in used else "fully" if d == 0 else "under"}

    def _note_redundant(self, deps, by_id, rep):
        touched = set()
        for cid, groups in deps.items():
            dup = sorted({d for g in groups for d in g if d != cid})
            rep.redundant.append({
                "id": cid, "kind": by_id[cid].kind, "name": by_id[cid].name,
                "rows": len(groups), "duplicates": [self._label(self.cons[d]) for d in dup],
            })
            touched.update(by_id[cid].ents)
        return touched

    def _analyse(self, ent_ids, cons, x, rep):
        cols = []
        for eid in ent_ids:
            e = self.ents[eid]
            cols.extend(range(e.off, e.off + e.n))
        cmap = {c: k for k, c in enumerate(cols)}
        n = len(cols)
        owners = []
        for c in cons:
            owners.extend([c.id] * c.rows)
        if cons:
            F, J = N.assemble(cons, x.copy(), cmap, n, central=True)
        else:
            J = np.zeros((0, n))
        Jn, live = N.normalize_rows(J)
        null = N.null_basis(Jn[live], n) if cons else np.eye(n)
        deps = N.dependent_rows(Jn, live, owners) if cons else {}
        rep.dof += null.shape[1]
        touched = self._note_redundant(deps, {c.id: c for c in cons}, rep)
        used = {e for c in cons for e in c.ents}
        for eid in ent_ids:
            e = self.ents[eid]
            k = cmap[e.off]
            sub = null[k:k + e.n]
            dof = N.numeric_rank(sub) if sub.size else 0
            if eid in touched:
                st = "over"
            elif eid not in used:
                st = "unconstrained"
            elif dof == 0:
                st = "fully"
            else:
                st = "under"
            rep.entities[eid] = {"kind": e.kind, "dof": dof, "status": st}

    def _unsettled(self, comps, x0, w, x1, rep):
        comps = [c for c in comps if c[1]]
        if sum(c.rows for _, cons in comps for c in cons) <= N.SPARSE_ROWS:
            return comps
        cons = [c for _, part in comps for c in part]
        F = np.abs(System(cons, range(len(x0)), len(x0)).residual(x0, x0))
        out = []
        r = 0
        for ent_ids, part in comps:
            rows = sum(c.rows for c in part)
            reach = max(1.0, max(abs(x0[i]) for c in part for i in c.vars.tolist())) if rows else 1.0
            if rows and float(F[r:r + rows].max()) > 1e-10 * reach:
                out.append((ent_ids, part))
            r += rows
        if len(out) > 4:
            ok, xn, it, _nf = N.solve_system([c for _, part in out for c in part], x0, w, max_it=12)
            if ok:
                rep.iterations += it
                x1[:] = xn
                return []
        return out

    def sound(self, was, every=False) -> bool:
        """False when an arc, or a line beside one (with `every`, any line), turned over on the way from `was` to the present values."""
        x = self._x
        beside = {i for c in self.cons.values() for i in c.ents} if every else set()
        for e in self.ents.values():
            o = e.off
            if e.kind in ("circle", "arc") and x[o + 2] <= 1e-9 * max(1.0, abs(was[o + 2])):
                return False
            if e.kind == "arc" and x[o:o + 5] != was[o:o + 5]:
                before = was[o + 4] - was[o + 3]
                now = before % K.TAU + (x[o + 4] - x[o + 3]) - before
                if not 1e-9 < now < K.TAU - 1e-9:
                    return False
        for c in self.cons.values():
            if c.kind in ("tangent", "smooth"):
                beside.update(c.ents)
        for i in beside:
            e = self.ents[i]
            o = e.off
            if e.kind == "line" and (x[o + 2] - x[o]) * (was[o + 2] - was[o]) + (x[o + 3] - x[o + 1]) * (was[o + 3] - was[o + 1]) < (1e-9 * ((was[o + 2] - was[o]) ** 2 + (was[o + 3] - was[o + 1]) ** 2) if every else 1e-18):
                return False
        return True

    def reach(self, goals, steps=8) -> bool:
        """Take dimensions from their present size to a new one in small steps, so the shape cannot jump to its mirror image."""
        for k in range(1, steps + 1):
            was = list(self._x)
            for cid, a, b in goals:
                try:
                    rep = self.set_value(cid, a + (b - a) * k / steps, analyse=False)
                except SolverFault:
                    return False
                if not rep.ok:
                    return False
            if not self.sound(was, every=True):
                return False
        return True

    def _travel(self, analyse):
        """Move the dragged values to their goal in steps, and stop where the shape would turn over."""
        path, self.path = self.path, []
        good = list(self._x)
        t, step = 0.0, 1.0
        rep = Report()
        bad = None
        while t < 1.0 and step >= STEP_LEAST:
            goal = min(1.0, t + step)
            for i, a, b in path:
                self._x[i] = b if goal == 1.0 else a + (b - a) * goal
            got = self._solve(False)
            if got.ok and self.sound(good):
                rep, t, good = got, goal, list(self._x)
                step *= 2.0
                continue
            bad = bad or (None if got.ok else got)
            self._x = list(good)
            step /= 2.0
        if t == 0.0 and bad is not None:
            return bad
        return self._solve(True) if analyse else rep

    def solve(self, analyse=True):
        return self._travel(analyse) if self.path else self._solve(analyse)

    def _solve(self, analyse=True):
        t0 = time.perf_counter()
        rep = Report()
        x0 = self.xarray()
        w = self._weights()
        x1 = x0.copy()
        failed = []
        comps = self._components()
        for ent_ids, cons in self._unsettled(comps, x0, w, x1, rep):
            cores = []

            def doubt():
                cores.extend(N.cores(cons, x0, w))
                return bool(cores)

            ok, xn, it, nf = N.solve_system(cons, x0, w, doubt=doubt)
            rep.iterations += it
            if not ok and not cores and sum(c.rows for c in cons) > N.SPARSE_ROWS:
                doubt()
            rep.cores.extend([c.id for c in part] for part in cores)
            if ok:
                for c in cons:
                    for i in c.vars:
                        x1[i] = xn[i]
                for eid in ent_ids:
                    e = self.ents[eid]
                    x1[e.off:e.off + e.n] = xn[e.off:e.off + e.n]
            else:
                failed.append((ent_ids, cons))
        if failed:
            rep.ok = False
            seen = {}
            known = {i for part in rep.cores for i in part}
            for ent_ids, cons in failed:
                hit = [c for c in cons if c.id in known]
                for c in hit or self._probe_conflicts(cons, x0, w) or [c for c in cons if np.max(np.abs(c.fn(x0))) > 1e-9]:
                    seen[c.id] = self._label(c)
            rep.conflicts = list(seen.values())
            rep.status = "conflict"
            rep.message = "constraints could not be satisfied: " + ", ".join(
                "%s %s" % (c["name"] or c["kind"], "#%d" % c["id"]) for c in rep.conflicts)
            if analyse:
                self._analyse_all(comps, x0, rep, keep_status=True)
            rep.ms = (time.perf_counter() - t0) * 1000.0
            return rep
        rep.moved = float(np.max(np.abs(x1 - x0))) if x0.size else 0.0
        self._x = [float(v) for v in x1]
        if analyse:
            self._analyse_all(comps, x1, rep)
        rep.ms = (time.perf_counter() - t0) * 1000.0
        return rep

    def _analyse_all(self, comps, x, rep, keep_status=False):
        if sum(c.rows for c in self.cons.values()) > N.SPARSE_ROWS:
            self._analyse_wide(x, rep)
        else:
            for ent_ids, cons in comps:
                self._analyse(ent_ids, cons, x, rep)
        if keep_status:
            return
        if rep.redundant:
            rep.status = "over"
            rep.message = "redundant constraints: " + ", ".join(
                "%s #%d" % (r["name"] or r["kind"], r["id"]) for r in rep.redundant)
        elif not self.cons:
            rep.status = "unconstrained"
        elif rep.dof == 0:
            rep.status = "fully"
        else:
            rep.status = "under"
