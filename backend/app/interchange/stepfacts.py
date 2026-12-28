"""What a STEP file says that the kernel does not hand over: the colours of single faces, the name of a part whose placement has
none, and the volume the writing program stored for checking."""

import math
import os
import re

from app.interchange.fileunits import ALIASES, LENGTH_MM, SI_PREFIX, STEP_CONV, STEP_SI
from app.interchange.stepedges import ENTITY, SIMPLE, _args, _refs

MAX_TEXT = 96 * 1024 * 1024
MAX_FACES = 20000
SOLIDS = ("MANIFOLD_SOLID_BREP", "BREP_WITH_VOIDS", "FACETED_BREP", "SHELL_BASED_SURFACE_MODEL")
STYLES = ("STYLED_ITEM", "OVER_RIDING_STYLED_ITEM")
WANTED = re.compile(r"[A-Z0-9_]+")
NAMED = {"red": (1, 0, 0), "green": (0, 1, 0), "blue": (0, 0, 1), "yellow": (1, 1, 0), "magenta": (1, 0, 1), "cyan": (0, 1, 1), "black": (0, 0, 0), "white": (1, 1, 1)}
AUTO = re.compile(r"^\s*(=>)?\s*\[?\d+(:\d+)+\]?\s*$")


def auto(name) -> bool:
    """Whether a name is only a number the kernel made up."""
    return bool(AUTO.match(str(name or "")))


def _string(s):
    s = s.strip()
    return s[1:-1].strip() if len(s) > 1 and s[0] == "'" == s[-1] else ""


