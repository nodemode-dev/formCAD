import math

import numpy as np

from app.interchange.brep import evalgeo as E
from app.interchange.brep import measure
from app.interchange.brep import model as B
from app.interchange.xt.parse import XtError, parse

MM = 1000.0
FINE = 2e-8
DEPTH = 12
FAULTS = (B.BrepError, XtError, KeyError, IndexError, TypeError, ValueError, ArithmeticError, AttributeError, np.linalg.LinAlgError)

BODY, SHELL, FACE, ASSEMBLY, ATTRIBUTE, POINTERS, WORLD = 12, 13, 14, 10, 81, 74, 101
LINE, CIRCLE, ELLIPSE, INTERSECTION, TRIMMED, B_CURVE, SP_CURVE = 30, 31, 32, 38, 133, 134, 137
PLANE, CYLINDER, CONE, SPHERE, TORUS, BLEND, BOUND, OFFSET, SWEPT, SPUN, B_SURFACE = 50, 51, 52, 53, 54, 56, 59, 60, 67, 68, 124


def arr(v):
    if v is None:
        raise B.BrepError("A point is not set.")
    return np.array(v, dtype=float)


class Shapes:
    """Curves and surfaces of one part. Work is done in the file's metres; what goes out is in millimetres."""

    def __init__(self, part):
        self.part = part
        self.ce, self.se, self.sg = {}, {}, {}
        self.depth = 0
        self.fitted = 0

    def node(self, i):
        n = self.part.get(i)
        if n is None:
            raise B.BrepError("A reference leads nowhere.")
        return n

    def deeper(self, store, i, make):
        if i in store:
            return store[i]
        if self.depth >= DEPTH:
            raise B.BrepError("The geometry is nested too deeply.")
        self.depth += 1
        try:
            got = store[i] = make(self.node(i))
        finally:
            self.depth -= 1
        return got

    def nurbs_curve(self, n):
        c = self.node(n["nurbs"])
        dim = c["vertex_dim"]
        flat = np.repeat(np.array(self.node(c["knots"])["knots"], dtype=float), np.array(self.node(c["knot_mult"])["mult"], dtype=int))
        V = np.array(self.node(c["bspline_vertices"])["vertices"], dtype=float).reshape(-1, dim)
        W = None
        if c["rational"]:
            W = V[:, -1].copy()
            V = V[:, :-1] / W[:, None]
        if V.shape[1] == 2:
            V = np.concatenate([V, np.zeros((len(V), 1))], axis=1)
        return B.bspline(c["degree"], V, W, flat), bool(c["closed"] or c["periodic"])

    def nurbs_surface(self, n):
        c = self.node(n["nurbs"])
        dim, nu, nv = c["vertex_dim"], c["n_u_vertices"], c["n_v_vertices"]
        knots = lambda a, m: np.repeat(np.array(self.node(c[a])["knots"], dtype=float), np.array(self.node(c[m])["mult"], dtype=int))
        V = np.array(self.node(c["bspline_vertices"])["vertices"], dtype=float).reshape(nu, nv, dim)
        W = None
        if c["rational"]:
            W = V[:, :, -1].copy()
            V = V[:, :, :-1] / W[:, :, None]
        return B.patch(c["u_degree"], c["v_degree"], V, W, knots("u_knots", "u_knot_mult"), knots("v_knots", "v_knot_mult")), bool(c["u_closed"] or c["u_periodic"]), bool(c["v_closed"] or c["v_periodic"])

    def curve_geo(self, i):
        """A curve given by numbers, in metres, or None for one that has to be worked out."""
        n = self.node(i)
        if n.type == LINE:
            return B.Geo("line", p=arr(n["pvec"]), d=arr(n["direction"]))
        if n.type == CIRCLE:
            return B.Geo("circle", p=arr(n["centre"]), z=arr(n["normal"]), x=arr(n["x_axis"]), r=n["radius"])
        if n.type == ELLIPSE:
            return B.Geo("ellipse", p=arr(n["centre"]), z=arr(n["normal"]), x=arr(n["x_axis"]), r=n["major_radius"], r2=n["minor_radius"])
        if n.type == B_CURVE:
            return self.nurbs_curve(n)[0]
        return None

    def curve(self, i):
        return self.deeper(self.ce, i, lambda n: self._curve(i, n))

    def _curve(self, i, n):
        if n.type == B_CURVE:
            g, closed = self.nurbs_curve(n)
            return E.Spline1(g["deg"], g["poles"], g["weights"], B.flat_knots(g["knots"], g["mults"]), closed)
        if n.type == INTERSECTION:
            pts, closed = self.chart(n)
            s, C = E.cubic(self.trace(n, pts, closed), closed)
            return E.Spline1(3, C, None, np.concatenate([[s[0]], np.repeat(s, 3), [s[-1]]]), closed)
        if n.type == TRIMMED:
            return self.curve(n["basis_curve"])
        g = self.curve_geo(i)
        if g is None:
            raise B.BrepError("A curve is of a kind the reference does not describe.")
        return E.curve_of(g)

    def chart(self, n):
        """The points an intersection curve is stored with, and whether it closes."""
        pts = [arr(p) for p in self.node(n["chart"])["hvec"] if p is not None]
        ends = [self.part.get(n[k]) for k in ("start", "end")]
        closed = any(e is not None and e["type"] == "H" for e in ends)
        if closed:
            if len(pts) > 2 and float(np.linalg.norm(pts[0] - pts[-1])) > 1e-7:
                pts.append(pts[0])
        else:
            for e, at in zip(ends, (0, -1)):
                if e is not None and e["type"] == "T" and e["hvec"] and e["hvec"][0] is not None:
                    q = arr(e["hvec"][0])
                    if float(np.linalg.norm(q - pts[at])) > 1e-9:
                        pts.insert(0 if at == 0 else len(pts), q)
        if len(pts) < 2:
            raise B.BrepError("An intersection curve has no points.")
        return pts, closed

    def trace(self, n, pts, closed, tol=FINE):
        a, b = n["surface"]
        try:
            return E.trace(self.surf(a), self.surf(b), pts, tol, closed)
        except FAULTS:
            self.fitted += 1
            return pts

    def surf(self, i):
        return self.deeper(self.se, i, lambda n: self._surf(n))

    def _surf(self, n):
        t = n.type
        if t == PLANE:
            return E.Plane(arr(n["pvec"]), arr(n["normal"]), arr(n["x_axis"]))
        if t == CYLINDER:
            return E.Cone(arr(n["pvec"]), arr(n["axis"]), arr(n["x_axis"]), n["radius"])
        if t == CONE:
            return E.Cone(arr(n["pvec"]), arr(n["axis"]), arr(n["x_axis"]), n["radius"], n["sin_half_angle"] / n["cos_half_angle"])
        if t == SPHERE:
            return E.Sphere(arr(n["centre"]), arr(n["axis"]), arr(n["x_axis"]), n["radius"])
        if t == TORUS:
            return E.Torus(arr(n["centre"]), arr(n["axis"]), arr(n["x_axis"]), n["major_radius"], n["minor_radius"])
        if t == B_SURFACE:
            g, cu, cv = self.nurbs_surface(n)
            return E.Patch(g["du"], g["dv"], g["poles"], g["weights"], B.flat_knots(g["ku"], g["mu"]), B.flat_knots(g["kv"], g["mv"]), cu, cv)
        if t == SWEPT:
            return E.Swept(self.curve(n["section"]), arr(n["sweep"]))
        if t == SPUN:
            return E.Spun(self.curve(n["profile"]), arr(n["base"]), arr(n["axis"]))
        if t == OFFSET:
            return E.Offset(self.surf(n["surface"]), n["offset"] * self.sign(n["surface"]))
        if t == BLEND:
            return E.Pipe(self.curve(n["spine"]), max(abs(x) for x in n["range"]))
        if t == BOUND:
            blend = self.node(n["blend"])
            return E.Rim(self.curve(blend["spine"]), self.surf(blend["surface"][1 - (1 if n["boundary"] else 0)]))
        raise B.BrepError("A surface is of a kind the reference does not describe.")

    def sign(self, i):
        return -1.0 if self.node(i)["sense"] == "-" else 1.0

    def surface(self, i):
        """The surface in metres, and whether its normal points against the one the file means."""
        return self.deeper(self.sg, i, lambda n: self._surface(i, n))

    def _surface(self, i, n):
        t = n.type
        if t == PLANE:
            return B.Geo("plane", p=arr(n["pvec"]), z=arr(n["normal"]), x=arr(n["x_axis"])), False
        if t == CYLINDER:
            return B.Geo("cylinder", p=arr(n["pvec"]), z=arr(n["axis"]), x=arr(n["x_axis"]), r=n["radius"]), False
        if t == CONE:
            half = math.atan2(n["sin_half_angle"], n["cos_half_angle"])
            z = arr(n["axis"])
            if half < 0:
                half, z = -half, -z
            return B.Geo("cone", p=arr(n["pvec"]), z=z, x=arr(n["x_axis"]), r=n["radius"], half=half), False
        if t == SPHERE:
            return B.Geo("sphere", p=arr(n["centre"]), z=arr(n["axis"]), x=arr(n["x_axis"]), r=n["radius"]), False
        if t == TORUS:
            return B.Geo("torus", p=arr(n["centre"]), z=arr(n["axis"]), x=arr(n["x_axis"]), r=n["major_radius"], r2=n["minor_radius"]), False
        if t == B_SURFACE:
            return self.nurbs_surface(n)[0], False
        if t == SWEPT:
            g = self.curve_geo(n["section"])
            if g is None:
                raise B.BrepError("A swept surface has a section the reference does not allow.")
            return B.Geo("extrusion", curve=g, d=arr(n["sweep"])), False
        if t == SPUN:
            g = self.curve_geo(n["profile"])
            if g is None:
                raise B.BrepError("A spun surface has a profile the reference does not allow.")
            return B.Geo("revolution", curve=g, p=arr(n["base"]), z=arr(n["axis"])), True
        if t == OFFSET:
            g, back = self.surface(n["surface"])
            d = n["offset"] * self.sign(n["surface"])
            return B.Geo("offset", surface=g, dist=-d if back else d), back
        if t == BLEND:
            return self.blend(n), True
        raise B.BrepError("A face lies on a surface of a kind that cannot be written.")

    def blend(self, n, tol=5e-8):
        """The round as a spline surface: exact arcs across, a cubic along the spine."""
        spine = self.curve(n["spine"])
        backs = self.node(n["spine"])["sense"] == "-"
        ids, rng = list(n["surface"]), list(n["range"])
        if backs:
            ids.reverse()
            rng.reverse()
        supports = [self.surf(k) for k in ids]
        if spine.lo is None:
            raise B.BrepError("A round follows a line without ends.")
        closed = bool(spine.period)

        def row(t):
            c = spine.eval(t)
            a = c + unit_or(supports[0].foot(c)[0] - c) * abs(rng[0])
            b = c + unit_or(supports[1].foot(c)[0] - c) * abs(rng[1])
            r = abs(rng[0]) or abs(rng[1])
            ea, eb = unit_or(a - c), unit_or(b - c)
            half = 0.5 * math.acos(max(-1.0, min(1.0, float(ea @ eb))))
            w = math.cos(half)
            if w < 0.02:
                raise B.BrepError("A round turns too far to be written in one piece.")
            m = c + unit_or(ea + eb) * (r / w)
            return np.array([[*a, 1.0], [*(m * w), w], [*b, 1.0]])

        lo, hi, k = spine.lo, spine.hi, 8
        rows = {}
        at = lambda t: rows.setdefault(t, None) if rows.get(t) is not None else rows.__setitem__(t, row(t)) or rows[t]
        while True:
            ts = [lo + (hi - lo) * j / k for j in range(k + 1)]
            R = np.array([at(t) for t in ts])
            net = hermite_rows(np.array(ts), R, closed)
            err = 0.0
            for j in range(k):
                t = 0.5 * (ts[j] + ts[j + 1])
                q = (net[3 * j] + 3 * net[3 * j + 1] + 3 * net[3 * j + 2] + net[3 * j + 3]) / 8.0
                err = max(err, float(np.abs(q[:, :3] / q[:, 3:] - at(t)[:, :3] / at(t)[:, 3:]).max()))
            if err <= tol or k >= 256:
                break
            k *= 2
        flat = np.concatenate([[ts[0]], np.repeat(ts, 3), [ts[-1]]])
        return B.patch(3, 2, net[:, :, :3] / net[:, :, 3:], net[:, :, 3], flat, [0, 0, 0, 1, 1, 1])


