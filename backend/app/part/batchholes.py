import json
import math

from app.part import names
from app.solid import work
from app.solid.work import SolidError

FAR = 1.0e9
HEAD = "hole"


class HoleTool:
    method = "feat_hole"

    def __init__(self, fid, params, shown=True):
        spec = params["spec"]
        self.shown = shown
        self.fid = fid
        self.params = params
        self.frame = object()
        self.flat = ()
        self.places = params["positions"]
        self.sides = 4 * len(self.places)
        self.key = "hole" + json.dumps({"spec": spec, "normal": params["normal"], "xdir": params.get("xdir")}, sort_keys=True, default=str)
        wide = max(float(spec.get(k) or 0.0) for k in ("diameter", "cbore_diameter", "csk_diameter", "tap_drill")) / 2.0
        n = params["normal"]
        size = math.sqrt(sum(v * v for v in n)) or 1.0
        n = [v / size for v in n]
        through = spec.get("depth") is None or bool(spec.get("through"))
        length = FAR if through else float(spec["depth"]) + wide * 6.0
        lo, hi = [FAR * 10] * 3, [-FAR * 10] * 3
        for p in self.places:
            for i in range(3):
                pad = wide * math.sqrt(max(1.0 - n[i] * n[i], 0.0))
                for q in (p[i], p[i] - n[i] * length):
                    lo[i], hi[i] = min(lo[i], q - pad), max(hi[i], q + pad)
        self.box = lo + hi

    def clear_of(self, other) -> bool:
        from app.part import batch

        return batch.apart(self.box, other.box)

    def together(self, base, tools):
        return cut_together(base, tools)

    def note(self, rb, threads) -> None:
        cache = rb.cache
        store = getattr(cache, "cosmetic", None)
        if store is None:
            store = cache.cosmetic = {}
        if self.shown:
            store[self.fid] = threads
        else:
            store.pop(self.fid, None)


def cut_together(base, tools):
    from app.part import batch

    places, owner = [], []
    for t in tools:
        for k, p in enumerate(t.places):
            places.append(p)
            owner.append((t.fid, k))
    try:
        res = batch.kcall("feat_hole", {**tools[0].params, "positions": places, "id": base.wid})
    except SolidError:
        raise batch.Unfit
    ident = res.get("id")
    batch.free(res.get("tool"))
    try:
        s, was = res["summary"], base.summary
        if res.get("ok") is False or res.get("warnings") or not res.get("adjacency") or not s.get("valid") or s["solids"] != was["solids"]:
            raise batch.Unfit
        hist = res["history"]["inputs"][0]
        faces = batch.carried(hist.get("faces") or {}, len(base.faces), s["faces"])
        edges = batch.carried(hist.get("edges") or {}, len(base.edges), s["edges"])
        named, kinds = {}, [set() for _ in places]
        for i, role in ((res.get("created") or {}).get("faces") or {}).items():
            head, _sep, rest = role.partition(":")
            if "#" in role or not head.startswith(HEAD) or int(i) in faces.values():
                raise batch.Unfit
            k = int(head[len(HEAD):])
            kinds[k].add(rest)
            named[int(i)] = "%s:%s%d:%s" % (owner[k][0], HEAD, owner[k][1], rest)
        grown = (s["edges"] - was["edges"], s["vertices"] - was["vertices"])
        if any(k != kinds[0] or "wall" not in k for k in kinds) or any(g % len(places) for g in grown) or len(named) + len(faces) != s["faces"]:
            raise batch.Unfit
        batch.same_edges(base, res, edges)

        def sig_fetch(tag, idx):
            got = batch.kcall("feat_signatures", {"id": ident, tag: list(idx)}, work.SHORT)
            return {int(k): v for k, v in (got.get(tag) or {}).items()}

        fk, ek = names.name_result("", res, base.wid, base.faces, base.edges, res["adjacency"], sig_fetch, named)
        shape = batch.Shape(ident, fk, ek, s, res["adjacency"])
        threads = res.get("cosmetic_threads") or []
        shape.threads = {}
        for (fid, _k), row in zip(owner, threads):
            shape.threads.setdefault(fid, []).append(row)
        return shape
    except batch.Unfit:
        batch.free(ident)
        raise


def tool_of(fid, step):
    from app.part import features_shapes

    call = features_shapes.hole_plan(step)
    if step.warnings or call["method"] != HoleTool.method or call["params"]["spec"].get("kind") == "tapered":
        return None
    return HoleTool(fid, call["params"], step.p("cosmetic") is not False)
