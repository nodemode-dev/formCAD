import pytest


def test_zoom_from_a_button_leaves_the_running_command_and_its_point(doc):
    doc.type("LINE", "0,0")
    s = doc.command("ZOOM", option="extents")
    assert s["active"] and s["command"] == "LINE" and s["error"] == ""
    doc.type("10,0", "")
    line = doc.only("line")
    assert line["start"][:2] == [0, 0] and line["end"][:2] == [10, 0]


def test_a_view_window_asked_from_a_button_returns_to_the_running_command(doc):
    doc.type("LINE", "0,0")
    s = doc.command("ZOOM", inputs=["window"])
    assert s["transparent"] and s["suspended"] == "LINE"
    s = doc.type("0,0", "50,50")
    assert s["command"] == "LINE" and not s["transparent"]
    assert doc.type("10,0", "")["active"] is False
    assert doc.only("line")["end"][:2] == [10, 0]


def test_a_drawing_command_from_a_button_replaces_the_running_one(doc):
    doc.type("CIRCLE", "5,5")
    s = doc.command("LINE", inputs=[])
    assert s["active"] and s["command"] == "LINE" and s["error"] == ""
    doc.type("0,0", "10,0", "")
    assert doc.kinds() == {"line": 1}


def test_a_setting_changed_within_a_command_goes_back_with_the_command_only_once(doc):
    doc.type("LINE", "0,0", "10,0")
    doc.command("ORTHO", state="on")
    assert doc.type("10,10", "")["active"] is False
    assert doc.kinds() == {"line": 2}
    doc.command("ORTHO", state="off")


def test_enter_at_the_first_point_of_a_line_goes_on_from_the_last_line(doc):
    doc.type("LINE", "0,0", "10,5", "")
    doc.type("CIRCLE", "50,50", "3")
    doc.type("LINE", "", "10,20", "")
    assert [e["start"][:2] + e["end"][:2] for e in doc.entities("line")] == [[0, 0, 10, 5], [10, 5, 10, 20]]


def test_enter_at_the_first_point_after_an_arc_draws_the_line_tangent_to_it(doc):
    doc.type("ARC", "0,0", "5,5", "10,0")
    doc.type("LINE", "", "4", "")
    line = doc.only("line")
    assert line["start"][:2] == pytest.approx([10, 0]) and line["end"][:2] == pytest.approx([10, -4])


def test_enter_at_the_first_point_in_an_empty_drawing_says_there_is_nothing_to_continue(doc):
    s = doc.type("LINE", "")
    assert not s["active"] and "No line or arc to continue." in s["output"]


def sheet(doc):
    doc.type("RECTANG", "0,0", "100,50")
    doc.type("LAYOUT", "S", "Layout1")
    doc.type("MVIEW", "20,20", "120,70")
    doc.type("MSPACE")


def port(doc) -> dict:
    return doc.only("viewport")


def test_zoom_with_xp_sets_the_scale_of_the_active_viewport(doc):
    sheet(doc)
    page = doc.snapshot()["view"]
    doc.type("ZOOM", "0.5XP")
    assert port(doc)["scale"] == pytest.approx(2.0) and port(doc)["view_center"][:2] == pytest.approx([50, 25])
    assert doc.snapshot()["view"] == page
    doc.type("ZOOM", "S", "0.02XP")
    assert port(doc)["scale"] == pytest.approx(50.0)
    doc.type("ZOOM", "P")
    assert port(doc)["scale"] == pytest.approx(2.0)


def test_zoom_window_and_pan_in_a_viewport_move_the_model_and_not_the_sheet(doc):
    sheet(doc)
    page = doc.snapshot()["view"]
    doc.type("ZOOM", "W")
    doc.type("40,30", "60,40")
    v = port(doc)
    assert v["view_center"][:2] == pytest.approx([50, 35]) and v["scale"] == pytest.approx(0.2)
    doc.type("PAN", "0,0", "10,0")
    assert port(doc)["view_center"][:2] == pytest.approx([40, 35])
    assert doc.snapshot()["view"] == page


def test_a_locked_viewport_keeps_its_scale_and_the_sheet_is_zoomed_instead(doc):
    sheet(doc)
    before = port(doc)
    doc.type("PSPACE")
    doc.type("MVIEW", "L", "ON", "ALL", "")
    doc.type("MSPACE")
    assert "locked" in doc.type("ZOOM", "0.5XP")["error"]
    doc.type("ZOOM", "W")
    doc.type("40,30", "60,40")
    after = port(doc)
    assert after["scale"] == before["scale"] and after["view_center"] == before["view_center"]
    assert doc.snapshot()["view"]["center"][:2] == pytest.approx([70, 55])


def test_zoom_with_xp_outside_a_viewport_says_what_to_do(doc):
    doc.type("RECTANG", "0,0", "10,10")
    before = doc.snapshot()["view"]
    assert "viewport" in doc.type("ZOOM", "0.5XP")["error"]
    assert doc.snapshot()["view"] == before


@pytest.mark.parametrize("short, name", [("LE", "LEADER"), ("QLEADER", "LEADER"), ("MO", "PROPERTIES"), ("-AR", "-ARRAY")])
def test_short_names_a_drafter_knows_start_their_command(doc, short, name):
    assert doc.type(short)["command"] == name
    doc.cancel()
