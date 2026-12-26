import csv
import math
import re
import zipfile
from xml.etree import ElementTree

import pytest
from pypdf import PdfReader

from tests.building.test_review_takeoff import box, sheet
from tests.building.test_takeoff_files import Book, Live
from tests.support.engine import Refused

LIST = "/api/review/takeoff/prices"


class Sheets(Book):
    """Works out every formula FormCAD writes: rounding, conditions, sums, and cells of another sheet."""

    def work(self, name, f):
        def picked(m):
            return repr(Book.work(self, name, m.group()))

        f = re.sub(r"SUMPRODUCT\(EXACT\(Takeoff!\w+\$\d+:\w+\$\d+,\w+\)\*Takeoff!\w+\$\d+:\w+\$\d+\)", picked, f)
        f = re.sub(r"\bSUM\(([A-Z]+\d+):([A-Z]+\d+)\)", lambda m: repr(sum(v for v in self.span(name, *m.groups()) if isinstance(v, float))), f)
        f = re.sub(r"\b(\w+)!([A-Z]+\d+)\b", lambda m: "(%r)" % self.get(m[1], m[2]), f)
        f = re.sub(r"\b[A-Z]{1,2}\d+\b", lambda m: "(%r)" % self.get(name, m.group()), f)
        f = re.sub(r"(?<![<>=!])=(?!=)", "==", f.replace("<>", "!=").replace("^", "**"))
        f = f.replace("IF(", "pick(").replace("AND(", "both(").replace("OR(", "either(")
        near = lambda v, n=0: math.copysign(math.floor(abs(v) * 10 ** n + 0.5 + 1e-7), v) / 10 ** n
        names = {"ROUND": near, "ROUNDUP": lambda v, n: math.ceil(v), "INT": math.floor, "SQRT": math.sqrt, "MAX": max, "MIN": min, "pick": lambda t, a, b: a if t else b, "both": lambda *a: all(a), "either": lambda *a: any(a)}
        f = re.sub(r"/(\(0\.0\))", r"/(1.0)", f)
        return float(eval(f, names))

    def row(self, name, key, col="A"):
        return next(int(re.sub(r"\D", "", r)) for (n, r), v in self.cells.items() if n == name and v == key and re.sub(r"\d", "", r) == col)

    def right(self):
        for (name, ref), v in self.cells.items():
            if isinstance(v, Live):
                assert self.work(name, str(v)) == pytest.approx(self.shown[name, ref], abs=1e-6), (name, ref, v)


@pytest.fixture()
def lists(data_dir):
    names = [data_dir / n for n in ("prices.json", "takeoff-crews.json", "takeoff-recipes.json", "takeoff-letter.json")]
    kept = {p: p.read_bytes() for p in names if p.exists()}
    for p in names:
        p.unlink(missing_ok=True)
    yield
    for p in names:
        p.unlink(missing_ok=True)
        if p in kept:
            p.write_bytes(kept[p])


@pytest.fixture()
def plan(doc, lists, tmp_path):
    sid = doc.post("/review/sets", {"path": sheet(tmp_path / "ground.pdf", box(60, 60, 340, 220))})["result"]["id"]
    doc.post("/review/takeoff/scale", {"set": sid, "pages": [1], "scale": 100})

    def item(kind="area", pts=((60, 60), (160, 60), (160, 160), (60, 160)), **more):
        return doc.post("/review/takeoff/items", {"set": sid, "page": 1, "kind": kind, "pts": [list(p) for p in pts], **more})["result"]

    item.set = sid
    return item


def rows(doc):
    return {r["id"]: r for r in doc.get("/review")["takeoff"]["items"]}


def test_a_price_of_the_list_fits_the_unit_and_the_money_of_the_job(engine, doc, plan):
    engine.put(LIST, {"name": "Floor", "values": {"unit": "SF", "unit_cost": "2.50", "labour": "1,25", "currency": "USD", "pack": 100}})
    engine.put(LIST, {"name": "Kerb", "values": {"unit": "m", "unit_cost": 30, "currency": "EUR"}})
    a = plan(name="Floor")
    assert rows(doc)[a["id"]]["unit_cost"] == pytest.approx(2.5 / 0.3048 ** 2)
    assert rows(doc)[a["id"]]["pack"] == pytest.approx(100 * 0.3048 ** 2)
    wrong = plan(kind="length", pts=((60, 60), (160, 60)), name="Floor")
    assert wrong["unit_cost"] == 0 and "does not fit" in wrong["price_note"]
    foreign = plan(kind="length", pts=((60, 60), (160, 60)), name="Kerb")
    assert foreign["unit_cost"] == 0 and "exchange rate" in foreign["price_note"]
    doc.put("/review/takeoff/exchange", {"rates": {"EUR": 1.10}})
    assert plan(kind="length", pts=((60, 60), (160, 60)), name="Kerb")["unit_cost"] == pytest.approx(33)


