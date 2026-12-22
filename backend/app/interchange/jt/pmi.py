"""The annotations of a JT file: their kind, their words and the views they stand in."""

from app.interchange.jt.box import JtError

MAX_ROWS = 100_000


class Note:
    __slots__ = ("kind", "words", "props")

    def __init__(self, kind, words, props=None):
        self.kind, self.words, self.props = kind, words, props or {}


class Annotations:
    def __init__(self):
        self.notes, self.views, self.attributes = [], [], []
        self.partly = ""


def rows(c):
    n = c.i32()
    if not 0 <= n <= min(MAX_ROWS, c.left()):
        raise JtError("The annotations are damaged.")
    return range(n)


def text(strings, i):
    return strings[i] if 0 <= i < len(strings) else ""


def base(c, version):
    c.i32()
    if c.u8():
        c.many("f", 9)
    c.f32()
    if version is None or version > 4:
        c.u8()


def segments(c):
    """Where each line of a drawn annotation starts. Version 10 writes four bytes for each, not two."""
    n = c.count(2)
    c.many("i" if c.major >= 10 else "h", n)
    return n


def marks(c):
    c.many("h", c.count(2))


def flat(c, version):
    """An annotation in a plane: what stands in it, as numbers of strings."""
    base(c, version)
    found = []
    for _ in rows(c):
        found.append(c.i32())
        c.many("i", 2)
        c.many("f", 7)
        segments(c)
        c.many("f", c.count(4))
    segments(c)
    if version is None or version > 4:
        marks(c)
    if version is None:
        marks(c)
    c.many("f", c.count(4))
    return found


def spatial(c, version):
    base(c, version)
    found = [c.i32()]
    c.i16()
    segments(c)
    c.many("f", c.count(4))
    return found


EARLY = (
    ("Dimension", flat, 0), ("Note", flat, 1), ("Datum feature", flat, 0), ("Datum target", flat, 0), ("Feature control frame", flat, 0), ("Line weld", flat, 0),
    ("Spot weld", spatial, 12), ("Surface finish", flat, 0), ("Measurement point", spatial, 12), ("Locator", flat, 0), ("Reference geometry", spatial, 0),
)


def groups(c, out):
    for _ in rows(c):
        c.i32()
        for _ in rows(c):
            kind = c.i32()
            if kind == 1:
                c.i32()
            elif kind == 2:
                c.f64()
            elif kind == 3:
                c.i32()
            else:
                raise JtError("The annotations are damaged.")
            c.many("i", 2)


def read(c):
    """The annotations of a segment, from the byte after the head of its object."""
    out = Annotations()
    late = c.major >= 10
    version = c.u8() if late else c.i16()
    c.i16()
    if late:
        version = None
    waiting = []
    if not late:
        for kind, how, more in EARLY:
            for _ in rows(c):
                found = how(c, version)
                if more == 12 and version >= 4:
                    c.many("f", 12)
                elif more == 1 and version > 5:
                    c.u32()
                waiting.append((kind, found, {}))
    groups(c, out)
    if not late:
        for _ in rows(c):
            c.i32()
            c.many("f", 9)
    for _ in rows(c):
        c.many("i", 5)
    attributes = [c.many("i", 2) for _ in rows(c)]
    strings = table(c)
    out.attributes = [(text(strings, a), text(strings, b)) for a, b in attributes]
    out.notes = [Note(kind, words(strings, found)) for kind, found, _ in waiting]
    if not late and c.left() < 4:
        return out
    try:
        for _ in rows(c):
            c.many("f", 15)
            row = c.many("i", 4)
            out.views.append((text(strings, row[3]), bool(row[1])))
            if late:
                pairs(c)
        for _ in rows(c):
            found = flat(c, version)
            props = pairs(c)
            name = text(strings, c.i32())
            c.i32()
            c.many("H", 3 if version is None or version > 6 else 2)
            out.notes.append(Note(name or "Annotation", words(strings, found), props))
    except JtError as err:
        out.partly = str(err)
    return out


def table(c):
    """The list of texts: letters of one byte in version 8, of two bytes later."""
    start = c.i
    for wide in (c.major > 8, c.major <= 8):
        c.i = start
        try:
            return [c.text() if wide else c.bytetext() for _ in rows(c)]
        except JtError as err:
            fault = err
    raise fault


def pairs(c):
    """Names and values as text, each followed by a byte that is 1 for one the reader should keep to himself."""
    out = {}
    for _ in rows(c):
        key, hidden = c.text(), c.u8()
        value, hidden_too = c.text(), c.u8()
        if key and not hidden and not hidden_too:
            out[key] = value
    return out


def words(strings, found):
    return " ".join(t for t in (text(strings, i).strip("\0 ") for i in found) if t)


SILENT = {"MVStyle", "Part Transform", "Multicad Geometry", "Centerline", "Section", "CuttingPlane"}
FORMS = ("profile of a line", "circular runout", "perpendicularity", "position", "total runout", "profile of a surface", "cylindricity", "symmetry", "angularity", "parallelism", "concentricity", "flatness", "circularity", "straightness")
LIMITS = {"0": " LMC", "1": " MMC"}


def figure(props, key, digits=None):
    try:
        v = float(props[key])
    except (KeyError, ValueError):
        return str(props.get(key, ""))
    if digits is not None and digits.isdigit():
        return "%.*f" % (min(int(digits), 9), v)
    return "%.10g" % v


def phrase(note):
    """An annotation in words, or nothing for one that only steers the picture. The drawn letters are numbers of shapes in
    newer files, so the words are put together from what is stored beside them."""
    p, kind = note.props, note.kind
    if kind in SILENT:
        return ""
    said = [p[k].strip() for k in sorted(p) if k.endswith(".string") and p[k].strip()]
    if kind in ("DatumFeatureSymbol", "Datum feature") and p.get("label"):
        return "Datum %s" % p["label"]
    if kind == "FeatureControlFrame":
        form = p.get("characteristic", "")
        out = [FORMS[int(form)] if form.isdigit() and int(form) < len(FORMS) else "tolerance"]
        for i in range(8):
            at = "ToleranceCompartment[%d]." % i
            if at + "value" not in p:
                break
            out[-1] += " %s%s" % (p[at + "value"], LIMITS.get(p.get(at + "modifier", ""), ""))
            for which in ("PrimaryDatum", "SecondaryDatum", "TertiaryDatum"):
                label = p.get("%s%s.Reference[0].label" % (at, which))
                if label:
                    out.append(label + LIMITS.get(p.get("%s%s.Reference[0].modifier" % (at, which), ""), ""))
        return " | ".join(out)
    if kind in ("Dimension", "Chamfer") and "value" in p:
        text_ = figure(p, "value", p.get("precision"))
        digits = p.get("tolerancePrecision")
        if "upperDelta" in p and "lowerDelta" in p and p.get("upperDelta") + p.get("lowerDelta") not in ("", "00"):
            up, low = figure(p, "upperDelta", digits), figure(p, "lowerDelta", digits)
            same = up.lstrip("+") == low.lstrip("-") and low.startswith("-")
            text_ += " +/-%s" % up if same else " +%s %s" % (up, low)
        return " ".join([("R" if p.get("type") == "3" and kind == "Dimension" else "") + text_] + said)
    if said:
        return " ".join(said)
    seen = "".join(ch for ch in note.words if ch >= " ").strip()
    return seen if sum(ch.isalnum() for ch in seen) else ""
