"""What an outside retest of FormCAD 0.86 found in DWG files: references, the version, windows of sheets, cut-off files, objects of add-on
programs."""

import errno

import ezdxf
import pytest
from ezdxf import xref

from app.doc import entities as E
from app.doc.model import Drawing
from app.interchange import dwg, dwgdoc, dwgkept, dwgread, dxfobjs, files, sheetfile
from app.interchange.dwgcodec import bits, tables

NEWER = ["R2004", "R2007", "R2010", "R2013", "R2018"]
TAGS = {"R2000": b"AC1015", "R2004": b"AC1018", "R2007": b"AC1021", "R2010": b"AC1024", "R2013": b"AC1027", "R2018": b"AC1032"}
PATHS = {"BASE": ("refs\\base plan.dwg", 4), "OVER": ("..\\over.dwg", 12)}


def host(tmp_path, version):
    doc = ezdxf.new("R2018" if version != "R2000" else "R2000")
    xref.define(doc, "BASE", PATHS["BASE"][0])
    xref.define(doc, "OVER", PATHS["OVER"][0], overlay=True)
    doc.modelspace().add_blockref("BASE", (5, 6))
    doc.saveas(tmp_path / "mid.dxf")
    out = str(tmp_path / "host.dwg")
    dwg.dxf_to_dwg(str(tmp_path / "mid.dxf"), out, version)
    return out


def main_bits(path, name):
    """The values of a block record before its handles, as the published layout has them, read here step by step."""
    c = dwgread.Container(open(path, "rb").read())
    classes = dwgread.read_classes(c)
    for h, loc in dwgread.object_map(c.handles):
        o = dwgread.parse_object(c, loc + c.base, classes)
        if o.name == "BLOCK_HEADER" and o.fields["name"] == name:
            return c.ver, o.data
    raise AssertionError(name)


@pytest.mark.parametrize("version", NEWER)
@pytest.mark.parametrize("name", PATHS)
def test_a_reference_block_is_written_without_a_count_of_what_it_owns(tmp_path, version, name):
    ver, r = main_bits(host(tmp_path, version), name)
    assert r.tv() == PATHS[name][0]
    while r.rc():
        pass
    r.tv()
    assert r.bl() == 0
    if ver >= 2007:
        r.bs(), r.b(), r.rc()
    else:
        assert r.p <= r.end


@pytest.mark.parametrize("version", ["R2000", *NEWER])
def test_the_paths_of_references_are_read_and_written_again(tmp_path, version):
    path = host(tmp_path, version)
    for _ in range(2):
        d, _report, _kind = files.read_any(path)
        have = {n: d.tables["blocks"].get(n)["xref"] for n in PATHS}
        assert {n: (x["path"], x["overlay"]) for n, x in have.items()} == {n: (p, f == 12) for n, (p, f) in PATHS.items()}
        files.write_any(d, path, version)


@pytest.mark.parametrize("version", NEWER)
def test_a_reference_written_by_an_older_formcad_is_still_read(tmp_path, monkeypatch, version):
    with monkeypatch.context() as m:
        real = tables._block_values
        m.setattr(tables, "_block_values", lambda c, r, counted: real(c, r, True))
        path = host(tmp_path, version)
    recs = dwgread.read(path)["records"].values()
    assert {r["name"]: r["xref_path"] for r in recs if r["_name"] == "BLOCK_HEADER" and r["xref"]} == {n: p for n, (p, _f) in PATHS.items()}


@pytest.mark.parametrize("version", TAGS)
def test_a_drawing_is_saved_in_the_version_it_has(docs, tmp_path, version):
    path = tmp_path / "v.dwg"
    d = Drawing(True)
    d.add_entity(E.Line(start=[0, 0, 0], end=[5, 5, 0]))
    files.write_any(d, str(path), version)
    doc = docs.open(path)
    for _ in range(2):
        doc.post("/command", {"command": "line", "args": {"points": [[0, 0], [9, 1]]}})
        doc.post("/interchange/saveas", {"path": str(path)})
        assert path.read_bytes()[:6] == TAGS[version]
    doc.post("/interchange/saveas", {"path": str(path), "version": "R2013"})
    assert path.read_bytes()[:6] == TAGS["R2013"]


