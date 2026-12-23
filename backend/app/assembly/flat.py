"""An assembly as one plain drawing: every shown body of its components as a solid in its place. Writers of files that know no
components take this instead of the document, which is not changed."""

import copy

import numpy as np

from app.assembly import parts, store, walk
from app.doc.model import SPACE_MODEL
from app.param.units import mm_per_unit
from app.render import looks
from app.solid import blobs, work


def shown(doc) -> tuple:
    """The bodies of the components that are seen, each with its number in the 3D picture, and the number of all."""
    out, n = [], 0
    if doc is not None and store.is_assembly(doc.drawing):
        for inst in walk.instances(doc):
            if inst.record["type"] == "assembly" or inst.part is None:
                continue
            for b in inst.part.bodies:
                n += 1
                if inst.visible and not inst.suppressed:
                    out.append((n, inst, b))
    return out, n


def drawing(doc, report, chosen=None) -> tuple:
    """The drawing to write, and the handles in it of the bodies chosen in the 3D picture of an assembly."""
    d = doc.drawing
    found, total = shown(doc)
    if not found:
        return d, chosen
    numbers = {total + i: e.handle for i, e in enumerate((e for e in d.ordered_entities() if e.kind == "solidbody" and e.owner == SPACE_MODEL), 1)}
    want = {int(n) for n in chosen or ()}
    x = copy.copy(d)
    x.header, x.blobs, x.ents, x.relations = dict(d.header), dict(d.blobs), dict(d.ents), {}
    x.spaces = {**d.spaces, SPACE_MODEL: list(d.spaces.get(SPACE_MODEL, ()))}
    x.recorder = None
    x.way_back = {}
    s = mm_per_unit(d)
    lost = 0
    for n, inst, b in found:
        if want and n not in want:
            continue
        name = inst.record["label"] + ("" if len(inst.part.bodies) == 1 else " / " + b.name)
        k = inst.part.mm_per_unit / s
        try:
            m = np.array(inst.world, dtype=np.float64)
            mm = m.copy()
            mm[:3, 3] *= s
            got = work.kcall("transform", {"id": parts.shapes(inst.part, b), "matrix": [float(v) for v in mm[:3].reshape(-1)]}, work.LONG)
        except work.SolidError as err:
            lost += 1
            report.warn("%s is not in the file. %s" % (name, err))
            continue
        e = work.new_body(x, got["id"], got["summary"], name, {"op": "component"}, b.rgb)
        e.material = b.material
        ent, src = b.ent, inst.part
        if ent is None and inst.part.source == "light":
            src, full = inst.part.full_body(b)
            ent = full.ent
        if ent is not None and len(ent.face_ids) == len(e.face_ids):
            e.face_ids = list(ent.face_ids)
            e.paint, e.skin = copy.deepcopy(ent.paint or {}), copy.deepcopy(ent.skin or {})
            if e.skin:
                looks.rescale(e, k)
                back = looks.poses(src.drawing).get(ent.handle) if src.source == "file" else None
                inside = np.eye(4) if back is None else back.copy()
                inside[:3, 3] *= k
                x.way_back[x.next_handle] = inside @ np.linalg.inv(m)
                for pic in looks.mentions(e.skin):
                    data = looks.read(src.drawing, pic)
                    if data is not None:
                        x.blobs.setdefault(blobs.PICTURE_DIR + pic, data)
        e.handle = numbers[n] = x.next_handle
        x.next_handle += 1
        x.ents[e.handle] = e
        x.spaces[SPACE_MODEL].append(e.handle)
    if lost:
        report.drop("solidbody", lost)
    return x, [numbers[n] for n in want if n in numbers] or [-1] if want else None
