import marshal
import math
from collections import OrderedDict

import manifold3d as mf
import numpy as np

from app.building import forms, ramps, shapes, slant, walls
from app.building import model as M

SKIP = {"name", "description", "status", "classification", "psets", "history", "seq", "expr", "option", "grid", "type", "own", "finishes", "department", "material", "external", "number", "keynote", "fire", "thermal", "fab", "follow",
        "layers", "manufacturer", "article", "acoustic", "cost", "guid", "bound", "phase", "demolished", "workset", "room", "room_type", "without"}
KEEP = 60000
_CACHE: "OrderedDict[tuple, dict]" = OrderedDict()


def pack(v) -> bytes:
    try:
        return marshal.dumps(v, 2)
    except ValueError:
        return repr(v).encode("utf-8")


def form(e: dict) -> bytes:
    return pack([(k, e[k]) for k in sorted(e) if k not in SKIP])


class Shapes:
    def __init__(self, h: dict, forms: dict | None = None):
        self.h = h
        self.form = (lambda e: forms[e["id"]]) if forms is not None else form
        self.hosted: dict = {}
        self.shafts: list = []
        found, joints = [], False
        for e in h["elements"].values():
            if not M.visible(h, e):
                continue
            k = e["kind"]
            if k == "wall":
                found.append(e)
            elif k in M.HOSTED or k == "dormer" or (k == "opening" and e.get("host")):
                self.hosted.setdefault(e["host"], []).append(e)
            elif k == "opening":
                self.shafts.append(e)
            elif k == "connection":
                joints = True
        self.joins, self.lean = slant.network(h, [e for e in found if e.get("status") != "demolish"])
        if any(e.get("status") == "demolish" for e in found):
            joins, lean = slant.network(h, [e for e in found if e.get("status") in ("demolish", "existing")])
            for e in found:
                if e.get("status") == "demolish":
                    self.joins[e["id"]] = joins[e["id"]]
                    self.lean.update({k: v for k, v in lean.items() if k == e["id"]})
        self.drilled, self.trimmed = {}, {}
        if joints:
            from app.building import detailing, steel

            self.drilled = steel.holes(h)
            self.trimmed = detailing.trims(h)

    def _tops(self, e: dict) -> tuple:
        z = M.base_z(self.h, e)
        return z, M.top_z(self.h, e, float(e.get("height") or 0.0)) if e.get("top") else None

    def key(self, e: dict) -> tuple:
        h, k = self.h, e["kind"]
        deps: tuple = ()
        if k == "wall":
            j = self.joins.get(e["id"]) or {}
            a = e.get("attach") or {}
            for t in (h["elements"].get(a.get("top") or ""), h["elements"].get(a.get("base") or "")):
                deps += (self.form(t), M.base_z(h, t)) if t else ()
            deps += (j.get("key"), form({x: e.get(x) for x in ("shape", "height", "slant")}))
            if e["id"] in self.lean:
                deps += (pack(self.lean[e["id"]]),)
            deps += tuple(self.form(o) for o in self.hosted.get(e["id"], []))
            return ("wall", e["id"], *self._tops(e), deps)
        if k in M.HOSTED or k == "dormer":
            host = h["elements"].get(e["host"])
            deps = (self.form(host), M.base_z(h, host)) if host else ()
        elif k in ("slab", "roof", "ceiling"):
            deps = tuple(self.form(o) for o in self.hosted.get(e["id"], [])) + tuple((self.form(o), *self._tops(o)) for o in self.shafts)
        elif k == "railing" and e.get("host"):
            host = h["elements"].get(e["host"])
            deps = (self.form(host), M.base_z(h, host)) if host else ()
        elif k in ("column", "beam"):
            hl, cut = self.drilled.get(e["id"]), self.trimmed.get(e["id"])
            deps = (repr(hl), repr(cut)) if hl or cut else ()
        elif k == "connection":
            deps = tuple((self.form(h["elements"][m]),M.base_z(h, h["elements"][m])) for m in e.get("members") or [] if m in h["elements"])
        elif k == "object":
            deps = (pack((h.get("objects") or {}).get(e["definition"])),)
        return (k, self.form(e), *self._tops(e), deps)

    def entry(self, e: dict) -> dict:
        key = self.key(e)
        hit = _CACHE.get(key)
        if hit is None:
            hit = {"solid": self.make(e)}
            _CACHE[key] = hit
            if len(_CACHE) > KEEP:
                _CACHE.popitem(last=False)
        return hit

    def solid(self, e: dict):
        return self.entry(e)["solid"]

    def mesh(self, e: dict) -> tuple | None:
        form = e.get("mesh") if e["kind"] == "freeform" else (e.get("look") or {}).get("mesh")
        if forms.stored(form):
            return self.stored_form(e, form)
        hit = self.entry(e)
        if "mesh" not in hit:
            s = hit["solid"]
            if e["kind"] == "separator":
                z = M.base_z(self.h, e)
                (a, b), (c, d) = e["start"], e["end"]
                u = walls._unit((a, b), (c, d))
                x, y = -u[1] * 50.0, u[0] * 50.0
                s = shapes.prism([(a - x, b - y), (c - x, d - y), (c + x, d + y), (a + x, b + y)], z, z + 10.0)
            if isinstance(s, tuple):
                hit["mesh"] = (np.asarray(s[1], np.float64), np.asarray(s[2], np.uint32)) if len(s[2]) else None
            elif s.is_empty():
                hit["mesh"] = None
            else:
                m = s.to_mesh64()
                hit["mesh"] = (np.asarray(m.vert_properties, np.float64)[:, :3], np.asarray(m.tri_verts, np.uint32))
        return hit["mesh"]

    def stored_form(self, e: dict, form: dict) -> tuple | None:
        """The triangles of a stored shape as they are, so that its colours keep their places."""
        key = ("drawn", *self.key(e))
        hit = _CACHE.get(key)
        if hit is None:
            if e["kind"] != "freeform":
                form = forms.placed(form, shapes.in_opening(self.h, self.h["elements"][e["host"]], e))
            v, t = forms.arrays(form)
            hit = _CACHE[key] = {"mesh": (v, t) if len(t) else None}
            if len(_CACHE) > KEEP:
                _CACHE.popitem(last=False)
        return hit["mesh"]

    def box(self, e: dict) -> tuple | None:
        hit = self.entry(e)
        if "box" not in hit:
            m = self.mesh(e)
            hit["box"] = None if m is None else (*m[0].min(axis=0).tolist(), *m[0].max(axis=0).tolist())
        return hit["box"]

    def volume(self, e: dict) -> float:
        if e["kind"] == "space":
            return (abs(M.area(e["outline"])) - sum(abs(M.area(q)) for q in e.get("holes") or [])) * float(e["height"])
        hit = self.entry(e)
        if "volume" not in hit:
            hit["volume"] = 0.0 if isinstance(hit["solid"], tuple) else float(hit["solid"].volume())
        return hit["volume"]

    def plain_wall(self, e: dict) -> bool:
        return not e.get("shape") and not e.get("attach") and e["id"] not in self.lean

    def wall_body(self, e: dict):
        h = self.h
        z0, z1 = M.base_z(h, e), M.top_z(h, e, e["height"])
        if e.get("shape"):
            z1 = max(z1, z0 + max(p[1] for p in e["shape"]))
        rings = self.joins[e["id"]]["rings"] if e["id"] in self.joins else walls.network([e])[e["id"]]["rings"]
        lean = self.lean.get(e["id"])

        def column(a, b):
            return slant.body(lean, a, b) if lean else shapes.prism(rings, a, b)

        s = column(z0, z1)
        a = e.get("attach") or {}
        base = h["elements"].get(a.get("base") or "")
        if base is not None:
            zb = M.base_z(h, base)
            if base["kind"] == "roof":
                low = column(zb - 10.0, z1)
                s = low - shapes.roof_under(base, zb, zb - 20000.0, top=True)
                z0 = zb - 10.0
            else:
                if base["kind"] == "ceiling":
                    zb += base["height"] + base["thickness"]
                on = shapes.prism(base["outline"], zb, max(z0, zb + 1.0))
                s = (s - shapes.prism(base["outline"], zb - 50000.0, zb)) + (column(zb, max(z0, zb + 1.0)) ^ on)
                z0 = min(z0, zb)
        top = h["elements"].get(a.get("top") or "")
        if top is not None:
            under, over = shapes.under_of(h, top, z0 - 1.0)
            high = under.bounding_box()[5]
            if high > z0:
                tall = column(z0, high)
                if base is not None:
                    tall = (tall - (column(z0, z1) - s))
                s = (tall ^ under) + (s - over)
        if e.get("shape"):
            s = s ^ shapes.face_solid(e, [(p[0], p[1] + M.base_z(h, e)) for p in e["shape"]], e["thickness"] + 4.0)
        return s

    def through(self, e: dict, s):
        cuts = []
        lo, hi = -1.0e6, 1.0e6
        b = s.bounding_box()
        for o in self.hosted.get(e["id"], []):
            if o["kind"] == "opening":
                cuts.append(shapes.prism(o["outline"], b[2] - 100.0, b[5] + 100.0))
            elif o["kind"] == "dormer":
                try:
                    cuts.append(shapes.dormer(e, o, M.base_z(self.h, e))["cut"])
                except M.BuildingError:
                    continue
        for o in self.shafts:
            lo, hi = M.base_z(self.h, o) + 1.0, M.top_z(self.h, o, o["height"]) + 1.0
            if hi > b[2] and lo < b[5] and lo < (b[2] + b[5]) / 2.0 < hi:
                cuts.append(shapes.prism(o["outline"], b[2] - 100.0, b[5] + 100.0))
        return s - mf.Manifold.batch_boolean(cuts, mf.OpType.Add) if cuts else s

    def make(self, e: dict):
        h, k = self.h, e["kind"]
        if k == "wall":
            s = self.wall_body(e)
            for o in self.hosted.get(e["id"], []):
                if o["kind"] != "dormer":
                    s = s - shapes.opening(h, e, o)
            return s
        z = M.base_z(h, e)
        if k == "slab":
            return self.through(e, shapes.prism(e["outline"], z - e["thickness"], z))
        if k == "ceiling":
            return self.through(e, shapes.prism(e["outline"], z + e["height"], z + e["height"] + e["thickness"]))
        if k == "roof":
            return self.through(e, shapes.roof_shell(e, z))
        if k == "dormer":
            host = h["elements"].get(e["host"])
            try:
                return shapes.dormer(host, e, M.base_z(h, host))["solid"]
            except M.BuildingError:
                return mf.Manifold()
        if k in ("opening", "separator"):
            return mf.Manifold()
        if k == "ramp":
            return ramps.solid(e, z)
        if k == "stair":
            return shapes.stair(e, z)
        if k == "railing":
            return shapes.railing(h, e)
        if k in M.HOSTED:
            if e.get("look"):
                return forms.body(forms.placed(e["look"]["mesh"], shapes.in_opening(h, h["elements"][e["host"]], e)))
            return shapes.filler(h, h["elements"][e["host"]], e)
        from app.building import geometry as G

        return G.other_solid(h, e, self.drilled)


def area_layers(sh: Shapes, e: dict) -> list:
    j = sh.joins.get(e["id"])
    if j is None:
        return []
    out = []
    for rings in j["layers"]:
        out.append(sum(abs(M.area([list(p) for p in r])) * (1 if M.area([list(p) for p in r]) > 0 else -1) for r in rings))
    return out


def length_of(e: dict) -> float:
    return walls.length(e)


def tangent(e: dict, s: float) -> float:
    _, d, _ = walls.at(e, s)
    return math.degrees(math.atan2(d[1], d[0]))
