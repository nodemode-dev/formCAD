"""Reference geometry seen from inside the feature tree: a plane on a face is read from the part as it was before the
features that stand on that plane, so a boss or cut that swallows the face cannot pull the plane from under itself."""
from app.bodies import refgeo
from app.solid import work


class Earlier(refgeo.Resolver):
    def __init__(self, d, bodies):
        super().__init__(d)
        self.bodies = bodies
        self.open = set()
        self.keys = None

    def entry(self, body):
        from app.part import lanes, store

        if any(body.offset or ()):
            return None
        path = lanes.path_of(self.d, body.handle)
        if self.keys is None:
            self.keys = {int(pid): key for key, pid in store.tree(self.d)["names"].items()}
        return self.bodies.get(path) if path is not None and ":" not in path else None

    def kernel(self, ref, which):
        body = self.body(ref.get("body"))
        e = self.entry(body) if which in ("face", "edge") else None
        if e is None or e.wid is None:
            return super().kernel(ref, which)
        have = e.faces if which == "face" else e.edges
        try:
            index = have.index(self.keys.get(int(ref.get(which))))
        except (TypeError, ValueError):
            return super().kernel(ref, which)
        try:
            return self.to_doc(work.kcall("geometry", {"id": e.wid, which: index}))
        except work.SolidError as err:
            raise refgeo.RefError(str(err))

    def record(self, name):
        t = self.d.tables.get(refgeo.TABLE)
        rec = t.get(name) if t is not None else None
        if rec is None or rec.get("kind") not in refgeo.KINDS or rec["name"] in self.open:
            return super().record(name)
        self.open.add(rec["name"])
        try:
            return {**rec, "status": "ok", "message": "", "geometry": refgeo.resolve(self.d, rec["kind"], rec["method"], rec["params"], self)}
        except refgeo.RefError:
            return super().record(name)
        finally:
            self.open.discard(rec["name"])


def seen_by(step) -> refgeo.Resolver:
    return Earlier(step.d, {lane: got[0] for lane, got in (getattr(step.rb, "tips", None) or {}).items()})


def stands_on(d, name) -> set:
    """The names of the plane and of all planes and axes made from it, in lower case."""
    out = {name.casefold()}
    rows = refgeo.records(d)
    while True:
        more = {r["name"].casefold() for r in rows if r["name"].casefold() not in out and any(refgeo.uses(r, x["name"]) for x in rows if x["name"].casefold() in out)}
        if not more:
            return out
        out |= more


def rescue(doc, rec):
    """The place of a plane whose face is gone from the finished part, from the state before the first feature that uses it."""
    from app.part import store, tree

    d = doc.drawing
    if not store.has_part(d):
        return None
    mine = stands_on(d, rec["name"])
    order = store.tree(d)["order"]
    recs = store.records(d)
    first = next((i for i, f in enumerate(order) if f in recs and refgeo.stood_on(recs[f]) & mine), None)
    if not first:
        return None
    tips = tree.context_tips(doc, order[first - 1])
    try:
        return refgeo.resolve(d, rec["kind"], rec["method"], rec["params"], Earlier(d, {lane: e for lane, (_f, e) in tips.items()}))
    except (refgeo.RefError, work.SolidError):
        return None
