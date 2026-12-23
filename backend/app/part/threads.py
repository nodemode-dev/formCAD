from app.part import features_core, profile, rebuild, store
from app.part.registry import TYPES, PartError, RefLost

ENDLESS = 1.0e6


class Reader:
    """Stands in for a rebuild when only the plain numbers of a feature are wanted."""

    def __init__(self, drawing):
        self.d = drawing
        self.cache = None


class Flat(rebuild.Step):
    def face(self, slot):
        return 0

    def signatures(self, tag):
        ref = (self.refs("face") or [{}])[0]
        return {"0": ref.get("sig") or {}}


def sketch_profile(rb, rec):
    ft = TYPES["sketch"]
    step = Flat(rb, rec, ft, rebuild.evaluate(rb.d, ft, rec.get("params")), None)
    return profile.build(rb.d, step.p("sketch"), features_core.sketch_frame(step), known=rec.get("segs") or {}, out={})


def of(drawing) -> list:
    """Every tapped hole of a part, read from its features: world position in mm, axis, size and depth."""
    from app.part import features_shapes

    tree = store.tree(drawing)
    recs = store.records(drawing)
    rb = Reader(drawing)
    out = []
    for fid in tree.get("order") or []:
        rec = recs.get(fid)
        if not rec or rec.get("type") != "hole" or rec.get("suppressed") or (rec.get("params") or {}).get("kind") != "tapped":
            continue
        try:
            ft = TYPES["hole"]
            step = Flat(rb, rec, ft, rebuild.evaluate(drawing, ft, rec.get("params")), None)
            sketch = recs.get((step.refs("sketch") or [{}])[0].get("id"))
            if sketch is None:
                continue
            prof = sketch_profile(rb, sketch)
            step.profile = lambda _slot, made=prof: made
            params = features_shapes.hole_plan(step)["params"]
        except (PartError, RefLost, ValueError, KeyError, TypeError):
            continue
        spec = params["spec"]
        thread = spec["thread"]
        depth = thread.get("depth") or spec.get("depth") or ENDLESS
        for at in params["positions"]:
            out.append({"feature": fid, "position": [float(c) for c in at], "axis": [-float(c) for c in params["normal"]], "nominal": thread["nominal"], "pitch": thread["pitch"], "depth": float(depth), "tap_drill": spec["tap_drill"]})
    return out
