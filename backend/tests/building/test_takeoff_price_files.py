import pytest

from tests.building.test_takeoff_bid import LIST, lists, plan, rows  # noqa: F401
from tests.support.engine import Refused


@pytest.fixture()
def load(engine, lists, tmp_path):  # noqa: F811
    def run(text, name="prices.csv", encoding="utf-8", **more):
        path = tmp_path / name
        path.write_text(text, encoding=encoding)
        got = engine.post(LIST + "/import", {"path": str(path), "dry": True, **more})
        return {r["name"]: r for r in got["rows"]}, {w["name"]: w for w in got["wrong"]}, got

    return run


def book(path, table):
    """A workbook with true numbers as numbers and the rest as text."""
    from app.review import takeoffbook as B

    B.write(str(path), [("Prices", [[(v, 0) for v in r] for r in table], [20] * len(table[0]))])
    return str(path)


def test_a_price_that_cannot_be_read_is_left_out_and_named(load):
    good, bad, got = load("Item,Unit,Price,Labour\nGood,m2,10,1\nBad line,m2,abc,0\nHalf,m2,12abc,\nDate,m2,12.03.2026,\nError,m2,#DIV/0!,\nMinus,m2,-5,\n")
    assert set(good) == {"Good"} and (got["read"], got["bad"]) == (1, 5)
    assert bad["Bad line"]["line"] == 3 and "Material price" in bad["Bad line"]["why"] and "abc" in bad["Bad line"]["why"]


@pytest.mark.parametrize("column", ["Material price", "Labour price", "Equipment price", "Subcontract price", "Waste %", "Pack", "Output per hour"])
def test_every_column_of_numbers_names_what_it_cannot_read(load, column):
    price = "" if column == "Material price" else "Material price,"
    good, bad, _got = load("Item,%s%s\nA,%sabc\nB,%s3\n" % (price, column, "5," if price else "", "5," if price else ""))
    assert set(good) == {"B"} and column in bad["A"]["why"] and "abc" in bad["A"]["why"]


@pytest.mark.parametrize("said,worth", [("1,234.50", 1234.5), ("$1,234.50", 1234.5), ("1'234.50", 1234.5), ("CHF 1\u2019234.50", 1234.5), ("1234.5 USD", 1234.5), ("1,234,567", 1234567), (".5", 0.5), ("1.5E+2", 150)])
def test_a_price_with_a_point(load, said, worth):
    good, _bad, _got = load('Item,Price\nA,"%s"\nB,2.75\n' % said)
    assert good["A"]["unit_cost"] == pytest.approx(worth)


@pytest.mark.parametrize("said,worth", [("1.234,50", 1234.5), ("1 234,50", 1234.5), ("1\u202f234,50 \u20ac", 1234.5), ("\u20ac 12,5", 12.5), ("1.234", 1234), ("1,234", 1.234), ("12,-", 12), ("1.234.567", 1234567)])
def test_a_price_with_a_comma(load, said, worth):
    good, _bad, _got = load("Item;Price\nA;%s\nB;2,75\n" % said)
    assert good["A"]["unit_cost"] == pytest.approx(worth)


def test_a_number_that_can_be_read_two_ways_is_said(load):
    good, _bad, got = load("Item,Price\nA,\"1,234\"\nB,1.234\nC,5\n")
    assert (good["A"]["unit_cost"], good["B"]["unit_cost"]) == (1234, 1.234)
    assert [u["name"] for u in got["unsure"]] == ["A", "B"] and "1234" in got["unsure"][0]["why"]


def test_empty_cells_are_nothing_and_a_line_without_price_or_name_is_named(load):
    good, bad, got = load("Item,Unit,Price,Labour,Waste\nOnly labour,m,,5,\nDash,m,-,5,\nNo price,m,,,\nConcrete,,,,\n,m,12,,\n\nLast,m,0,,\n")
    assert set(good) == {"Only labour", "Dash", "Last"} and good["Dash"]["labour"] == 5
    assert "no price" in bad["No price"]["why"] and "no name" in bad[""]["why"] and "Concrete" not in bad and got["bad"] == 2


def test_the_money_in_a_cell_counts_and_must_agree(load):
    good, bad, _got = load("Item,Price,Labour,Currency\nA,\u20ac 5,,\nB,\u00a3 5,\u20ac 1,\nC,\u20ac 5,,USD\nD,5,,\u20ac\nE,5,,\n", currency="USD")
    assert {n: r["currency"] for n, r in good.items()} == {"A": "EUR", "D": "EUR", "E": "USD"}
    assert set(bad) == {"B", "C"}


def test_a_unit_or_crew_that_is_not_known_is_named(load):
    good, bad, got = load("Item,Unit,Price,Labour,Crew\nA,???,5,,\nB,m,5,7,Night shift\n")
    assert "???" in bad["A"]["why"] and good["B"]["labour"] == 7 and "Night shift" in got["unsure"][0]["why"]


def test_a_title_with_commas_above_a_table_with_semicolons(load):
    good, _bad, got = load("Prices, spring, for all, of us\nItem;Unit;Price\n\"Pipe\n20 mm\";m;1,5\n")
    assert [r["unit_cost"] for r in good.values()] == [1.5] and not got["bad"]


