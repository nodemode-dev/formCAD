from app.additive import placement, slicing
from app.meshes import threemf
from app.meshes.core import Mesh


def write_plate(parts: list, items: list, bed, title: str, plate_id: str, unit: str = "millimeter") -> bytes:
    """parts are rows of the 3MF writer with their handle; each item of the plate is one build item, so copies share one object."""
    at = {p["handle"]: k for k, p in enumerate(parts)}
    builds = []
    for k, it in enumerate(items):
        i = at.get(int(it["body"]))
        if i is not None:
            _v, m = placement.transform(parts[i]["mesh"].v, it)
            builds.append((i, m, "%s-%d" % (str(parts[i]["name"])[:60], k + 1)))
    return threemf.write_3mf(parts, unit, title, builds, "Plate %s, bed %g by %g mm" % (plate_id, bed[0], bed[1]))


def loose(body, rgb=None) -> dict:
    """A body known only by its triangles, as a row of the 3MF writer."""
    v, t = slicing.weld(body.v, body.t)
    return {"name": body.name, "mesh": Mesh(v, t), "rgb": rgb, "groups": [], "handle": body.handle}
