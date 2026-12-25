from ezdxf.entities.dxfgroups import DXFGroup

KINDS = {"LINE", "CIRCLE", "ARC", "POINT", "LWPOLYLINE", "ELLIPSE", "SOLID", "TRACE", "3DFACE"}


def _plain(e, grouped: set) -> bool:
    return (e.dxftype() in KINDS and not (e.xdata and e.xdata.data) and not e.has_extension_dict and not e.reactors and not e.appdata
            and e.dxf.handle not in grouped)


def lift(doc) -> dict:
    """Takes the entities that need no translation out of a document that is about to become text, and returns the full order of every space
    they were taken from. `put_back` returns them to the document read from that text."""
    grouped = {e.dxf.handle for _name, g in doc.groups if isinstance(g, DXFGroup) for e in g}
    held = {}
    for layout in doc.blocks:
        space = layout.entity_space.entities
        order, rest = [], []
        for e in space:
            if not e.is_alive:
                continue
            if _plain(e, grouped):
                order.append(e)
            else:
                order.append(e.dxf.handle)
                rest.append(e)
        if len(rest) < len(order):
            held[layout.block_record_handle] = order
            space[:] = rest
    return held


def put_back(doc, held: dict) -> None:
    for layout in doc.blocks:
        order = held.get(layout.block_record_handle)
        if not order:
            continue
        space = layout.entity_space.entities
        there = {e.dxf.handle: e for e in space}
        known = {o for o in order if isinstance(o, str)}
        out = [e for h, e in there.items() if h not in known]
        for o in order:
            if not isinstance(o, str):
                doc.entitydb[o.dxf.handle] = o
                out.append(o)
            elif o in there:
                out.append(there[o])
        space[:] = out