class Facts:
    def __init__(self, text):
        self.text = text
        self.at, self.kinds = {}, {}
        self.top = 0
        for m in ENTITY.finditer(text):
            n = int(m.group(1))
            self.at[n] = m
            self.top = max(self.top, n)
            word = WANTED.match(text, m.start(2))
            if word:
                self.kinds.setdefault(word.group(0), []).append(n)

    def get(self, n):
        m = self.at.get(n)
        body = SIMPLE.match(m.group(2)) if m is not None else None
        return (body.group(1), _args(body.group(2))) if body else ("", [])

    def refs(self, n):
        m = self.at.get(n)
        return _refs(m.group(2)) if m is not None else []

    def products(self):
        """The product behind each product definition, as (record, id, name)."""
        out = {}
        for word in ("PRODUCT_DEFINITION", "PRODUCT_DEFINITION_WITH_ASSOCIATED_DOCUMENTS"):
            for n in self.kinds.get(word, ()):
                _k, a = self.get(n)
                form = _refs(a[2])[:1] if len(a) > 2 else []
                _k, f = self.get(form[0]) if form else ("", [])
                p = _refs(f[2])[:1] if len(f) > 2 else []
                _k, q = self.get(p[0]) if p else ("", [])
                if len(q) > 1:
                    out[n] = (p[0], _string(q[0]), _string(q[1]))
        return out

    def named(self):
        """The text with the name of its part on every placement that has none or only a number of the kernel, and how many that were."""
        products, put, done = self.products(), {}, 0
        for p, ident, name in products.values():
            if not name and ident:
                put[p] = (1, ident)
        for n in self.kinds.get("NEXT_ASSEMBLY_USAGE_OCCURRENCE", ()):
            _k, a = self.get(n)
            if len(a) > 4 and (not _string(a[1]) or auto(_string(a[1]))):
                hit = products.get((_refs(a[4]) or [0])[0])
                if hit and (hit[2] or hit[1]):
                    put[n] = (1, hit[2] or hit[1])
                    done += 1
        return self.changed({n: self.with_arg(n, i, "'%s'" % v) for n, (i, v) in put.items()}), done or len(put)

    def with_arg(self, n, i, value):
        kind, a = self.get(n)
        a = list(a)
        a[i] = value
        return "%s(%s)" % (kind, ",".join(a))

    def changed(self, records, more=()):
        """The text with some records written anew and others added at the end of the data."""
        if not records and not more:
            return self.text
        out, last = [], 0
        for n in sorted(records, key=lambda k: self.at[k].start(2)):
            m = self.at[n]
            out += [self.text[last:m.start(2)], records[n]]
            last = m.end(2)
        tail = self.text[last:]
        if more:
            cut = tail.rfind("ENDSEC")
            tail = tail[:cut] + "".join("#%d=%s;\n" % row for row in more) + tail[cut:]
        return "".join(out) + tail

    def colour(self, n, depth=0):
        if depth > 10:
            return None
        m = self.at.get(n)
        if m is None:
            return None
        text = m.group(2)
        kind, a = self.get(n)
        if kind == "COLOUR_RGB":
            try:
                rgb = tuple(min(1.0, max(0.0, float(x))) for x in a[1:4])
            except ValueError:
                return None
            return rgb if len(rgb) == 3 else None
        if kind == "DRAUGHTING_PRE_DEFINED_COLOUR":
            return NAMED.get(_string(a[0]).lower())
        if text.startswith(("CURVE_STYLE", "POINT_STYLE", "SURFACE_STYLE_BOUNDARY", "SURFACE_STYLE_PARAMETER_LINE", "SURFACE_STYLE_SILHOUETTE", "TEXT_STYLE")):
            return None
        for r in _refs(text):
            c = self.colour(r, depth + 1)
            if c is not None:
                return c
        return None

    def faces(self, n, depth=0):
        """The faces of a solid, a shell model or a shell, in order."""
        kind, a = self.get(n)
        if depth > 6 or len(a) < 2:
            return []
        if kind in ("CLOSED_SHELL", "OPEN_SHELL"):
            return _refs(a[1])
        if kind in ("ORIENTED_CLOSED_SHELL", "ORIENTED_OPEN_SHELL"):
            return self.faces(_refs(a[2])[0], depth + 1) if len(a) > 2 and _refs(a[2]) else []
        if kind in SOLIDS:
            return [f for r in _refs(",".join(a[1:])) for f in self.faces(r, depth + 1)]
        return []

    def painted(self):
        """The colour of every styled face, and of every solid that has one."""
        faces, wholes = {}, {}
        for word in STYLES:
            for n in self.kinds.get(word, ()):
                _k, a = self.get(n)
                if len(a) < 3:
                    continue
                item = (_refs(a[2]) or [0])[0]
                kind = self.get(item)[0]
                if kind not in SOLIDS + ("CLOSED_SHELL", "OPEN_SHELL", "ADVANCED_FACE", "FACE_SURFACE"):
                    continue
                rgb = next((c for c in map(self.colour, _refs(a[1])) if c is not None), None)
                if rgb is None:
                    continue
                if kind in ("ADVANCED_FACE", "FACE_SURFACE"):
                    faces[item] = rgb
                elif kind in SOLIDS:
                    wholes[item] = rgb
                else:
                    for f in self.faces(item):
                        faces.setdefault(f, rgb)
        return faces, wholes

    def shapes(self):
        """The representations that are the shape of a product, not of one of its features."""
        out, links = set(), []
        for n in self.kinds.get("SHAPE_DEFINITION_REPRESENTATION", ()):
            _k, a = self.get(n)
            if len(a) > 1 and self.get((_refs(a[0]) or [0])[0])[0] == "PRODUCT_DEFINITION_SHAPE":
                out.update(_refs(a[1]))
        for n in self.kinds.get("SHAPE_REPRESENTATION_RELATIONSHIP", ()):
            _k, a = self.get(n)
            links.append((_refs(",".join(a[2:])) + [0, 0])[:2])
        for _ in range(4):
            out.update({x for one, two in links if one in out or two in out for x in (one, two) if x})
        return out

    def millimetres(self, n, depth=0):
        """The length unit a measure is given in."""
        m = self.at.get(n)
        if m is None or depth > 6:
            return None
        text = m.group(2)
        if "LENGTH_UNIT" in text:
            si = STEP_SI.search(text.encode("latin-1"))
            if si:
                return LENGTH_MM[SI_PREFIX.get(si.group(1).decode("latin-1").upper(), "mm")]
            conv = STEP_CONV.search(text.encode("latin-1"))
            return LENGTH_MM.get(ALIASES.get(conv.group(1).decode("latin-1").strip().lower(), "")) if conv else None
        return next((k for k in (self.millimetres(r, depth + 1) for r in _refs(text)) if k), None)

    def by_colour(self):
        """A text in which every solid with coloured faces is only those faces, as surfaces, and the colours in their order for
        each product. None when no face has a colour that the body does not have."""
        faces, wholes = self.painted()
        if not faces:
            return None
        records, more, rows, top, real = {}, [], 0, self.top, self.shapes()
        colours = []
        for word in ("ADVANCED_BREP_SHAPE_REPRESENTATION", "MANIFOLD_SURFACE_SHAPE_REPRESENTATION", "FACETED_BREP_SHAPE_REPRESENTATION", "SHAPE_REPRESENTATION"):
            for n in self.kinds.get(word, ()):
                if n not in real:
                    continue
                kind, a = self.get(n)
                items = _refs(a[1]) if len(a) > 1 else []
                new, seen = [], []
                for i in items:
                    if self.get(i)[0] not in SOLIDS:
                        new.append(i)
                        continue
                    mine = [f for f in self.faces(i) if faces.get(f) not in (None, wholes.get(i))]
                    seen += [faces[f] for f in mine]
                    if mine:
                        top += 2
                        more += [(top - 1, "OPEN_SHELL('',(%s))" % ",".join("#%d" % f for f in mine)), (top, "SHELL_BASED_SURFACE_MODEL('',(#%d))" % (top - 1))]
                        new.append(top)
                if seen:
                    records[n] = "%s(%s)" % (kind, ",".join([a[0], "(%s)" % ",".join("#%d" % i for i in new)] + a[2:]))
                    colours.append(seen)
                    rows += len(seen)
        if not records or rows > MAX_FACES:
            return None
        for n in self.kinds.get("SHAPE_DEFINITION_REPRESENTATION", ()):
            _k, a = self.get(n)
            if self.get((_refs(a[0]) or [0])[0])[0] != "PRODUCT_DEFINITION_SHAPE":
                records[n] = "CARTESIAN_POINT('',(0.,0.,0.))"
        return self.changed(records, more), colours

    def volumes(self, mm):
        """The volumes stored for checking, in cubic millimetres, by the name of the product."""
        products, out = self.products(), []
        for n in self.kinds.get("PROPERTY_DEFINITION_REPRESENTATION", ()):
            _k, a = self.get(n)
            if len(a) < 2:
                continue
            _k, prop = self.get((_refs(a[0]) or [0])[0])
            if len(prop) < 3 or "geometric validation" not in prop[0].lower():
                continue
            word, whole = self.get((_refs(prop[2]) or [0])[0])
            if word == "SHAPE_ASPECT" and len(whole) > 2:
                word, whole = self.get((_refs(whole[2]) or [0])[0])
            product = products.get((_refs(whole[2]) or [0])[0]) if len(whole) > 2 else None
            for i in self.refs((_refs(a[1]) or [0])[0]):
                m = self.at.get(i)
                v = re.search(r"VOLUME_MEASURE\s*\(\s*([-+0-9.Ee]+)\s*\)", m.group(2)) if m is not None else None
                if v and product:
                    out.append((product[2] or product[1], float(v.group(1)) * (self.millimetres(i) or mm) ** 3))
        return out


def read(path):
    if os.path.getsize(path) > MAX_TEXT:
        return None
    with open(path, "rb") as fh:
        return Facts(fh.read().decode("latin-1"))


def matched(want, have):
    """For each face of `want` the number of the same face in `have`, both given as geometry rows of the kernel."""
    out, free = [], set(range(len(have)))
    for w in want:
        best, at = math.inf, None
        for i in free:
            h = have[i]
            if abs(h["area"] - w["area"]) > 1e-3 * max(w["area"], 1e-9):
                continue
            q = math.dist(h["centroid"], w["centroid"])
            if q < best:
                best, at = q, i
        if at is None or best > 1e-3 * math.sqrt(max(w["area"], 1e-9)) + 1e-4:
            out.append(None)
            continue
        free.discard(at)
        out.append(at)
    return out
