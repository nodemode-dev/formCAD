"""The kernel's own STEP text back into the neutral model, for writing formats the kernel does not write. It reads what the
worker writes: millimetres, radians, one product for each body and no placements."""

import re

import numpy as np

from app.interchange.brep import model as B

TOKEN = re.compile(r"\s*(?:('(?:[^']|'')*')|(#\d+)|([-+]?\d[\d.]*(?:[Ee][-+]?\d+)?)|(\.[A-Za-z_0-9]+\.)|([A-Za-z_][A-Za-z_0-9]*)|([(),$*]))")
RECORD = re.compile(r"#(\d+)\s*=\s*((?:'(?:[^']|'')*'|[^';])*);")


class Ref(int):
    pass


def tokens(text):
    out, i, n = [], 0, len(text)
    while i < n:
        m = TOKEN.match(text, i)
        if m is None:
            if text[i:].strip():
                raise B.BrepError("The kernel's STEP text could not be read.")
            break
        i = m.end()
        s, ref, num, enum, word, mark = m.groups()
        if s is not None:
            out.append(("s", s[1:-1].replace("''", "'")))
        elif ref:
            out.append(("v", Ref(ref[1:])))
        elif num:
            out.append(("v", float(num)))
        elif enum:
            out.append(("v", enum))
        elif word:
            out.append(("w", word))
        else:
            out.append(("m", mark))
    return out


def values(toks, i):
    """The list that starts at an opening bracket, and where it ends."""
    out = []
    i += 1
    while toks[i] != ("m", ")"):
        k, v = toks[i]
        if k == "m" and v == "(":
            v, i = values(toks, i)
            out.append(v)
            continue
        if k == "w":
            v, i = values(toks, i + 1)
            out.append(v[0] if len(v) == 1 else v)
            continue
        if not (k == "m" and v == ","):
            out.append(None if k == "m" else v)
        i += 1
    return out, i + 1