def test_a_price_a_person_put_in_the_list_is_not_changed_by_a_job(engine, doc, plan):
    engine.put(LIST, {"name": "Brick", "values": {"unit": "m2", "unit_cost": 80}})
    it = plan(name="Brick")
    doc.patch("/review/takeoff/items/%s" % it["id"], {"unit_cost": 95})
    plan(name="Plaster", unit_cost=12)
    got = {r["name"]: r for r in engine.get(LIST)["rows"]}
    assert got["Brick"]["unit_cost"] == 80 and got["Plaster"]["unit_cost"] == 12
    dry = doc.post("/review/takeoff/prices", {"dry": True})["result"]
    assert (dry["before"], dry["after"]) == (95 * 100 + 12 * 100, 80 * 100 + 12 * 100)
    assert rows(doc)[it["id"]]["unit_cost"] == 95
    doc.post("/review/takeoff/prices", {})
    assert rows(doc)[it["id"]]["unit_cost"] == 80


def test_a_price_list_from_a_european_table_and_there_and_back_as_a_workbook(engine, lists, tmp_path):
    src = tmp_path / "prices.csv"
    src.write_text("Price list of the year;;;\nItem;Unit;Price;Labour\nTimber C24;m³;1.234,50;12,5\nBolt M16;pcs;0,85;\nNo price;m;;\nOdd;furlong;3;\n", encoding="cp1252")
    look = engine.post(LIST + "/import", {"path": str(src), "currency": "EUR", "dry": True})
    assert (look["read"], look["new"], look["bad"]) == (2, 2, 2)
    assert "furlong" in look["wrong"][1]["why"] and not engine.get(LIST)["rows"]
    engine.post(LIST + "/import", {"path": str(src), "currency": "EUR"})
    engine.put("/api/review/takeoff/crews", {"values": {"name": "Two carpenters", "members": [{"role": "Carpenter", "count": 2, "rate": 40}]}})
    engine.put(LIST, {"name": "Stud", "values": {"unit": "m", "unit_cost": 4, "crew": "Two carpenters", "output": 20}})
    engine.put("/api/review/takeoff/recipes", {"name": "Partition", "kind": "length", "formulas": [{"name": "Stud", "expr": "ceil(q/0.6)*d", "unit": "m", "unit_cost": 4, "crew": "Two carpenters", "output": 20}]})
    out = tmp_path / "all.xlsx"
    assert engine.post(LIST + "/export", {"path": str(out)})["prices"] == 3
    was = {r["name"]: r for r in engine.get(LIST)["rows"]}
    assert was["Timber C24"]["unit_cost"] == 1234.5 and was["Timber C24"]["currency"] == "EUR" and was["Bolt M16"]["unit"] == "each"
    assert was["Stud"]["labour"] == pytest.approx(2 * 40 / 20)
    engine.post(LIST + "/remove", {"names": list(was)})
    engine.delete("/api/review/takeoff/recipes/Partition")
    back = engine.post(LIST + "/import", {"path": str(out)})
    assert (back["read"], back["assemblies"], back["crews"]) == (3, 1, 1)
    now = {r["name"]: r for r in engine.get(LIST)["rows"]}
    keys = ("unit", "unit_cost", "labour", "crew", "output", "currency")
    assert {n: [r[k] for k in keys] for n, r in now.items()} == {n: [r[k] for k in keys] for n, r in was.items()}
    kit = next(r for r in engine.get("/api/review/takeoff/recipes")["recipes"] if r["name"] == "Partition")
    assert kit["formulas"][0]["labour"] == pytest.approx(4) and kit["formulas"][0]["expr"] == "ceil(q/0.6)*d"


