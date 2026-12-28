"""Prices in other currencies: an unclear sign is asked about, and everything is turned at a rate that is written down."""
import pytest

from tests.building.test_takeoff_bid import LIST, lists, plan, rows  # noqa: F401
from tests.support.engine import Refused

FEED = """<gesmes:Envelope><gesmes:subject>Reference rates</gesmes:subject><Cube><Cube time='2026-12-24'>
<Cube currency='USD' rate='1.0695'/><Cube currency='JPY' rate='173.21'/></Cube></Cube></gesmes:Envelope>"""


@pytest.fixture()
def bring(engine, lists, tmp_path):  # noqa: F811
    path = tmp_path / "prices.csv"

    def run(text, **more):
        path.write_text(text, encoding="utf-8")
        return engine.post(LIST + "/import", {"path": str(path), "currency": "EUR", **more})

    return run


@pytest.mark.parametrize("said,sign,could", [("$12", "$", "USD"), ("¥1200", "¥", "JPY"), ("kr 85", "kr", "SEK"), ("Rs 40", "Rs", "INR")])
def test_a_sign_of_several_countries_is_never_taken_as_the_money_of_the_job(bring, said, sign, could):
    look = bring("Item,Price\nA,%s\n" % said, dry=True)
    assert [(x["sign"], x["lines"]) for x in look["asked"]] == [(sign, 1)] and could in look["asked"][0]["could"]
    with pytest.raises(Refused, match="can mean"):
        bring("Item,Price\nA,%s\n" % said)
    done = bring("Item,Price\nA,%s\n" % said, signs={sign: could}, to="EUR", rates={could: 0.5})
    assert done["read"] == 1


def test_signs_that_say_it_and_the_sign_of_the_job_are_not_asked(bring):
    look = bring("Item,Price\nA,R$ 20\nB,Fr. 9\nC,US$ 5\nD,4\n", dry=True)
    assert look["asked"] == [] and look["plain"] == 1
    assert {x["currency"] for x in look["money"]} == {"BRL", "CHF", "USD", "EUR"}
    assert bring("Item,Price\nA,$12\n", currency="CAD", dry=True)["asked"] == []


def test_the_currency_of_a_row_goes_before_what_was_said_for_its_sign(bring, engine):
    assert bring("Item,Price,Currency\nPipe,kr 12,NOK\nBolt,kr 15,\nRod,$ 4,AUD\nNut,$ 3,\n", signs={"kr": "DKK", "$": "CAD"})["read"] == 4
    assert {r["name"]: r["currency"] for r in engine.get(LIST)["rows"]} == {"Pipe": "NOK", "Bolt": "DKK", "Rod": "AUD", "Nut": "CAD"}


def test_a_dollar_with_letters_before_it_is_known_or_has_choices(bring):
    look = bring("Item,Price\nA,AU$ 20\nB,CA$ 9\nC,QQ$ 5\n", dry=True)
    assert {x["currency"] for x in look["money"]} == {"AUD", "CAD"}
    assert [(x["sign"], "USD" in x["could"]) for x in look["asked"]] == [("QQ$", True)]


def test_everything_is_turned_and_the_file_s_own_price_is_written_down(bring, engine):
    bring("Item,Unit,Price,Labour\nTile,m2,$12,3\nMortar,kg,2,\n", signs={"$": "USD"}, to="EUR", rates={"USD": 0.92}, source="European Central Bank, 2026-12-24")
    got = {r["name"]: r for r in engine.get(LIST)["rows"]}
    assert (got["Tile"]["unit_cost"], got["Tile"]["labour"], got["Tile"]["currency"]) == (pytest.approx(11.04), pytest.approx(2.76), "EUR")
    assert "Material price 12, Labour price 3 USD" in got["Tile"]["origin"] and "2026-12-24" in got["Tile"]["origin"]
    assert got["Mortar"]["unit_cost"] == 2 and got["Mortar"]["origin"] == ""
    assert engine.put(LIST, {"was": "Tile", "name": "Tile", "values": {"trade": "Floors"}})["row"]["origin"]
    assert engine.put(LIST, {"was": "Tile", "name": "Tile", "values": {"unit_cost": 15}})["row"]["origin"] == ""


def test_a_currency_without_a_rate_stops_the_import(bring):
    with pytest.raises(Refused, match="what one USD is worth in EUR"):
        bring("Item,Price\nA,US$ 12\n", to="EUR")


def test_another_currency_without_a_rate_says_that_the_prices_keep_their_numbers(doc, plan):  # noqa: F811
    plan(name="Tile", unit_cost=20)
    put = lambda **k: doc.command("takeoffjob", what="currency", values=k)["result"]  # noqa: E731
    assert "the prices of 1 item keep their numbers and now count as EUR" in put(currency="EUR")["note"]
    assert "note" not in put(currency="USD", rate=2) and "note" not in put(currency="USD")


def test_rates_come_from_the_web_only_when_a_person_agreed(engine, monkeypatch):
    from app.core import guard
    from app.review import money

    asked = []
    monkeypatch.setattr(money, "_get", lambda url: asked.append(url) or FEED)
    with pytest.raises(Refused, match="only when you agree"):
        engine.post("/api/review/takeoff/rates/online", {})
    assert not asked
    got = engine.post("/api/review/takeoff/rates/online", {"agree": True})
    assert asked == [money.ADDRESS] and got["date"] == "2026-12-24" and got["rates"] == {"EUR": 1.0, "USD": 1.0695, "JPY": 173.21}
    assert engine.get("/api/review/takeoff/rates") == got
    mark = guard.CALLER.set("agent")
    try:
        with pytest.raises(money.S.ReviewError, match="Only a person"):
            money.online(True)
    finally:
        guard.CALLER.reset(mark)


def test_a_quote_in_an_unclear_currency_names_the_choice(doc, tmp_path):
    path = tmp_path / "quote.csv"
    path.write_text("Item,Price\nTile,¥1200\n", encoding="utf-8")
    with pytest.raises(Refused, match="JPY or CNY"):
        doc.post("/review/takeoff/quotes", {"values": {"bidder": "A", "trade": "Floors", "path": str(path)}})
    assert doc.post("/review/takeoff/quotes", {"values": {"bidder": "A", "trade": "Floors", "path": str(path), "currency": "JPY"}})["result"]
