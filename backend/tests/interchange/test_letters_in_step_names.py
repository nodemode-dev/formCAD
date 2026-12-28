"""Names with letters outside plain ASCII come out of a STEP file as they went in, here and in other programs."""
import pytest

from app.interchange import stepnames

NAME = "Träger Ø20 日本"


def test_letters_are_written_as_the_standard_says(tmp_path):
    at = tmp_path / "a.step"
    twice = NAME.encode("utf-8").decode("latin-1").encode("utf-8")
    at.write_bytes(b"DATA;\n#1=PRODUCT('" + twice + b"','it''s plain','" + "Ø".encode() + b"');\n")
    assert stepnames.mend(str(at))
    said = at.read_bytes()
    assert said.isascii() and b"Tr\\X2\\00E4\\X0\\ger \\X2\\00D8\\X0\\20" in said and b"'it''s plain'" in said
    assert not stepnames.mend(str(at))


def test_a_long_name_that_the_kernel_broke_over_lines_is_whole_again(tmp_path):
    at = tmp_path / "a.step"
    long = "Geländer am Treppenhaus Süd, Größe 日本 " * 5
    twice = long.encode("utf-8").decode("latin-1").encode("utf-8")
    broken = b"\n".join(twice[i:i + 71] for i in range(0, len(twice), 71))
    at.write_bytes(b"DATA;\n#1=PRODUCT('A'odd','" + b"plain " * 9 + b"\n',(#2));\n#3=PRODUCT('" + broken + b"','it''s plain',(#2));\n")
    assert stepnames.mend(str(at))
    said = at.read_bytes()
    assert said.isascii() and stepnames.coded(long).encode() in said and b"'it''s plain',(#2));\n" in said and b"plain \n',(#2));\n" in said


@pytest.mark.parametrize("name", ["", "Plate 5", "Größe", "日本"])
def test_a_right_name_is_left_alone(name):
    assert stepnames.whole(name) == name and stepnames.whole(name.encode("utf-8").decode("latin-1")) == name


@pytest.mark.kernel
@pytest.mark.parametrize("name", [NAME, "Stützenfußplatte an der Außentreppe, 日本, " * 4 + "Süd", "橋の手すり支柱取付金具" * 3])
def test_the_name_of_a_body_survives_a_step_file(engine, tmp_path, name):
    from app.automation import ops

    d = engine.new_doc(template="part")
    h = d.command("box", corner=[0, 0, 0], cube=10)["result"]["handle"]
    ops.document(d.id).drawing.get(h).name = name
    at = tmp_path / "b.step"
    d.command("export", path=str(at))
    assert at.read_bytes().isascii()
    e = engine.new_doc(template="part")
    e.command("import", path=str(at))
    assert stepnames.coded(name) in at.read_text(encoding="ascii").replace("\n", "")
    assert [b["name"] for b in e.entities("solidbody")] == [name]
