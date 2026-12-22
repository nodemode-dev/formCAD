import math
import time

import numpy as np

from app.interchange import acis
from app.interchange.brep import model as B
from app.interchange.errors import InterchangeError

MAX_BYTES = 512 * 1024 * 1024
WORK_SECONDS = 180.0


def load(path):
    with open(path, "rb") as fh:
        raw = fh.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise InterchangeError("The file is larger than 512 MB.", "toobig")
    try:
        if acis.is_sab(raw):
            return acis.parse_sab(raw)
        text = raw.decode("utf-8-sig", "surrogateescape").encode("utf-8", "surrogateescape").decode("latin-1")
        if not text.lstrip()[:1].isdigit():
            raise acis.AcisError("The SAT header is damaged.")
        return acis.parse_sat(text)
    except acis.AcisError as err:
        raise InterchangeError("The ACIS file cannot be read: %s" % err, "damaged")
    except (ValueError, IndexError, OverflowError, RecursionError):
        raise InterchangeError("The ACIS file is damaged and cannot be read.", "damaged")


def bbox(shell):
    pts = [e.v0.p for f in shell.faces for lp in f.loops for e, _ in lp.edges] + [e.v1.p for f in shell.faces for lp in f.loops for e, _ in lp.edges]
    for f in shell.faces:
        s = f.surface
        if s.kind in ("sphere", "torus"):
            r = s["r"] if s.kind == "sphere" else abs(s["r"]) + s["r2"]
            pts += [s["p"] - r, s["p"] + r]
    if not pts:
        return 0.0
    a = np.array(pts)
    return float(np.linalg.norm(a.max(axis=0) - a.min(axis=0)))


