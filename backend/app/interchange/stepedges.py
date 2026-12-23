import contextlib
import math
import os
import re
import tempfile

HAS_COMPOSITE = re.compile(rb"\bCOMPOSITE_CURVE\s*\(")
ENTITY = re.compile(r"#(\d+)\s*=\s*((?:'(?:[^']|'')*'|[^';])*);")
SIMPLE = re.compile(r"\s*([A-Z0-9_]+)\s*\((.*)\)\s*$", re.S)
MAX_REWRITE = 256 * 1024 * 1024
MAX_DEPTH = 16


class Unsplittable(Exception):
    pass


def _args(body: str) -> list:
    out, depth, start, quoted = [], 0, 0, False
    for i, c in enumerate(body):
        if c == "'":
            quoted = not quoted
        elif quoted:
            continue
        elif c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
        elif c == "," and depth == 0:
            out.append(body[start:i].strip())
            start = i + 1
    out.append(body[start:].strip())
    return out


def _ref(s: str) -> int:
    if not re.fullmatch(r"#\d+", s):
        raise Unsplittable(s)
    return int(s[1:])


def _refs(s: str) -> list:
    return [int(x) for x in re.findall(r"#(\d+)", s)]


def _flag(s: str) -> bool:
    return s.strip().upper() == ".T."


class File:
    def __init__(self, text: str):
        self.text = text
        self.at = {}
        self.top = 0
        for m in ENTITY.finditer(text):
            n = int(m.group(1))
            self.at[n] = m
            self.top = max(self.top, n)
        self.radian = self._radian()

    def _radian(self) -> float:
        m = re.search(r"CONVERSION_BASED_UNIT\s*\(\s*'DEGREE'", self.text, re.I)
        return math.pi / 180.0 if m else 1.0

    def get(self, n: int) -> tuple:
        m = self.at.get(n)
        if m is None:
            raise Unsplittable("#%d" % n)
        got = SIMPLE.match(m.group(2))
        if got is None or got.group(1) == "":
            return "", []
        return got.group(1), _args(got.group(2))

    def numbers(self, n: int) -> list:
        kind, a = self.get(n)
        if kind not in ("CARTESIAN_POINT", "DIRECTION"):
            raise Unsplittable(kind)
        return [float(x) for x in a[1].strip("() \n\r").split(",")]

    def frame(self, n: int) -> tuple:
        kind, a = self.get(n)
        if kind != "AXIS2_PLACEMENT_3D":
            raise Unsplittable(kind)
        o = self.numbers(_ref(a[1]))
        z = self.numbers(_ref(a[2])) if a[2] != "$" else [0.0, 0.0, 1.0]
        x = self.numbers(_ref(a[3])) if len(a) > 3 and a[3] != "$" else ([1.0, 0.0, 0.0] if abs(z[0]) < 0.9 * math.hypot(*z) else [0.0, 1.0, 0.0])
        z = _unit(z)
        k = sum(p * q for p, q in zip(x, z))
        x = _unit([p - k * q for p, q in zip(x, z)])
        return o, x, _cross(z, x)

    def point_at(self, curve: int, t: float) -> list:
        kind, a = self.get(curve)
        if kind == "LINE":
            p = self.numbers(_ref(a[1]))
            vk, v = self.get(_ref(a[2]))
            d = _unit(self.numbers(_ref(v[1])))
            return [q + t * float(v[2]) * w for q, w in zip(p, d)]
        if kind in ("CIRCLE", "ELLIPSE"):
            o, x, y = self.frame(_ref(a[1]))
            r1, r2 = float(a[2]), float(a[3] if kind == "ELLIPSE" else a[2])
            t *= self.radian
            return [q + r1 * math.cos(t) * u + r2 * math.sin(t) * v for q, u, v in zip(o, x, y)]
        raise Unsplittable(kind)

    def ends(self, curve: int) -> tuple:
        kind, a = self.get(curve)
        if kind == "TRIMMED_CURVE":
            basis = _ref(a[1])
            return self.trim(basis, a[2]), self.trim(basis, a[3])
        if kind == "POLYLINE":
            pts = _refs(a[1])
            return self.numbers(pts[0]), self.numbers(pts[-1])
        if kind == "B_SPLINE_CURVE_WITH_KNOTS":
            pts, mult = _refs(a[2]), [int(x) for x in a[6].strip("() ").split(",")]
            if mult[0] <= int(a[1]) or mult[-1] <= int(a[1]):
                raise Unsplittable("open knots")
            return self.numbers(pts[0]), self.numbers(pts[-1])
        raise Unsplittable(kind)

    def trim(self, basis: int, spec: str) -> list:
        m = re.search(r"#(\d+)", spec)
        if m:
            return self.numbers(int(m.group(1)))
        m = re.search(r"PARAMETER_VALUE\s*\(\s*([-+0-9.Ee]+)\s*\)", spec)
        if not m:
            raise Unsplittable(spec)
        return self.point_at(basis, float(m.group(1)))

    def pieces(self, curve: int, forward: bool = True, depth: int = 0) -> list:
        """The simple curves a composite is made of, in running order: curve, sense, first point, last point."""
        if depth > MAX_DEPTH:
            raise Unsplittable("depth")
        kind, a = self.get(curve)
        if kind == "COMPOSITE_CURVE":
            rows = []
            for s in _refs(a[1]):
                sk, sa = self.get(s)
                if sk != "COMPOSITE_CURVE_SEGMENT":
                    raise Unsplittable(sk)
                rows += self.pieces(_ref(sa[2]), _flag(sa[1]), depth + 1)
            return rows if forward else [(c, not s, q, p) for c, s, p, q in reversed(rows)]
        p, q = self.ends(curve)
        sense = True
        if kind == "TRIMMED_CURVE":
            curve, sense = _ref(a[1]), _flag(a[4])
        return [(curve, sense, p, q)] if forward else [(curve, not sense, q, p)]


