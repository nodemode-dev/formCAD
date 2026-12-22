import math

import manifold3d as mf
import numpy as np

from app.building import kit
from app.building import model as M


class Builder:
    def __init__(self, name: str):
        from app.graph import registry

        registry.ensure_loaded()
        self.reg = registry
        self.name = name
        self.nodes, self.wires = [], []
        self.n = 0

    def node(self, type_id: str, nick: str = "", settings=None, **values) -> dict:
        nt = self.reg.get(type_id)
        self.n += 1
        nid = "n%d" % self.n
        ins = []
        for p in nt.inputs:
            port = {"access": p.access, "id": "%s_i_%s" % (nid, p.name), "name": p.name}
            if p.name in values and not isinstance(values[p.name], dict):
                v = values[p.name]
                port["persistent"] = {"tree": {"{0}": [v]}, "type": "text" if isinstance(v, str) else "boolean" if isinstance(v, bool) else "number"}
            ins.append(port)
        outs = [{"access": "item", "id": "%s_o_%s" % (nid, p.name), "name": p.name} for p in nt.outputs]
        rec = {"id": nid, "type": nt.id, "guid": nt.guid, "nickname": nick, "settings": dict(settings or {}), "enabled": True, "x": 0.0, "y": 0.0, "ports": {"in": ins, "out": outs}}
        self.nodes.append(rec)
        for name, v in values.items():
            if isinstance(v, dict) and "out" in v:
                self.wire(v["out"], "%s_i_%s" % (nid, name))
        return {"id": nid, "out": "%s_o_%s" % (nid, nt.outputs[0].name)}

    def wire(self, src: str, dst: str) -> None:
        self.wires.append({"id": "w%d" % (len(self.wires) + 1), "from": src, "to": dst, "order": 0})

    def slider(self, name: str, value: float, lo: float, hi: float) -> dict:
        return self.node("input.slider", name, {"min": lo, "max": hi, "step": 0.0, "decimals": 0, "integer": False}, value=float(value))

    def expr(self, text: str, **xyzw) -> dict:
        return self.node("math.expression", "", None, expression=text, **xyzw)

    def output(self, name: str, src: dict) -> None:
        self.node("io.output", name, {"name": name}, value=src)

    def rect(self, w: dict, d: dict, x=None, y=None) -> dict:
        origin = self.node("vector.point", "", None, x=x if x is not None else 0.0, y=y if y is not None else 0.0, z=0.0)
        plane = self.node("vector.plane_xy", "", None, origin=origin)
        return self.node("curve.rectangle", "", None, plane=plane, width=w, height=d, centred=True)

    def definition(self) -> dict:
        return {"format": "formcad.graph", "version": "1.0.0", "min_reader": "1.0.0", "name": self.name, "meta": {"name": self.name, "description": "FormCAD starter object", "author": "", "license": "Apache-2.0"},
                "app": {"name": "formCAD"}, "nodes": self.nodes, "wires": self.wires, "groups": [], "libraries": [], "extensions": {}, "notes": [], "settings": {"units": "mm", "tolerance": 0.001, "seed": 0, "enabled": True, "time_budget": 10.0}}


def table() -> dict:
    b = Builder("Table")
    w, d, h = b.slider("width", 1600, 400, 4000), b.slider("depth", 800, 400, 2000), b.slider("height", 740, 400, 1200)
    t, leg = 40.0, 60.0
    b.output("top_profile", b.rect(w, d))
    b.output("top_base", b.expr("x-%g" % t, x=h))
    b.output("top_height", b.expr("%g" % t))
    for i, (sx, sy) in enumerate(((1, 1), (-1, 1), (-1, -1), (1, -1))):
        x = b.expr("%d*(x/2-%g)" % (sx, leg), x=w)
        y = b.expr("%d*(x/2-%g)" % (sy, leg), x=d)
        b.output("leg%d_profile" % i, b.rect(b.expr("%g" % leg), b.expr("%g" % leg), x, y))
        b.output("leg%d_base" % i, b.expr("0"))
        b.output("leg%d_height" % i, b.expr("x-%g" % t, x=h))
    return b.definition()


