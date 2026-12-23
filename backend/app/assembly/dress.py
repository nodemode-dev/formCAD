"""Colours, materials and pictures on the faces of the parts in an assembly. The part keeps them; the assembly only shows them.
Faces are numbered as the assembly's 3D picture numbers them, and a layout is in the part's own place: each body of that
picture carries the way back there."""

import json

from app.render import looks
from app.solid import blobs


def rows(lp, body) -> list:
    """What to draw on the faces of a body of a loaded part."""
    if body.ent is None:
        return list(getattr(body, "looks", None) or [])
    if not (body.ent.paint or body.ent.skin):
        return []
    done = getattr(body, "looks", None)
    if done is None:
        back = looks.poses(lp.drawing).get(body.handle) if lp.source == "file" and body.ent.skin else None
        at = {pid: i + 1 for i, pid in enumerate(body.face_ids)}
        done = body.looks = [{**r, "faces": [at[f] for f in r["faces"]]} for r in looks.rows(lp.drawing, body.ent, back)]
    return done


def pictures(found: list) -> list:
    return list(dict.fromkeys(n for r in found for n in (r.get("picture"), (r.get("map") or {}).get("pic")) if n))


def keep(host_drawing, lp, body, room: int) -> dict | None:
    """What an assembly keeps for the time when the file of a part is not there, with its pictures."""
    found = rows(lp, body)
    if not found:
        return None
    for name in pictures(found):
        data = looks.read(lp.drawing, name) if body.ent is not None else None
        if data is not None and len(data) <= room:
            host_drawing.blobs.setdefault(blobs.PICTURE_DIR + name, data)
            room -= len(data)
    return {"rows": json.loads(json.dumps(found)), "pics": [{"pic": n} for n in pictures(found)]}


def dressed(doc) -> dict:
    """Every body in the 3D picture of an assembly with faces that look different, by its number there."""
    from app.assembly import walk

    out, n = {}, 0
    for inst in walk.instances(doc):
        if inst.record["type"] == "assembly" or inst.part is None:
            continue
        for b in inst.part.bodies:
            n += 1
            if found := rows(inst.part, b):
                out[n] = found
    d = doc.drawing
    for e in d.ordered_entities():
        if e.kind == "solidbody" and e.owner == "model":
            n += 1
            if found := looks.rows(d, e):
                out[n] = found
    return out


def picture(doc, name: str) -> bytes | None:
    """A picture of the assembly itself or of one of its parts."""
    from app.assembly import walk

    data = looks.read(doc.drawing, name)
    if data is not None or not looks.NAME.match(str(name)):
        return data
    seen = set()
    for inst in walk.instances(doc):
        if inst.part is None:
            continue
        d = getattr(inst.part, "host", None) or inst.part.drawing
        if id(d) not in seen:
            seen.add(id(d))
            data = looks.read(d, name)
            if data is not None:
                return data
    return None
