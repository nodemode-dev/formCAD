import re

import pytest

from tests.interchange.common import metric, ok

pytestmark = pytest.mark.kernel
RED, BLUE = [1.0, 0.0, 0.0], [0.0, 0.0, 1.0]


def solids(doc):
    return [e for e in doc.entities() if e["kind"] == "solidbody"]


def face_at(doc, e, z):
    """The id of the flat face at a height."""
    from app.doc.service import service
    from app.solid import work

    d = service.docs[doc.id].drawing
    b = d.get(e["handle"])
    wid = work.worker_id(d, b)
    for i, pid in enumerate(b.face_ids):
        g = work.kcall("geometry", {"id": wid, "face": i})
        if g["kind"] == "plane" and abs(g["centroid"][2] - z) < 1e-6 and abs(g["normal"][2]) > 0.99:
            return str(pid)
    raise AssertionError("no face at %g" % z)


def test_placements_without_a_name_take_the_name_of_their_part(docs, fixtures, tmp_path):
    text = (fixtures / "interchange" / "assembly-colours-ap214.step").read_text()
    path = tmp_path / "nameless.step"
    path.write_text(re.sub(r"(NEXT_ASSEMBLY_USAGE_OCCURRENCE\()'[^']*',\s*'[^']*'", r"\1'',''", text))
    got = solids(docs.open(path))
    assert sorted(e["name"] for e in got) == ["Block", "Pin", "Plate", "Vase"]
    assert not any("0:1" in str(e["source"]["path"]) for e in got)


def test_a_part_without_any_name_is_called_after_the_file(docs, fixtures, tmp_path):
    text = (fixtures / "interchange" / "assembly-colours-ap214.step").read_text()
    text = re.sub(r"(NEXT_ASSEMBLY_USAGE_OCCURRENCE\()'[^']*',\s*'[^']*'", r"\1'',''", text)
    path = tmp_path / "pump.step"
    path.write_text(re.sub(r"(= PRODUCT\()'[^']*','[^']*'", r"\1'',''", text))
    assert [e["name"] for e in solids(docs.open(path))] == ["pump 1", "pump 2", "pump 3", "pump 4"]


def coloured_box(text):
    """Every flat face of a STEP box at z = 30 becomes red, one with a side at x = 0 blue."""
    from app.interchange.stepfacts import Facts

    f = Facts(text)
    faces = f.kinds["ADVANCED_FACE"]
    top = f.top

    def at(n):
        plane = f.get(int(re.search(r"#(\d+)", f.get(n)[1][2]).group(1)))
        place = f.get(int(plane[1][1][1:]))
        point = [float(v) for v in f.get(int(place[1][1][1:]))[1][1].strip("()").split(",")]
        axis = [float(v) for v in f.get(int(place[1][2][1:]))[1][1].strip("()").split(",")]
        return point, axis

    def pick(k, v):
        return next(n for n in faces if abs(at(n)[1][k]) > 0.9 and abs(at(n)[0][k] - v) < 1e-9)

    rows = []
    for n, rgb in ((pick(2, 30.0), "1.,0.,0."), (pick(0, 0.0), "0.,0.,1.")):
        c = top + 1
        rows += ["#%d=COLOUR_RGB('',%s);" % (c, rgb), "#%d=FILL_AREA_STYLE_COLOUR('',#%d);" % (c + 1, c), "#%d=FILL_AREA_STYLE('',(#%d));" % (c + 2, c + 1), "#%d=SURFACE_STYLE_FILL_AREA(#%d);" % (c + 3, c + 2),
                 "#%d=SURFACE_SIDE_STYLE('',(#%d));" % (c + 4, c + 3), "#%d=SURFACE_STYLE_USAGE(.BOTH.,#%d);" % (c + 5, c + 4), "#%d=PRESENTATION_STYLE_ASSIGNMENT((#%d));" % (c + 6, c + 5), "#%d=STYLED_ITEM('',(#%d),#%d);" % (c + 7, c + 6, n)]
        top = c + 7
    cut = text.rindex("ENDSEC")
    return text[:cut] + "\n".join(rows) + "\n" + text[cut:]


