import math

import numpy as np

SHADOW = (0.16, 0.17, 0.22)
COLOURS = {"tree": [(0.42, 0.30, 0.20), (0.30, 0.52, 0.30)], "person": [(0.35, 0.38, 0.46), (0.86, 0.72, 0.60)], "car": [(0.62, 0.64, 0.70), (0.20, 0.22, 0.26)]}


def _m(manifold) -> tuple:
    m = manifold.to_mesh()
    return np.asarray(m.vert_properties, float)[:, :3], np.asarray(m.tri_verts, np.int64)


def entourage(kind: str) -> list:
    import manifold3d as mf

    if kind == "tree":
        trunk = mf.Manifold.cylinder(2500.0, 150.0, 120.0, 12)
        crown = mf.Manifold.sphere(1800.0, 16).scale([1.0, 1.0, 1.3]).translate([0, 0, 4300.0])
        return [_m(trunk), _m(crown)]
    if kind == "person":
        body = mf.Manifold.cylinder(1450.0, 230.0, 170.0, 12)
        head = mf.Manifold.sphere(120.0, 12).translate([0, 0, 1600.0])
        return [_m(body), _m(head)]
    body = mf.Manifold.cube([4400.0, 1800.0, 700.0]).translate([-2200.0, -900.0, 350.0])
    cab = mf.Manifold.cube([2400.0, 1600.0, 600.0]).translate([-1300.0, -800.0, 1050.0])
    wheels = None
    for x in (-1400.0, 1400.0):
        for y in (-950.0, 850.0):
            w = mf.Manifold.cylinder(200.0, 330.0, 330.0, 16).rotate([90, 0, 0]).translate([x, y + 100.0, 330.0])
            wheels = w if wheels is None else wheels + w
    return [_m(body + cab), _m(wheels)]


def _place(v: np.ndarray, at, rot: float, scale: float) -> np.ndarray:
    c, s = math.cos(math.radians(rot)), math.sin(math.radians(rot))
    R = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])
    return (v * scale) @ R.T + np.asarray(at, float)


def build(C: dict, shadow_rings: list, ground: float = 0.0) -> dict:
    import manifold3d as mf

    verts, tris, t0, cols, ids, guids, classes = [], [], [], [], [], [], []
    nv = nt = 0

    def add(v, t, colour, guid, cls, alpha=1.0):
        nonlocal nv, nt
        if not len(v) or not len(t):
            return
        verts.append(np.asarray(v, float))
        tris.append(np.asarray(t, np.int64) + nv)
        t0.append(nt)
        cols.append(list(colour) + [alpha])
        ids.append(len(ids) + 1)
        guids.append(guid)
        classes.append(cls)
        nv += len(v)
        nt += len(t)

    if shadow_rings:
        by = {}
        for r in shadow_rings:
            by.setdefault(r["id"], []).append([tuple(p) for p in r["ring"]])
        for k, rings in by.items():
            try:
                cs = mf.CrossSection(rings, mf.FillRule.NonZero)
                v, t = _m(cs.extrude(4.0).translate([0, 0, ground + 2.0]))
                add(v, t, SHADOW, "shadow-%s" % k, "IfcAnnotation", 0.6)
            except Exception:
                continue
    for e in C["entourage"].values():
        for i, (v, t) in enumerate(entourage(e["kind"])):
            add(_place(v, e["at"], e["rotation"], e["scale"]), t, COLOURS[e["kind"]][i], e["id"] if i == 0 else "%s-%d" % (e["id"], i), "IfcGeographicElement" if e["kind"] == "tree" else "IfcBuildingElementProxy")
    for g in C["guides"]:
        a, b = np.asarray(g["from"], float), np.asarray(g["to"], float)
        d = b - a
        L = float(np.linalg.norm(d[:2])) or 1.0
        n = np.array([-d[1], d[0], 0.0]) / L * 25.0
        add([a - n, a + n, b + n, b - n], [[0, 1, 2], [0, 2, 3]], (0.95, 0.55, 0.20), g["id"], "IfcAnnotation")
    if not verts:
        return {"verts": np.zeros((0, 3)), "tris": np.zeros((0, 3), np.uint32), "tstart": np.zeros(0, np.int64), "colours": np.zeros((0, 4), np.float32), "ids": np.zeros(0, np.int64), "guids": np.array([]), "classes": np.array([])}
    return {"verts": np.concatenate(verts), "tris": np.concatenate(tris).astype(np.uint32), "tstart": np.asarray(t0, np.int64), "colours": np.asarray(cols, np.float32),
            "ids": np.asarray(ids, np.int64), "guids": np.asarray(guids), "classes": np.asarray(classes)}


def dae(parts: list) -> str:
    geo, nodes, mats, effects = [], [], [], []
    for pi, (name, a) in enumerate(parts):
        v, t, t0 = a["verts"] / 1000.0, a["tris"], list(a["tstart"]) + [len(a["tris"])]
        for e in range(len(a["tstart"])):
            sub = t[t0[e]:t0[e + 1]]
            if not len(sub):
                continue
            used, inv = np.unique(sub, return_inverse=True)
            vv = v[used]
            gid = "g%d_%d" % (pi, e)
            c = a["colours"][e]
            mats.append('<material id="m%s"><instance_effect url="#e%s"/></material>' % (gid, gid))
            effects.append('<effect id="e%s"><profile_COMMON><technique sid="t"><lambert><diffuse><color>%.4f %.4f %.4f %.4f</color></diffuse></lambert></technique></profile_COMMON></effect>' % (gid, c[0], c[1], c[2], c[3]))
            geo.append('<geometry id="%s" name="%s"><mesh><source id="%s-p"><float_array id="%s-a" count="%d">%s</float_array><technique_common><accessor source="#%s-a" count="%d" stride="3"><param name="X" type="float"/><param name="Y" type="float"/><param name="Z" type="float"/></accessor></technique_common></source><vertices id="%s-v"><input semantic="POSITION" source="#%s-p"/></vertices><triangles material="mat" count="%d"><input semantic="VERTEX" source="#%s-v" offset="0"/><p>%s</p></triangles></mesh></geometry>'
                       % (gid, _esc(str(a["guids"][e])), gid, gid, vv.size, " ".join("%.5f" % x for x in vv.ravel()), gid, len(vv), gid, gid, len(sub), gid, " ".join(str(int(x)) for x in inv.ravel())))
            nodes.append('<node id="n%s" name="%s %s"><instance_geometry url="#%s"><bind_material><technique_common><instance_material symbol="mat" target="#m%s"/></technique_common></bind_material></instance_geometry></node>' % (gid, _esc(name), _esc(str(a["guids"][e])), gid, gid))
    return ('<?xml version="1.0" encoding="utf-8"?>\n<COLLADA xmlns="http://www.collada.org/2005/11/COLLADASchema" version="1.4.1"><asset><contributor><authoring_tool>FormCAD</authoring_tool></contributor><unit name="meter" meter="1"/><up_axis>Z_UP</up_axis></asset>'
            '<library_effects>%s</library_effects><library_materials>%s</library_materials><library_geometries>%s</library_geometries><library_visual_scenes><visual_scene id="scene">%s</visual_scene></library_visual_scenes><scene><instance_visual_scene url="#scene"/></scene></COLLADA>\n'
            % ("".join(effects), "".join(mats), "".join(geo), "".join(nodes)))


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")
