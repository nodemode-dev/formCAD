"""The parts of a 3DM archive that the kernel's reader leaves out: block definitions and their placements, groups, subdivision
cages, texts, text dots, named views and page layouts. Everything is read from the archive's own chunks with bounds checks."""

import math
import re
import struct
import uuid

from app.interchange.errors import InterchangeError

MAX_BYTES = 1 << 31
MAX_RECORDS = 500000
MAX_CAGE = 200000
MAGIC = b"3D Geometry File Format"
SHORT = 0x80000000
SETTINGS, INSTANCES, OBJECTS, GROUPS = 0x10000015, 0x10000021, 0x10000013, 0x10000018
OBJECT, DEFINITION, GROUP = 0x20008070, 0x20008076, 0x20008073
KIND, CLASS, CLASS_ID, CLASS_DATA, ATTRIBUTES = 0x82000071, 0x00027FFA, 0x0002FFFB, 0x0002FFFC, 0x02008072
NAMED_VIEWS, VIEWS, VIEW, VIEWPORT, VIEW_NAME, VIEW_PAGE = 0x20008036, 0x20008037, 0x2000803B, 0x2000823B, 0x20008A3B, 0x20008C3B
ANON = 0x40008000
REFERENCE, SUBD, TEXT, DOT, DETAIL = "f9cfb638", "f09ba4d9", "57376349", "74198302", "c8c66efa"
SKIPS = {0x04: 4, 0x06: 4, 0x07: 4, 0x08: 8, 0x0C: 1, 0x0D: 1, 0x0E: 1, 0x0F: 1, 0x10: 1, 0x13: 1, 0x14: 16}


class Cut(ValueError):
    pass


def finite(vals) -> bool:
    return all(math.isfinite(v) and abs(v) < 1e15 for v in vals)


class Reader:
    def __init__(self, data: bytes, at: int = 0, end: int | None = None, wide: bool = True):
        self.b = data
        self.p = at
        self.end = len(data) if end is None else min(end, len(data))
        self.wide = wide

    def take(self, fmt: str):
        size = struct.calcsize("<" + fmt)
        if self.p < 0 or self.p + size > self.end:
            raise Cut("the data ends too early")
        out = struct.unpack_from("<" + fmt, self.b, self.p)
        self.p += size
        return out if len(out) > 1 else out[0]

    def skip(self, n: int) -> None:
        if n < 0 or self.p + n > self.end:
            raise Cut("the data ends too early")
        self.p += n

    def ident(self) -> str:
        self.skip(16)
        return str(uuid.UUID(bytes_le=bytes(self.b[self.p - 16:self.p])))

    def string(self) -> str:
        n = self.take("I")
        if n > 4_000_000:
            raise Cut("a text is too long")
        self.skip(2 * n)
        return self.b[self.p - 2 * n:self.p].decode("utf-16-le", "replace").rstrip("\0")

    def chunks(self):
        head = 12 if self.wide else 8
        count = 0
        while self.p + head <= self.end and count < MAX_RECORDS:
            code = self.take("I")
            size = self.take("q" if self.wide else "i")
            if code & SHORT:
                yield code, size, self.p, self.p
            else:
                if size < 0 or self.p + size > self.end:
                    return
                a = self.p
                self.p += size
                yield code, size, a, a + size
            count += 1

    def inside(self, a: int, z: int) -> "Reader":
        return Reader(self.b, a, z, self.wide)


def attributes(r: Reader) -> dict:
    out = {"id": "", "layer": -1, "name": "", "mode": 0, "groups": [], "viewport": "", "visible": True, "color": None}
    r.take("B")
    out["id"] = r.ident()
    out["layer"] = r.take("i")
    try:
        while True:
            tag = r.take("B")
            if tag == 0:
                break
            if tag in (0x01, 0x02):
                s = r.string()
                if tag == 0x01:
                    out["name"] = s
            elif tag == 0x05:
                r.skip(4)
                r.skip(r.take("q" if r.wide else "i"))
            elif tag == 0x0C:
                out["mode"] = r.take("B") & 15
            elif tag == 0x12:
                n = r.take("I")
                if n > 100000:
                    break
                out["groups"] = [r.take("i") for _ in range(n)]
            elif tag == 0x14:
                out["viewport"] = r.ident()
            elif tag in SKIPS:
                r.skip(SKIPS[tag])
            else:
                break
    except Cut:
        pass
    return out