def cabinet() -> dict:
    b = Builder("Cabinet")
    w, d, h = b.slider("width", 600, 200, 3000), b.slider("depth", 600, 200, 1000), b.slider("height", 900, 200, 2600)
    b.output("body_profile", b.rect(w, d))
    b.output("body_base", b.expr("100"))
    b.output("body_height", b.expr("x-100", x=h))
    b.output("plinth_profile", b.rect(b.expr("x-40", x=w), b.expr("x-80", x=d)))
    b.output("plinth_base", b.expr("0"))
    b.output("plinth_height", b.expr("100"))
    return b.definition()


def bed() -> dict:
    b = Builder("Bed")
    w, d = b.slider("width", 1600, 800, 2400), b.slider("length", 2000, 1800, 2400)
    b.output("base_profile", b.rect(w, d))
    b.output("base_base", b.expr("150"))
    b.output("base_height", b.expr("400"))
    b.output("head_profile", b.rect(w, b.expr("60"), None, b.expr("x/2-30", x=d)))
    b.output("head_base", b.expr("0"))
    b.output("head_height", b.expr("1000"))
    return b.definition()


STARTER = {"table": table, "cabinet": cabinet, "bed": bed}
_cache: dict = {}


def class_of(h: dict, name: str) -> str:
    own = h.get("objects", {}).get(name)
    return own.get("ifc_class") or "IfcFurniture" if own else kit.ifc_class(name) if name in kit.KIT else "IfcFurniture"


def add_mesh(h: dict, name: str, path: str, unit: str = "mm", ifc_class: str = "IfcFurniture") -> dict:
    from app.interchange.errors import InterchangeError
    from app.meshes import files

    name = "".join(c if c.isalnum() or c in "-_" else "_" for c in str(name))[:40]
    if not name or name in STARTER or name in kit.KIT:
        raise M.BuildingError("Give the object a name of its own.")
    if not str(path).lower().endswith(files.MESH_EXT):
        raise M.BuildingError("A library object is read from an STL or OBJ file.")
    try:
        m, _info = files.read_file(path, files.unit_mm(None, unit or "mm"))
    except InterchangeError as err:
        raise M.BuildingError(str(err))
    if len(m.t) > 50000:
        raise M.BuildingError("The object has %d triangles; 50000 is the most for a library object." % len(m.t))
    lo, hi = m.v.min(axis=0), m.v.max(axis=0)
    v = m.v - [(lo[0] + hi[0]) / 2.0, (lo[1] + hi[1]) / 2.0, lo[2]]
    h.setdefault("objects", {})[name] = {"mesh": {"verts": v.round(3).tolist(), "tris": m.t.tolist()}, "ifc_class": ifc_class}
    return {"name": name, "triangles": len(m.t), "size": [round(float(c), 1) for c in hi - lo]}


def definition(h: dict, name: str) -> dict:
    if name in h.get("objects", {}):
        if "graph" not in h["objects"][name]:
            raise M.BuildingError("%s comes from a mesh file and has no graph." % name)
        return h["objects"][name]["graph"]
    if name in kit.KIT:
        raise M.BuildingError("%s is a ready object and has no graph; its sizes can be set." % kit.KIT[name][0])
    if name not in STARTER:
        raise M.BuildingError("No object definition %s." % name)
    if name not in _cache:
        _cache[name] = STARTER[name]()
    return _cache[name]


