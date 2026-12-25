"""Bodies as Parasolid text, schema 13006, the one whose layouts the reference lists. Programs that know only that one read them too."""

import math

import numpy as np

from app.interchange.brep import evalgeo as E
from app.interchange.brep import model as B
from app.interchange.xt.schema import BASE, fields

HEADER = """**ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz**************************
**PARASOLID !"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~0123456789**************************
**PART1;
MC=unknown;
APPL=formCAD;
FORMAT=text;
GUISE=transmit;
**PART2;
SCH=SCH_1300000_13006;
USFLD_SIZE=0;
**PART3;
**END_OF_HEADER*****************************************************************
"""
VERSION = ": TRANSMIT FILE created by modeller version 1300000"
SCHEMA = "SCH_1300000_13006"
CODE = {name: code for code, (name, _s) in BASE.items()}
LAYOUT = {code: fields(s) for code, (_n, s) in BASE.items()}
EXACT = 1e-8
LIMIT = 500.0


class Node:
    __slots__ = ("code", "v", "n")

    def __init__(self, kind, **v):
        self.code, self.v, self.n = CODE[kind], v, 0


class Curveless(B.BrepError):
    pass


def num(x):
    x = float(x)
    if not math.isfinite(x):
        raise B.BrepError("The body holds a number that is not finite.")
    if x == 0:
        return "0 "
    s = "%.17g" % x
    short = repr(x)
    s = short if len(short) < len(s) else s
    if s.endswith(".0"):
        s = s[:-2]
    return s + " "


class Part:
    def __init__(self):
        self.nodes = []
        self.loose = 0
        self.worst = 0.0

    def add(self, kind, **v):
        n = Node(kind, **v)
        self.nodes.append(n)
        return n

    def write(self, first):
        order = [first] + [n for n in self.nodes if n is not first]
        for i, n in enumerate(order, 1):
            n.n = i
        out = ["T%d %s%d %s0 " % (len(VERSION), VERSION, len(SCHEMA), SCHEMA)]
        for n in order:
            lay = LAYOUT[n.code]
            varies = lay[-1][2] == 1
            out.append("%d " % n.code)
            if varies:
                out.append("%d " % len(n.v[lay[-1][0]]))
            out.append("%d " % n.n)
            for name, code, count in lay:
                v = n.v.get(name)
                if count == 0:
                    out.append(self.one(code, v))
                else:
                    rows = list(v or ([None] * count if count > 1 else []))
                    out.append("".join(self.one(code, x) for x in rows))
        out.append("1 0 ")
        return "".join(out)

    def one(self, code, v):
        if code == "p":
            return "%d " % (v.n if v is not None else 0)
        if code == "c":
            return v or "?"
        if code == "l":
            return "T" if v else "F"
        if code in "dnut":
            return "%d " % (v or 0)
        if v is None:
            return "?"
        if code == "f":
            return num(v)
        return "".join(num(x) for x in np.asarray(v, dtype=float).ravel())


def lines(text, wide=80):
    """Breaks the stream so that no line ends in a space: a reader may drop one there."""
    out, i, n = [], 0, len(text)
    while i < n:
        j = min(n, i + wide)
        while j < n and j > i + 1 and text[j - 1] == " ":
            j -= 1
        out.append(text[i:j])
        i = j
    return "\n".join(out) + "\n"


