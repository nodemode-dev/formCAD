import re
import struct
import zlib

import pytest

from tests.annotation import _read as R

A4 = {"paper": "ISO A4 (210.00 x 297.00 MM)", "landscape": True, "scale": "1:1", "area": "extents", "compress": False, "margins": [0, 0, 0, 0]}


def opened(path):
    """Reads the file by the layout of its bytes, without the code that wrote it."""
    raw = path.read_bytes()
    head = re.match(rb"PIAFILEVERSION_2\.0,(CTB|STB)VER1,compress\r\npmzlibcodec", raw)
    _sum, size, packed = struct.unpack_from("<III", raw, head.end())
    assert packed == len(raw) - head.end() - 12
    body = zlib.decompress(raw[head.end() + 12:])
    assert len(body) == size and body.endswith(b"\0")
    styles, now = {}, None
    text = body[:-1].decode("cp1252")
    for line in text.split("plot_style{")[1].splitlines():
        got = re.match(r"^ (\d+)\{$", line)
        if got:
            now = {}
        elif line == " }":
            styles[now["name"]] = now
        elif now is not None and line.startswith("  "):
            k, v = line.strip().split("=", 1)
            now[k] = v.lstrip('"')
    weights = dict(re.findall(r"^ (\d+)=([\d.]+)$", text.split("custom_lineweight_table{")[1], re.M))
    return head.group(1).decode(), styles, {int(k): float(v) for k, v in weights.items()}


def act(doc, action, **args):
    return doc.post("/plot/styles", {"action": action, "args": args})


def test_an_edited_table_is_written_as_a_ctb_file_and_read_again(mm, docs, tmp_path):
    act(mm, "create", kind="color", name="Büro")
    act(mm, "setstyle", table="Büro", style="Color_1", fields={"color": [10, 20, 30], "lineweight": 0.35, "screening": 60, "linetype": "ISO Dash Dot", "cap": "square", "join": "bevel", "fill": "dots"})
    act(mm, "setstyle", table="Büro", style="Color_2", fields={"grayscale": True, "lineweight": 0.33})
    path = tmp_path / "Büro.ctb"
    assert act(mm, "save", name="Büro", path=str(path))["path"] == str(path)
    kind, styles, weights = opened(path)
    assert kind == "CTB" and len(styles) == 255
    one, two, three = styles["Color_1"], styles["Color_2"], styles["Color_3"]
    assert int(one["mode_color"]) & 0xFFFFFF == 0x0A141E
    assert (one["screen"], one["linetype"], one["end_style"], one["join_style"], one["fill_style"]) == ("60", "25", "1", "1", "71")
    assert weights[int(one["lineweight"])] == pytest.approx(0.35)
    assert weights[int(two["lineweight"])] == pytest.approx(0.33) and int(two["color_policy"]) & 2
    assert (three["color"], three["linetype"], three["lineweight"], three["fill_style"]) == ("-1", "31", "0", "73")
    again = docs()
    got = act(again, "load", path=str(path))
    assert got["name"] == "Büro.ctb"
    first = got["styles"][0]
    assert (first["color"], first["lineweight"], first["linetype"], first["screening"], first["cap"]) == ([10, 20, 30], pytest.approx(0.35), "ISO Dash Dot", 60, "square")


def test_named_styles_are_written_as_an_stb_file(mm, tmp_path):
    act(mm, "create", kind="named", name="Office")
    act(mm, "addstyle", table="Office", style="Walls", fields={"lineweight": 0.5, "color": [0, 0, 0]})
    path = tmp_path / "Office.stb"
    act(mm, "save", name="Office", path=str(path))
    kind, styles, weights = opened(path)
    assert kind == "STB" and set(styles) == {"Normal", "Walls"}
    assert weights[int(styles["Walls"]["lineweight"])] == pytest.approx(0.5)


def test_a_table_is_not_written_as_the_other_kind(engine, mm, tmp_path):
    r = engine.raw("POST", mm.url("/plot/styles"), json={"action": "save", "args": {"name": "monochrome", "path": str(tmp_path / "m.stb")}})
    assert r.status_code == 400 and ".ctb" in r.json()["detail"]
    assert not (tmp_path / "m.stb").exists()


def test_a_ctb_beside_the_drawing_is_listed_and_an_edited_copy_is_what_plots(engine, mm, docs, tmp_path):
    act(mm, "create", kind="color", name="Office")
    act(mm, "setstyle", table="Office", style="Color_1", fields={"color": [0, 0, 255]})
    act(mm, "save", name="Office", path=str(tmp_path / "Office.ctb"))
    mm.type("LINE", "0,0", "100,0", "")
    mm.command("chprop", handles=[mm.only("line")["handle"]], color=1)
    mm.save(tmp_path / "a.fcad")
    doc = docs.open(tmp_path / "a.fcad")
    assert "Office.ctb" in [t["name"] for t in doc.get("/plot/styles")["tables"]]
    _job, data = R.plot(engine, doc, "pdf", {**A4, "style_table": "Office.ctb"})
    assert b"0 0 1 RG" in b"\n".join(R.pdf_streams(data))
    act(doc, "setstyle", table="Office.ctb", style="Color_1", fields={"color": [0, 255, 0]})
    _job, data = R.plot(engine, doc, "pdf", {**A4, "style_table": "Office.ctb"})
    assert b"0 1 0 RG" in b"\n".join(R.pdf_streams(data))


def test_a_linetype_of_a_ctb_draws_dashes_in_millimetres_of_paper(engine, mm):
    mm.type("LINE", "0,0", "100,0", "")
    mm.command("chprop", handles=[mm.only("line")["handle"]], color=1)
    act(mm, "create", kind="color", name="Dashes")
    act(mm, "setstyle", table="Dashes", style="Color_1", fields={"linetype": "ISO Dash"})
    for scale in ("1:1", "1:2"):
        _job, data = R.plot(engine, mm, "pdf", {**A4, "scale": scale, "style_table": "Dashes"})
        on, off = map(float, re.search(rb"\[([\d.]+) ([\d.]+)\] \S+ d", b"\n".join(R.pdf_streams(data))).groups())
        assert (on * 25.4 / 72, off * 25.4 / 72) == pytest.approx((6.0, 1.5), abs=0.01)
