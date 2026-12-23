import functools

import numpy as np

BARK, LEAF, PINE = (0.42, 0.30, 0.20), (0.30, 0.52, 0.30), (0.20, 0.42, 0.28)
CLOTH, SKIN = (0.35, 0.38, 0.46), (0.86, 0.72, 0.60)
PAINT, RUBBER, WHITE = (0.62, 0.64, 0.70), (0.20, 0.22, 0.26), (0.90, 0.90, 0.88)
WOOD, STEEL, GLOW = (0.62, 0.46, 0.30), (0.40, 0.43, 0.47), (0.98, 0.93, 0.74)


def _wheels(mf, xs, ys, r, w):
    out = None
    for x in xs:
        for y in ys:
            one = mf.Manifold.cylinder(w, r, r, 20).rotate([90, 0, 0]).translate([x, y + w / 2.0, r])
            out = one if out is None else out + one
    return out


def _rod(mf, a, b, r):
    a, b = np.asarray(a, float), np.asarray(b, float)
    return mf.Manifold.hull(mf.Manifold.sphere(r, 8).translate(a.tolist()) + mf.Manifold.sphere(r, 8).translate(b.tolist()))


def _tree(mf):
    return [(mf.Manifold.cylinder(2500.0, 150.0, 120.0, 12), BARK), (mf.Manifold.sphere(1800.0, 16).scale([1.0, 1.0, 1.3]).translate([0, 0, 4300.0]), LEAF)]


def _conifer(mf):
    tiers = None
    for z, r, h in ((1000.0, 1700.0, 2600.0), (2500.0, 1300.0, 2300.0), (4000.0, 900.0, 2200.0)):
        c = mf.Manifold.cylinder(h, r, 40.0, 16).translate([0, 0, z])
        tiers = c if tiers is None else tiers + c
    return [(mf.Manifold.cylinder(1300.0, 160.0, 140.0, 10), BARK), (tiers, PINE)]


def _bush(mf):
    b = None
    for x, y, r in ((0, 0, 620.0), (520, 180, 480.0), (-460, 220, 500.0), (60, -460, 460.0)):
        s = mf.Manifold.sphere(r, 12).translate([x, y, r * 0.8])
        b = s if b is None else b + s
    return [(b.trim_by_plane([0, 0, 1], 0.0), LEAF)]


def _figure(mf, tall):
    k = tall / 1720.0
    legs = _rod(mf, (-95, 0, 90), (-95, 0, 820), 78) + _rod(mf, (95, 0, 90), (95, 0, 820), 78)
    body = _rod(mf, (0, 0, 900), (0, 0, 1330), 170).scale([1.15, 0.72, 1.0])
    arms = _rod(mf, (-235, 0, 1370), (-260, 20, 830), 48) + _rod(mf, (235, 0, 1370), (260, 20, 830), 48)
    head = mf.Manifold.sphere(115.0, 16).scale([0.85, 0.95, 1.1]).translate([0, 0, 1595.0])
    neck = mf.Manifold.cylinder(140.0, 55.0, 55.0, 12).translate([0, 0, 1400.0])
    return [((legs + body + arms).scale([k, k, k]), CLOTH), ((head + neck).scale([k, k, k]), SKIN)]


def _seated(mf):
    legs = None
    for x in (-95, 95):
        one = _rod(mf, (x, 380, 80), (x, 400, 480), 72) + _rod(mf, (x, 400, 480), (x, 0, 500), 82)
        legs = one if legs is None else legs + one
    body = _rod(mf, (0, 0, 560), (0, 20, 960), 165).scale([1.15, 0.75, 1.0])
    arms = _rod(mf, (-230, 20, 980), (-240, 90, 680), 46) + _rod(mf, (230, 20, 980), (240, 90, 680), 46) + _rod(mf, (-240, 90, 680), (-120, 330, 620), 42) + _rod(mf, (240, 90, 680), (120, 330, 620), 42)
    head = mf.Manifold.sphere(115.0, 16).scale([0.85, 0.95, 1.1]).translate([0, 20, 1230.0])
    return [(legs + body + arms, CLOTH), (head + mf.Manifold.cylinder(130.0, 55.0, 55.0, 12).translate([0, 20, 1040.0]), SKIN)]