def test_labour_comes_from_a_crew_and_what_it_does_in_an_hour(engine, doc, plan):
    engine.put("/api/review/takeoff/crews", {"values": {"name": "Masons", "members": [{"role": "Mason", "count": 2, "rate": 45}, {"role": "Helper", "count": 1, "rate": 30}]}})
    it = plan(name="Wall", unit_cost=50, crew="Masons", output=5, waste=10)
    row = rows(doc)[it["id"]]
    assert row["labour"] == pytest.approx((2 * 45 + 30) / 5)
    assert (row["crew_hours"], row["hours"]) == (pytest.approx(110 / 5), pytest.approx(110 / 5 * 3))
    doc.put("/review/takeoff/units", {"units": "imperial"})
    feet = rows(doc)[it["id"]]
    assert feet["line_total"] == pytest.approx(row["line_total"], abs=0.02) and feet["hours"] == pytest.approx(66, abs=1e-3)
    doc.put("/review/takeoff/units", {"units": "metric"})
    doc.put("/review/takeoff/crews", {"values": {"name": "Masons", "members": [{"role": "Mason", "count": 2, "rate": 50}, {"role": "Helper", "count": 1, "rate": 30}]}})
    assert rows(doc)[it["id"]]["labour_cost"] == pytest.approx(110 / 5 * 130)
    said = doc.get("/review/takeoff/summary")["labour_hours"]
    assert {r["name"]: r["hours"] for r in said["roles"]} == {"Mason": 44, "Helper": 22} and said["hours"] == 66
    doc.patch("/review/takeoff/items/%s" % it["id"], {"labour": 7})
    assert not rows(doc)[it["id"]]["crew"] and rows(doc)[it["id"]]["labour_cost"] == 770
    with pytest.raises(Refused, match="no crew called"):
        doc.patch("/review/takeoff/items/%s" % it["id"], {"crew": "Nobody", "output": 1})


def test_markups_and_taxes_each_on_their_own_base(doc, plan):
    plan(name="A", unit_cost=10, labour=5, plant=2, sub=3)
    got = doc.put("/review/takeoff/bid/lines", {"lines": [{"id": "overhead", "percent": 10}, {"name": "Payroll burden", "on": "labour", "percent": 20}, {"id": "profit", "percent": 5, "on": "subtotal"},
                                                        {"name": "Bond", "fixed": 150, "on": "direct"}, {"name": "Sales tax on material", "on": "material", "percent": 8, "tax": True}, {"id": "tax", "percent": 0, "on": "subtotal"}]})["result"]["bid"]
    direct, burden = 2000.0, 100.0
    profit = (direct + 200 + burden) * 0.05
    assert got["kinds"] == {"material": 1000, "labour": 500, "equipment": 200, "subcontract": 300}
    assert got["subtotal"] == pytest.approx(direct + 200 + burden + profit + 150)
    assert got["taxes"] == 80 and got["total"] == pytest.approx(got["subtotal"] + 80)
    old = doc.put("/review/takeoff/bid", {"overhead": 0})["result"]
    assert old["total"] == pytest.approx(2000 + 100 + 105 + 150 + 80)


def test_an_alternate_stays_out_until_it_is_taken(doc, plan):
    plan(name="Oak floor", unit_cost=80, omitted_by="Tiles")
    plan(name="Tiled floor", unit_cost=60, alternate="tiles ")
    doc.put("/review/takeoff/bid", {"overhead": 10, "profit": 0, "tax": 0})
    out = doc.get("/review/takeoff/bid")
    alt = out["alternates"][0]
    assert out["direct"] == 8000 == doc.get("/review")["takeoff"]["total"]
    assert (alt["name"], alt["direct"], alt["price"]) == ("Tiles", -2000, -2200)
    doc.patch("/review/takeoff/alternates/Tiles", {"values": {"accepted": True}})
    taken = doc.get("/review/takeoff/bid")
    assert taken["direct"] == 6000 and taken["alternates"][0]["price"] == -2200
    assert out["total"] + alt["total"] == taken["total"]
    doc.type("U")
    assert doc.get("/review/takeoff/bid")["direct"] == 8000


