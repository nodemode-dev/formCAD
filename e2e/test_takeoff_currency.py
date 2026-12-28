import json

import pytest

from helpers import until
from test_takeoff_bid import choose, desk, dialog, takeoff  # noqa: F401
from test_takeoff_daily import shot

BANK = {"date": "2026-01-05", "rates": {"EUR": 1.0, "USD": 1.25, "GBP": 0.8}, "source": "European Central Bank"}


def shown(page, words):
    box = page.locator(".cv-scrim:not([hidden]) .cv-dialog", has_text=words).last
    box.wait_for(timeout=8000)
    return box


@pytest.fixture()
def bank(page):
    """Stands in for the web and counts how often the window asks for it."""
    asked = []

    def answer(route):
        asked.append(json.loads(route.request.post_data or "{}"))
        route.fulfill(status=200, content_type="application/json", body=json.dumps(BANK))
    page.route("**/api/review/takeoff/rates/online", answer)
    return asked


def price_list(desk, page, path):  # noqa: F811
    if not page.locator(".cv-scrim:not([hidden]) .cv-dialog", has_text="Price List").count():
        desk.open("Prices and crews").get_by_role("button", name="Price list...").click()
    box = dialog(page, "Price List")
    box.get_by_role("button", name="Import...").click()
    choose(page, "Import Prices", path)
    return box


def rows(desk):  # noqa: F811
    return {r["name"]: r for r in desk.api.get("/api/review/takeoff/prices")["rows"]}


def test_foreign_prices_ask_for_the_currency_and_are_converted_with_a_typed_rate(desk, page, tmp_path, bank):  # noqa: F811
    path = tmp_path / "foreign.csv"
    path.write_text("Item;Unit;Price\nTiles e2e;m2;€ 10,00\nGlue e2e;pcs;$ 4,00\n", encoding="utf-8")
    price_list(desk, page, path)
    ask = shown(page, "Change every price into")
    assert ask.locator("input").first.input_value() == "USD"
    sign = ask.locator("select")
    go = ask.get_by_role("button", name="Go on")
    if sign.count():
        assert go.is_disabled()
        sign.first.select_option("USD")
    rate = ask.locator(".tk-money-row", has_text="1 EUR").locator("input")
    assert go.is_disabled()
    rate.fill("1,20")
    go.click()
    done = shown(page, "2 prices read")
    assert "Tiles e2e" in done.inner_text() and "12.00 USD" in done.inner_text()
    done.get_by_role("button", name="Import", exact=True).click()
    got = until(lambda: (lambda r: r if "Tiles e2e" in r else None)(rows(desk)), what="the prices")
    assert (got["Tiles e2e"]["unit_cost"], got["Tiles e2e"]["currency"]) == (12.0, "USD") and "EUR" in got["Tiles e2e"]["origin"]
    assert (got["Glue e2e"]["unit_cost"], got["Glue e2e"]["currency"]) == (4.0, "USD")
    assert bank == []


def test_rates_come_from_the_web_only_after_the_warning_is_agreed_to(desk, page, tmp_path, bank):  # noqa: F811
    path = tmp_path / "pounds.csv"
    path.write_text("Item;Unit;Price\nBrick e2e;pcs;£ 2.00\n", encoding="utf-8")
    price_list(desk, page, path)
    ask = shown(page, "Change every price into")
    for s in ask.locator("select").all():
        s.select_option("GBP")
    ask.get_by_role("button", name="Get the rates of the day...").click()
    warn = shown(page, "FormCAD goes online for this")
    words = warn.inner_text()
    assert "from the web" in words and "www.ecb.europa.eu" in words and "sees your internet address" in words
    shot(page, "online-warning")
    warn.get_by_role("button", name="Cancel").click()
    page.wait_for_timeout(300)
    assert bank == []
    rate = ask.locator(".tk-money-row", has_text="1 GBP").locator("input")
    assert rate.input_value() == ""

    ask.get_by_role("button", name="Get the rates of the day...").click()
    shown(page, "FormCAD goes online for this").get_by_role("button", name="Get the rates", exact=True).click()
    until(lambda: rate.input_value() == "1.5625", what="the rate of the day")
    assert bank == [{"agree": True}]
    shot(page, "rates")
    assert "2026-01-05" in ask.inner_text() and "European Central Bank" in ask.inner_text() and "for information only" in ask.inner_text()
    ask.get_by_role("button", name="Cancel").click()
    page.wait_for_timeout(200)
    assert "Brick e2e" not in rows(desk)


def test_the_currency_of_a_job_with_prices_changes_with_a_rate(desk, page, bank):  # noqa: F811
    sid = desk.api.get("/api/docs/%s/review" % desk.doc)["sets"][0]["id"]
    desk.api.post("/api/docs/%s/review/takeoff/items" % desk.doc, {"set": sid, "page": 1, "kind": "count", "pts": [[100, 100], [120, 100]], "name": "Pump e2e", "unit_cost": 50})
    until(lambda: takeoff(desk)["total"] == 100, what="the total")
    field = desk.open("Summary").get_by_label("Currency", exact=True).first
    field.fill("EUR")
    field.press("Enter")
    ask = shown(page, "Exchange rate")
    assert ask.locator("input").first.is_disabled()
    ask.locator(".tk-money-row", has_text="1 USD").locator("input").fill("0.5")
    ask.get_by_role("button", name="Change the prices").click()
    until(lambda: takeoff(desk)["currency"] == "EUR" and takeoff(desk)["total"] == pytest.approx(50), what="the converted total")
    assert bank == []