def _car(mf):
    body = mf.Manifold.cube([4400.0, 1800.0, 700.0]).translate([-2200.0, -900.0, 350.0])
    cab = mf.Manifold.hull(mf.Manifold.cube([2700.0, 1620.0, 20.0]).translate([-1450.0, -810.0, 1040.0]) + mf.Manifold.cube([1700.0, 1400.0, 20.0]).translate([-1050.0, -700.0, 1480.0]))
    return [(body + cab, PAINT), (_wheels(mf, (-1400.0, 1400.0), (-850.0, 850.0), 330.0, 200.0), RUBBER)]


def _van(mf):
    body = mf.Manifold.hull(mf.Manifold.cube([5400.0, 2000.0, 900.0]).translate([-2700.0, -1000.0, 400.0]) + mf.Manifold.cube([4300.0, 1900.0, 900.0]).translate([-2700.0, -950.0, 1450.0]))
    return [(body, WHITE), (_wheels(mf, (-1700.0, 1800.0), (-930.0, 930.0), 360.0, 230.0), RUBBER)]


def _bicycle(mf):
    wheels = None
    for x in (-520.0, 520.0):
        ring = (mf.Manifold.cylinder(40.0, 340.0, 340.0, 32) - mf.Manifold.cylinder(60.0, 300.0, 300.0, 32).translate([0, 0, -10.0])).rotate([90, 0, 0]).translate([x, 20.0, 340.0])
        wheels = ring if wheels is None else wheels + ring
    joints = {"r": (-520, 0, 340), "f": (520, 0, 340), "b": (-60, 0, 300), "s": (-190, 0, 800), "h": (400, 0, 830), "g": (400, 0, 980)}
    frame = None
    for a, b in ("rb", "rs", "bs", "bh", "sh", "hf", "hg"):
        one = _rod(mf, joints[a], joints[b], 18)
        frame = one if frame is None else frame + one
    frame += _rod(mf, (400, -260, 980), (400, 260, 980), 14) + mf.Manifold.cube([240.0, 130.0, 50.0]).translate([-300.0, -65.0, 820.0])
    return [(frame, PAINT), (wheels, RUBBER)]


def _bench(mf):
    seat = mf.Manifold.cube([1600.0, 420.0, 45.0]).translate([-800.0, -210.0, 420.0]) + mf.Manifold.cube([1600.0, 45.0, 380.0]).translate([-800.0, 190.0, 480.0])
    legs = mf.Manifold.cube([60.0, 420.0, 430.0]).translate([-700.0, -190.0, 0.0]) + mf.Manifold.cube([60.0, 420.0, 430.0]).translate([640.0, -190.0, 0.0])
    return [(seat, WOOD), (legs, STEEL)]


def _lamp(mf):
    post = mf.Manifold.cylinder(4200.0, 70.0, 45.0, 14) + mf.Manifold.cylinder(120.0, 180.0, 160.0, 18)
    return [(post, STEEL), (mf.Manifold.sphere(230.0, 16).translate([0, 0, 4350.0]), GLOW)]


MAKE = {"tree": _tree, "conifer": _conifer, "bush": _bush, "person": lambda mf: _figure(mf, 1720.0), "child": lambda mf: _figure(mf, 1150.0), "seated": _seated,
        "car": _car, "van": _van, "bicycle": _bicycle, "bench": _bench, "lamp": _lamp}


@functools.lru_cache(maxsize=32)
def parts(kind: str) -> tuple:
    import manifold3d as mf

    out = []
    for solid, colour in MAKE[kind](mf):
        m = solid.to_mesh()
        out.append((np.asarray(m.vert_properties, float)[:, :3], np.asarray(m.tri_verts, np.int64), colour))
    return tuple(out)