def unit_or(v):
    n = float(np.linalg.norm(v))
    if n < 1e-15:
        raise B.BrepError("A round has no width.")
    return v / n


def hermite_rows(s, R, closed):
    n = len(s)
    flat = R.reshape(n, -1)
    if closed:
        w = 2
        L = s[-1] - s[0]
        F = np.concatenate([flat[n - 1 - w:n - 1], flat, flat[1:w + 1]])
        q = np.concatenate([s[n - 1 - w:n - 1] - L, s, s[1:w + 1] + L])
        D = slopes(q, F)[w:w + n]
    else:
        D = slopes(s, flat)
    out = [flat[0]]
    for k in range(n - 1):
        h = s[k + 1] - s[k]
        out += [flat[k] + D[k] * h / 3.0, flat[k + 1] - D[k + 1] * h / 3.0, flat[k + 1]]
    return np.array(out).reshape((-1,) + R.shape[1:])


def slopes(s, F):
    from app.interchange.acis import _node_d

    k = F.shape[1]
    wide = np.concatenate([F, np.zeros((len(F), (-k) % 3))], axis=1)
    return np.concatenate([_node_d(s, wide[:, j:j + 3]) for j in range(0, wide.shape[1], 3)], axis=1)[:, :k]


class Bodies(Shapes):
    def __init__(self, part, report):
        super().__init__(part)
        self.report = report
        self.verts, self.edges, self.out = {}, {}, {}

    def surface_mm(self, i):
        if i not in self.out:
            g, back = self.surface(i)
            self.out[i] = (B.scaled(g, MM), back)
        return self.out[i]

    def vertex(self, i):
        if i not in self.verts:
            self.verts[i] = B.Vertex(arr(self.node(self.node(i)["point"])["pvec"]) * MM)
        return self.verts[i]

    def edge(self, i):
        got = self.edges.get(i)
        if got is None:
            got = self.edges[i] = self._edge(self.node(i))
        if isinstance(got, Exception):
            raise got
        return got

    def _edge(self, e):
        f = self.node(e["fin"])
        g = self.part.get(f["other"]) or f
        ahead, behind = (f, g) if f["sense"] == "+" else (g, f)
        v1 = self.vertex(ahead["vertex"]) if self.part.get(ahead["vertex"]) else None
        v0 = self.vertex(behind["vertex"]) if self.part.get(behind["vertex"]) else None
        ci, same = e["curve"], True
        fin = None
        if self.part.get(ci) is None:
            fin = next((x for x in (f, g) if self.part.get(x["curve"]) is not None), None)
            if fin is None:
                raise B.BrepError("An edge has no curve.")
            ci = fin["curve"]
        c = self.node(ci)
        if c["sense"] == "-":
            same = not same
        rng = None
        if c.type == TRIMMED:
            rng = (c["parm_1"], c["parm_2"], arr(c["point_1"]), arr(c["point_2"]))
            ci = c["basis_curve"]
            c = self.node(ci)
            if c["sense"] == "-":
                same = not same
        if c.type == SP_CURVE:
            return self.on_surface(c, rng, v0, v1, fin)
        if c.type == INTERSECTION:
            return self.crossing(c, v0, v1, same)
        geo = self.curve_geo(ci)
        if geo is None:
            raise B.BrepError("An edge follows a curve of a kind that cannot be written.")
        if v0 is None or v1 is None:
            at = B.Vertex(self.curve(ci).eval(0.0 if geo.kind != "bspline" else geo["knots"][0]) * MM)
            return B.Edge(at, at, B.scaled(geo, MM), same)
        if geo.kind == "bspline":
            ev = self.curve(ci)
            if ev.period:
                a, b = ev.nearest(v0.p / MM), ev.nearest(v1.p / MM)
                a, b = (a, b) if same else (b, a)
                if v0 is v1:
                    b = a
                span = ev.hi - ev.lo
                if not (abs(a - ev.lo) < 1e-9 * span and (abs(b - ev.hi) < 1e-9 * span or v0 is v1)):
                    geo = B.segment(geo, a, b)
        return B.Edge(v0, v1, B.scaled(geo, MM), same)

    def finish(self, pts, v0, v1, closed=False):
        """An edge along points given in metres, in the direction of the edge."""
        if v0 is None or v1 is None:
            v0 = v1 = B.Vertex(pts[0] * MM)
        s, C = E.cubic(np.array(pts) * MM, closed)
        flat = np.concatenate([[s[0]], np.repeat(s, 3), [s[-1]]])
        return B.Edge(v0, v1, B.bspline(3, C, None, flat), True)

    def crossing(self, c, v0, v1, same):
        pts, closed = self.chart(c)
        if not same:
            pts = pts[::-1]
        if v0 is None or v1 is None:
            return self.finish(self.trace(c, pts, closed), None, None, closed)
        a, b = v0.p / MM, v1.p / MM
        i, j = place(pts, a), place(pts, b)
        whole = v0 is v1
        if closed and (whole or j <= i):
            run = [p for k, p in enumerate(pts[:-1]) if k > i] + [p for k, p in enumerate(pts[:-1]) if k < j]
        else:
            run = [p for k, p in enumerate(pts) if i < k < j]
        gap = 1e-7
        while run and float(np.linalg.norm(run[0] - a)) < gap:
            run.pop(0)
        while run and float(np.linalg.norm(run[-1] - b)) < gap:
            run.pop()
        return self.finish(self.trace(c, [a] + run + [b], False), v0, v1)

    def on_surface(self, c, rng, v0, v1, fin):
        base = self.surf(c["surface"])
        flat = self.curve(c["b_curve"])
        lo, hi = (rng[0], rng[1]) if rng else (flat.lo, flat.hi)
        at = lambda t: base.eval(*(flat.eval(t)[:2]))
        n, tol = 8, 5e-8
        while True:
            ts = np.linspace(lo, hi, n + 1)
            pts = [at(t) for t in ts]
            fit = E.cubic(pts)
            err = max(float(np.linalg.norm(E.bezier_mid(fit, k) - nearest_between(at, ts[k], ts[k + 1], E.bezier_mid(fit, k)))) for k in range(n))
            if err <= tol or n >= 256:
                break
            n *= 2
        if v0 is None or v1 is None:
            return self.finish(pts if fin is None or fin["sense"] == "+" else pts[::-1], None, None, True)
        a, b = v0.p / MM, v1.p / MM
        if float(np.linalg.norm(pts[0] - a) + np.linalg.norm(pts[-1] - b)) > float(np.linalg.norm(pts[0] - b) + np.linalg.norm(pts[-1] - a)):
            pts.reverse()
        pts[0], pts[-1] = a, b
        return self.finish(pts, v0, v1)

    def face(self, n):
        g, back = self.surface_mm(n["surface"])
        same = (n["sense"] == self.node(n["surface"])["sense"]) != back
        loops = []
        for _, lp in self.part.chain(n["loop"]):
            ring, start, seen = [], lp["fin"], set()
            i = start
            while i and i not in seen:
                seen.add(i)
                f = self.node(i)
                if self.part.get(f["edge"]) is None:
                    ring = None
                    break
                ring.append((self.edge(f["edge"]), f["sense"] == "+"))
                i = f["forward"]
            if ring:
                loops.append(B.Loop(ring))
            elif self.part.get(start) is not None:
                loops.append(B.Loop([], self.vertex(self.node(start)["vertex"])))
        face = B.Face(g, same, loops)
        if self.node(n["surface"]).type == BLEND and measure.faces_out(face) < 0:
            face.same = not same
        face.rgb = self.labels(n)[1]
        return face

    def values(self, i):
        n = self.part.get(i)
        return None if n is None or not n.v or not isinstance(n.v[-1], list) else n.v[-1]

    def attributes(self, n):
        for _, a in self.part.chain(n.get("attributes_groups")):
            if a.type != ATTRIBUTE:
                continue
            d = self.part.get(a["definition"])
            ident = self.values(d["identifier"]) if d is not None else None
            if ident:
                yield "".join(map(str, ident)), [self.values(k) for k in a["fields"]]

    def labels(self, n):
        name, rgb = "", None
        for key, vals in self.attributes(n):
            if key == "SDL/TYSA_COLOUR" and vals and vals[0] and len(vals[0]) >= 3:
                try:
                    rgb = tuple(min(1.0, max(0.0, float(x))) for x in vals[0][:3])
                except (TypeError, ValueError):
                    rgb = None
            elif key == "SDL/TYSA_NAME" and vals and vals[0]:
                name = name or "".join(str(x) for x in vals[0])
            elif key == "SDL/TYSA_UNAME" and vals and vals[0]:
                name = "".join(chr(x & 0xFFFF) for x in vals[0]) or name
        return name.strip("\0 "), rgb

    def body(self, n):
        from app.interchange.acisin import bbox

        kinds = {1: "solid", 2: "wire", 3: "sheet"}
        kind = kinds.get(n["body_type"], "general")
        out = B.Body()
        out.name, out.rgb = self.labels(n)
        failed, total, seen = 0, 0, set()
        for _, reg in self.part.chain(n["region"]):
            solid = reg["type"] == "S"
            shells = []
            for _, sh in self.part.chain(reg["shell"]):
                faces = []
                for field, step in (("face", "next"), ("front_face", "next_front")):
                    for i, f in self.part.chain(sh[field], step):
                        if not solid and (kind == "solid" or i in seen):
                            continue
                        seen.add(i)
                        total += 1
                        try:
                            made = self.face(f)
                        except FAULTS as err:
                            failed += 1
                            self.report.extra.setdefault("skipped_faces", []).append(str(err)[:160])
                            continue
                        if field == "front_face":
                            made.same = not made.same
                            made.loops = [B.Loop([(e, not fwd) for e, fwd in reversed(lp.edges)], lp.vertex) for lp in made.loops]
                        faces.append(made)
                if faces:
                    shells.append(B.Shell(faces, solid))
            if solid and shells:
                shells.sort(key=bbox, reverse=True)
                out.lumps.append(shells)
            else:
                out.sheets += shells
        if failed and out.lumps:
            out.sheets += [B.Shell(s.faces, False) for lump in out.lumps for s in lump]
            out.lumps = []
        if failed:
            self.report.warn("%d of %d faces of a body could not be rebuilt; the rest came in as a surface body." % (failed, total))
        if out.rgb is None:
            colours = {f.rgb for f in out.faces()}
            if len(colours) == 1:
                out.rgb = colours.pop()
        for f in out.faces():
            f.rgb = None
        out.extra["kind"] = kind
        return out