def test_quotes_are_compared_on_one_footing_and_one_takes_the_place_of_the_own_cost(doc, plan, tmp_path):
    plan(name="Ducts", trade="Air", unit_cost=20)
    plan(kind="count", pts=((70, 70), (80, 80)), name="Grilles", trade="air", unit_cost=100)
    plan(name="Paint", trade="Finishes", unit_cost=5)
    form = tmp_path / "ask.xlsx"
    assert doc.post("/review/takeoff/quotes/ask", {"trade": "Air", "path": str(form)})["items"] == 2
    filled = tmp_path / "bidder.csv"
    filled.write_text("Item,Unit,Quantity,Price,Amount\nDucts,m2,100,18,\n", encoding="utf-8")
    a = doc.post("/review/takeoff/quotes", {"values": {"bidder": "North", "trade": "Air", "amount": 2050, "adjust": [{"name": "Testing left out", "amount": 300}]}})["result"]["id"]
    b = doc.post("/review/takeoff/quotes", {"values": {"bidder": "South", "trade": "Air", "path": str(filled)}})["result"]["id"]
    c = doc.post("/review/takeoff/quotes", {"values": {"bidder": "West", "trade": "Air", "amount": 2000, "currency": "EUR"}})["result"]["id"]
    t = doc.get("/review/takeoff/quotes")["trades"][0]
    by = {q["id"]: q for q in t["quotes"]}
    assert t["own"] == 2200 and by[a]["level"] == 2350 and by[b]["level"] == 1800
    assert by[b]["missing"] == ["Grilles"] and by[b]["lowest"] and by[c]["level"] is None and "EUR" in by[c]["note"]
    with pytest.raises(Refused, match="exchange rate"):
        doc.patch("/review/takeoff/quotes/%s" % c, {"values": {"chosen": True}})
    doc.patch("/review/takeoff/quotes/%s" % a, {"values": {"chosen": True}})
    bid = doc.get("/review/takeoff/bid")
    assert bid["direct"] == 500 + 2350 and bid["kinds"]["subcontract"] == 2350
    doc.patch("/review/takeoff/quotes/%s" % a, {"values": {"remove": True}})
    assert doc.get("/review/takeoff/bid")["direct"] == 2700


def test_another_currency_with_a_rate_changes_every_price(doc, plan):
    it = plan(name="A", unit_cost=10, labour=5, formulas=[{"name": "Glue", "expr": "a*0.3", "unit": "kg", "unit_cost": 2}])
    was = rows(doc)[it["id"]]["line_total"]
    doc.put("/review/takeoff/units", {"units": "metric", "currency": "EUR", "rate": "0.9"})
    assert rows(doc)[it["id"]]["line_total"] == pytest.approx(was * 0.9) and doc.get("/review")["takeoff"]["exchange"] == {"USD": 0.9}
    doc.put("/review/takeoff/units", {"units": "metric", "currency": "GBP"})
    assert rows(doc)[it["id"]]["line_total"] == pytest.approx(was * 0.9)


@pytest.fixture()
def job(engine, doc, plan):
    engine.put("/api/review/takeoff/crews", {"values": {"name": "Masons", "members": [{"role": "Mason", "count": 2, "rate": 45}, {"role": "Helper", "count": 1, "rate": 30}]}})
    plan(name="Slab", trade="Concrete", depth=200, waste=5, unit_cost=120, plant=9, crew="Masons", output=2, times=3,
         formulas=[{"name": "Mesh", "expr": "ceil(a*1.1/11.52)", "unit": "each", "unit_cost": 35}, {"name": "Edge", "expr": "(p+h)*d if d > 0.1 else 0", "unit": "m2", "unit_cost": 7, "crew": "Masons", "output": 8}])
    plan(kind="length", pts=((60, 60), (78, 60)), name="Wall", trade="Walls", unit="ft", depth=2400, unit_cost=1, formulas=[{"name": "Studs", "expr": "ceil(l/0.6)+1", "unit": "each", "unit_cost": 6.25, "pack": 10}])
    plan(name="Paint", trade="Finishes", unit_cost=4, formulas=[{"name": "Studs", "expr": "max(q, 2)*0.13", "unit": "each", "unit_cost": 6.25, "pack": 10}])
    plan(name="Carpet", trade="Finishes", unit_cost=30, alternate="Carpet")
    q = doc.post("/review/takeoff/quotes", {"values": {"bidder": "North", "trade": "Walls", "amount": 900, "adjust": [{"name": "Skips", "amount": 50}]}})["result"]["id"]
    doc.patch("/review/takeoff/quotes/%s" % q, {"values": {"chosen": True}})
    doc.put("/review/takeoff/exchange", {"rates": {"EUR": 1.25}})
    doc.put("/review/takeoff/bid/lines", {"lines": [{"id": "overhead", "percent": 10}, {"name": "Burden", "on": "labour", "percent": 20}, {"name": "Bond", "fixed": 150}, {"id": "profit", "percent": 5, "on": "subtotal"}, {"id": "tax", "percent": 7, "on": "subtotal"}]})
    return q