class Reader:
    def __init__(self, text):
        self.rows = {int(m.group(1)): m.group(2) for m in RECORD.finditer(text)}
        self.done, self.made = {}, {}

    def get(self, i):
        if i not in self.done:
            toks = tokens(self.rows[i])
            parts, k = {}, 0
            if toks[0] == ("m", "("):
                k = 1
            first = ""
            while k < len(toks) and toks[k][0] == "w":
                name = toks[k][1]
                first = first or name
                parts[name], k = values(toks, k + 1)
            self.done[i] = (first, parts)
        return self.done[i]

    def one(self, i):
        name, parts = self.get(i)
        return name, parts[name]

    def once(self, i, make):
        if i not in self.made:
            self.made[i] = make()
        return self.made[i]

    def xyz(self, i):
        return np.array(self.one(i)[1][1], dtype=float)

    def frame(self, i):
        _n, a = self.one(i)
        z = self.xyz(a[2]) if a[2] is not None else np.array([0.0, 0.0, 1.0])
        return self.xyz(a[1]), B.unit(z), B.across(z, self.xyz(a[3]) if a[3] is not None else None)

    def curve(self, i):
        return self.once(i, lambda: self._curve(i))

    def _curve(self, i):
        name, parts = self.get(i)
        a = parts[name]
        if name in ("SURFACE_CURVE", "SEAM_CURVE"):
            return self.curve(a[1])
        if name == "TRIMMED_CURVE":
            return self.curve(a[1])
        if name == "LINE":
            return B.Geo("line", p=self.xyz(a[1]), d=self.xyz(self.one(a[2])[1][1]))
        if name in ("CIRCLE", "ELLIPSE"):
            p, z, x = self.frame(a[1])
            if name == "CIRCLE":
                return B.Geo("circle", p=p, z=z, x=x, r=a[2])
            if a[3] > a[2]:
                return B.Geo("ellipse", p=p, z=z, x=np.cross(z, x), r=a[3], r2=a[2])
            return B.Geo("ellipse", p=p, z=z, x=x, r=a[2], r2=a[3])
        if "B_SPLINE_CURVE_WITH_KNOTS" in parts:
            k = parts["B_SPLINE_CURVE_WITH_KNOTS"]
            base = parts.get("B_SPLINE_CURVE") or k[1:]
            ends = k if "B_SPLINE_CURVE" in parts else k[6:]
            w = parts.get("RATIONAL_B_SPLINE_CURVE")
            return B.bspline(int(base[0]), [self.xyz(p) for p in base[1]], w[0] if w else None, B.flat_knots(ends[1], ends[0]))
        raise B.BrepError("An edge lies on a curve of kind %s." % name.lower())

    def surface(self, i):
        return self.once(i, lambda: self._surface(i))

    def _surface(self, i):
        name, parts = self.get(i)
        a = parts[name]
        if name == "RECTANGULAR_TRIMMED_SURFACE":
            return self.surface(a[1])
        if name in ("PLANE", "CYLINDRICAL_SURFACE", "CONICAL_SURFACE", "SPHERICAL_SURFACE", "TOROIDAL_SURFACE", "DEGENERATE_TOROIDAL_SURFACE"):
            p, z, x = self.frame(a[1])
            if name == "PLANE":
                return B.Geo("plane", p=p, z=z, x=x)
            if name == "CYLINDRICAL_SURFACE":
                return B.Geo("cylinder", p=p, z=z, x=x, r=a[2])
            if name == "CONICAL_SURFACE":
                return B.Geo("cone", p=p, z=z, x=x, r=a[2], half=a[3]) if a[3] >= 0 else B.Geo("cone", p=p, z=-z, x=x, r=a[2], half=-a[3])
            if name == "SPHERICAL_SURFACE":
                return B.Geo("sphere", p=p, z=z, x=x, r=a[2])
            return B.Geo("torus", p=p, z=z, x=x, r=a[2] if name[0] == "T" or a[4] == ".T." else -a[2], r2=a[3])
        if name == "SURFACE_OF_LINEAR_EXTRUSION":
            return B.Geo("extrusion", curve=self.curve(a[1]), d=self.xyz(self.one(a[2])[1][1]))
        if name == "SURFACE_OF_REVOLUTION":
            ax = self.one(a[2])[1]
            return B.Geo("revolution", curve=self.curve(a[1]), p=self.xyz(ax[1]), z=self.xyz(ax[2]))
        if name == "OFFSET_SURFACE":
            return B.Geo("offset", surface=self.surface(a[1]), dist=a[2])
        if "B_SPLINE_SURFACE_WITH_KNOTS" in parts:
            k = parts["B_SPLINE_SURFACE_WITH_KNOTS"]
            base = parts.get("B_SPLINE_SURFACE") or k[1:]
            ends = k if "B_SPLINE_SURFACE" in parts else k[8:]
            w = parts.get("RATIONAL_B_SPLINE_SURFACE")
            return B.patch(int(base[0]), int(base[1]), [[self.xyz(p) for p in row] for row in base[2]], w[0] if w else None, B.flat_knots(ends[2], ends[0]), B.flat_knots(ends[3], ends[1]))
        raise B.BrepError("A face lies on a surface of kind %s." % name.lower())

    def vertex(self, i):
        return self.once(i, lambda: B.Vertex(self.xyz(self.one(i)[1][1])))

    def edge(self, i):
        def make():
            a = self.one(i)[1]
            return B.Edge(self.vertex(a[1]), self.vertex(a[2]), self.curve(a[3]), a[4] == ".T.")

        return self.once(i, make)

    def face(self, i):
        a = self.one(i)[1]
        loops = []
        for b in a[1]:
            _n, bound = self.one(b)
            kind, ring = self.one(bound[1])
            if kind == "VERTEX_LOOP":
                loops.append(B.Loop([], self.vertex(ring[1])))
                continue
            rows = []
            for o in ring[1]:
                oe = self.one(o)[1]
                rows.append((self.edge(oe[3]), oe[4] == ".T."))
            if bound[2] != ".T.":
                rows = [(e, not f) for e, f in reversed(rows)]
            loops.append(B.Loop(rows))
        return B.Face(self.surface(a[2]), a[3] == ".T.", loops)

    def shell(self, i, closed):
        name, a = self.one(i)
        if name == "ORIENTED_CLOSED_SHELL":
            inner = self.shell(a[2], closed)
            if a[3] != ".T.":
                turn(inner)
            return inner
        return B.Shell([self.face(f) for f in a[1]], closed and name == "CLOSED_SHELL")

    def body(self):
        out = B.Body()
        for i in self.rows:
            head = self.rows[i].lstrip()
            if head.startswith("MANIFOLD_SOLID_BREP"):
                out.lumps.append([self.shell(self.one(i)[1][1], True)])
            elif head.startswith("BREP_WITH_VOIDS"):
                a = self.one(i)[1]
                out.lumps.append([self.shell(a[1], True)] + [self.shell(s, True) for s in a[2]])
            elif head.startswith("SHELL_BASED_SURFACE_MODEL"):
                out.sheets += [self.shell(s, False) for s in self.one(i)[1][1]]
        return out


def turn(shell):
    """The same shell with every face looking the other way."""
    for f in shell.faces:
        f.same = not f.same
        f.loops = [B.Loop([(e, not fwd) for e, fwd in reversed(lp.edges)], lp.vertex) for lp in f.loops]


def read(path):
    with open(path, encoding="latin-1") as fh:
        text = fh.read()
    k = text.find("DATA;")
    return Reader(text[k + 5 :] if k >= 0 else text).body()