def nearest_between(f, a, b, x):
    """The point of a curve nearest to x between two parameters, by golden section."""
    g = 0.6180339887498949
    c, d = b - g * (b - a), a + g * (b - a)
    fc, fd = f(c), f(d)
    for _ in range(24):
        if float(np.linalg.norm(fc - x)) < float(np.linalg.norm(fd - x)):
            b, d, fd = d, c, fc
            c = b - g * (b - a)
            fc = f(c)
        else:
            a, c, fc = c, d, fd
            d = a + g * (b - a)
            fd = f(d)
    return fc


def place(pts, x):
    """Where a point lies along a chain of points, as an index with a fraction."""
    best = (math.inf, 0.0)
    for k in range(len(pts) - 1):
        d = pts[k + 1] - pts[k]
        t = float((x - pts[k]) @ d) / max(float(d @ d), 1e-300)
        t = min(1.0, max(0.0, t))
        q = float(np.linalg.norm(pts[k] + t * d - x))
        if q < best[0] - 1e-15:
            best = (q, k + t)
    return best[1]


def matrix(t):
    if t is None:
        return None
    R = np.array(t["rotation_matrix"], dtype=float).reshape(3, 3)
    s = t["scale"] or 1.0
    M = np.zeros((3, 4))
    M[:, :3] = R * s
    M[:, 3] = arr(t["translation_vector"]) * s * MM
    return M


