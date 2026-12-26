import pytest

from tests.support import geometry


@pytest.fixture
def two(doc):
    doc.type("-LAYER", "M WALLS C 1 WALLS M DOORS C 3 DOORS", "")
    doc.command("layer", name="WALLS", current=True)
    doc.type("LINE", "0,0", "100,0", "", "CIRCLE", "0,0", "5", "CIRCLE", "50,0", "9")
    doc.command("layer", name="DOORS", current=True)
    doc.type("CIRCLE", "0,50", "5")
    return doc


@pytest.mark.parametrize("word, name", [("OP", "OPTIONS"), ("MO", "PROPERTIES"), ("UCS", "UCS"), ("FI", "FILTER"), ("SP", "SPELL"), ("LAYTRANS", "LAYTRANS"), ("HELP", "HELP"), ("PREFERENCES", "OPTIONS"),
                                        ("ADC", "BLOCKSPALETTE"), ("BHATCH", "HATCH"), ("ZE", "ZOOMEXTENTS"), ("3DO", "3DORBIT"), ("MLA", "MLEADERALIGN"), ("QUIT", "QUIT"), ("LSP", "APPLOAD"), ("-LT", "-LINETYPE")])
def test_a_typed_name_starts_the_command_it_names(doc, word, name):
    doc.type(word)
    said = [x for x in doc.last["history"] if x.startswith("Command: ")]
    assert said[-1] == "Command: " + name


def test_a_name_for_something_else_says_what_to_use(doc):
    doc.type("NETLOAD")
    assert doc.error().startswith("Unknown command: NETLOAD. ") and "APPLOAD" in doc.error()


def test_no_added_short_name_hides_a_command_or_points_nowhere(engine):
    from app.cmd import registry

    registry.load_modules()
    for short, name in registry.ALIASES.items():
        assert name in registry.COMMANDS and (short not in registry.COMMANDS or short == name)


def test_a_window_command_tells_the_window_what_to_open(doc):
    doc.type("OPTIONS")
    assert doc.last["result"]["window"] == "settings"
    doc.type("VS", "Hidden")
    assert doc.last["result"]["window"] == "v3-mode-hiddenLine"
    doc.type("HELP", "LINE")
    assert any("LINE:" in x for x in doc.output()) or any("LINE:" in x for x in doc.last["history"])


def test_filter_joins_conditions_with_and_or_not(two):
    two.command("filter", conditions=[{"kind": "circle"}, {"property": "layer", "value": "WALLS"}, {"property": "radius", "operator": ">", "value": "6", "join": "not"}])
    got = two.last["result"]["handles"]
    assert len(got) == 1
    c = next(e for e in two.entities("circle") if e["handle"] == got[0])
    assert c["radius"] == 5.0 and c["layer"] == "WALLS"
    two.command("filter", conditions=[{"kind": "line"}, {"property": "layer", "value": "DOORS", "join": "or"}], name="mix")
    assert two.last["result"]["count"] == 2
    two.command("filter", name="MIX")
    assert two.last["result"]["count"] == 2


def test_filter_typed_makes_the_selection_for_the_next_command(two):
    two.type("FILTER", "Add", "circle", "radius", "=", "5", "Apply", "")
    assert len(two.state()["selection"]) == 2
    two.type("ERASE")
    assert two.kinds() == {"line": 1, "circle": 1}


@pytest.mark.parametrize("found", [True, False])
def test_spelling_finds_offers_and_corrects_words(doc, monkeypatch, found):
    from app.doc import spelling

    if not found:
        monkeypatch.setattr(spelling, "available", dict)
    doc.type("TEXT", "0,0", "2", "0", "CONCERTE wall 12mm TYP", "")
    doc.command("mtext", contents="{\\fArial|b0;Seperate} the \\H2x;foundtion", point=[0, 10], width=50)
    doc.command("spell")
    words = {w["word"]: w for w in doc.last["result"]["words"]}
    assert set(words) == {"CONCERTE", "Seperate", "foundtion"}
    assert "CONCRETE" in words["CONCERTE"]["suggestions"] and words["foundtion"]["suggestions"][0] == "foundation"
    doc.type("SPELL", "")
    for good in ("CONCRETE", "Separate", "foundation"):
        doc.type(good)
    assert doc.idle()
    assert doc.only("text")["text"] == "CONCRETE wall 12mm TYP"
    assert doc.only("mtext")["contents"] == "{\\fArial|b0;Separate} the \\H2x;foundation"


