"""Bodies of IFC elements against volumes and colours worked out by hand."""

import math

import numpy as np
import pytest
from tests.support.ifctext import Ifc

pytestmark = pytest.mark.bim
RED, BLUE = (0.9, 0.2, 0.1), (0.1, 0.2, 0.9)


@pytest.fixture
def drawn(bim, tmp_path):
    """Writes a file, reads its bodies and gives per GlobalId: class, volume in cubic metres, box and colour."""
    from app.bim import bodies, federation

    def run(ifc) -> dict:
        model = bim.call("open", {"path": ifc.write(tmp_path / "in.ifc")})["model"]
        try:
            bim.call("geometry", {"model": model, "out": str(tmp_path / "out.npz")})
        finally:
            bim.call("close", {"model": model})
        arrays = federation.load_npz(str(tmp_path / "out.npz"))
        out = {}
        for b, colour in zip(bodies.read(arrays), arrays["colours"].tolist()):
            p = b.tri - b.lo
            out[b.ident] = (b.cls, float(np.einsum("ij,ij->i", p[:, 0], np.cross(p[:, 1], p[:, 2])).sum()) / 6e9, [*b.lo.tolist(), *b.hi.tolist()], colour[:3], b.shut)
        return out

    return run


def window(f, wall, where, x, z, w=1200.0, h=1500.0, deep=600.0):
    return f.opening(wall, [f.push(f.rectangle(w, h, w / 2, h / 2), deep, f.axes((0, 300, 0), (0, -1, 0), (1, 0, 0)))], f.at((x, 0, z), where))


@pytest.mark.parametrize("schema", ["IFC2X3", "IFC4"])
def test_openings_are_taken_off_walls_of_every_outline(drawn, schema):
    f = Ifc(schema)
    here = f.at((1000, 2000, 0), None, (0, 0, 1), (0.6, 0.8, 0))
    straight = f.wall("straight", [f.push(f.rectangle(5000, 200, 2500), 3000)], here)
    window(f, straight, here, 1000, 900)
    f.opening(straight, [f.push(f.rectangle(900, 400, 450), 2100)], f.at((3500, 0, 0), here))
    mitred = f.wall("mitred", [f.push(f.outline((0, -100), (5000, -100), (4800, 100), (200, 100)), 3000)], here)
    window(f, mitred, here, 1000, 900)
    f.opening(mitred, [f.push(f.add("IfcCircleProfileDef", ".AREA.", None, f.flat(), 300.0), 600, f.axes((0, 300, 0), (0, -1, 0), (1, 0, 0)))], f.at((3500, 0, 1500), here))
    niche = f.wall("niche", [f.push(f.rectangle(5000, 200, 2500), 3000)], here)
    window(f, niche, here, 1000, 900, deep=350.0)
    got = drawn(f)
    n = math.ceil(2 * math.pi / (2 * math.acos(1 - 0.5 / 300)))
    disc = n / 2 * 0.3**2 * math.sin(2 * math.pi / n)
    assert got[straight][1] == pytest.approx(5 * 0.2 * 3 - 1.2 * 1.5 * 0.2 - 0.9 * 2.1 * 0.2, abs=1e-6)
    assert got[mitred][1] == pytest.approx(4.8 * 0.2 * 3 - 1.2 * 1.5 * 0.2 - disc * 0.2, abs=1e-5)
    assert got[niche][1] == pytest.approx(5 * 0.2 * 3 - 1.2 * 1.5 * 0.15, abs=1e-6)
    assert all(row[4] for row in got.values()), "a body that is cut stays closed"
    assert got[straight][2] == pytest.approx([1000 - 80, 2000 - 60, 0, 1000 + 3000 + 80, 2000 + 4000 + 60, 3000], abs=0.01)


def test_openings_given_as_skins_are_taken_off_without_the_kernel(bim, tmp_path):
    f = Ifc()
    here = f.at((500, 0, 0))
    wall = f.wall("W", [f.push(f.rectangle(5000, 200, 2500), 3000)], here)
    spots = [f.point(x, y, z) for z in (900, 2400) for x, y in ((1000, -300), (2200, -300), (2200, 300), (1000, 300))]
    faces = tuple(f.add("IfcFace", (f.add("IfcFaceOuterBound", f.add("IfcPolyLoop", tuple(spots[i] for i in ring)), True),)) for ring in ((3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)))
    f.opening(wall, [f.add("IfcFacetedBrep", f.add("IfcClosedShell", faces))], f.at((0, 0, 0), here))
    model = bim.call("open", {"path": f.write(tmp_path / "s.ifc")})["model"]
    out = str(tmp_path / "s.npz")
    if "geometry_part" in bim.probe()["methods"]:
        first = bim.call("geometry_part", {"model": model, "out": out})
        assert first["done"] == first["total"] == 2
    else:
        bim.call("geometry", {"model": model, "out": out})
    from app.bim import bodies, federation

    got = {b.ident: b for b in bodies.read(federation.load_npz(out))}[wall]
    assert got.solid.volume() / 1e9 == pytest.approx(5 * 0.2 * 3 - 1.2 * 1.5 * 0.2, abs=1e-6)
    bim.call("close", {"model": model})


