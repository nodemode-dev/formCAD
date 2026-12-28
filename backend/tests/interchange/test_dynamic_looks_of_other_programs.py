"""The file is made up here from the published DXF group codes: a door in two looks, shown once in each of them."""
import re

import ezdxf
import pytest

from app.interchange import dynread


def _object(name, handle, owner, *tags):
    rows = [(0, name), (5, handle), (330, owner), *tags]
    return "".join("%d\n%s\n" % r for r in rows)


def _file(path, twisted=False):
    doc = ezdxf.new("R2018", setup=False)
    for app in ("AcDbBlockRepBTag",):
        doc.appids.new(app)
    door = doc.blocks.new("DOOR")
    frame = door.add_line((0, 0), (90, 0))
    leaf = door.add_line((0, 0), (0, 90))
    slide = door.add_line((0, 5), (90, 5), dxfattribs={"invisible": 1})
    copy = doc.blocks.new("*U7")
    copy.add_line((0, 0), (95 if twisted else 90, 0))
    copy.add_line((0, 0), (0, 90), dxfattribs={"invisible": 1})
    copy.add_line((0, 5), (90, 5))
    copy.block_record.set_xdata("AcDbBlockRepBTag", [(1070, 1), (1005, door.block_record.dxf.handle)])
    doc.modelspace().add_blockref("DOOR", (0, 0))
    doc.modelspace().add_blockref("*U7", (500, 0))
    holder = door.block_record.new_extension_dict().add_dictionary("HOLDER", hard_owned=True)
    doc.saveas(path)
    owner = holder.dxf.handle
    h = [e.dxf.handle for e in (frame, leaf, slide)]
    node = [(100, "AcDbEvalExpr"), (90, 1), (98, 33), (99, 329), (100, "AcDbBlockElement"), (300, "Visibility"), (98, 33), (99, 329), (1071, 0), (100, "AcDbBlockParameter"), (280, 1), (281, 0),
            (100, "AcDbBlock1PtParameter"), (1010, 20.0), (1020, 95.0), (1030, 0.0), (93, 0), (170, 0), (171, 0),
            (100, "AcDbBlockVisibilityParameter"), (281, 0), (301, "Door type"), (302, ""), (91, 0), (93, 2), (331, h[1]), (331, h[2]), (92, 2),
            (303, "Hinged"), (94, 1), (332, h[1]), (95, 0), (303, "Sliding"), (94, 1), (332, h[2]), (95, 0)]
    made = _object("ACAD_EVALUATION_GRAPH", "F001", owner, (100, "AcDbEvalGraph"), (96, 1), (97, 0), (91, 0), (93, 32), (95, 1), (360, "F002"), (92, -1), (92, -1), (92, -1), (92, -1))
    made += _object("BLOCKVISIBILITYPARAMETER", "F002", "F001", *node)
    text = re.sub(r"\nHOLDER\n( *3[56]0)\n%s\n" % owner, r"\nACAD_ENHANCEDBLOCK\n\1\nF001\n", path.read_text(encoding="utf-8"))
    assert "ACAD_ENHANCEDBLOCK" in text
    at = text.rindex("  0\nENDSEC", 0, text.index("ACDSDATA") if "ACDSDATA" in text else len(text))
    path.write_text(text[:at] + made + text[at:], encoding="utf-8")
    ezdxf.readfile(path)
    return path


@pytest.fixture
def read_dynamic(monkeypatch):
    """What the DXF reader is to call after its last step."""
    from app.interchange import dxf_read

    if "dynread" not in dxf_read.__dict__:
        reader = next(c for c in vars(dxf_read).values() if isinstance(c, type) and hasattr(c, "read_blocks") and hasattr(c, "finish"))
        plain = reader.finish

        def finish(self, fc):
            plain(self, fc)
            dynread.attach(self.doc, self.d)

        monkeypatch.setattr(reader, "finish", finish)


def _state(doc, h):
    [row] = doc.post("/grips/read", {"handles": [h]})["sets"]
    return row.get("dynamic", {}).get("properties", [None])[0], [g for g in row["grips"] if str(g["id"]).startswith("dyn:")]


def test_the_looks_of_a_door_from_another_program_are_known_and_can_be_changed(engine, tmp_path, read_dynamic):
    doc = engine.open_doc(_file(tmp_path / "door.dxf"))
    plain, sliding = sorted(doc.entities("insert"), key=lambda e: e["position"][0])
    look, grips = _state(doc, plain["handle"])
    assert (look["name"], look["value"], look["states"]) == ("Door type", "Hinged", ["Hinged", "Sliding"])
    assert grips[0]["p"] == [20.0, 95.0]
    assert _state(doc, sliding["handle"])[0]["value"] == "Sliding"
    state = doc.command("dynblock.set", handle=plain["handle"], name="Door type", value="Sliding")
    assert not state.get("error"), state
    out = tmp_path / "out.dxf"
    doc.post("/save", {"path": str(out)})
    for ref in ezdxf.readfile(out).modelspace().query("INSERT"):
        seen = sorted((tuple(e.dxf.start)[:2], tuple(e.dxf.end)[:2]) for e in ref.block() if e.dxftype() == "LINE" and not e.dxf.get("invisible", 0))
        assert seen == [((0.0, 0.0), (90.0, 0.0)), ((0.0, 5.0), (90.0, 5.0))]


def test_a_reference_that_was_also_changed_in_another_way_stays_as_it_is_drawn(engine, tmp_path, read_dynamic):
    doc = engine.open_doc(_file(tmp_path / "door.dxf", twisted=True))
    refs = sorted(doc.entities("insert"), key=lambda e: e["position"][0])
    assert _state(doc, refs[0]["handle"])[0]["value"] == "Hinged"
    assert _state(doc, refs[1]["handle"]) == (None, [])
