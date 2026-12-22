import math
import re

import numpy as np

from app.interchange.brep.model import BrepError, across, unit

HEAD = """ISO-10303-21;
HEADER;
FILE_DESCRIPTION(('formCAD exchange'),'2;1');
FILE_NAME('%s','2000-01-01T00:00:00',(''),(''),'formCAD','formCAD','');
FILE_SCHEMA(('AUTOMOTIVE_DESIGN { 1 0 10303 214 1 1 1 1 }'));
ENDSEC;
DATA;
"""

UNITS = {"mm": (".MILLI.", 1.0), "cm": (".CENTI.", 10.0), "m": ("$", 1000.0), "um": (".MICRO.", 0.001), "in": ("INCH", 25.4), "ft": ("FOOT", 304.8)}


def real(x):
    x = float(x)
    if not math.isfinite(x) or abs(x) > 1e12:
        raise BrepError("The geometry holds numbers out of range.")
    if x == 0:
        return "0."
    s = repr(x).upper()
    if "." not in s:
        s = s.replace("E", ".E") if "E" in s else s + "."
    return s


def text(s):
    out = []
    for c in str(s)[:200]:
        o = ord(c)
        if c == "'":
            out.append("''")
        elif c == "\\":
            out.append("\\\\")
        elif 32 <= o < 127:
            out.append(c)
        elif o < 0x10000:
            out.append("\\X2\\%04X\\X0\\" % o)
        else:
            out.append("\\X4\\%08X\\X0\\" % o)
    return "'" + "".join(out) + "'"


def ints(v):
    return "(" + ",".join(str(int(x)) for x in v) + ")"


def reals(v):
    return "(" + ",".join(real(x) for x in v) + ")"