def test_a_wall_under_a_roof_ends_at_the_plane_and_keeps_its_window(drawn):
    f = Ifc()
    here = f.at()
    plane = f.add("IfcPlane", f.axes((0, 0, 2000), (-1, 0, 5), (5, 0, 1)))
    cut = f.add("IfcBooleanClippingResult", ".DIFFERENCE.", f.push(f.rectangle(5000, 200, 2500), 3000), f.add("IfcHalfSpaceSolid", plane, False))
    wall = f.wall("gable", [cut], here)
    window(f, wall, here, 1000, 500)
    got = drawn(f)[wall]
    assert got[1] == pytest.approx((5 * 2.0 + 5 * 1.0 / 2 - 1.2 * 1.5) * 0.2, abs=1e-6) and got[4]
    assert got[2][5] == pytest.approx(3000, abs=0.01)


def test_sections_and_shafts_have_their_true_volume(drawn):
    f = Ifc()
    beam = f.element("IfcBeam", "I", [f.push(f.add("IfcIShapeProfileDef", ".AREA.", None, f.flat(), 150.0, 300.0, 7.0, 11.0, 15.0, None, None), 6000)])
    tube = f.element("IfcColumn", "tube", [f.push(f.add("IfcRectangleHollowProfileDef", ".AREA.", None, f.flat(), 200.0, 100.0, 8.0, None, None), 3000)])
    slab = f.element("IfcSlab", "slab", [f.push(f.rectangle(6000, 4000), 200)])
    f.opening(slab, [f.push(f.rectangle(800, 600, 400, 300), 400)], f.at((0, 0, -100)))
    got = drawn(f)
    fillets = (4 - math.pi) * 15**2
    assert got[beam][1] * 1e9 / 6000 == pytest.approx(2 * 150 * 11 + 278 * 7 + fillets, rel=2e-3)
    assert got[tube][1] == pytest.approx((0.2 * 0.1 - 0.184 * 0.084) * 3, abs=1e-7)
    assert got[slab][1] == pytest.approx((6 * 4 - 0.8 * 0.6) * 0.2, abs=1e-7)


@pytest.mark.parametrize("schema", ["IFC2X3", "IFC4"])
def test_an_element_takes_its_own_colour_then_that_of_its_material(drawn, schema):
    f = Ifc(schema)
    red, blue = f.look(*RED), f.look(*BLUE)
    brick, plain = f.material("Brick", red), f.material("Plain")
    box = lambda: f.push(f.rectangle(1000, 200, 500), 1000)
    layers = lambda *ms: f.add("IfcMaterialLayerSet", tuple(f.add("IfcMaterialLayer", m, 100.0, None, *(() if schema == "IFC2X3" else (None, None, None, None))) for m in ms), "w", *(() if schema == "IFC2X3" else (None,)))
    own, by, one, two, bare, none = (f.wall(n, [i]) for n, i in (("own", f.paint(box(), blue)), ("by", box()), ("one", box()), ("two", box()), ("bare", box()), ("none", box())))
    f.made_of(brick, own, by)
    f.made_of(layers(brick), one)
    f.made_of(layers(brick, plain), two)
    f.made_of(plain, bare)
    window(f, by, f.ground, 100, 100, 200.0, 200.0)
    got = {k: v[3] for k, v in drawn(f).items()}
    assert got[own] == pytest.approx(BLUE, abs=1e-5)
    assert got[by] == pytest.approx(RED, abs=1e-5) and got[one] == pytest.approx(RED, abs=1e-5)
    assert got[two] == got[bare] == got[none] != got[by]


def test_a_tower_is_read_in_steps_and_plain_walls_come_with_the_first(bim, tmp_path):
    if "geometry_part" not in bim.probe()["methods"]:
        pytest.skip("this BIM worker reads a model in one go")
    f = Ifc()
    for i in range(30):
        here = f.at((0, 3000.0 * (i % 6), 3000.0 * (i // 6)))
        window(f, f.wall("W%d" % i, [f.push(f.rectangle(5000, 200, 2500), 3000)], here), here, 1000, 900)
    ball = f.add("IfcRevolvedAreaSolid", f.rectangle(100, 100, 300), f.axes(), f.add("IfcAxis1Placement", f.point(0, 0, 0), f.way(0, 1, 0)), 2 * math.pi)
    f.element("IfcBuildingElementProxy", "ring", [ball])
    model = bim.call("open", {"path": f.write(tmp_path / "t.ifc")})["model"]
    out = str(tmp_path / "t.npz")
    first = bim.call("geometry_part", {"model": model, "out": out})
    assert (first["elements"], first["done"], first["total"]) == (60, 60, 61)
    last = bim.call("geometry_part", {"model": model, "out": out, "at": first["done"]})
    assert (last["elements"], last["done"], last["total"]) == (1, 61, 61)
    whole = bim.call("geometry", {"model": model, "out": out})
    assert whole["elements"] == 61 and whole["triangles"] == first["triangles"] + last["triangles"]
    bim.call("close", {"model": model})
