"""The simple objects of a drawing go into a DWG file without a DXF text in between. The DXF writer says what each one is made of, the
DWG writer takes it from a stand-in that only holds those values. An object that anything else refers to goes the long way."""

import copy
import re

from app.interchange import dxfcommon as C
from app.interchange import dxfobjs

KINDS = {"line": "LINE", "circle": "CIRCLE", "arc": "ARC", "point": "POINT", "ellipse": "ELLIPSE", "ray": "RAY", "xline": "XLINE", "solid": "SOLID", "text": "TEXT",
         "mtext": "MTEXT", "lwpolyline": "LWPOLYLINE", "insert": "INSERT"}
FEW = 200
BLOCK = re.compile(r"[\w][\w \-]*\Z")
HEX = re.compile(r"^\s*([0-9A-Fa-f]{1,16})\s*$", re.M)
THICK = {"LINE", "CIRCLE", "ARC", "POINT", "SOLID", "TEXT", "LWPOLYLINE"}


class Values:
    """The attributes of a stand-in, asked the way the attributes of a DXF object are asked."""

    def __init__(self, given: dict):
        self.__dict__.update(given)

    def get(self, key, default=None):
        return self.__dict__.get(key, default)

    def hasattr(self, key) -> bool:
        return key in self.__dict__

    def is_supported(self, key) -> bool:
        return key in self.__dict__


class Stand:
    is_alive = True
    xdata = None
    has_extension_dict = False
    has_columns = False
    attribs = ()
    seqend = None
    text = ""
    rows = ()

    def __init__(self, kind: str, given: dict):
        self.kind = kind
        self.dxf = Values(given)

    def dxftype(self) -> str:
        return self.kind

    def get_reactors(self) -> list:
        return []

    def set_points(self, rows, format="xyseb") -> None:
        self.rows = rows

    def get_points(self, format="xyseb") -> list:
        return self.rows

    @property
    def closed(self) -> bool:
        return bool(self.dxf.get("flags", 0) & 1)

    def real(self, doc):
        """The same object as the DXF library knows it, for the preview picture."""
        from ezdxf.entities import factory

        e = factory.new(self.kind, dxfattribs={k: v for k, v in self.dxf.__dict__.items() if k != "handle"}, doc=doc)
        if self.rows:
            e.set_points(self.rows, format="xyseb")
        return e


class _Space:
    def new_entity(self, kind: str, given: dict) -> Stand:
        if kind not in THICK:
            given.pop("thickness", None)
        return Stand(kind, given)


def _spoken_of(d) -> set:
    out = {int(h) for g in d.tables["groups"].values() for h in g.get("members") or ()} if "groups" in d.tables else set()
    foreign = d.foreign.get(dxfobjs.KEY) if isinstance(d.foreign, dict) else None
    for row in ((foreign or {}).get("items") or {}).values():
        out.update(int(x, 16) for x in HEX.findall(str(row[2])))
    for e in d.ents.values():
        k = e.kind
        if k == "hatch":
            for loop in e.loops:
                out.update(int(h) for h in loop.get("sources") or ())
        elif k == "viewport":
            clip = getattr(e, "clip", None)
            if isinstance(clip, int):
                out.add(clip)
        elif k == "leader":
            note = (e.extra.get(C.KEEP) or {}).get("annotation")
            if note:
                out.add(int(note[1]))
    return out


def _plain(e) -> bool:
    if e.xdata or e.reactors or e.extra or e.annotation_scales or e.plot_style != "ByLayer" or e.handle <= 0:
        return False
    n = e.normal
    if n[0] or n[1] or n[2] != 1.0:
        return False
    if e.kind == "mtext":
        return not e.columns
    if e.kind == "insert":
        return not e.attributes
    return True


def split(d, version: str, report) -> tuple:
    """The drawing without its simple objects, and those as stand-ins by the space they are in."""
    from app.interchange import dxf_write

    if len(d.ents) < FEW or any("%{" in (getattr(e, "text", "") or getattr(e, "contents", "")) for e in d.ents.values() if e.kind in ("text", "mtext")):
        return d, {}
    taken, spaces, known = {}, dict(d.spaces.items()), None
    w = dxf_write.Writer(d, version, report)
    space = _Space()
    for name, handles in d.spaces.items():
        rec = d.tables["blocks"].get(name[6:]) if name.startswith("block:") else None
        if name != "model" and (rec is None or rec.get("xref") or rec.get("edit") or not BLOCK.match(name[6:])):
            continue
        if any(a >= b for a, b in zip(handles, handles[1:])):
            continue
        rest, out = [], []
        for h in handles:
            e = d.ents.get(h)
            if e is None or e.kind not in KINDS or not _plain(e):
                rest.append(h)
                continue
            if known is None:
                known = _spoken_of(d)
            stand = None
            if h not in known:
                try:
                    stand = getattr(w, "w_" + e.kind)(e, space)
                except Exception:
                    stand = None
            if not isinstance(stand, Stand) or stand.kind != KINDS[e.kind]:
                rest.append(h)
                continue
            stand.dxf.handle = "%X" % h
            out.append(stand)
            report.count(e.kind)
        if out:
            taken[name], spaces[name] = (out, frozenset(rest)), rest
    if not taken:
        return d, {}
    slim = copy.copy(d)
    slim.recorder = None
    slim.spaces = spaces
    return slim, taken


def as_spelled(doc, held: dict, taken: dict) -> None:
    """A text before 2007 spells letters of other scripts as codes, in the names of layers, linetypes, styles and blocks too. The
    objects that did not go through the text get the same spelling, or they would bring a second layer of that name."""
    if doc.dxfversion >= "AC1021":
        return
    ents = [e for order in held.values() for e in order if not isinstance(e, str)] + [e for stands, _own in taken.values() for e in stands]
    for key, table in (("layer", doc.layers), ("linetype", doc.linetypes), ("style", doc.styles), ("name", doc.block_records)):
        codes = {C._u_escapes(n).casefold(): n for n in (str(x.dxf.get("name", "")) for x in table) if "\\U+" in n}
        for e in ents if codes else ():
            ns = e.dxf.__dict__
            if key in ns:
                ns[key] = codes.get(str(ns[key]).casefold(), ns[key])


def join(doc, taken: dict) -> None:
    """Puts the stand-ins between the objects that came through the DXF text, by their handles. A part that the DXF
    writer added to an object stays behind that object."""
    for name, (stands, own) in taken.items():
        layout = doc.modelspace() if name == "model" else doc.blocks.get(name[6:])
        if layout is None:
            raise ValueError("block %s is not in the document" % name[6:])
        have = layout.entity_space.entities
        out, i = [], 0
        for e in have:
            h = int(e.dxf.handle, 16)
            if h in own:
                while i < len(stands) and int(stands[i].dxf.handle, 16) < h:
                    out.append(stands[i])
                    i += 1
            out.append(e)
        have[:] = out + stands[i:]