def reference(r: Reader) -> dict:
    r.take("B")
    target = r.ident()
    m = r.take("16d")
    if not finite(m):
        raise Cut("a block placement is not finite")
    return {"def": target, "matrix": [list(m[0:4]), list(m[4:8]), list(m[8:12])]}


def dot(r: Reader) -> dict:
    r.take("B")
    p = r.take("3d")
    h = r.take("i")
    if not finite(p):
        raise Cut("a text dot has no place")
    return {"point": list(p), "height": h, "text": r.string()}


def plain(rtf: str) -> str:
    """The words of a rich text."""
    if not rtf.lstrip().startswith("{\\rtf"):
        return rtf
    out, stack, skip, i = [], [], False, 0
    n = len(rtf)
    while i < n:
        ch = rtf[i]
        if ch == "{":
            stack.append(skip)
            m = re.compile(r"\{\\(\*|fonttbl|colortbl|stylesheet|info|pict)").match(rtf, i)
            if m:
                skip = True
            i += 1
        elif ch == "}":
            skip = stack.pop() if stack else False
            i += 1
        elif ch == "\\":
            m = re.compile(r"\\([a-zA-Z]+)(-?\d{1,9})? ?").match(rtf, i)
            if m:
                word, arg = m.group(1), m.group(2)
                i = m.end()
                if skip:
                    continue
                if word in ("par", "line"):
                    out.append("\n")
                elif word == "tab":
                    out.append("\t")
                elif word == "u" and arg:
                    out.append(chr(int(arg) % 65536))
                    if i < n and rtf[i] == "?":
                        i += 1
            elif rtf[i + 1:i + 2] == "'" and re.fullmatch(r"[0-9a-fA-F]{2}", rtf[i + 2:i + 4]):
                if not skip:
                    out.append(bytes([int(rtf[i + 2:i + 4], 16)]).decode("cp1252", "replace"))
                i += 4
            else:
                if not skip and rtf[i + 1:i + 2] in ("{", "}", "\\"):
                    out.append(rtf[i + 1])
                i += 2
        else:
            if not skip and ch not in "\r\n":
                out.append(ch)
            i += 1
    return "".join(out).strip("\n")


def text(r: Reader) -> dict:
    start = r.p
    at = r.b.find("{\\rtf".encode("utf-16-le"), start, min(r.end, start + 4096))
    r.p = at - 4 if at >= 4 else start + 0x3C
    words = plain(r.string())
    after = r.p
    f = r.take("12d")
    if not finite(f):
        raise Cut("a text has no place")
    height = None
    if after + 511 <= r.end:
        h, scale = struct.unpack_from("<d", r.b, after + 503)[0], struct.unpack_from("<d", r.b, after + 386)[0]
        if scale == 2.0625 and 1e-6 < h < 1e6:
            height = h
    return {"text": words, "origin": list(f[0:3]), "x": list(f[3:6]), "y": list(f[6:9]), "height": height}


def tail(r: Reader) -> list:
    extra = []
    while True:
        n = r.take("B")
        if n == 255:
            return extra
        if n:
            r.skip(n)
            extra.append((n, r.p - n))


def links(r: Reader) -> list:
    return [r.take("IB") for _ in range(r.take("H"))]