class Reader:
    def __init__(self, m, scale, report):
        self.m = m
        self.k = scale
        self.report = report
        self.curves, self.surfaces, self.verts, self.edges = {}, {}, {}, {}

    def at(self, p, tr):
        p = np.asarray(p, dtype=float)
        if tr is not None:
            a, t, s = tr
            p = (p @ a) * s + t
        return p * self.k

    def along(self, d, tr):
        return np.asarray(d, dtype=float) if tr is None else np.asarray(d, dtype=float) @ tr[0]

    def size(self, x, tr):
        return x * self.k * (1.0 if tr is None else tr[2])

    def curve(self, ci, tr):
        """The curve in millimetres, and whether it runs against the record it came from."""
        got = self.curves.get(ci)
        if got is None:
            c = acis.read_curve(self.m, ci) if ci >= 0 else None
            if isinstance(c, acis.Straight):
                got = (B.Geo("line", p=self.at(c.root, tr), d=B.unit(self.along(c.d, tr))), False)
            elif isinstance(c, acis.Ellipse):
                got = (self.ring(c, tr), False)
            elif isinstance(c, acis.BsCurve):
                P = c.P / c.w[:, None]
                got = (B.bspline(c.p, [self.at(p, tr) for p in P], c.w if c.bs["rational"] else None, c.U), bool(c.reverse))
            else:
                raise B.BrepError("An edge has no curve that can be used.")
            self.curves[ci] = got
        return got

    def ring(self, c, tr):
        z = self.along(c.n, tr)
        if tr is not None and np.linalg.det(tr[0]) < 0:
            z = -z
        a, b = self.size(c.r, tr), self.size(c.r * c.ratio, tr)
        x = self.along(c.e1, tr)
        p = self.at(c.c, tr)
        if abs(a - b) <= 1e-9 * a:
            return B.Geo("circle", p=p, z=z, x=x, r=a)
        if b > a:
            return B.Geo("ellipse", p=p, z=z, x=self.along(c.e2, tr), r=b, r2=a)
        return B.Geo("ellipse", p=p, z=z, x=x, r=a, r2=b)

    def surface(self, si, tr):
        """The surface in millimetres, and whether its own normal points against the record's."""
        got = self.surfaces.get(si)
        if got is None:
            got = self._surface(si, tr)
            if tr is not None and np.linalg.det(tr[0]) < 0 and got[0].kind == "patch":
                got = (got[0], not got[1])
            self.surfaces[si] = got
        return got

    def _surface(self, si, tr):
        s = acis.read_surface(self.m, si)
        if isinstance(s, tuple):
            s = acis.Spline(s[0], s[1])
        if isinstance(s, acis.Plane):
            return B.Geo("plane", p=self.at(s.root, tr), z=self.along(s.n, tr), x=self.along(s.e1, tr)), False
        if isinstance(s, acis.Sphere):
            return B.Geo("sphere", p=self.at(s.c, tr), z=self.along(s.e3, tr), x=self.along(s.e1, tr), r=self.size(s.R, tr)), s.uvsign < 0
        if isinstance(s, acis.Torus):
            return B.Geo("torus", p=self.at(s.c, tr), z=self.along(s.n, tr), x=self.along(s.e1, tr), r=self.size(s.R, tr), r2=self.size(s.rr, tr)), s.uvsign < 0
        if isinstance(s, acis.Cone):
            return self.cone(s, tr), s.uvsign < 0
        if type(s) is acis.Spline:
            P = s.P / s.w[:, :, None]
            shape = P.shape
            P = np.array([self.at(p, tr) for p in P.reshape(-1, 3)]).reshape(shape)
            flat = float(s.w.max() - s.w.min()) == 0
            return B.patch(s.du, s.dv, P, None if flat else s.w, s.U, s.V), s.uvsign < 0
        raise B.BrepError("A face has no surface that can be used.")

    def cone(self, s, tr):
        n, x = self.along(s.n, tr), self.along(s.e1, tr)
        p, r = self.at(s.c, tr), self.size(s.r, tr)
        slope = s.sine / s.cosine if abs(s.cosine) > 1e-12 else 0.0
        if abs(s.ratio - 1.0) > 1e-9:
            if abs(slope) > 1e-12:
                raise B.BrepError("A cone with an elliptical base is not read.")
            ring = self.ring(acis.Ellipse(s.c, s.n, s.e1 * s.r, s.ratio), tr)
            return B.Geo("extrusion", curve=ring, d=n)
        if abs(slope) <= 1e-12:
            return B.Geo("cylinder", p=p, z=n, x=x, r=r)
        return B.Geo("cone", p=p, z=n if slope > 0 else -n, x=x, r=r, half=math.atan(abs(slope)))

    def vertex(self, vi, tr):
        got = self.verts.get(vi)
        if got is None:
            got = self.verts[vi] = B.Vertex(self.at(acis.read_vertex(self.m, vi), tr))
        return got

    def edge(self, ei, tr):
        if ei in self.edges:
            return self.edges[ei]
        e = acis.read_edge(self.m, ei)
        if e["curve"] < 0:
            got = self.vertex(e["v0"], tr)
        else:
            g, back = self.curve(e["curve"], tr)
            got = B.Edge(self.vertex(e["v0"], tr), self.vertex(e["v1"], tr), g, e["reversed"] == back)
        self.edges[ei] = got
        return got

    def face(self, fi, tr):
        f = acis.read_face(self.m, fi)
        g, back = self.surface(f["surface"], tr)
        loops = []
        for li in f["loops"]:
            ring, point = [], None
            for ei, rev in acis.read_loop(self.m, li):
                e = self.edge(ei, tr)
                if isinstance(e, B.Vertex):
                    point = e
                else:
                    ring.append((e, not rev))
            if ring:
                loops.append(B.Loop(ring))
            elif point is not None:
                loops.append(B.Loop([], point))
        return B.Face(g, f["reversed"] == back, loops), f["double"]

    def body(self, bi, tr):
        m = self.m
        c = m.cur(bi)
        acis._skip_ints(c)
        lump = c.ptr()
        out = B.Body()
        first = lambda i: m.cur(i).ptr()
        failed = 0
        for li in acis._chain(m, lump, "lump", first):
            cl = m.cur(li)
            cl.ptr()
            solids = []
            for si in acis._chain(m, cl.ptr(), "shell", first):
                rows = []
                acis._shell_faces(m, si, rows, set())
                one, two = [], []
                for fi in rows:
                    try:
                        f, double = self.face(fi, tr)
                    except (B.BrepError, acis.AcisError, ValueError, IndexError, TypeError, ArithmeticError, np.linalg.LinAlgError):
                        failed += 1
                        continue
                    (two if double else one).append(f)
                if one:
                    solids.append(B.Shell(one))
                if two:
                    out.sheets.append(B.Shell(two, False))
            if solids:
                solids.sort(key=bbox, reverse=True)
                out.lumps.append(solids)
        if failed:
            out.sheets += [B.Shell(s.faces, False) for lump in out.lumps for s in lump]
            out.lumps = []
            self.report.warn("%d face%s of the ACIS model could not be rebuilt; the rest came in as surfaces." % (failed, "" if failed == 1 else "s"))
        return out