def _cross(a, b) -> list:
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def _unit(v) -> list:
    n = math.hypot(*v)
    if n <= 0:
        raise Unsplittable("direction")
    return [x / n for x in v]


def split(text: str) -> tuple:
    f = File(text)
    fresh, swap = [], {}
    count = 0

    def add(body: str) -> int:
        f.top += 1
        fresh.append("#%d=%s;" % (f.top, body))
        return f.top

    halves = {}
    for n, m in f.at.items():
        if not m.group(2).lstrip().startswith("EDGE_CURVE"):
            continue
        _k, a = f.get(n)
        curve = _ref(a[3])
        kind, c = f.get(curve)
        if kind in ("SURFACE_CURVE", "SEAM_CURVE"):
            curve = _ref(c[1])
            kind, c = f.get(curve)
        if kind != "COMPOSITE_CURVE":
            continue
        rows = f.pieces(curve, _flag(a[4]))
        gap = max((math.dist(p[3], q[2]) for p, q in zip(rows, rows[1:])), default=0.0)
        size = max(math.dist(r[2], r[3]) for r in rows)
        if gap > 1e-3 * max(size, 1e-9):
            raise Unsplittable("the pieces of #%d do not meet" % curve)
        stops = [_ref(a[1])]
        for r in rows[:-1]:
            p = add("CARTESIAN_POINT('',(%s))" % ",".join(_real(x) for x in r[3]))
            stops.append(add("VERTEX_POINT('',#%d)" % p))
        stops.append(_ref(a[2]))
        halves[n] = [
            add("EDGE_CURVE('',#%d,#%d,#%d,%s)" % (stops[i], stops[i + 1], r[0], ".T." if r[1] else ".F.")) for i, r in enumerate(rows)
        ]
        count += 1
    if not count:
        return text, 0
    runs = {}
    for n, m in f.at.items():
        if not m.group(2).lstrip().startswith("ORIENTED_EDGE"):
            continue
        _k, a = f.get(n)
        parts = halves.get(_ref(a[3]))
        if parts is None:
            continue
        ahead = _flag(a[4])
        runs[n] = [add("ORIENTED_EDGE('',*,*,#%d,%s)" % (e, a[4])) for e in (parts if ahead else reversed(parts))]
    for n, m in f.at.items():
        kind = m.group(2).lstrip()
        if not kind.startswith(("EDGE_LOOP", "PATH", "OPEN_PATH")):
            continue
        name, a = f.get(n)
        ids = _refs(a[1])
        if any(i in runs for i in ids):
            swap[n] = "%s(%s,(%s))" % (name, a[0], ",".join("#%d" % j for i in ids for j in runs.get(i, [i])))
    out, pos = [], 0
    for n, m in f.at.items():
        if n in swap:
            out += [text[pos:m.start()], "#%d=%s;" % (n, swap[n])]
            pos = m.end()
    last = max(m.end() for m in f.at.values())
    out += [text[pos:last], "\n", "\n".join(fresh), text[last:]]
    return "".join(out), count


def _real(x: float) -> str:
    s = repr(float(x)).upper()
    return s if "." in s else s.replace("E", ".E")


@contextlib.contextmanager
def readable(path: str, report=None):
    """The path to hand the kernel. It loses an edge drawn on a composite curve, and with it the bounds of the faces that
    share the edge, so such edges are split into one edge for each piece in a temporary copy."""
    if os.path.getsize(path) > MAX_REWRITE:
        yield path
        return
    with open(path, "rb") as fh:
        raw = fh.read()
    if not HAS_COMPOSITE.search(raw):
        yield path
        return
    try:
        text, count = split(raw.decode("latin-1"))
    except (Unsplittable, ValueError, IndexError, ZeroDivisionError) as err:
        if report is not None:
            report.warn("The file draws edges on composite curves that could not be taken apart (%s)." % str(err)[:80])
        yield path
        return
    if not count:
        yield path
        return
    with tempfile.TemporaryDirectory(prefix="fcstep_") as tmp:
        fixed = os.path.join(tmp, os.path.basename(path))
        with open(fixed, "wb") as fh:
            fh.write(text.encode("latin-1"))
        if report is not None:
            report.note("%d edge%s drawn on composite curves %s split into simple pieces." % (count, "" if count == 1 else "s", "was" if count == 1 else "were"))
        yield fixed
