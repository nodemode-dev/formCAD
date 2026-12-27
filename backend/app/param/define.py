"""Give a sketch the sizes it still lacks, one at a time, until nothing in it can move."""

import copy
import time

from app.param import adapt, intent, marks, ops, sketch
from app.param import store as S
from app.param import units as U
from app.solve.errors import SolverFault

SECONDS = 8.0
MOST = 400


class Definer:
    def __init__(self, d, name):
        self.d, self.name = d, name
        self.net = adapt.load(d, sketch=name)
        self.ents = [d.get(h) for h in S.members(d, S.get_sketch(d, name)) if adapt.constrainable(d.get(h))]
        self.pieces = [p for e in self.ents for p in intent.pieces(e)]
        self.rep = self.net.sk.solve()
        if not self.rep.ok or self.rep.redundant:
            raise S.ParamError("The sketch has relations that contradict or repeat each other. Settle those first.")
        self.dof = self.rep.dof
        self.next = S.next_id(d)
        self.recs = []
        self.tried = 0
        self.until = time.perf_counter() + SECONDS
        box = [v for e in self.ents for v in (e.bounds() or [])]
        self.tol = 1e-9 * max([1.0] + [abs(v) for v in box])

    @property
    def busy(self) -> bool:
        return self.dof > 0 and self.tried < MOST and time.perf_counter() < self.until

    def add(self, kind, refs) -> bool:
        """Keeps the relation when it takes away freedom and moves nothing."""
        if not self.busy:
            return False
        self.tried += 1
        sk = self.net.sk
        cid = self.next
        was = list(sk._x)
        value = None
        try:
            solid = self.net.refs(refs)
            was = list(sk._x)
            if kind in S.DIM_KINDS:
                value = float(U.format_value(sk.measure(kind, solid)))
                if value <= self.tol:
                    return False
            sk.restore(cid, kind, solid, value, None, {})
        except (SolverFault, S.ParamError):
            sk.cons.pop(cid, None)
            return False
        rep = sk.solve()
        if not rep.ok or rep.dof >= self.dof or any(r["id"] == cid for r in rep.redundant):
            sk.remove(cid)
            sk._x = was
            return False
        self.dof = rep.dof
        self.next += 1
        self.recs.append({"id": cid, "kind": kind, "refs": refs, "sketch": self.name, "label": "", "expr": "" if value is None else U.format_value(value), "value": value, "driving": True, "ctx": {}})
        return True

    def spots(self) -> list:
        rows = [([e.handle, part], p, end) for e in self.ents for part, p, end in intent.anchors(e)]
        return sorted(rows, key=lambda r: r[2])

    def base(self):
        """The point the others are measured from: the fixed one, or the lowest left corner, which then gets fixed."""
        for r in S.constraints(self.d):
            if r["kind"] == "fix" and r.get("sketch") == self.name and not r.get("dangling"):
                h, part = int(r["refs"][0][0]), r["refs"][0][1]
                ent = self.d.get(h)
                if part == "whole" and ent is not None and ent.kind != "point":
                    part = next((n for n, _p, _e in intent.anchors(ent)), part)
                p = marks.point_of(ent, part) if ent is not None else None
                if p is not None:
                    return [h, part], p
        spots = self.spots()
        if not spots:
            return None, None
        ref, p, _end = min(spots, key=lambda r: (not intent.close(r[1], (0.0, 0.0), self.tol), not r[2], round(r[1][0] + r[1][1], 6), r[1][0]))
        self.add("fix", [ref])
        return ref, p

    def radii(self) -> None:
        first = []
        for p in self.pieces:
            if p.kind == "line":
                continue
            like = next((q for q in first if q.kind == p.kind and abs(q.r - p.r) <= self.tol), None)
            if like is not None and self.add("equal", [like.ref(), p.ref()]):
                continue
            if self.add("diameter" if p.kind == "circle" else "radius", [p.ref()]):
                first.append(p)

    def overall(self) -> None:
        for way, k in (("vertical", 0), ("horizontal", 1)):
            sides = sorted((p for p in self.pieces if p.kind == "line" and intent.level(p) == way), key=lambda p: p.a[k])
            if len(sides) > 1 and sides[-1].a[k] - sides[0].a[k] > self.tol:
                self.add("distance", [sides[0].ref(), [sides[-1].h, sides[-1].ends[0]]])

    def places(self, base, at) -> None:
        placed = []
        for ref, p, end in self.spots():
            if ref == base or not self.busy:
                continue
            for k, across, kind in ((0, "vertical", "hdistance"), (1, "horizontal", "vdistance")):
                mate = next((q for q, pt in placed if abs(pt[k] - p[k]) <= self.tol), None) if not end else None
                if mate is None and abs(at[k] - p[k]) <= self.tol:
                    mate = base
                if mate is None or not self.add(across, [mate, ref]):
                    self.add(kind, [base, ref])
            if not end:
                placed.append((ref, p))

    def lengths(self) -> None:
        for p in self.pieces:
            if p.kind == "line":
                self.add("distance", [p.ref()])

    def run(self) -> None:
        base, at = self.base()
        if base is None:
            return
        self.radii()
        self.overall()
        self.places(base, at)
        self.lengths()

    def store(self) -> list:
        d = self.d
        names = []
        ops.insist(d, self.net)
        for rec in self.recs:
            if rec["kind"] in S.DIM_KINDS:
                rec["label"] = S.next_label(d, rec["kind"])
                names.append("%s = %s" % (rec["label"], rec["expr"]))
            rec["ctx"] = copy.deepcopy(self.net.sk.cons[rec["id"]].ctx)
            S.put_con(d, rec)
        if self.recs:
            ops.commit_net(d, self.net)
            ops.mark(d)
        return names


def define(d, name) -> dict:
    sketch.find(d, name)
    sketch.adopt(d)
    job = Definer(d, name)
    before = job.dof
    job.run()
    names = job.store()
    return {"sketch": name, "before": before, "dof": job.dof, "dimensions": names, "relations": len(job.recs) - len(names), "status": "fully" if job.dof == 0 and job.ents else "under"}
