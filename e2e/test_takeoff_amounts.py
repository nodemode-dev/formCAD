from helpers import until
from test_takeoff_bid import choose, desk, dialog, takeoff  # noqa: F401


def test_an_amount_is_read_as_typed_and_words_are_refused(desk, page, tmp_path):  # noqa: F811
    sid = desk.api.get("/api/docs/%s/review" % desk.doc)["sets"][0]["id"]
    desk.api.post("/api/docs/%s/review/takeoff/items" % desk.doc, {"set": sid, "page": 1, "kind": "count", "pts": [[100, 100]], "name": "Pump e2e"})
    desk.panel.locator(".take-items tbody tr", has_text="Pump e2e").click()
    cost = desk.panel.locator(".take-sec", has=page.locator(".u8-sec-title", has_text="Picked item")).get_by_label("Unit cost", exact=True).first
    cost.fill("1,234.50")
    cost.press("Enter")
    until(lambda: takeoff(desk)["total"] == 1234.5 or None, what="1,234.50 as the price")
    cost.fill("abc")
    cost.press("Enter")
    page.locator(".cv-toast", has_text="abc is not a number").first.wait_for()
    until(lambda: cost.input_value() == "1234.5" or None, what="the price as it was")
    assert takeoff(desk)["total"] == 1234.5

    path = tmp_path / "prices.csv"
    path.write_text("Item;Unit;Price\nValve e2e;pcs;1.234,50\nBad line;m2;abc\n", encoding="utf-8")
    desk.open("Prices and crews").get_by_role("button", name="Price list...").click()
    box = dialog(page, "Price List")
    box.get_by_role("button", name="Import...").click()
    choose(page, "Import Prices", path)
    ask = page.locator(".cv-scrim:not([hidden]) .cv-dialog", has_text="1 prices read")
    ask.get_by_text("1 left out").wait_for()
    assert "Bad line" in ask.inner_text() and "abc is not a number" in ask.inner_text()
    ask.get_by_role("button", name="Import", exact=True).click()
    box.locator(".tk-say", has_text="Left out, Line 3: Bad line").wait_for()
    got = {r["name"]: r["unit_cost"] for r in desk.api.get("/api/review/takeoff/prices")["rows"]}
    assert got["Valve e2e"] == 1234.5 and "Bad line" not in got