class BodyWriter:
    def __init__(self, part, body, name, rgb):
        self.p, self.body = part, body
        self.name, self.rgb = name, rgb
        self.ids = 0
        self.surfaces, self.curves, self.points, self.edges, self.verts = [], [], [], [], []
        self.at = {}
        self.eval = {}

    def id(self):
        self.ids += 1
        return self.ids

    def geometry(self, kind, chain, **v):
        n = self.p.add(kind, node_id=self.id(), sense="+", **v)
        chain.append(n)
        return n

    def depends(self, owner, shared):
        n = self.p.add("GEOMETRIC_OWNER", owner=owner, shared_geometry=shared)
        first = shared.v.get("geometric_owner")
        if first is None:
            n.v["next"] = n.v["previous"] = n
            shared.v["geometric_owner"] = n
        else:
            last = first.v["previous"]
            last.v["next"], n.v["previous"], n.v["next"], first.v["previous"] = n, last, first, n

    def nurbs_curve(self, g):
        P, W = np.asarray(g["poles"]) / 1000.0, g["weights"]
        if W is not None:
            W = np.asarray(W)
            P = np.concatenate([P * W[:, None], W[:, None]], axis=1)
        closed = float(np.linalg.norm(np.asarray(g["poles"][0]) - np.asarray(g["poles"][-1]))) < 1e-6
        return self.p.add(
            "NURBS_CURVE", degree=g["deg"], n_vertices=len(P), vertex_dim=P.shape[1], n_knots=len(g["knots"]), knot_type=6, periodic=False, closed=closed, rational=W is not None, curve_form=1,
            bspline_vertices=self.p.add("BSPLINE_VERTICES", vertices=P.ravel().tolist()), knot_mult=self.p.add("KNOT_MULT", mult=list(g["mults"])), knots=self.p.add("KNOT_SET", knots=list(g["knots"])),
        )

    def curve(self, g, owner):
        m = lambda v: np.asarray(v, dtype=float) / 1000.0
        if g.kind == "line":
            return self.geometry("LINE", self.curves, owner=owner, pvec=m(g["p"]), direction=B.unit(g["d"]))
        if g.kind == "circle":
            return self.geometry("CIRCLE", self.curves, owner=owner, centre=m(g["p"]), normal=B.unit(g["z"]), x_axis=B.across(g["z"], g["x"]), radius=g["r"] / 1000.0)
        if g.kind == "ellipse":
            return self.geometry("ELLIPSE", self.curves, owner=owner, centre=m(g["p"]), normal=B.unit(g["z"]), x_axis=B.across(g["z"], g["x"]), major_radius=g["r"] / 1000.0, minor_radius=g["r2"] / 1000.0)
        if g.kind == "bspline":
            return self.geometry("B_CURVE", self.curves, owner=owner, nurbs=self.nurbs_curve(g))
        raise B.BrepError("A curve of kind %s cannot be written." % g.kind)

    def surface(self, g, owner):
        """The surface node and whether its natural normal is the other way than ours."""
        m = lambda v: np.asarray(v, dtype=float) / 1000.0
        k = g.kind
        if k in ("plane", "cylinder", "cone", "sphere", "torus"):
            z, x, p = B.unit(g["z"]), B.across(g["z"], g["x"]), m(g["p"])
            if k == "plane":
                return self.geometry("PLANE", self.surfaces, owner=owner, pvec=p, normal=z, x_axis=x), False
            if k == "cylinder":
                return self.geometry("CYLINDER", self.surfaces, owner=owner, pvec=p, axis=z, radius=g["r"] / 1000.0, x_axis=x), False
            if k == "cone":
                return self.geometry("CONE", self.surfaces, owner=owner, pvec=p, axis=z, radius=g["r"] / 1000.0, sin_half_angle=math.sin(g["half"]), cos_half_angle=math.cos(g["half"]), x_axis=x), False
            if k == "sphere":
                return self.geometry("SPHERE", self.surfaces, owner=owner, centre=p, radius=g["r"] / 1000.0, axis=z, x_axis=x), False
            return self.geometry("TORUS", self.surfaces, owner=owner, centre=p, axis=z, major_radius=g["r"] / 1000.0, minor_radius=g["r2"] / 1000.0, x_axis=x), False
        if k == "patch":
            P, W = np.asarray(g["poles"]) / 1000.0, g["weights"]
            if W is not None:
                W = np.asarray(W)
                P = np.concatenate([P * W[:, :, None], W[:, :, None]], axis=2)
            cu = float(np.abs(g["poles"][0] - g["poles"][-1]).max()) < 1e-6
            cv = float(np.abs(g["poles"][:, 0] - g["poles"][:, -1]).max()) < 1e-6
            q = self.p.add
            n = q(
                "NURBS_SURF", u_periodic=False, v_periodic=False, u_degree=g["du"], v_degree=g["dv"], n_u_vertices=P.shape[0], n_v_vertices=P.shape[1], u_knot_type=6, v_knot_type=6, n_u_knots=len(g["ku"]), n_v_knots=len(g["kv"]),
                rational=W is not None, u_closed=cu, v_closed=cv, surface_form=1, vertex_dim=P.shape[2], bspline_vertices=q("BSPLINE_VERTICES", vertices=P.ravel().tolist()),
                u_knot_mult=q("KNOT_MULT", mult=list(g["mu"])), v_knot_mult=q("KNOT_MULT", mult=list(g["mv"])), u_knots=q("KNOT_SET", knots=list(g["ku"])), v_knots=q("KNOT_SET", knots=list(g["kv"])),
            )
            return self.geometry("B_SURFACE", self.surfaces, owner=owner, nurbs=n), False
        if k == "extrusion":
            c = self.curve(g["curve"], self.top)
            n = self.geometry("SWEPT_SURF", self.surfaces, owner=owner, section=c, sweep=B.unit(g["d"]))
            self.depends(n, c)
            return n, False
        if k == "revolution":
            c = self.curve(g["curve"], self.top)
            n = self.geometry("SPUN_SURF", self.surfaces, owner=owner, profile=c, base=m(g["p"]), axis=B.unit(g["z"]))
            self.depends(n, c)
            return n, True
        if k == "offset":
            inner, back = self.surface(g["surface"], self.top)
            n = self.geometry("OFFSET_SURF", self.surfaces, owner=owner, check="U", true_offset=False, surface=inner, offset=(-1 if back else 1) * g["dist"] / 1000.0)
            self.depends(n, inner)
            return n, back
        raise B.BrepError("A surface of kind %s cannot be written." % k)

    def off(self, g, surface):
        """How far an edge strays from a surface, in metres."""
        ev = self.eval
        for x, make in ((g, E.curve_of), (surface, E.surface_of)):
            if id(x) not in ev:
                ev[id(x)] = make(x)
        return ev[id(g)], ev[id(surface)]

    def stray(self, e, f):
        try:
            c, s = self.off(e.curve, f.surface)
            t0, t1 = c.nearest(e.v0.p), c.nearest(e.v1.p)
            if e.curve.kind == "line":
                return
            if e.v0 is e.v1 or t1 == t0:
                t1 = t0 + (c.period or 0.0)
            if c.period and (t1 < t0) == e.same:
                t1 += c.period if e.same else -c.period
            for k in (0.21, 0.5, 0.83):
                p = c.eval(t0 + k * (t1 - t0))
                q, _n = s.foot(p)
                self.p.worst = max(self.p.worst, float(np.linalg.norm(p - q)) / 1000.0)
        except (B.BrepError, ArithmeticError, ValueError, np.linalg.LinAlgError):
            return

    def vertex(self, v):
        if id(v) not in self.at:
            p = np.asarray(v.p, dtype=float) / 1000.0
            if float(np.abs(p).max()) > LIMIT:
                raise B.BrepError("The body reaches further than 500 m from the origin, which the format does not allow.")
            n = self.p.add("VERTEX", node_id=self.id(), owner=self.top)
            n.v["point"] = self.geometry("POINT", self.points, owner=n, pvec=p)
            del n.v["point"].v["sense"]
            self.at[id(v)] = n
            self.verts.append(n)
        return self.at[id(v)]

    def edge(self, e, ring):
        if id(e) not in self.at:
            n = self.p.add("EDGE", node_id=self.id(), owner=self.top)
            n.v["curve"] = self.curve(e.curve, n)
            n.v["curve"].v["sense"] = "+" if e.same else "-"
            v0, v1 = (None, None) if ring else (self.vertex(e.v0), self.vertex(e.v1))
            self.at[id(e)] = (n, v0, v1, [])
            self.edges.append(n)
        return self.at[id(e)]

    def fin(self, e, forward, loop, ring):
        n, v0, v1, fins = self.edge(e, ring)
        f = self.p.add("FIN", loop=loop, edge=n, sense="+" if forward else "-", vertex=v1 if forward else v0)
        fins.append(f)
        return f

    def face(self, f, back, front):
        n = self.p.add("FACE", node_id=self.id(), shell=back, front_shell=front, sense="+")
        surf, flip = self.surface(f.surface, n)
        n.v["surface"] = surf
        n.v["sense"] = "+" if f.same != flip else "-"
        last = None
        for ring, vertex in cut(f):
            lp = self.p.add("LOOP", node_id=self.id(), face=n)
            if ring:
                fins = [self.fin(e, fwd, lp, id(e) in self.rings) for e, fwd in ring]
                for a, b in zip(fins, fins[1:] + fins[:1]):
                    a.v["forward"], b.v["backward"] = b, a
                for e, _fwd in ring:
                    self.stray(e, f)
            else:
                g = self.p.add("FIN", loop=lp, vertex=self.vertex(vertex), sense="+")
                g.v["forward"] = g.v["backward"] = g
                fins = [g]
            lp.v["fin"] = fins[0]
            if last is None:
                n.v["loop"] = lp
            else:
                last.v["next"] = lp
            last = lp
        return n

    def write(self):
        """The body node with everything it holds."""
        b = self.body
        add = self.p.add
        self.top = top = add("BODY", res_size=1000.0, res_linear=1e-8, state=1, body_type=1 if b.lumps else 3, nom_geom_state=1)
        uses = {}
        for f in b.faces():
            for ring, _v in cut(f):
                for e, _fwd in ring:
                    for v in (e.v0, e.v1):
                        uses.setdefault(id(v), set()).add(id(e))
        for f in b.faces():
            for _r, v in cut(f):
                if v is not None:
                    uses.setdefault(id(v), set()).update((0, -1))
        self.rings = {id(e) for f in b.faces() for ring, _v in cut(f) for e, _d in ring if e.v0 is e.v1 and len(uses[id(e.v0)]) == 1}
        regions = [add("REGION", node_id=self.id(), body=top, type="V")]
        voids = lambda r: add("SHELL", node_id=self.id(), region=r)
        outside = regions[0]
        faces = []

        def hang(region, shell):
            if region.v.get("shell") is None:
                region.v["shell"] = shell
            else:
                s = region.v["shell"]
                while s.v.get("next") is not None:
                    s = s.v["next"]
                s.v["next"] = shell

        for lump in b.lumps:
            solid = add("REGION", node_id=self.id(), body=top, type="S")
            regions.append(solid)
            for k, sh in enumerate(lump):
                if k:
                    hole = add("REGION", node_id=self.id(), body=top, type="V")
                    regions.append(hole)
                inner = voids(solid)
                inner.v["body"] = top
                outer = voids(outside if k == 0 else hole)
                hang(solid, inner)
                hang(outside if k == 0 else hole, outer)
                top.v.setdefault("shell", inner)
                rows = [self.face(f, inner, outer) for f in sh.faces]
                chain(rows, "next", "previous")
                chain(rows, "next_front", "previous_front")
                inner.v["face"], outer.v["front_face"] = rows[0], rows[0]
                faces += rows
        if not b.lumps:
            for sh in b.sheets:
                s = voids(outside)
                s.v["body"] = top
                hang(outside, s)
                top.v.setdefault("shell", s)
                rows = [self.face(f, s, s) for f in sh.faces]
                chain(rows, "next", "previous")
                chain(rows, "next_front", "previous_front")
                s.v["face"] = s.v["front_face"] = rows[0]
                faces += rows
        chain(regions, "next", "previous")
        top.v["region"] = outside
        for n, _v0, _v1, fins in [x for x in self.at.values() if isinstance(x, tuple)]:
            self.close_edge(n, _v0, _v1, fins, bool(b.lumps))
        for rows, field in ((self.surfaces, "boundary_surface"), (self.curves, "boundary_curve"), (self.points, "boundary_point"), (self.edges, "edge"), (self.verts, "vertex")):
            chain(rows, "next", "previous")
            top.v[field] = rows[0] if rows else None
        for f in [n for n in self.p.nodes if n.code == CODE["FIN"] and n.v.get("vertex") is not None and n.v.get("loop") is not None]:
            v = f.v["vertex"]
            if v.v.get("owner") is top:
                f.v["next_at_vx"], v.v["fin"] = v.v.get("fin"), f
        self.attributes(top, faces)
        top.v["highest_node_id"] = self.ids
        return top

    def close_edge(self, n, v0, v1, fins, solid):
        ahead = [f for f in fins if f.v["sense"] == "+"]
        behind = [f for f in fins if f.v["sense"] == "-"]
        if solid and (len(ahead) != 1 or len(behind) != 1):
            raise B.BrepError("The solid is not closed: an edge does not join exactly two faces.")
        for rows, sense, v in ((ahead, "+", v1), (behind, "-", v0)):
            if not rows:
                rows.append(self.p.add("FIN", edge=n, sense=sense, vertex=v))
        ring = [f for pair in zip(ahead, behind) for f in pair]
        for a, b in zip(ring, ring[1:] + ring[:1]):
            a.v["other"] = b
        n.v["fin"] = ahead[0]

    def attributes(self, top, faces):
        heads = []
        if self.rgb:
            d = self.definition("SDL/TYSA_COLOUR", 8001, (4, 6), 2)
            prev = None
            for f in faces:
                a = self.p.add("ATTRIBUTE", node_id=self.id(), definition=d, owner=f, previous_of_type=prev, fields=[self.p.add("REAL_VALUES", values=[float(x) for x in self.rgb[:3]])])
                f.v["attributes_groups"] = a
                if prev is None:
                    heads.append(a)
                else:
                    prev.v["next_of_type"] = a
                prev = a
        name = "".join(c for c in str(self.name or "") if 32 <= ord(c) < 127)[:200]
        if name:
            d = self.definition("SDL/TYSA_NAME", 8017, tuple(range(13)), 3)
            a = self.p.add("ATTRIBUTE", node_id=self.id(), definition=d, owner=top, fields=[self.p.add("CHAR_VALUES", values=list(name))])
            top.v["attributes_groups"] = a
            heads.append(a)
        if heads:
            block = self.p.add("POINTER_LIS_BLOCK", n_entries=len(heads), entries=heads + [None] * (20 - len(heads)))
            top.v["attribute_chains"] = self.p.add("LIST", owner=top, list_type=4, list_length=len(heads), block_length=20, size_of_entry=8, list_block=block, finger_block=block, finger_index=1, notransmit=True)

    def definition(self, name, number, owners, kind):
        known = getattr(self.p, "defs", None)
        if known is None:
            known = self.p.defs = {}
        if name not in known:
            known[name] = self.p.add("ATTRIB_DEF", identifier=self.p.add("ATT_DEF_ID", string=list(name)), type_id=number, actions=[0, 0, 0, 0, 3, 5, 0, 0], legal_owners=[i in owners for i in range(14)], fields=[kind])
        return known[name]


