"""The kernel's published shape text, for bodies of flat faces, with round holes at most. The kernel's STEP reader checks
every edge of a face against every other one, which takes minutes for a gear whose flat end has thousands of edges. Text that
already is a shape skips that. Anything else gives None and goes the ordinary way."""

import math

import numpy as np

from app.interchange.brep.model import BrepError, Edge, across, unit

LONG_LOOP = 500
TAU = 2.0 * math.pi


def heavy(body):
    """Whether a body has a loop long enough to be worth it."""
    return any(len(lp.edges) > LONG_LOOP for f in body.faces() for lp in f.loops)


def n(*v):
    return " ".join("%.17g" % float(x) for x in v)


class Text:
    def __init__(self):
        self.curves, self.flats, self.surfaces, self.shapes = [], [], [], []
        self.at, self.keep, self.rows, self.seams = {}, [], {}, {}

    def add(self, store, text):
        store.append(text)
        return len(store)

    def shape(self, kind, head, flags, kids=()):
        return self.add(self.shapes, (kind, head, flags, kids))

    def vertex(self, v):
        if id(v) not in self.at:
            self.keep.append(v)
            self.at[id(v)] = self.shape("Ve", "1e-07\n%s\n0 0\n" % n(*v.p), "0101101")
        return self.at[id(v)]

    def run(self, e):
        """The curve number, first and last parameter, and whether the edge runs along the curve."""
        g = e.curve
        a, b = (e.v0, e.v1) if e.same else (e.v1, e.v0)
        if g.kind == "line":
            d = unit(g["d"])
            c = "1 %s" % n(*g["p"], *d)
            lo, hi = float((a.p - g["p"]) @ d), float((b.p - g["p"]) @ d)
        elif g.kind in ("circle", "ellipse"):
            z, x = unit(g["z"]), across(g["z"], g["x"])
            y = np.cross(z, x)
            r2 = g.get("r2", g["r"])
            c = "%s %s %s" % ("2" if g.kind == "circle" else "3", n(*g["p"], *z, *x, *y), n(g["r"]) if g.kind == "circle" else n(g["r"], r2))
            ang = lambda v: math.atan2(float((v.p - g["p"]) @ y) / r2, float((v.p - g["p"]) @ x) / g["r"])
            lo = ang(a)
            hi = lo + TAU if a is b else ang(b)
            while hi <= lo + 1e-12:
                hi += TAU
        elif g.kind == "bspline":
            P, W = g["poles"], g["weights"]
            c = "7 %d 0  %d %d %d %s\n %s\n" % (W is not None, g["deg"], len(P), len(g["knots"]), " ".join(n(*p) + ("" if W is None else " " + n(w)) for p, w in zip(P, W if W is not None else P)), " ".join("%s %d" % (n(k), m) for k, m in zip(g["knots"], g["mults"])))
            lo, hi = g["knots"][0], g["knots"][-1]
            if float(np.linalg.norm(P[0] - a.p)) + float(np.linalg.norm(P[-1] - b.p)) > 1e-4:
                raise BrepError("part of a spline")
        else:
            raise BrepError("curve")
        if not hi > lo:
            raise BrepError("range")
        return c, lo, hi, a, b

    def edge(self, e):
        if id(e) not in self.at:
            c, lo, hi, a, b = self.run(e)
            self.keep.append(e)
            k = self.add(self.curves, c)
            row = [" 1e-07 1 1 0\n1  %d 0 %s\n" % (k, n(lo, hi))] + ["2  %d %d 0 %s\n" % (pc, s, n(lo, hi)) for pc, s in self.rows.get(id(e), ())]
            self.at[id(e)] = self.shape("Ed", "".join(row) + "0\n", "0101000", ((1, self.vertex(a)), (-1, self.vertex(b))))
        return self.at[id(e)]

    def bore(self, f):
        """A cylinder between two full rings: moves the free vertices of the rings onto one line and gives the seam."""
        g = f.surface
        z, x = unit(g["z"]), across(g["z"], g["x"])
        if len(f.loops) != 2 or any(len(lp.edges) != 1 or lp.edges[0][0].v0 is not lp.edges[0][0].v1 or lp.edges[0][0].curve.kind != "circle" for lp in f.loops):
            raise BrepError("cylinder")
        rings = [lp.edges[0][0] for lp in f.loops]
        rings.sort(key=lambda e: float((e.curve["p"] - g["p"]) @ z))
        s = self.add(self.surfaces, "2 %s" % n(*g["p"], *z, *x, *np.cross(z, x), g["r"]))
        hs = []
        for e in rings:
            h = float((e.curve["p"] - g["p"]) @ z)
            hs.append(h)
            e.v0.p = g["p"] + h * z + g["r"] * x
            _c, lo, _hi, _a, _b = self.run(e)
            turn = 1.0 if float(unit(e.curve["z"]) @ z) > 0 else -1.0
            start = -lo if turn > 0 else lo + TAU
            self.rows.setdefault(id(e), []).append((self.add(self.flats, "1 %s" % n(start, h, turn, 0)), s))
        return s, rings, hs, z

    def seam(self, s, rings, hs, z):
        c = self.add(self.curves, "1 %s" % n(*rings[0].v0.p, *z))
        p1 = self.add(self.flats, "1 %s" % n(TAU, hs[0], 0, 1))
        p0 = self.add(self.flats, "1 %s" % n(0, hs[0], 0, 1))
        H = hs[1] - hs[0]
        return self.shape("Ed", " 1e-07 1 1 0\n1  %d 0 %s\n3  %d %dCN %d 0 %s\n0\n" % (c, n(0, H), p1, p0, s, n(0, H)), "0101000", ((1, self.vertex(rings[0].v0)), (-1, self.vertex(rings[1].v0))))

    def face(self, f, bores):
        g = f.surface
        if g.kind == "cylinder":
            s, rings, hs, z = bores[id(f)]
            seam = self.seam(s, rings, hs, z)
            up = [1 if float(unit(e.curve["z"]) @ z) > 0 else -1 for e in rings]
            wires = [self.shape("Wi", "", "0101100", ((up[0], self.edge(rings[0])), (1, seam), (-up[1], self.edge(rings[1])), (-1, seam)))]
        else:
            z, x = unit(g["z"]), across(g["z"], g["x"])
            s = self.add(self.surfaces, "1 %s" % n(*g["p"], *z, *x, *np.cross(z, x)))
            wires = []
            for lp in f.loops:
                if lp.vertex is not None:
                    raise BrepError("vertex loop")
                wires.append(self.shape("Wi", "", "0101100", [((1 if fwd == e.same else -1) * (1 if f.same else -1), self.edge(e)) for e, fwd in lp.edges]))
        return self.shape("Fa", "0  1e-07 %d 0\n" % s, "0111000", [(1, w) for w in wires]), 1 if f.same else -1

    def write(self, fh, root):
        total = len(self.shapes)
        fh.write("DBRep_DrawableShape\n\nCASCADE Topology V1, (c) Matra-Datavision\nLocations 0\n")
        fh.write("Curve2ds %d\n%s" % (len(self.flats), "".join(x + "\n" for x in self.flats)))
        fh.write("Curves %d\n%s" % (len(self.curves), "".join(x + "\n" for x in self.curves)))
        fh.write("Polygon3D 0\nPolygonOnTriangulations 0\n")
        fh.write("Surfaces %d\n%s" % (len(self.surfaces), "".join(x + "\n" for x in self.surfaces)))
        fh.write("Triangulations 0\n\nTShapes %d\n" % total)
        ref = lambda sign, k: "%s%d 0 " % ("+" if sign > 0 else "-", total - k + 1)
        for kind, head, flags, kids in self.shapes:
            fh.write("%s\n%s\n%s\n%s*\n" % (kind, head, flags, "".join(ref(s, k) for s, k in kids)))
        fh.write("\n%s\n" % ref(1, root))


def write(path, body):
    """Writes one body, or gives False when it holds more than flat faces and plain round holes."""
    t = Text()
    if any(f.surface.kind not in ("plane", "cylinder") for f in body.faces()) or len(body.lumps) != 1 or body.sheets:
        return False
    try:
        bores = {id(f): t.bore(f) for f in body.faces() if f.surface.kind == "cylinder"}
        shells = []
        for sh in body.lumps[0]:
            rows = [t.face(f, bores) for f in sh.faces]
            shells.append((1, t.shape("Sh", "", "0101100", [(s, k) for k, s in rows])))
        root = t.shape("So", "", "1100000", shells)
    except BrepError:
        return False
    with open(path, "w", encoding="ascii") as fh:
        t.write(fh, root)
    return True
