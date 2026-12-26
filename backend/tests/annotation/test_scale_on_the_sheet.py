import pytest

from tests.annotation.test_layouts import new_sheet, viewport


def attribute(doc, handle, tag):
    return next(a["value"] for a in next(e for e in doc.entities("insert") if e["handle"] == handle)["attributes"] if a["tag"] == tag)


def scale(doc, vp, text):
    state = doc.command("viewport.set", handle=vp, scaleText=text)
    assert not state["error"], state["error"]


def texts(doc):
    return sorted(e["text"] for e in doc.entities("text"))


def put(doc, text, at):
    state = doc.command("text", text=text, point=at, height=3)
    assert not state["error"], state["error"]


@pytest.fixture()
def sheet(mm):
    mm.type("LINE", "0,0", "100,0", "")
    new_sheet(mm, "Sheet")
    return mm


def title_of(doc):
    state = doc.command("titleblock", point=[290, 5])
    assert not state["error"], state["error"]
    return state["result"]["handle"]


def test_the_scale_in_the_title_block_follows_the_viewport_and_undo(sheet):
    vp = viewport(sheet, [[20, 60], [270, 190]], "1:2", [50, 0])
    block = title_of(sheet)
    assert attribute(sheet, block, "SCALE") == "1:2"
    scale(sheet, vp, "1:5")
    assert attribute(sheet, block, "SCALE") == "1:5"
    sheet.undo()
    assert attribute(sheet, block, "SCALE") == "1:2"


def test_a_title_block_placed_before_the_viewport_gets_its_scale(sheet):
    block = title_of(sheet)
    viewport(sheet, [[20, 60], [270, 190]], "1:10", [50, 0])
    assert attribute(sheet, block, "SCALE") == "1:10"


def test_a_small_detail_changes_its_own_label_only(sheet):
    viewport(sheet, [[10, 60], [200, 200]], "1:2", [50, 0])
    detail = viewport(sheet, [[210, 100], [280, 160]], "2:1", [50, 0])
    block = title_of(sheet)
    put(sheet, "SCALE 2:1", [215, 95])
    put(sheet, "Scale 1:2", [15, 55])
    put(sheet, "Slope 2:1 to the drain", [215, 90])
    scale(sheet, detail, "5:1")
    assert [t for t in texts(sheet) if ":" in t] == ["SCALE 5:1","Scale 1:2", "Slope 2:1 to the drain"]
    assert attribute(sheet, block, "SCALE") == "1:2"


def test_a_scale_field_in_a_text_shows_the_scale_of_its_sheet(sheet):
    vp = viewport(sheet, [[20, 60], [270, 190]], "1:2", [50, 0])
    put(sheet, "%{sheet:scale}", [20, 20])
    put(sheet, "1:10", [20, 10])
    ids = {e["text"]: e["handle"] for e in sheet.entities("text")}

    def wide(handle):
        box = next(i for i in sheet.get("/display", space="layout:Sheet")["items"] if i["h"] == handle)["geom"]["box"]
        return round(box[1][0] - box[0][0], 6)

    assert wide(ids["%{sheet:scale}"]) != wide(ids["1:10"])
    scale(sheet, vp, "1:10")
    assert wide(ids["%{sheet:scale}"]) == wide(ids["1:10"])


@pytest.mark.parametrize("was, now, text, want", [
    ("1:50", "1:100", "M 1:50", "M 1:100"),
    ("1:50", "1:100", "1 : 50", "1:100"),
    ("1:50", "1:100", "1:500", None),
    ("1:50", "1:100", "wall 1:50 thick", None),
])
def test_only_a_text_that_is_nothing_but_a_scale_is_rewritten(was, now, text, want):
    from app.doc.kinds import scalefollow

    assert scalefollow.renewed(text, [was], [now], True) == want
