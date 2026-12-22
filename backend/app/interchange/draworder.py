"""What lies over what. A DXF file holds its objects in that order. A DWG file is drawn by ascending handle, and a table under the
block's extension dictionary, SORTENTSTABLE, gives an object another handle to be sorted by (Open Design Specification for .dwg
files, objects SORTENTSTABLE and DICTIONARY)."""

NAME = "ACAD_SORTENTS"


def _table(layout):
    rec = layout.block_record
    if not rec.has_extension_dict:
        return None
    found = rec.get_extension_dict().dictionary.get(NAME)
    return found if found is not None and found.dxftype() == "SORTENTSTABLE" else None


def stamp(doc, new: bool) -> int:
    """Brings the tables that came with the file up to date and, with `new`, gives one to every space whose objects are not in the
    order of their handles. Returns how many spaces of that kind were left without one."""
    left = 0
    for layout in doc.blocks:
        own = [int(e.dxf.handle, 16) for e in layout.entity_space.entities if e.is_alive and e.dxf.handle]
        want = sorted(own)
        if not new and _table(layout) is None:
            left += want != own
            continue
        if want == own and _table(layout) is None:
            continue
        layout.set_redraw_order([("%X" % h, "%X" % s) for h, s in zip(own, want) if h != s])
    return left


def ordered(layout) -> list:
    """The objects of a layout or block from the lowest to the highest."""
    out = list(layout)
    table = _table(layout)
    given = {}
    for h, s in table or ():
        try:
            given[h] = int(s, 16)
        except (TypeError, ValueError):
            continue
    if not given:
        return out
    try:
        return sorted(out, key=lambda e: given.get(e.dxf.handle, int(e.dxf.handle, 16)) or 1 << 128)
    except (TypeError, ValueError):
        return out