def chain(rows, ahead, back):
    for a, b in zip(rows, rows[1:]):
        a.v[ahead], b.v[back] = b, a


def cut(f):
    """The loops of a face without seams: an edge a loop runs both ways closes a surface on itself, which the format does not
    need. Taking it out splits the loop. What is left of nothing is a point at the tip of a cone."""
    if f.surface.kind == "patch":
        for lp in f.loops:
            yield lp.edges, lp.vertex
        return
    for lp in f.loops:
        if lp.vertex is not None:
            if f.surface.kind == "cone":
                yield [], lp.vertex
            continue
        rows = list(lp.edges)
        seen = {}
        for e, _d in rows:
            seen[id(e)] = seen.get(id(e), 0) + 1
        if max(seen.values()) < 2:
            yield rows, None
            continue
        start = next(i for i, (e, _d) in enumerate(rows) if seen[id(e)] > 1)
        rows = rows[start:] + rows[:start]
        run = []
        for i, (e, d) in enumerate(rows):
            if seen[id(e)] < 2:
                run.append((e, d))
                continue
            if run:
                yield run, None
                run = []
            nxt = rows[(i + 1) % len(rows)]
            if nxt[0] is e and f.surface.kind == "cone":
                v = e.v1 if d else e.v0
                slope = math.tan(f.surface["half"])
                h = float((v.p - f.surface["p"]) @ B.unit(f.surface["z"]))
                if abs(f.surface["r"] + h * slope) < 1e-4:
                    yield [], v
        if run:
            yield run, None


def text(bodies):
    """Text for a list of (body, name, colour), and how far the worst edge strays from its faces, in metres."""
    part = Part()
    tops = [BodyWriter(part, b, name, rgb).write() for b, name, rgb in bodies]
    first = tops[0] if len(tops) == 1 else part.add("POINTER_LIS_BLOCK", n_entries=len(tops), entries=tops)
    return HEADER + lines(part.write(first)), part.worst