def tree(data, report, name=""):
    """The product tree of an XT file or stream."""
    part = data if hasattr(data, "nodes") else parse(data)
    reader = Bodies(part, report)
    made = {}

    def bodies_of(i, depth=0):
        for k, b in part.chain(i):
            if b.type == BODY:
                yield k, b
                if depth < 8 and part.get(b.get("child")) is not None:
                    yield from bodies_of(b["child"], depth + 1)

    def node_of(i, depth=0):
        n = part.get(i)
        if n is None or depth > 32:
            return None
        if i in made:
            return made[i]
        out = None
        if n.type == BODY:
            b = reader.body(n)
            if b.lumps or b.sheets:
                out = B.Node(b.name, [b], key=("xt", id(part), i))
            else:
                report.drop("%s body without faces" % ("wire" if n["body_type"] == 2 else "empty"))
        elif n.type == ASSEMBLY:
            kids = []
            for _, inst in part.chain(n["sub_instance"], "next_in_part"):
                child = node_of(inst["part"], depth + 1)
                if child is None:
                    continue
                M = matrix(part.get(inst["transform"]))
                if M is not None:
                    det = float(np.linalg.det(M[:, :3]))
                    if abs(det - 1.0) > 1e-6:
                        report.warn("A mirrored or scaled instance is left out.")
                        continue
                label = reader.labels(inst)[0]
                kids.append(B.Node(label or child.name, child.bodies, child.children, M, child.key))
            out = B.Node(reader.labels(n)[0], [], kids, key=("xt", id(part), i))
        made[i] = out
        return out

    root = part.get(1)
    tops = []
    if root is None:
        raise XtError("The data has no root.")
    if root.type == WORLD:
        tops = [i for i, n in part.chain(root["assembly"]) if n.type == ASSEMBLY and not part.get(n["ref_instance"])]
        tops += [k for k, b in bodies_of(root["body"]) if not part.get(b["ref_instance"])]
    elif root.type == POINTERS:
        tops = [k for _, n in part.chain(1, "next_block") for k in n["entries"] if k]
    elif root.type == BODY:
        tops = [k for k, _ in bodies_of(1)]
    else:
        tops = [1]
    nodes = [x for x in (node_of(i) for i in tops) if x is not None]
    if reader.fitted:
        report.warn("%d curve%s where surfaces meet could not be followed and kept only the accuracy of the points stored in the file." % (reader.fitted, "" if reader.fitted == 1 else "s"))
    out = B.Node(name)
    for x in nodes:
        if x.children:
            out.children.append(x)
        else:
            out.bodies += x.bodies
    out.key = None
    return out, part