def test_a_workbook_is_read_as_strictly(engine, lists, tmp_path):  # noqa: F811
    path = book(tmp_path / "p.xlsx", [["Item", "Unit", "Price", "Labour"], ["Number", "m", 1.234, 2], ["Text", "m", "1.234,50", "0,85"], ["Bad", "m", "abc", 0], ["Bad labour", "m", 5, "n/a"], ["Error", "m", "#N/A", ""], ["Empty", "m", "", ""]])
    got = engine.post(LIST + "/import", {"path": path, "dry": True})
    assert {r["name"]: r["unit_cost"] for r in got["rows"]} == {"Number": 1.234, "Text": 1234.5}
    assert [w["name"] for w in got["wrong"]] == ["Bad", "Bad labour", "Error", "Empty"] and got["bad"] == 4
    engine.post(LIST + "/import", {"path": path})
    assert {r["name"] for r in engine.get(LIST)["rows"]} == {"Number", "Text"}


def test_a_line_that_is_left_out_keeps_the_price_in_the_list(engine, lists, tmp_path):  # noqa: F811
    engine.put(LIST, {"name": "Tile", "values": {"unit": "m2", "unit_cost": 30, "labour": 9}})
    path = tmp_path / "p.csv"
    path.write_text("Item,Unit,Price,Labour\nTile,m2,oops,4\nNew,m2,3,\n", encoding="utf-8")
    assert engine.post(LIST + "/import", {"path": str(path)})["bad"] == 1
    assert next(r for r in engine.get(LIST)["rows"] if r["name"] == "Tile")["unit_cost"] == 30


def test_a_workbook_with_a_bad_crew_changes_nothing(engine, lists, tmp_path):  # noqa: F811
    from app.review import takeoffbook as B

    path = tmp_path / "kits.xlsx"
    B.write(str(path), [("Prices", [["Item", "Price", "Crew", "Output per hour"], ["Stud", 4, "Joiners", 10]], [20] * 4), ("Crews", [["Crew", "Role", "People", "Rate per hour"], ["Joiners", "Joiner", 1, "forty"]], [20] * 4)])
    with pytest.raises(Refused, match="Joiners.*forty"):
        engine.post(LIST + "/import", {"path": str(path)})
    assert not engine.get(LIST)["rows"]
    B.write(str(path), [("Prices", [["Item", "Price", "Crew", "Output per hour"], ["Stud", 4, "Joiners", 10]], [20] * 4), ("Crews", [["Crew", "Role", "People", "Rate per hour"], ["Joiners", "Joiner", 1, 40]], [20] * 4)])
    assert not engine.post(LIST + "/import", {"path": str(path), "dry": True})["unsure"]
    engine.post(LIST + "/import", {"path": str(path)})
    assert engine.get(LIST)["rows"][0]["labour"] == 4


def test_a_price_typed_by_hand_is_refused_and_not_taken_as_nothing(engine, doc, plan):  # noqa: F811
    engine.put(LIST, {"name": "Tile", "values": {"unit": "m2", "unit_cost": 30}})
    for values in ({"unit_cost": "abc"}, {"labour": "12x"}, {"waste": "lots"}):
        with pytest.raises(Refused, match="not a number"):
            engine.put(LIST, {"name": "Tile", "values": values})
    assert engine.get(LIST)["rows"][0]["unit_cost"] == 30
    it = plan(name="Floor", unit_cost=5)
    for values in ({"unit_cost": "abc"}, {"formulas": [{"name": "Glue", "expr": "a", "unit_cost": "abc"}]}):
        with pytest.raises(Refused, match="not a number"):
            doc.patch("/review/takeoff/items/%s" % it["id"], values)
    with pytest.raises(Refused, match="not a number"):
        doc.put("/review/takeoff/bid/lines", {"lines": [{"name": "Risk", "percent": "five"}]})
    assert rows(doc)[it["id"]]["unit_cost"] == 5


def test_a_quote_with_a_price_that_cannot_be_read_is_refused_by_line(doc, plan, tmp_path):  # noqa: F811
    plan(name="Ducts", trade="Air")
    plan(name="Fans", trade="Air")
    path = tmp_path / "north.csv"

    def add(text):
        path.write_text(text, encoding="utf-8")
        doc.post("/review/takeoff/quotes", {"values": {"bidder": "North", "trade": "Air", "path": str(path)}})
        return doc.get("/review/takeoff/quotes")["trades"][0]["quotes"][-1]

    with pytest.raises(Refused, match="Ducts.*1O50"):
        add("Item,Unit,Price\nDucts,m2,1O50\nFans,m2,3\n")
    q = add("Item;Unit;Price\nDucts;m2;1,50\nFans;m2;on request\n")
    assert q["missing"] == ["Fans"] and q["amount"] is None and q["level"] == 150
    with pytest.raises(Refused, match="Ducts.*twice"):
        add("Item,Unit,Price\nDucts,m2,1\nDucts,m2,2\n")