def test_single_faces_keep_the_colour_they_have_in_a_step_file(docs, tmp_path):
    src = metric(docs())
    ok(src, "box", corner=[0, 0, 0], size=[10, 20, 30])
    ok(src, "cylinder", center=[100, 0, 0], radius=5, height=40)
    path = tmp_path / "paint.step"
    ok(src, "export", path=str(path))
    path.write_text(coloured_box(path.read_text()))
    doc = docs.open(path)
    box = max(solids(doc), key=lambda e: e["summary"]["faces"])
    pin = min(solids(doc), key=lambda e: e["summary"]["faces"])
    assert sorted(box["paint"].values()) == [BLUE, RED] and not pin.get("paint")
    assert box["paint"][face_at(doc, box, 30.0)] == RED
    again = tmp_path / "again.step"
    ok(doc, "export", path=str(again))
    back = docs.open(again)
    box = max(solids(back), key=lambda e: e["summary"]["faces"])
    assert box["paint"][face_at(back, box, 30.0)] == pytest.approx(RED, abs=1e-3) and len(box["paint"]) == 2


def test_the_volume_a_step_file_states_is_compared_with_the_solid(docs, tmp_path):
    src = metric(docs())
    ok(src, "box", corner=[0, 0, 0], size=[10, 20, 30])
    path = tmp_path / "box.step"
    ok(src, "export", path=str(path), options={"unit": "in"})
    out = ok(metric(docs()), "import", path=str(path))["report"]
    assert out["extra"]["check"]["compared"] == 1 and not out["extra"]["check"]["bad"]
    text = path.read_text()
    hit = re.search(r"VOLUME_MEASURE\(\s*([0-9.E+-]+)\)", text)
    path.write_text(text.replace(hit.group(0), "VOLUME_MEASURE(%r)" % (float(hit.group(1)) * 1.5)))
    out = ok(metric(docs()), "import", path=str(path))["report"]
    (row,) = out["extra"]["check"]["bad"]
    assert row["made"] == pytest.approx(6000, rel=1e-6) and row["file"] == pytest.approx(9000, rel=1e-6)
    assert any("33 percent less" in w for w in out["warnings"])


def test_every_placement_of_a_part_has_its_coloured_faces(docs, fixtures, tmp_path):
    from app.interchange.stepfacts import Facts

    text = (fixtures / "interchange" / "assembly-clamp.step").read_text()
    f = Facts(text)
    solid = f.kinds["MANIFOLD_SOLID_BREP"][0]
    face, top = f.faces(solid)[0], f.top
    rows = ["COLOUR_RGB('',1.,0.,0.)", "FILL_AREA_STYLE_COLOUR('',#%d)", "FILL_AREA_STYLE('',(#%d))", "SURFACE_STYLE_FILL_AREA(#%d)", "SURFACE_SIDE_STYLE('',(#%d))", "SURFACE_STYLE_USAGE(.BOTH.,#%d)", "PRESENTATION_STYLE_ASSIGNMENT((#%d))"]
    more = [(top + 1 + i, r % (top + i) if "%" in r else r) for i, r in enumerate(rows)] + [(top + 8, "STYLED_ITEM('',(#%d),#%d)" % (top + 7, face))]
    path = tmp_path / "clamp.step"
    path.write_text(f.changed({}, more))
    got = solids(docs.open(path))
    first = got[0]["source"]["def"]
    same = [e for e in got if e["source"]["def"] == first]
    assert len(got) == 13 and len(same) > 1
    where = {tuple(e["face_ids"].index(int(k)) for k in e["paint"]) for e in same}
    assert len(where) == 1 and all(list(e["paint"].values()) == [RED] for e in same)
    assert not any(e.get("paint") for e in got if e["source"]["def"] != first)
