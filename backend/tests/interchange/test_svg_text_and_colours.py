import math

import pytest

from tests.interchange.common import metric, ok

HEAD = '<?xml version="1.0"?>\n<!DOCTYPE svg PUBLIC "-//W3C//DTD SVG 1.1//EN" "http://www.w3.org/Graphics/SVG/1.1/DTD/svg11.dtd">\n<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="200mm" height="100mm" viewBox="0 0 200 100">%s</svg>'


@pytest.fixture()
def opened(docs, tmp_path):
    def make(body):
        path = tmp_path / "a.svg"
        path.write_text(HEAD % body, encoding="utf-8")
        return docs.open(path)

    return make


def test_text_comes_in_as_text_with_its_place_size_turn_and_colour(opened):
    doc = opened('<text x="20" y="30" font-size="10" fill="#ff0000">Valve <tspan font-weight="bold">A</tspan></text>'
                 '<g font-size="5" text-anchor="middle"><text transform="translate(100 50) rotate(-90)">Süd<tspan x="0" dy="1.2em">two</tspan></text></g>')
    a, b, c = doc.entities("text")
    assert (a["text"].split(), a["color"]) == (["Valve", "A"], "#FF0000")
    assert a["position"][:2] == pytest.approx([20, 70]) and a["height"] == pytest.approx(7.2) and a["rotation"] == pytest.approx(0)
    assert (b["text"], b["halign"], b["color"]) == ("Süd", 1, 7) and b["rotation"] == pytest.approx(math.pi / 2)
    assert b["align_point"][:2] == pytest.approx([100, 50]) and c["text"] == "two" and c["align_point"][:2] == pytest.approx([106, 50])


def test_lines_take_their_colour_and_width_from_attributes_style_texts_rules_and_groups(opened):
    doc = opened('<style>.cut{stroke:rgb(0,128,255);stroke-width:0.5} #b {stroke:#0a0}</style><g stroke="blue" stroke-width="0.35">'
                 '<line x1="0" y1="0" x2="10" y2="0"/><line class="cut" x1="0" y1="10" x2="10" y2="10"/><line id="b" x1="0" y1="20" x2="10" y2="20"/>'
                 '<line style="stroke:black" x1="0" y1="30" x2="10" y2="30"/></g>')
    assert [(e["color"], e["lineweight"]) for e in doc.entities("line")] == [("#0000FF", 35), ("#0080FF", 50), ("#00AA00", 35), (7, 35)]


def test_a_named_filling_becomes_a_solid_hatch_behind_the_outline(opened, engine):
    doc = opened('<path fill="#ffcc00" stroke="red" d="M10 10H50V40C40 50 20 50 10 40Z M20 20V30H30V20Z"/><circle cx="100" cy="50" r="10" fill="none" stroke="red"/>')
    rows = [e for e in doc.entities() if e["owner"] == "model"]
    (hatch,) = doc.entities("hatch")
    assert rows[0]["handle"] == hatch["handle"] and hatch["solid"] and hatch["color"] == "#FFCC00" and len(hatch["loops"]) == 2

    def area(v):
        return abs(sum(a["p"][0] * b["p"][1] - b["p"][0] * a["p"][1] for a, b in zip(v, v[1:] + v[:1]))) / 2

    whole, hole = sorted((area(l["vertices"]) for l in hatch["loops"]), reverse=True)
    assert hole == pytest.approx(100) and whole == pytest.approx(40 * 30 + 210, rel=2e-3)


def test_round_corners_of_a_rectangle_are_arcs(opened):
    doc = opened('<rect x="10" y="10" width="60" height="40" rx="8" fill="none" stroke="black"/>')
    (p,) = doc.entities("lwpolyline")
    assert p["closed"] and len(p["vertices"]) == 8
    assert sorted(round(abs(v["bulge"]), 6) for v in p["vertices"]) == [0] * 4 + [round(math.tan(math.pi / 8), 6)] * 4
    xs, ys = [v["p"][0] for v in p["vertices"]], [v["p"][1] for v in p["vertices"]]
    assert (min(xs), max(xs), min(ys), max(ys)) == pytest.approx((10, 70, 50, 90))


def test_symbols_are_drawn_at_every_place_that_uses_them(opened):
    doc = opened('<defs><g id="s"><circle cx="0" cy="0" r="2" stroke="red" fill="none"/></g><symbol id="q" viewBox="0 0 10 10"><line x1="0" y1="0" x2="10" y2="10" stroke="red"/></symbol></defs>'
                 '<use href="#s" x="20" y="30"/><use xlink:href="#s" transform="translate(50 60) scale(2)"/><use href="#q" x="100" y="0" width="20" height="20"/><use href="#gone"/>')
    assert [(e["center"][0], e["center"][1], e["radius"]) for e in doc.entities("circle")] == [pytest.approx((20, 70, 2)), pytest.approx((50, 40, 4))]
    (line,) = doc.entities("line")
    assert line["start"][:2] == pytest.approx([100, 100]) and line["end"][:2] == pytest.approx([120, 80])


def test_a_symbol_that_uses_itself_ends(opened):
    doc = opened('<g id="a"><line x1="0" y1="0" x2="5" y2="0"/><use href="#a" x="1"/></g>')
    assert len(doc.entities("line")) == 2


def test_entities_in_the_document_type_are_still_refused(docs, tmp_path):
    from app.interchange.errors import InterchangeError
    from app.interchange.svg_import import read_svg_bytes

    with pytest.raises(InterchangeError):
        read_svg_bytes(b'<!DOCTYPE svg [<!ENTITY a "b">]><svg xmlns="http://www.w3.org/2000/svg">&a;</svg>')
