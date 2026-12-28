"""STEP files with thousands of edges on one face. The reader's repair compares every edge with every other, which can take many
minutes; for such files alone it is left out. Whether the body is valid is still checked after reading."""

import re

EDGES = 300
LOOP = re.compile(rb"(?:EDGE_LOOP|ADVANCED_FACE)\s*\(([^;]*);")
SLOW = ("FixSelfIntersectionMode", "FixSelfIntersectingEdgeMode", "FixIntersectingEdgesMode", "FixNonAdjacentIntersectingEdgesMode", "FixIntersectingWiresMode", "FixNotchedEdgesMode", "FixSplitFaceMode")


def has_long_loops(path: str) -> bool:
    with open(path, "rb") as fh:
        text = fh.read()
    return any(m.end() - m.start() > EDGES * 3 and m.group(1).count(b"#") > EDGES for m in LOOP.finditer(text))


def ease(reader, path: str) -> bool:
    """To be called between reading the file and translating it, because reading sets the parameters anew."""
    if not hasattr(reader, "SetShapeFixParameters") or not has_long_loops(path):
        return False
    from OCP.TCollection import TCollection_AsciiString as Text

    held = reader.GetShapeFixParameters()
    for name in SLOW:
        key = Text("FixShape." + name)
        if held.IsBound(key):
            held.UnBind(key)
        held.Bind(key, Text("0"))
    reader.SetShapeFixParameters(held)
    return True