def test_layers_are_translated_to_those_of_another_drawing(two, engine, tmp_path):
    std = engine.new_doc("std")
    std.type("-LAYER", "M A-WALL C 5 A-WALL L Continuous A-WALL M 0-DOORS C 6 0-DOORS", "")
    path = str(tmp_path / "std.dxf")
    std.post("/save", {"path": path})
    two.command("laytrans", file=path, mapping={"WALLS": "A-WALL", "DOORS": "0-DOORS"})
    assert not two.error()
    rows = {r["name"]: r for r in two.snapshot()["tables"]["layers"]}
    assert "WALLS" not in rows and rows["A-WALL"]["color"] == 5 and rows["0-DOORS"]["color"] == 6
    assert two.only("line")["layer"] == "A-WALL"


def test_text_case_alignment_and_bylayer(doc):
    doc.type("TEXT", "0,0", "2", "0", "hello WORLD. next one", "", "TEXT", "7,10", "2", "0", "two", "")
    a, b = doc.entities("text")
    doc.command("tcase", handles=[a["handle"]], case="sentence")
    doc.command("textalign", handles=[a["handle"], b["handle"]], by="left")
    a, b = doc.entities("text")
    assert a["text"] == "Hello world. Next one"
    assert abs(a["position"][0] - b["position"][0]) < 0.4 and geometry.close(b["position"][1], 10)
    doc.type("CHPROP", "ALL", "", "C", "1", "")
    doc.type("SETBYLAYER", "ALL", "", "Y")
    assert {e["color"] for e in doc.entities()} == {256}


def test_minsert_stays_one_object_with_rows_and_columns(doc):
    doc.type("CIRCLE", "0,0", "1")
    doc.command("block", name="hole", base=[0, 0], handles=[doc.only("circle")["handle"]])
    before = len(doc.entities("insert"))
    doc.type("MINSERT", "hole", "10,10", "", "", "3", "4", "20", "30")
    ins = doc.entities("insert")
    assert len(ins) == before + 1
    assert ins[-1]["array"] == {"rows": 3, "cols": 4, "row_spacing": 20.0, "col_spacing": 30.0}


def test_multiple_repeats_until_escape(doc):
    doc.type("MULTIPLE", "CIRCLE", "0,0", "1", "5,5", "2")
    assert doc.state()["command"] == "CIRCLE"
    doc.cancel()
    assert doc.idle() and len(doc.entities("circle")) == 2
    doc.type("LINE", "0,0", "1,1", "")
    assert doc.idle()


def test_a_loaded_routine_goes_before_an_added_short_name_but_not_before_a_command(doc):
    doc.type('(defun c:mla () (command "_.CIRCLE" "0,0" 4) (princ))', '(defun c:line () (command "_.CIRCLE" "0,0" 9) (princ))')
    doc.type("MLA")
    assert doc.only("circle")["radius"] == 4.0
    doc.type("LINE", "0,0", "5,0", "")
    assert len(doc.entities("line")) == 1


def test_routines_can_read_and_set_the_usual_settings(doc):
    doc.type('(setq a (getvar "EXPERT"))', '(setvar "CMDDIA" 0)', '(setvar "USERR1" 2.5)', '(princ (list a (getvar "CMDDIA") (getvar "USERR1") (> (getvar "CDATE") 20260101.0) (getvar "UCSORG")))')
    assert "(0 0 2.5 T (0.0 0.0 0.0))" in " ".join(doc.output())


def test_routine_points_are_in_the_coordinate_system(doc):
    doc.command("ucs", origin=[100, 50], angle=90)
    doc.type("(setq p (getpoint))", "3,4")
    doc.type("(princ (list p (trans p 1 0)))")
    assert "(3.0 4.0 0.0)" in " ".join(doc.output()) and "(96.0 53.0 0.0)" in " ".join(doc.output())
    doc.type('(command "_.LINE" p (polar p 0 10) "")')
    assert all(geometry.close(x, y) for x, y in zip(doc.only("line")["end"][:2], [96, 63]))
