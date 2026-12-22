"""The serialized object stream of SketchUp files up to version 2020 (and of later files saved in that form)."""

import math
import struct

MAX_OBJECTS = 20_000_000
MAX_DEPTH = 150
MAX_ITEMS = 5_000_000
FORMS: dict = {}


class Broken(ValueError):
    pass


class Obj:
    __slots__ = ("cls", "at", "f")

    def __init__(self, cls: str, at: int):
        self.cls = cls
        self.at = at
        self.f = {}

    def __repr__(self):
        return "<%s @%x %s>" % (self.cls, self.at, {k: v for k, v in self.f.items() if not isinstance(v, (list, bytes, Obj))})


def finite(vals) -> bool:
    return all(math.isfinite(v) and abs(v) < 1e12 for v in vals)


class Stream:
    """Objects are counted as they are first met, classes too, and later named by their number. Reading starts at the
    first class that matters here, so the count of everything before it is found from the first number that is used."""

    def __init__(self, data: bytes, versions: dict, at: int):
        self.b = data
        self.p = at
        self.end = len(data)
        self.v = versions
        self.ids = versions.get("CEntity", 3) >= 5
        self.objects = []
        self.base = None
        self.before = {}
        self.made = {}
        self.depth = 0

    # numbers and texts

    def take(self, fmt: str):
        s = FORMS.get(fmt)
        if s is None:
            s = FORMS[fmt] = struct.Struct("<" + fmt)
        p = self.p
        self.p = q = p + s.size
        if q > self.end:
            raise Broken("the file ends too early")
        out = s.unpack_from(self.b, p)
        return out if len(out) > 1 else out[0]

    def raw(self, n: int) -> bytes:
        if n < 0 or self.p + n > self.end:
            raise Broken("the file ends too early")
        self.p += n
        return self.b[self.p - n:self.p]

    def text(self) -> str:
        if self.b[self.p:self.p + 3] != b"\xff\xfe\xff":
            raise Broken("a text is missing at %x" % self.p)
        self.p += 3
        n = self.take("B")
        if n == 255:
            n = self.take("H")
            if n == 0xFFFF:
                n = self.take("I")
        return self.raw(2 * n).decode("utf-16-le", "replace")

    def count(self) -> int:
        n = self.take("I")
        if n > MAX_ITEMS or n > self.end - self.p:
            raise Broken("a count of %d is impossible at %x" % (n, self.p - 4))
        return n

    # objects

    def link(self, expect: tuple, make: bool = True):
        """An object: a new one is read here, a known one comes back as its number until `resolve`."""
        at = self.p
        if at + 2 > self.end:
            raise Broken("the file ends too early")
        tag = self.b[at] | self.b[at + 1] << 8
        self.p = at + 2
        if tag == 0:
            return None
        if tag < 0x7FFF:
            return tag
        if tag == 0xFFFF:
            _schema, n = self.take("HH")
            if not 0 < n < 64:
                raise Broken("a class has no name at %x" % at)
            name = self.raw(n).decode("latin-1")
            self.objects.append(name)
            return self.fresh(name, expect, at)
        big = tag == 0x7FFF
        if big:
            tag = self.take("I")
            cls, num = bool(tag & 0x80000000), tag & 0x7FFFFFFF
        else:
            cls, num = bool(tag & 0x8000), tag & 0x7FFF
        if not cls:
            return num
        return self.fresh(self.name_of(num, expect, at), expect, at)

    def name_of(self, num: int, expect: tuple, at: int) -> str:
        if self.base is None:
            known = [i for i, o in enumerate(self.objects) if isinstance(o, str) and o in expect]
            if len(known) == 1:
                self.base = num - known[0]
            elif len(expect) == 1 or num in self.before:
                return self.before.setdefault(num, expect[0])
            else:
                raise Broken("a class number is unclear at %x" % at)
        i = num - self.base
        if i < 0:
            return self.before.setdefault(num, expect[0])
        if i >= len(self.objects) or not isinstance(self.objects[i], str):
            raise Broken("a class number is wrong at %x (%d)" % (at, num))
        return self.objects[i]

    def fresh(self, name: str, expect: tuple, at: int):
        if name not in expect:
            raise Broken("a %s stands where a %s is due at %x" % (name, expect[0], at))
        if len(self.objects) > MAX_OBJECTS or self.depth > MAX_DEPTH:
            raise Broken("the file is too large or too deeply nested")
        o = Obj(name, at)
        self.objects.append(o)
        self.depth += 1
        fn = self.made.get(name)
        if fn is None:
            fn = self.made[name] = getattr(self, "r_" + name.lower(), None)
        if fn is None:
            raise Broken("a %s cannot be read at %x" % (name, at))
        fn(o)
        self.depth -= 1
        return o

    def get(self, x):
        """The object behind a link."""
        if x is None or isinstance(x, Obj):
            return x
        if self.base is None:
            return None
        i = x - self.base
        o = self.objects[i] if 0 <= i < len(self.objects) else None
        return o if isinstance(o, Obj) else None

    # shared parts

    def head(self, o) -> None:
        o.f["attrs"] = self.link(("CAttributeContainer",))
        if self.ids:
            o.f["pid"] = self.number()

    def number(self) -> int:
        """A number that is stored as a map of the bytes that are not zero, then those bytes."""
        mask = self.take("B")
        if not mask:
            return 0
        return sum(self.take("B") << (8 * i) for i in range(8) if mask >> i & 1)

    def r_cattributecontainer(self, o) -> None:
        self.head(o)
        rows = o.f["sets"] = []
        while True:
            x = self.link(("CAttributeNamed", "CFaceTextureCoords"))
            if x is None:
                return
            rows.append(x)

    def r_cattributenamed(self, o) -> None:
        self.head(o)
        self.take("I")
        o.f["name"] = self.text()
        vals = o.f["values"] = {}
        while True:
            key = self.text()
            if not key:
                if self.v.get("CAttributeNamed", 1) >= 1:
                    self.take("I")
                return
            vals[key] = self.value()

    def value(self, depth: int = 0):
        t = self.take("B")
        if t == 0:
            return None
        if t == 4:
            return self.take("i")
        if t == 6:
            return self.take("d")
        if t == 7:
            return bool(self.take("B"))
        if t == 10:
            return self.text()
        if t == 11 and depth < 8:
            return [self.value(depth + 1) for _ in range(self.count())]
        raise Broken("an attribute of type %d at %x" % (t, self.p))

    def drawn(self, o) -> None:
        self.head(o)
        o.f["material"] = self.link(("CMaterial",))
        o.f["hidden"] = self.raw(6)[0]
        o.f["layer"] = self.link(("CLayer",))

    def r_cmaterial(self, o) -> None:
        self.head(o)
        o.f["name"] = self.text()
        self.material(o)

    def r_cdib(self, o) -> None:
        o.f["type"] = self.take("I")
        o.f["data"] = self.raw(self.take("I"))

    def material(self, o) -> None:
        o.f["kind"] = self.take("B")
        if o.f["kind"] == 1:
            t = o.f["texture"] = Obj("CTexture", self.p)
            self.head(t)
            pic = t.f["picture"] = self.link(("CDib",))
            if isinstance(pic, Obj) and pic.f["type"] == 1:
                self.take("I")
            t.f["size"] = self.take("2d")
            t.f["path"] = self.text()
            o.f["rgba"] = tuple(self.raw(4))
            self.take("B")
            self.raw(4)
        else:
            self.take("B")
            o.f["rgba"] = tuple(self.raw(4))
        o.f["file"] = self.text()
        o.f["zero"], o.f["alpha"], o.f["see"] = self.take("ddB")

    def r_clayer(self, o) -> None:
        self.head(o)
        o.f["name"] = self.text()
        o.f["flags"] = self.take("B")
        m = o.f["material"] = Obj("CMaterial", self.p)
        self.r_cmaterial(m)
        o.f["more"] = self.take("I")
        if self.v.get("CLayer", 2) >= 3:
            self.link(("CCustomLineStyle",))

    def holder(self, o) -> None:
        """Materials, layers, definitions and entities of the model or of one definition."""
        self.link(("CAttributeContainer",))
        if self.ids:
            self.number()
        o.f["materials"] = [self.link(("CMaterial",)) for _ in range(self.count())]
        self.after_materials(o)

    def after_materials(self, o) -> None:
        self.link(("CMaterial",))
        self.link(("CAttributeContainer",))
        if self.ids:
            self.number()
        self.layers_on(o)

    def layers_on(self, o) -> None:
        o.f["layers"] = [self.link(("CLayer",)) for _ in range(self.count())]
        self.link(("CLayer",))
        if self.v.get("CLayerManager", 4) >= 7:
            self.folder()
        o.f["definitions"] = [self.link(("CComponentDefinition",)) for _ in range(self.count())]
        n = self.count()
        rows = o.f["entities"] = []
        for _ in range(n):
            rows.append(self.link(ENTITIES))

    def folder(self) -> None:
        a = self.raw(3)
        self.text()
        b = self.raw(9 if self.v.get("CLayerGroup", 2) < 3 else 10)
        if any(a) or any(b):
            raise Broken("layer folders at %x" % self.p)

    def r_ccomponentdefinition(self, o) -> None:
        self.drawn(o)
        self.holder(o)
        self.raw(6)
        o.f["guid"] = self.raw(16)
        o.f["name"], o.f["about"], o.f["path"] = self.text(), self.text(), self.text()
        self.take("I")
        self.raw((34 if self.v.get("CComponentBehavior", 5) < 5 else 38) + 4 + (1 if self.ids else 0))
        self.link(("CThumbnail",))

    def r_cthumbnail(self, o) -> None:
        self.head(o)
        self.link(("CCamera",))
        self.link(("CDib",))

    def r_ccamera(self, o) -> None:
        self.raw(139)
        self.text()
        self.raw(33)

    def r_ccurve(self, o) -> None:
        self.head(o)
        self.take("B")
        o.f["n"] = self.take("I")

    def r_carccurve(self, o) -> None:
        self.r_ccurve(o)
        o.f["center"], o.f["normal"], o.f["x"] = self.take("3d"), self.take("3d"), self.take("3d")
        o.f["angles"] = self.take("2d")
        o.f["y"] = self.take("3d")

    def r_cfacetexturecoords(self, o) -> None:
        self.head(o)
        self.raw(196)
        self.raw(32 * self.count())
        self.raw(32 * self.count())
        self.raw(8)

    def r_cconstructionline(self, o) -> None:
        self.drawn(o)
        o.f["at"], o.f["along"] = self.take("3d"), self.take("3d")
        o.f["from"], o.f["to"] = self.take("2d")
        self.raw(4)

    def r_cconstructionpoint(self, o) -> None:
        self.drawn(o)
        o.f["p"] = self.take("3d")
        self.raw(25)

    def r_cskfont(self, o) -> None:
        self.head(o)
        o.f["name"] = self.text()
        self.raw(15)

    def r_ctext(self, o) -> None:
        self.drawn(o)
        self.link(("CSkFont",))
        self.raw(48)
        self.link(ENTITIES + ("CVertex",))
        self.link(ENTITIES + ("CVertex",))
        for _ in range(self.count()):
            self.link(ENTITIES)
        self.raw(4)
        o.f["p"], o.f["to"] = self.take("3d"), self.take("3d")
        if not finite(o.f["p"]):
            raise Broken("a text has no place at %x" % self.p)
        self.raw(15)
        o.f["text"] = self.text()
        self.raw(5)

    def placed(self, o) -> None:
        self.drawn(o)
        o.f["def"] = self.link(("CComponentDefinition",))
        o.f["matrix"] = self.take("13d")
        if not finite(o.f["matrix"]):
            raise Broken("a placement is not usable at %x" % self.p)
        o.f["name"] = self.text()
        if self.v.get("CComponentInstance", 4) >= 5:
            self.raw(16)

    r_cgroup = r_ccomponentinstance = r_cimage = placed

    def r_cvertex(self, o) -> None:
        self.head(o)
        p = self.take("3d")
        if not finite(p):
            raise Broken("a corner is not finite at %x" % self.p)
        o.f["p"] = p

    def r_cedge(self, o) -> None:
        self.drawn(o)
        o.f["a"] = self.link(("CVertex",))
        o.f["b"] = self.link(("CVertex",))
        o.f["curve"] = self.link(("CCurve", "CArcCurve"))

    def r_cface(self, o) -> None:
        self.drawn(o)
        o.f["plane"] = self.take("4d")
        o.f["loops"] = [self.link(("CLoop",)) for _ in range(self.count())]
        o.f["behind"] = self.link(("CMaterial",))

    def r_cloop(self, o) -> None:
        self.head(o)
        o.f["flags"] = self.raw(2)
        uses = o.f["uses"] = []
        while True:
            x = self.link(("CEdgeUse",))
            if x is None:
                return
            uses.append(x)

    def r_cedgeuse(self, o) -> None:
        self.head(o)
        o.f["edge"] = self.link(("CEdge",))
        o.f["back"] = self.take("B")
        self.link(("CLoop",))


ENTITIES = ("CEdge", "CFace", "CGroup", "CComponentInstance", "CImage", "CConstructionLine", "CConstructionPoint", "CText", "CDimensionLinear", "CDimensionRadial", "CSectionPlane")