def cage(r: Reader) -> dict:
    """The control cage of the finest stored level that a subdivision object starts from."""
    r.take("B")
    top = level = None
    for code, _size, a, z in r.chunks():
        if code == ANON:
            top = r.inside(a, z)
            break
    if top is None:
        raise Cut("the subdivision object holds no cage")
    top.skip(72)
    for code, _size, a, z in top.chunks():
        if code == ANON:
            level = r.inside(a, z)
            break
    if level is None:
        raise Cut("the subdivision object holds no cage")
    r = level
    r.skip(61)
    first = r.take("4I")
    nv, ne, nf = first[1] - first[0], first[2] - first[1], first[3] - first[2]
    if min(nv, ne, nf) <= 0 or max(nv, ne, nf) > MAX_CAGE:
        raise Cut("the cage is empty or too large")
    pts, slot, corners = [], {}, set()
    for _ in range(nv):
        ident, _a, _l = r.take("IIH")
        tail(r)
        tag = r.take("B")
        p = r.take("3d")
        if not finite(p):
            raise Cut("a cage point is not finite")
        _ne, _nf, more = r.take("HHB")
        if more:
            r.skip(more)
        links(r)
        links(r)
        tail(r)
        slot[ident] = len(pts)
        pts.append(list(p))
        if tag == 3:
            corners.add(ident)
    edges, sharp = {}, []
    for _ in range(ne):
        ident, _a, _l = r.take("IIH")
        tail(r)
        tag = r.take("B")
        r.take("H")
        _s0, _s1, start = r.take("3d")
        v = links(r)
        around = links(r)
        end = start
        for n, at in tail(r):
            if n == 8:
                end = struct.unpack_from("<d", r.b, at)[0]
        if len(v) != 2 or v[0][0] not in slot or v[1][0] not in slot:
            raise Cut("a cage edge has no ends")
        pair = (slot[v[0][0]], slot[v[1][0]])
        edges[ident] = pair
        if tag == 2:
            if len(around) != 1:
                sharp.append((*pair, math.inf))
        elif start > 0 or end > 0:
            sharp.append((*pair, (start + end) / 2.0))
    faces = []
    for _ in range(nf):
        r.take("IIH")
        tail(r)
        r.take("II")
        r.take("H")
        ring = links(r)
        tail(r)
        loop = []
        for e, back in ring:
            if e not in edges:
                raise Cut("a cage face uses a missing edge")
            loop.append(edges[e][1 if back else 0])
        faces.append(loop)
    return {"v": pts, "f": faces, "crease": sharp, "corners": len(corners)}


def camera(r: Reader) -> dict:
    start = r.p
    v = r.take("B4I")
    if v[0] >> 4 != 1:
        raise Cut("an unknown viewport version")
    eye, look, up = r.take("3d"), r.take("3d"), r.take("3d")
    r.skip(72)
    fr = r.take("6d")
    r.skip(24)
    if not finite(eye + look + up + fr):
        raise Cut("a view is not finite")
    ident = ""
    if r.p + 16 <= r.end and v[0] & 15 >= 2:
        ident = r.ident()
    size = math.dist(look, (0, 0, 0))
    if size < 1e-12 or fr[3] - fr[2] <= 0 or fr[1] - fr[0] <= 0:
        raise Cut("a view has no direction")
    return {"persp": v[4] == 2, "eye": list(eye), "look": [c / size for c in look], "up": list(up), "frustum": list(fr), "id": ident, "at": start}


def view(r: Reader) -> dict:
    out = {"name": "", "cam": None, "page": None}
    for code, _size, a, z in r.chunks():
        q = r.inside(a, z)
        if code == VIEWPORT:
            try:
                out["cam"] = camera(q)
            except Cut:
                pass
        elif code == VIEW_NAME:
            out["name"] = q.string()
        elif code == VIEW_PAGE:
            ver, kind = q.take("BI")
            w, h = q.take("2d")
            if kind == 1 and ver >> 4 == 1 and finite((w, h)) and 0 < w < 1e5 and 0 < h < 1e5:
                out["page"] = (w, h)
        elif code == 0xFFFFFFFF:
            break
    return out


def views(r: Reader) -> list:
    r.take("I")
    return [view(r.inside(a, z)) for code, _s, a, z in r.chunks() if code == VIEW]


def detail(r: Reader) -> dict:
    """A page's window onto the model: its frame on the page and what it shows."""
    whole = r.b[r.p:r.end]
    at = whole.find(struct.pack("<I", VIEWPORT), 0, 200)
    if at < 0:
        raise Cut("a page window shows nothing")
    q = r.inside(r.p + at, r.end)
    _code, size = q.take("I"), q.take("q" if r.wide else "i")
    cam = camera(r.inside(q.p, q.p + size))
    # the frame is a closed five point line: its count, five knots, its count again and fifteen numbers
    mark = struct.pack("<I5d I".replace(" ", ""), 5, 0.0, 1.0, 2.0, 3.0, 4.0, 5)
    k = whole.find(mark)
    if k < 0:
        raise Cut("a page window has no plain frame")
    pts = r.inside(r.p + k + len(mark), r.end).take("15d")
    if not finite(pts):
        raise Cut("a page window has no plain frame")
    xs, ys = pts[0::3], pts[1::3]
    return {"cam": cam, "box": [min(xs), min(ys), max(xs), max(ys)]}


