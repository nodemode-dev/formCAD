"""A product tree as a FormCAD assembly: every distinct part is read by the kernel once, and every placement becomes an
embedded component that shares the stored shape."""

import copy

import numpy as np

from app.interchange.brep import bring
from app.interchange.brep.model import Node
from app.interchange.errors import InterchangeError


def leaves(node, M=None, trail=(), out=None, hidden=False, depth=0):
    """Every placed part of a tree with its place in the whole."""
    out = [] if out is None else out
    here = np.eye(4) if M is None else M
    if node.matrix is not None:
        step = np.eye(4)
        step[:3] = node.matrix
        here = here @ step
    hidden = hidden or node.hidden
    if node.bodies:
        out.append((trail + (node.name,), here, node, hidden))
    if depth < 64:
        for c in node.children:
            leaves(c, here, trail + (node.name,), out, hidden, depth + 1)
    return out


def assembly(root, path, fmt, report, options=None, unit="mm", tol=1e-5):
    from app.assembly import props as aprops
    from app.assembly import store, xform
    from app.doc.entities import entity_from_dict
    from app.param.units import mm_per_unit
    from app.solid import ids

    placed = leaves(root)
    if not placed:
        raise InterchangeError("The assembly holds no parts that can be read.", "empty")
    slots, unique = {}, []
    for _trail, _M, node, _h in placed:
        key = node.key if node.key is not None else id(node)
        if key not in slots:
            slots[key] = "part %d" % len(unique)
            unique.append(Node(slots[key], node.bodies + [], [], np.eye(4)[:3], key=("slot", len(unique))))
    flat = Node("parts", [], [Node(n.name, [], [Node(b.name, [b])  for b in n.bodies], n.matrix) for n in unique])
    d = bring.drawing(flat, path, fmt, report, None, options, unit, tol)
    by_slot = {}
    for e in list(d.entities("model")):
        trail = (e.source or {}).get("path") or []
        slot = next((p for p in trail if p in slots.values()), None)
        if slot is None and len(unique) == 1:
            slot = unique[0].name
        by_slot.setdefault(slot, []).append(d.erase_entity(e.handle))
    h = store.blank()
    k = mm_per_unit(d)
    for n, (trail, M, node, hidden) in enumerate(placed, 1):
        bodies = by_slot.get(slots[node.key if node.key is not None else id(node)])
        if not bodies:
            continue
        m = M.copy()
        m[:3, 3] /= k
        try:
            m = xform.as_matrix(m)
        except xform.TransformError as err:
            report.warn("%s is left out: %s" % (trail[-1], err))
            continue
        cid = "C%d" % n
        space = "part:%s" % cid
        d.ensure_space(space)
        for body in bodies:
            c = entity_from_dict(copy.deepcopy(body.to_dict()))
            c.handle = 0
            c.reactors = []
            c.face_ids, c.edge_ids = ids.fresh(d, len(c.face_ids), len(c.edge_ids))
            c.source = {key: v for key, v in c.source.items() if key not in ("path", "def")}
            d.add_entity(c, space)
        props = {}
        for key, v in (("source_file", node.file), ("source_config", node.config)):
            if v:
                props[key] = aprops.clean_value(v[-500:])
        label = " / ".join(t for t in trail[1:] if t) or node.name
        store.put(d, {
            "name": cid, "id": cid, "n": n, "label": store.unique_label(d, store.clean_label(label, cid)), "type": "embedded", "ref": {}, "embedded": {"space": space},
            "transform": xform.to_list(m), "visible": not hidden, "suppressed": False, "fixed": True, "config": "", "props": props, "sig": {}, "cache": {}, "search": {}, "note": "",
        })
        h["next"] = n + 1
    store.save_header(d, h)
    report.counts.pop("bodies", None)
    report.notes = [t for t in report.notes if " 3D bod" not in t]
    report.count("components", len(store.components(d)))
    report.count("distinct parts", len(unique))
    return d