class Writer:
    def __init__(self, fh, name="part", tol=1e-5, unit_name="mm"):
        self.fh = fh
        self.k = 1.0 / UNITS[unit_name][1]
        self.n = 0
        self.geo = {}
        self.keep = []
        self.styles = {}
        self.layers = {}
        self.styled = []
        fh.write(HEAD % re.sub(r"[^A-Za-z0-9 ._-]", "_", name)[:80])
        u1 = self.length_unit(unit_name)
        u2 = self.put("(NAMED_UNIT(*)PLANE_ANGLE_UNIT()SI_UNIT($,.RADIAN.))")
        u3 = self.put("(NAMED_UNIT(*)SI_UNIT($,.STERADIAN.)SOLID_ANGLE_UNIT())")
        u4 = self.put("UNCERTAINTY_MEASURE_WITH_UNIT(LENGTH_MEASURE(%s),#%d,'distance_accuracy_value','')" % (real(tol * self.k), u1))
        self.ctx = self.put("(GEOMETRIC_REPRESENTATION_CONTEXT(3)GLOBAL_UNCERTAINTY_ASSIGNED_CONTEXT((#%d))GLOBAL_UNIT_ASSIGNED_CONTEXT((#%d,#%d,#%d))REPRESENTATION_CONTEXT('',''))" % (u4, u1, u2, u3))
        self.app = self.put("APPLICATION_CONTEXT('core data for automotive mechanical design processes')")
        self.put("APPLICATION_PROTOCOL_DEFINITION('international standard','automotive_design',2000,#%d)" % self.app)
        self.pctx = self.put("PRODUCT_CONTEXT('',#%d,'mechanical')" % self.app)
        self.dctx = self.put("PRODUCT_DEFINITION_CONTEXT('part definition',#%d,'design')" % self.app)

    def length_unit(self, name):
        word, mm = UNITS[name]
        if word.startswith("."):
            return self.put("(LENGTH_UNIT()NAMED_UNIT(*)SI_UNIT(%s,.METRE.))" % word)
        if word == "$":
            return self.put("(LENGTH_UNIT()NAMED_UNIT(*)SI_UNIT($,.METRE.))")
        base = self.put("(LENGTH_UNIT()NAMED_UNIT(*)SI_UNIT(.MILLI.,.METRE.))")
        ex = self.put("DIMENSIONAL_EXPONENTS(1.,0.,0.,0.,0.,0.,0.)")
        m = self.put("LENGTH_MEASURE_WITH_UNIT(LENGTH_MEASURE(%s),#%d)" % (real(mm), base))
        return self.put("(CONVERSION_BASED_UNIT('%s',#%d)LENGTH_UNIT()NAMED_UNIT(#%d))" % (word, m, ex))

    def put(self, body):
        self.n += 1
        self.fh.write("#%d=%s;\n" % (self.n, body))
        return self.n

    def once(self, obj, make):
        got = self.geo.get(id(obj))
        if got is None:
            got = make()
            self.geo[id(obj)] = got
            self.keep.append(obj)
        return got

    def point(self, p):
        return self.put("CARTESIAN_POINT('',(%s,%s,%s))" % (real(p[0] * self.k), real(p[1] * self.k), real(p[2] * self.k)))

    def size(self, x):
        return real(x * self.k)

    def direction(self, d):
        d = unit(d)
        return self.put("DIRECTION('',(%s,%s,%s))" % (real(d[0]), real(d[1]), real(d[2])))

    def frame(self, p, z, x):
        z = unit(z)
        return self.put("AXIS2_PLACEMENT_3D('',#%d,#%d,#%d)" % (self.point(p), self.direction(z), self.direction(across(z, x))))

    def curve(self, g):
        return self.once(g, lambda: self._curve(g))

    def _curve(self, g):
        k = g.kind
        if k == "line":
            v = self.put("VECTOR('',#%d,1.)" % self.direction(g["d"]))
            return self.put("LINE('',#%d,#%d)" % (self.point(g["p"]), v))
        if k == "circle":
            return self.put("CIRCLE('',#%d,%s)" % (self.frame(g["p"], g["z"], g["x"]), self.size(g["r"])))
        if k == "ellipse":
            return self.put("ELLIPSE('',#%d,%s,%s)" % (self.frame(g["p"], g["z"], g["x"]), self.size(g["r"]), self.size(g["r2"])))
        if k == "bspline":
            pts = "(" + ",".join("#%d" % self.point(p) for p in g["poles"]) + ")"
            base = "%d,%s,.UNSPECIFIED.,.F.,.F." % (g["deg"], pts)
            ends = "%s,%s,.UNSPECIFIED." % (ints(g["mults"]), reals(g["knots"]))
            if g["weights"] is None:
                return self.put("B_SPLINE_CURVE_WITH_KNOTS('',%s,%s)" % (base, ends))
            return self.put("(BOUNDED_CURVE()B_SPLINE_CURVE(%s)B_SPLINE_CURVE_WITH_KNOTS(%s)CURVE()GEOMETRIC_REPRESENTATION_ITEM()RATIONAL_B_SPLINE_CURVE(%s)REPRESENTATION_ITEM(''))" % (base, ends, reals(g["weights"])))
        raise BrepError("A curve of kind %s cannot be written." % k)

    def surface(self, g):
        return self.once(g, lambda: self._surface(g))

    def _surface(self, g):
        k = g.kind
        if k in ("plane", "cylinder", "cone", "sphere", "torus"):
            f = self.frame(g["p"], g["z"], g["x"])
            if k == "plane":
                return self.put("PLANE('',#%d)" % f)
            if k == "cylinder":
                return self.put("CYLINDRICAL_SURFACE('',#%d,%s)" % (f, self.size(g["r"])))
            if k == "cone":
                return self.put("CONICAL_SURFACE('',#%d,%s,%s)" % (f, self.size(g["r"]), real(g["half"])))
            if k == "sphere":
                return self.put("SPHERICAL_SURFACE('',#%d,%s)" % (f, self.size(g["r"])))
            if abs(g["r"]) <= g["r2"]:
                return self.put("DEGENERATE_TOROIDAL_SURFACE('',#%d,%s,%s,%s)" % (f, self.size(abs(g["r"])), self.size(g["r2"]), ".T." if g["r"] > 0 else ".F."))
            return self.put("TOROIDAL_SURFACE('',#%d,%s,%s)" % (f, self.size(g["r"]), self.size(g["r2"])))
        if k == "patch":
            rows = "(" + ",".join("(" + ",".join("#%d" % self.point(p) for p in row) + ")" for row in g["poles"]) + ")"
            base = "%d,%d,%s,.UNSPECIFIED.,.F.,.F.,.F." % (g["du"], g["dv"], rows)
            ends = "%s,%s,%s,%s,.UNSPECIFIED." % (ints(g["mu"]), ints(g["mv"]), reals(g["ku"]), reals(g["kv"]))
            if g["weights"] is None:
                return self.put("B_SPLINE_SURFACE_WITH_KNOTS('',%s,%s)" % (base, ends))
            w = "(" + ",".join(reals(r) for r in g["weights"]) + ")"
            return self.put("(BOUNDED_SURFACE()B_SPLINE_SURFACE(%s)B_SPLINE_SURFACE_WITH_KNOTS(%s)GEOMETRIC_REPRESENTATION_ITEM()RATIONAL_B_SPLINE_SURFACE(%s)REPRESENTATION_ITEM('')SURFACE())" % (base, ends, w))
        if k == "extrusion":
            v = self.put("VECTOR('',#%d,1.)" % self.direction(g["d"]))
            return self.put("SURFACE_OF_LINEAR_EXTRUSION('',#%d,#%d)" % (self.curve(g["curve"]), v))
        if k == "revolution":
            ax = self.put("AXIS1_PLACEMENT('',#%d,#%d)" % (self.point(g["p"]), self.direction(g["z"])))
            return self.put("SURFACE_OF_REVOLUTION('',#%d,#%d)" % (self.curve(g["curve"]), ax))
        if k == "offset":
            return self.put("OFFSET_SURFACE('',#%d,%s,.F.)" % (self.surface(g["surface"]), self.size(g["dist"])))
        raise BrepError("A surface of kind %s cannot be written." % k)

    def vertex(self, v):
        return self.once(v, lambda: self.put("VERTEX_POINT('',#%d)" % self.point(v.p)))

    def edge(self, e):
        return self.once(e, lambda: self.put("EDGE_CURVE('',#%d,#%d,#%d,%s)" % (self.vertex(e.v0), self.vertex(e.v1), self.curve(e.curve), ".T." if e.same else ".F.")))

    def face(self, f):
        bounds = []
        for lp in f.loops:
            if lp.vertex is not None:
                ring = self.put("VERTEX_LOOP('',#%d)" % self.vertex(lp.vertex))
            else:
                ring = self.put("EDGE_LOOP('',(%s))" % ",".join("#%d" % self.put("ORIENTED_EDGE('',*,*,#%d,%s)" % (self.edge(e), ".T." if fwd else ".F.")) for e, fwd in lp.edges))
            bounds.append(self.put("FACE_BOUND('',#%d,.T.)" % ring))
        n = self.put("ADVANCED_FACE(%s,(%s),#%d,%s)" % (text(f.name), ",".join("#%d" % b for b in bounds), self.surface(f.surface), ".T." if f.same else ".F."))
        if f.rgb:
            self.styled.append((n, tuple(f.rgb)))
        return n

    def shell(self, s, closed):
        return self.put("%s('',(%s))" % ("CLOSED_SHELL" if closed else "OPEN_SHELL", ",".join("#%d" % self.face(f) for f in s.faces)))

    def body_items(self, b):
        """The representation items of a body and the word for the representation that holds them."""
        items = []
        for lump in b.lumps:
            outer = self.shell(lump[0], True)
            if len(lump) > 1:
                voids = ",".join("#%d" % self.put("ORIENTED_CLOSED_SHELL('',*,#%d,.T.)" % self.shell(s, True)) for s in lump[1:])
                items.append(self.put("BREP_WITH_VOIDS(%s,#%d,(%s))" % (text(b.name), outer, voids)))
            else:
                items.append(self.put("MANIFOLD_SOLID_BREP(%s,#%d)" % (text(b.name), outer)))
        if b.sheets:
            items.append(self.put("SHELL_BASED_SURFACE_MODEL(%s,(%s))" % (text(b.name), ",".join("#%d" % self.shell(s, False) for s in b.sheets))))
        if b.rgb:
            self.styled.extend((i, tuple(b.rgb)) for i in items)
        if b.layer:
            self.layers.setdefault(b.layer, []).extend(items)
        word = "ADVANCED_BREP_SHAPE_REPRESENTATION" if not b.sheets else "MANIFOLD_SURFACE_SHAPE_REPRESENTATION" if not b.lumps else "SHAPE_REPRESENTATION"
        return items, word

    def product(self, name, items, word):
        origin = self.frame((0, 0, 0), (0, 0, 1), (1, 0, 0))
        rep = self.put("%s('',(%s),#%d)" % (word, ",".join("#%d" % i for i in [origin] + items), self.ctx))
        p = self.put("PRODUCT(%s,%s,'',(#%d))" % (text(name), text(name), self.pctx))
        self.put("PRODUCT_RELATED_PRODUCT_CATEGORY('part',$,(#%d))" % p)
        f = self.put("PRODUCT_DEFINITION_FORMATION('','',#%d)" % p)
        d = self.put("PRODUCT_DEFINITION('design','',#%d,#%d)" % (f, self.dctx))
        s = self.put("PRODUCT_DEFINITION_SHAPE('','',#%d)" % d)
        self.put("SHAPE_DEFINITION_REPRESENTATION(#%d,#%d)" % (s, rep))
        return d, rep, origin

    def place(self, parent, child, name, matrix, serial):
        pd, prep, _po = parent
        cd, crep, corg = child
        m = np.eye(4)[:3] if matrix is None else np.asarray(matrix, dtype=float)
        target = self.frame(m[:, 3], m[:, 2], m[:, 0])
        t = self.put("ITEM_DEFINED_TRANSFORMATION('','',#%d,#%d)" % (corg, target))
        r = self.put("(REPRESENTATION_RELATIONSHIP('','',#%d,#%d)REPRESENTATION_RELATIONSHIP_WITH_TRANSFORMATION(#%d)SHAPE_REPRESENTATION_RELATIONSHIP())" % (crep, prep, t))
        u = self.put("NEXT_ASSEMBLY_USAGE_OCCURRENCE('%d',%s,'',#%d,#%d,$)" % (serial, text(name), pd, cd))
        s = self.put("PRODUCT_DEFINITION_SHAPE('','',#%d)" % u)
        self.put("CONTEXT_DEPENDENT_SHAPE_REPRESENTATION(#%d,#%d)" % (r, s))

    def close(self):
        for item, rgb in self.styled:
            if rgb not in self.styles:
                c = self.put("COLOUR_RGB('',%s,%s,%s)" % tuple(real(min(1.0, max(0.0, x))) for x in rgb))
                fc = self.put("FILL_AREA_STYLE_COLOUR('',#%d)" % c)
                fa = self.put("FILL_AREA_STYLE('',(#%d))" % fc)
                sf = self.put("SURFACE_STYLE_FILL_AREA(#%d)" % fa)
                ss = self.put("SURFACE_SIDE_STYLE('',(#%d))" % sf)
                su = self.put("SURFACE_STYLE_USAGE(.BOTH.,#%d)" % ss)
                self.styles[rgb] = self.put("PRESENTATION_STYLE_ASSIGNMENT((#%d))" % su)
        rows = [self.put("STYLED_ITEM('',(#%d),#%d)" % (self.styles[rgb], item)) for item, rgb in self.styled]
        if rows:
            self.put("MECHANICAL_DESIGN_GEOMETRIC_PRESENTATION_REPRESENTATION('',(%s),#%d)" % (",".join("#%d" % r for r in rows), self.ctx))
        for name, items in self.layers.items():
            self.put("PRESENTATION_LAYER_ASSIGNMENT(%s,'',(%s))" % (text(name), ",".join("#%d" % i for i in items)))
        self.fh.write("ENDSEC;\nEND-ISO-10303-21;\n")


def write(path, root, tol=1e-5, unit_name="mm"):
    """Writes a product tree as STEP text. Shared parts (same key) are written once and placed many times. Returns the
    number of bodies written."""
    with open(path, "w", encoding="ascii") as fh:
        w = Writer(fh, root.name or "part", tol, unit_name)
        made, count, serial = {}, 0, 0

        def part(node):
            nonlocal count, serial
            if node.key is not None and node.key in made:
                return made[node.key]
            solid = [b for b in node.bodies if b.lumps or b.sheets]
            count += len(solid)
            if len(solid) == 1 and not node.children:
                got = w.product(solid[0].name or node.name, *w.body_items(solid[0]))
            else:
                kids = [(w.product(b.name or node.name, *w.body_items(b)), b.name or node.name, None) for b in solid]
                for c in node.children:
                    g = part(c)
                    if g is not None:
                        kids.append((g, c.name, c.matrix))
                if not kids:
                    return None
                got = w.product(node.name, [], "SHAPE_REPRESENTATION")
                for g, name, matrix in kids:
                    serial += 1
                    w.place(got, g, name, matrix, serial)
            if node.key is not None:
                made[node.key] = got
            return got

        part(root)
        w.close()
    return count
