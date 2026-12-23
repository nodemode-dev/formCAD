"""Opens a SketchUp file of any version and gives its scene."""

import re

from app.interchange.errors import InterchangeError
from app.interchange.sketchup import packed, stream
from app.interchange.sketchup.scene import Face, Part, Place, Scene

HEAD = b"\xff\xfe\xff\x0eS\x00k\x00e\x00t\x00c\x00h\x00U\x00p\x00"
MAX_BYTES = 1 << 30
CLASS = re.compile(rb"\xff\xff..(..)(CMaterial|CLayer|CEdge)", re.S)


def version_map(data: bytes) -> dict:
    i = data.find(b"CVersionMap", 0, 1 << 20)
    if i < 0:
        raise stream.Broken("the table of versions is missing")
    s = stream.Stream(data, {}, i + 11)
    out = {}
    for _ in range(1000):
        name = s.text()
        if not name:
            break
        out[name] = s.take("I")
        if name == "End-Of-Version-Map":
            break
    return out


def first(data: bytes, name: bytes) -> int:
    """Where the definition of a class starts in the stream."""
    mark = len(name).to_bytes(2, "little") + name
    at = data.find(mark)
    while at >= 0:
        if data[at - 4:at - 2] == b"\xff\xff":
            return at - 4
        at = data.find(mark, at + 1)
    return -1


def old(data: bytes) -> Scene:
    versions = version_map(data)
    m, y = first(data, b"CMaterial"), first(data, b"CLayer")
    if y < 0:
        raise stream.Broken("the layers are missing")
    root = stream.Obj("CSketchUpModel", 0)
    s = stream.Stream(data, versions, (m if 0 <= m < y else y) - 4)
    cut = ""
    try:
        if 0 <= m < y:
            root.f["materials"] = [s.link(("CMaterial",)) for _ in range(s.count())]
            s.after_materials(root)
        else:
            s.layers_on(root)
    except stream.Broken as err:
        if "entities" not in root.f:
            raise
        cut = str(err)
    return convert(s, root, data, cut)


def unit(data: bytes, start: int) -> int:
    mark = b"\xff\xfe\xff\x0a" + "LengthUnit".encode("utf-16-le") + b"\x04"
    at = data.find(mark, start)
    if at < 0:
        at = data.find(mark)
    return int.from_bytes(data[at + len(mark):at + len(mark) + 4], "little") if at >= 0 else 0


def convert(s, root, data: bytes, cut: str) -> Scene:
    out = Scene()
    out.cut = cut
    out.unit = unit(data, s.p)
    for o in s.objects:
        if isinstance(o, stream.Obj) and o.cls == "CMaterial" and "rgba" in o.f:
            r, g, b, _a = o.f["rgba"]
            see = o.f.get("alpha", 1.0) if o.f.get("see") else 1.0
            out.materials[id(o)] = (o.f["name"], (r, g, b), max(0.0, min(1.0, see)) if see == see else 1.0)
            out.textures += int(o.f.get("kind") == 1)
            held = o.f["texture"].f if o.f.get("kind") == 1 else {}
            pic = held.get("picture")
            if isinstance(pic, stream.Obj) and pic.f.get("data") and held.get("size"):
                out.pictures[id(o)] = (bytes(pic.f["data"]), held["size"], (held.get("path") or "").replace("\\", "/").rpartition("/")[2])
        elif isinstance(o, stream.Obj) and o.cls == "CLayer":
            out.layers[id(o)] = (o.f.get("name") or "", not o.f.get("flags"))
    key = lambda x: None if s.get(x) is None else id(s.get(x))
    out.root = part(s, root, "Model", key, out)
    byid = {id(o): o for o in s.objects if isinstance(o, stream.Obj) and o.cls == "CComponentDefinition" and "entities" in o.f}
    left = [out.root]
    while left:
        for p in left.pop().places:
            if p.part in byid and p.part not in out.parts:
                o = byid[p.part]
                out.parts[p.part] = part(s, o, o.f.get("name") or "", key, out)
                left.append(out.parts[p.part])
    return out


def part(s, holder, name: str, key, out: Scene) -> Part:
    p = Part(name)
    slot, used, loose = {}, set(), []

    def corner(x):
        v = s.get(x)
        if v is None or "p" not in v.f:
            raise stream.Broken("an edge has no corner")
        if id(v) not in slot:
            slot[id(v)] = len(p.points)
            p.points.append(v.f["p"])
        return slot[id(v)]

    for x in holder.f.get("entities", ()):
        o = s.get(x)
        if o is None:
            continue
        hidden, mat, layer = bool(o.f.get("hidden")), key(o.f.get("material")), key(o.f.get("layer"))
        if o.cls == "CEdge":
            loose.append((o, layer, hidden))
        elif o.cls == "CFace":
            rings = []
            for lp in o.f["loops"]:
                ring = []
                for u in getattr(s.get(lp), "f", {}).get("uses", ()):
                    use = s.get(u)
                    e = s.get(use.f.get("edge")) if use is not None else None
                    if e is None or "b" not in e.f:
                        raise stream.Broken("a face uses a missing edge")
                    used.add(id(e))
                    ring.append(corner(e.f["b"] if use.f["back"] else e.f["a"]))
                rings.append(ring)
            if rings:
                p.faces.append(Face(rings, mat or key(o.f.get("behind")), layer, hidden))
        elif o.cls in ("CGroup", "CComponentInstance"):
            if o.f.get("def") is not None:
                p.places.append(Place(key(o.f["def"]), o.f["matrix"], o.f.get("name") or "", mat, layer, hidden))
        elif o.cls == "CText":
            p.texts.append((o.f["p"], o.f["text"], layer))
        else:
            out.other[o.cls] = out.other.get(o.cls, 0) + 1
    for o, layer, hidden in loose:
        if id(o) not in used and not hidden:
            p.lines.append((corner(o.f["a"]), corner(o.f["b"]), layer))
    return p


def load(path: str) -> Scene:
    with open(path, "rb") as fh:
        data = fh.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise InterchangeError("The SketchUp file is larger than 1 GB.", "too_large")
    if not data.startswith(HEAD):
        raise InterchangeError("This is not a SketchUp file: its first bytes are different.", "badfile")
    said = re.match(r"\{([0-9.]+)\}", data[36:80].decode("utf-16-le", "replace"))
    version = said.group(1) if said else ""
    try:
        at = data.find(b"PK\x03\x04", 0, 256)
        out = packed.read(data, at) if at >= 0 else old(data)
    except (packed.Broken, stream.Broken) as err:
        raise InterchangeError("The SketchUp file cannot be read: %s." % err, "badfile")
    out.version = version
    return out