def library(h: dict) -> list:
    from app.graph import runner

    out = []
    for name in list(STARTER) + [n for n in h.get("objects", {}) if n not in STARTER]:
        if "mesh" in h.get("objects", {}).get(name, {}):
            out.append({"name": name, "starter": False, "params": [], "group": "This project"})
            continue
        spec = runner.describe(runner.load_graph(definition(h, name)))
        out.append({"name": name, "starter": name in STARTER, "params": [{"name": i["name"], "default": i.get("default"), "min": i.get("min"), "max": i.get("max")} for i in spec["inputs"]], "label": name.capitalize() if name in STARTER else name, "group": "Basic" if name in STARTER else "This project"})
    return out + kit.rows()


def add_definition(h: dict, name: str, graph: dict, ifc_class: str = "IfcFurniture") -> dict:
    from app.graph import runner

    if not name or len(name) > 40 or not name.replace("_", "").replace("-", "").isalnum():
        raise M.BuildingError("An object name has 1 to 40 letters, digits, hyphens or underscores.")
    spec = runner.describe(runner.load_graph(graph))
    parts = [o["name"][:-8] for o in spec["outputs"] if o["name"].endswith("_profile")]
    if not parts:
        raise M.BuildingError("An object graph has outputs named <part>_profile, <part>_base and <part>_height.")
    h.setdefault("objects", {})[name] = {"graph": graph, "ifc_class": ifc_class}
    return {"name": name, "parts": parts}


def evaluate(h: dict, e: dict) -> list:
    from app.graph import runner

    if e["definition"] in kit.KIT and e["definition"] not in h.get("objects", {}):
        return [{"name": str(i), "ring": [list(p) for p in ring], "base": z, "height": t} for i, (ring, z, t) in enumerate(kit.parts(e["definition"], e.get("params") or {}))]
    res = runner.run(definition(h, e["definition"]), inputs=dict(e.get("params") or {}), timeout=10.0)
    if not res.get("ok"):
        raise M.BuildingError("The object %s did not solve: %s" % (e["definition"], "; ".join(m.get("text", "") for m in res.get("messages", [])[:3])))
    outs = res["outputs"]

    def first(name, default=None):
        tree = (outs.get(name) or {}).get("tree") or {}
        for items in tree.values():
            if items:
                return items[0]
        return default

    parts = []
    for name in sorted(k[:-8] for k in outs if k.endswith("_profile")):
        prof = first(name + "_profile")
        if not isinstance(prof, dict) or not isinstance(prof.get("v"), list):
            continue
        pts = [[float(p[0]), float(p[1])] for p in prof["v"] if isinstance(p, list) and len(p) >= 2]
        parts.append({"name": name, "ring": pts, "base": float(first(name + "_base", 0.0) or 0.0), "height": float(first(name + "_height", 100.0) or 100.0)})
    return parts


def solid(h: dict, e: dict):
    mesh = h.get("objects", {}).get(e["definition"], {}).get("mesh")
    if mesh:
        a = math.radians(e.get("rotation", 0.0))
        v = np.asarray(mesh["verts"], np.float64) @ np.array([[math.cos(a), math.sin(a), 0.0], [-math.sin(a), math.cos(a), 0.0], [0.0, 0.0, 1.0]]) + [e["at"][0], e["at"][1], M.base_z(h, e)]
        t = np.asarray(mesh["tris"], np.uint32)
        try:
            s = mf.Manifold(mf.Mesh(vert_properties=v.astype(np.float32), tri_verts=t))
        except Exception:
            s = mf.Manifold()
        return s if not s.is_empty() else ("mesh", v, t)
    s = mf.Manifold()
    for p in evaluate(h, e):
        ring = [tuple(q) for q in p["ring"]]
        if len(ring) > 1 and ring[0] == ring[-1]:
            ring = ring[:-1]
        if M.area([list(q) for q in ring]) < 0:
            ring = ring[::-1]
        if p["height"] > 0 and len(ring) >= 3:
            s += mf.CrossSection([ring]).extrude(p["height"]).translate([0, 0, p["base"]])
    z = M.base_z(h, e)
    return s.rotate([0.0, 0.0, e.get("rotation", 0.0)]).translate([e["at"][0], e["at"][1], z])