def index(path: str) -> dict:
    """Everything this module knows how to read, by object id."""
    with open(path, "rb") as fh:
        data = fh.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise InterchangeError("The 3DM file is larger than 2 GB.", "too_large")
    out = {"objects": {}, "defs": {}, "groups": {}, "named": [], "views": [], "bad": []}
    if data[:23] != MAGIC:
        return out
    try:
        wide = int(data[24:32]) >= 50
    except ValueError:
        return out
    r = Reader(data, 32, None, wide)
    for code, _size, a, z in r.chunks():
        t = r.inside(a, z)
        if code == SETTINGS:
            for c2, _s, a2, z2 in t.chunks():
                if c2 in (VIEWS, NAMED_VIEWS):
                    try:
                        out["views" if c2 == VIEWS else "named"] = views(r.inside(a2, z2))
                    except (Cut, struct.error):
                        out["bad"].append("views")
        elif code == OBJECTS:
            objects(t, out)
        elif code == INSTANCES:
            records(t, DEFINITION, out, "defs")
        elif code == GROUPS:
            records(t, GROUP, out, "groups")
    members(out)
    return out


def payload(r: Reader):
    cls, body = "", None
    for c, _s, a, z in r.chunks():
        if c == CLASS:
            for c2, _s2, a2, z2 in r.inside(a, z).chunks():
                if c2 == CLASS_ID and z2 - a2 >= 16:
                    cls = r.inside(a2, z2).ident()
                elif c2 == CLASS_DATA and body is None:
                    body = r.inside(a2, z2)
    return cls, body


def records(t: Reader, code: int, out: dict, slot: str) -> None:
    n = 0
    for c, _s, a, z in t.chunks():
        if c != code:
            continue
        cls, body = payload(t.inside(a, z))
        if body is None:
            continue
        out[slot][n] = body
        n += 1


def objects(t: Reader, out: dict) -> None:
    readers = {REFERENCE: ("instance", reference), SUBD: ("subd", cage), TEXT: ("text", text), DOT: ("dot", dot), DETAIL: ("detail", detail)}
    for c, _s, a, z in t.chunks():
        if c != OBJECT:
            continue
        box = t.inside(a, z)
        cls, body = payload(box)
        at = None
        for c2, _s2, a2, z2 in t.inside(a, z).chunks():
            if c2 == ATTRIBUTES:
                try:
                    at = attributes(t.inside(a2, z2))
                except (Cut, struct.error):
                    pass
        if at is None:
            continue
        rec = {**at, "class": cls[:8], "what": "", "error": ""}
        job = readers.get(cls[:8])
        if job and body is not None:
            rec["what"] = job[0]
            try:
                rec["data"] = job[1](body)
            except (Cut, struct.error, OverflowError) as err:
                rec["error"] = str(err) or "not read"
        out["objects"][at["id"]] = rec


def members(out: dict) -> None:
    """A block definition names its objects by id; the list is found by the ids that the object table knows."""
    known = {k: uuid.UUID(k).bytes_le for k in out["objects"]}
    raw_of = {v: k for k, v in known.items()}
    wanted = {o["data"]["def"] for o in out["objects"].values() if o["what"] == "instance" and not o["error"]}
    found = {}
    for body in out["defs"].values():
        raw = bytes(body.b[body.p:body.end])
        ident = next((w for w in wanted if raw.find(uuid.UUID(w).bytes_le, 0, 200) >= 0), None)
        if ident is None:
            continue
        ids, i = [], 0
        while i + 20 <= len(raw):
            key = raw_of.get(raw[i + 4:i + 20])
            if key is None:
                i += 1
                continue
            n = struct.unpack_from("<I", raw, i)[0]
            if n and i + 4 + 16 * n <= len(raw):
                ids = [raw_of.get(raw[i + 4 + 16 * k:i + 20 + 16 * k]) for k in range(min(n, MAX_RECORDS))]
                break
            i += 1
        k = raw.find(uuid.UUID(ident).bytes_le)
        found[ident] = {"name": title(raw, k + 16), "members": [x for x in ids if x]}
    out["defs"] = found
    names = {}
    for n, body in out["groups"].items():
        try:
            names[n] = groupname(body)
        except (Cut, struct.error):
            pass
    out["groups"] = names


def title(raw: bytes, at: int) -> str:
    for step in range(16):
        try:
            q = Reader(raw, at + step)
            n = q.take("I")
            if 1 < n < 256:
                q.p -= 4
                s = q.string()
                if len(s) == n - 1 and s.isprintable():
                    return s
        except Cut:
            break
    return ""


def groupname(r: Reader):
    first = r.take("B")
    if first >> 4 != 1:
        raise Cut("an unknown group version")
    return r.take("i"), r.string()