def labels(m):
    """Names and colours that other programs hang on bodies and faces, by record number."""
    names, colours = {}, {}
    for i, (name, toks) in enumerate(m.records):
        if not name.endswith("attrib"):
            continue
        at = [k for k, t in enumerate(toks) if isinstance(t, acis.Ptr)]
        owner = next((int(toks[k]) for k in reversed(at) if m.kind(int(toks[k])) in ("body", "face")), -1)
        if owner < 0 or not at:
            continue
        rest = toks[at[-1] + 1:]
        if "color" in name or "colour" in name:
            nums = [float(t) for t in rest if isinstance(t, (int, float)) and not isinstance(t, (acis.Ptr, acis.Flag))]
            if name.startswith("rgb") and len(nums) >= 3 and all(0.0 <= x <= 1.0 for x in nums[-3:]):
                colours[owner] = tuple(nums[-3:])
        elif "name" in name:
            words = [str(t) for t in rest if isinstance(t, acis.Text)]
            if words and words[-1].strip():
                try:
                    names[owner] = words[-1].encode("latin-1").decode("utf-8")
                except (UnicodeDecodeError, UnicodeEncodeError):
                    names[owner] = words[-1]
    return names, colours


def read(path, report):
    """The bodies of a SAT or SAB file as a product tree in millimetres."""
    src = load(path)
    units = float(src.header.get("units") or 1.0)
    if not math.isfinite(units) or units <= 0:
        units = 1.0
    try:
        found = acis.bodies(src)
        if not found:
            raise InterchangeError("The ACIS file holds no bodies.", "empty")
        plain = acis.parse_sat(acis.normalize(src, time.monotonic() + WORK_SECONDS))
        rows = acis.bodies(plain)
    except acis.AcisError as err:
        raise InterchangeError("The ACIS file cannot be read: %s" % err, "damaged")
    except (ValueError, IndexError, TypeError, ArithmeticError, RecursionError, np.linalg.LinAlgError):
        raise InterchangeError("The ACIS file is damaged and cannot be read.", "damaged")
    names, colours = labels(src)
    root = B.Node("")
    for old, b in zip(found, rows):
        r = Reader(plain, units, report)
        body = r.body(b.index, b.transform)
        if not body.lumps and not body.sheets:
            report.drop("ACIS body without faces")
            continue
        if len(old.faces) > sum(1 for _ in body.faces()):
            report.warn("A body lost %d of its %d faces." % (len(old.faces) - sum(1 for _ in body.faces()), len(old.faces)))
        body.name = names.get(old.index, "")
        body.rgb = colours.get(old.index)
        if body.rgb is None:
            seen = {colours.get(fi) for fi in old.faces}
            if len(seen) == 1:
                body.rgb = seen.pop()
        root.bodies.append(body)
    if not root.bodies:
        raise InterchangeError("The ACIS file holds no solids or surfaces.", "empty")
    report.note("ACIS version %s, %s, 1 unit is %g mm." % (src.version, "binary" if path.lower().endswith("b") else "text", units))
    return root
