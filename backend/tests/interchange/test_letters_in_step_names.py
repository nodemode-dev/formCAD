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


@pytest.mark.parametrize("name", ["", "Plate 5", "Größe", "日本"])
def test_a_right_name_is_left_alone(name):
    assert stepnames.whole(name) == name and stepnames.whole(name.encode("utf-8").decode("latin-1")) == name


@pytest.mark.kernel
def test_the_name_of_a_body_survives_a_step_file(engine, tmp_path):
    from app.automation import ops

    d = engine.new_doc(template="part")
    h = d.command("box", corner=[0, 0, 0], cube=10)["result"]["handle"]
    ops.document(d.id).drawing.get(h).name = NAME
    at = tmp_path / "b.step"
    d.command("export", path=str(at))
    assert at.read_bytes().isascii()
    e = engine.new_doc(template="part")
    e.command("import", path=str(at))
    assert [b["name"] for b in e.entities("solidbody")] == [NAME]