def test_every_figure_of_the_workbook_follows_what_was_measured(doc, job, tmp_path):
    path = tmp_path / "job.xlsx"
    doc.post("/review/takeoff/book/export", {"path": str(path)})
    b = Sheets(path)
    assert b.names == ["Takeoff", "By trade", "Order list", "Labour hours", "Bid", "Quotes", "Alternates", "Not in the bid"]
    b.right()
    bid = doc.get("/review/takeoff/bid")
    assert b.get("Bid", "D%d" % (b.row("Bid", "In EUR, one is worth") - 1)) == pytest.approx(bid["total"], abs=1e-6)
    slab, mesh = b.row("Takeoff", "Slab", "B"), b.row("Takeoff", "Slab: Mesh", "B")
    assert b.get("Takeoff", "I%d" % mesh) == math.ceil(100 * 1.1 / 11.52)
    order = b.row("Order list", "Mesh")
    assert b.get("Order list", "C%d" % order) == 30
    b.cells["Takeoff", "AF%d" % slab] = 200.0
    b.cells["Takeoff", "I%d" % slab] = 40.0
    assert b.get("Takeoff", "I%d" % mesh) == math.ceil(200 * 1.1 / 11.52)
    assert b.get("Order list", "C%d" % order) == 3 * math.ceil(200 * 1.1 / 11.52)
    hours = b.row("Labour hours", "Mason", "B")
    assert b.get("Labour hours", "E%d" % hours) > 2 * 40 * 3 * 1.05 / 2


def test_the_workbook_keeps_its_columns_and_the_csv_has_the_new_costs(doc, job, tmp_path):
    path = tmp_path / "job.csv"
    total = doc.post("/review/takeoff/book/export", {"path": str(path)})["total"]
    got = list(csv.DictReader(path.read_text(encoding="utf-8-sig").splitlines()))
    kinds = ("Material", "Labour", "Equipment", "Subcontract")
    for r in got:
        assert sum(float(r[k] or 0) for k in kinds) == pytest.approx(float(r["Total"] or 0), abs=0.005), r["Item"]
    assert float(got[-1]["Total"]) == pytest.approx(total) == pytest.approx(sum(float(r["Total"]) for r in got[:-1]))


def test_a_wall_of_three_spacings_has_four_studs(doc, plan):
    it = plan(kind="length", pts=((60, 60), (78, 60)), name="Partition", formulas=[{"name": "Studs", "expr": "ceil(q/0.6)+1", "unit": "each"}])
    assert rows(doc)[it["id"]]["materials"][0]["quantity"] == 4


def words(path):
    if str(path).endswith(".pdf"):
        return "\n".join(p.extract_text() for p in PdfReader(str(path)).pages)
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    with zipfile.ZipFile(path) as z:
        return "\n".join("".join(t.text or "" for t in p.iter(w + "t")) for p in ElementTree.fromstring(z.read("word/document.xml")).iter(w + "p"))


@pytest.mark.parametrize("ext", ["pdf", "docx"])
def test_the_letter_says_the_price_without_the_overhead(doc, job, tmp_path, ext):
    doc.put("/review/takeoff/letter", {"values": {"from_company": "Bau GmbH & Söhne", "to_name": "Ms Ito", "project": "Harbour House", "number": "17", "date": "2027-01-20", "valid_days": "45", "exclusions": "- Permits\n- Night work <late>", "breakdown": "trade"}})
    path = tmp_path / ("bid." + ext)
    doc.post("/review/takeoff/letter/export", {"path": str(path), "kind": "proposal"})
    doc.post("/review/takeoff/letter/export", {"path": str(path), "kind": "proposal"})
    text = words(path)
    bid = doc.get("/review/takeoff/bid")
    for s in ("Harbour House", "Ms Ito", "Bau GmbH & Söhne", "Permits", "Night work <late>", "6 March 2027", "{:,.2f}".format(bid["subtotal"]), "{:,.2f}".format(bid["total"]), "Carpet"):
        assert s in text, s
    for s in ("Overhead", "Burden", "Profit", "Bond"):
        assert s not in text, s
    said = text.split("Price before tax")[0]
    shares = {n: re.search(n + r"\s+([\d,]+\.\d\d)", said) for n in ("Concrete", "Finishes", "Walls")}
    assert sum(round(float(m[1].replace(",", "")) * 100) for m in shares.values()) == round(bid["subtotal"] * 100)


def test_what_the_program_made_waits_to_be_looked_at(doc, plan, tmp_path):
    hand = plan(name="By hand")
    doc.post("/review/takeoff/items", {"set": plan.set, "page": 1, "kind": "count", "pts": [[70, 70]], "name": "Lamp", "symbol": {"page": 1, "box": [65, 65, 75, 75]}})
    t = doc.get("/review")["takeoff"]
    lamp = next(r for r in t["items"] if r["name"] == "Lamp")
    assert t["unseen"] == 1 and lamp["unseen"] and not rows(doc)[hand["id"]]["unseen"]
    doc.patch("/review/takeoff/items", {"ids": [lamp["id"]], "values": {"seen": True}})
    assert doc.get("/review")["takeoff"]["unseen"] == 0