@pytest.mark.parametrize("number, centre, size, view, height, itself", [
    (1, (0, 0), (0.3, 0.2), (5, 4), 9, True), (1, (148.5, 105), (320, 220), (148.5, 105), 220, True), (1, (100, 100), (80, 60), (5000, 4000), 6000, False), (2, (0, 0), (80, 60), (0, 0), 60, False)])
def test_the_window_that_is_the_paper_itself_is_known(number, centre, size, view, height, itself):
    assert sheetfile.is_sheet_itself(number, centre, *size, view, height) is itself


def test_a_cut_off_file_is_not_replaced_by_what_is_left_of_it(engine, docs, tmp_path):
    made = ezdxf.new("R2010")
    for i in range(400):
        made.modelspace().add_line((i, 0), (i, 5))
    path = tmp_path / "cut.dxf"
    made.saveas(path)
    whole = path.read_text(encoding="utf-8")
    part = whole[: whole.index("AcDbLine", int(len(whole) * 0.45)) + 40]
    path.write_text(part, encoding="utf-8")
    doc = docs.open(path)
    assert 0 < len(doc.entities("line")) < 400
    r = engine.raw("POST", doc.url("/interchange/saveas"), json={"path": str(path)})
    assert r.status_code == 400 and "cut off" in r.json()["detail"] and "another name" in r.json()["detail"]
    assert path.read_text(encoding="utf-8") == part
    doc.post("/interchange/saveas", {"path": str(tmp_path / "rest.dxf")})
    assert len(ezdxf.readfile(tmp_path / "rest.dxf").modelspace()) == len(doc.entities("line"))


def test_an_object_of_an_add_on_program_keeps_its_layer_and_colour(tmp_path):
    doc = ezdxf.new("R2018")
    for name, colour in (("WALL", 1), ("AXIS", 3)):
        doc.layers.add(name, color=colour)
    w = bits.BitWriter()
    w.bits(0x2A5, 10)
    rec = {"_mtail": (w.pos, w.getvalue()), "_stail": None, "_htail": None, "_strflag": 0, "graphics": None}
    for layer, extra in (("WALL", []), ("AXIS", [(62, 5)]), ("WALL", [(62, 7), (420, 0x102030)])):
        tags = [(0, dwgkept.TYPE), (5, doc.entitydb.next_handle()), (330, doc.modelspace().layout_key), (100, "AcDbEntity"), (8, layer), *extra]
        tags += dwgkept.pack(rec, "ACME_WALL", {"dxf": "ACME_WALL", "cpp": "AcmeWall", "app": "ACME", "flags": 0}, 2018)
        doc.modelspace().add_entity(dwgdoc._load_tags(tags, doc))
    dxfobjs.add_classes(doc, [dwgkept.CLASS])
    doc.saveas(tmp_path / "mid.dxf")
    path = str(tmp_path / "acme.dwg")
    dwg.dxf_to_dwg(str(tmp_path / "mid.dxf"), path, "R2018")
    for _ in range(2):
        d, _report, _kind = files.read_any(path)
        assert [(e.type_name, e.layer, e.color) for e in d.entities("model")] == [("ACME_WALL", "WALL", 256), ("ACME_WALL", "AXIS", 5), ("ACME_WALL", "WALL", "#102030")]
        files.write_any(d, path, "R2018")


def test_a_full_disk_is_named_as_such(tmp_path, monkeypatch):
    from app.interchange.dwgcodec import writer

    def full(*_a):
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(writer, "write_dwg", full)
    d = Drawing(True)
    d.add_entity(E.Line(start=[0, 0, 0], end=[5, 5, 0]))
    with pytest.raises(files.InterchangeError) as err:
        files.write_any(d, str(tmp_path / "a.dwg"), "R2018")
    assert "disk has room" in str(err.value) and "fault in FormCAD" not in str(err.value)


