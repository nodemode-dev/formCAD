import os
import re

from helpers import until
from test_takeoff_daily import desk  # noqa: F401


def shot(page, name):
    where = os.environ.get("FORMCAD_SHOTS")
    if where:
        page.screenshot(path=os.path.join(where, name + "-dark.png"))
        page.evaluate("() => document.querySelector('[aria-label=\"Light or dark\"]').click()")
        page.wait_for_timeout(600)
        page.screenshot(path=os.path.join(where, name + "-light.png"))
        page.evaluate("() => document.querySelector('[aria-label=\"Light or dark\"]').click()")


def dialog(page, title):
    box = page.locator(".cv-scrim:not([hidden]) .cv-dialog", has=page.locator(".cv-dialog-title", has_text=re.compile("^%s$" % title)))
    box.wait_for()
    return box


def choose(page, title, path):
    box = dialog(page, title)
    box.locator("input").first.fill(str(path))
    page.keyboard.press("Enter")
    box.wait_for(state="hidden")


def takeoff(desk):  # noqa: F811
    return desk.api.get("/api/docs/%s/review" % desk.doc)["takeoff"]


def bid(desk):  # noqa: F811
    return desk.api.get("/api/docs/%s/review/takeoff/bid" % desk.doc)


def test_from_the_price_list_to_the_bid_letter(desk, tmp_path):  # noqa: F811
    page = desk.page
    prices = desk.open("Prices and crews")
    prices.get_by_role("button", name="Crews...").click()
    crews = dialog(page, "Crews")
    crews.get_by_label("Name", exact=True).fill("Floorers")
    crews.get_by_label("Role").fill("Floorer")
    crews.get_by_label("People").fill("2")
    crews.get_by_label("Rate per hour").fill("40")
    crews.get_by_label("Rate per hour").press("Tab")
    crews.get_by_role("button", name="Save").click()
    crews.locator(".tk-say", has_text="Saved Floorers").wait_for()
    crews.locator(".cv-dialog-foot button", has_text="Close").click()
    prices.get_by_role("button", name="Price list...").click()
    box = dialog(page, "Price List")
    box.get_by_role("button", name="Add an item").click()
    row = box.locator("tbody tr").first
    row.get_by_label("Item").fill("Oak floor")
    row.get_by_label("Item").press("Enter")
    box.locator(".tk-say", has_text="Saved Oak floor").wait_for()
    row.get_by_label("Material price").fill("60,5")
    row.get_by_label("Material price").press("Enter")
    row.locator("select[aria-label='Crew']").select_option("Floorers", force=True)
    row.get_by_label("Output per hour").fill("8")
    row.get_by_label("Output per hour").press("Enter")
    until(lambda: desk.api.get("/api/review/takeoff/prices?q=Oak%20floor")["rows"][0]["labour"] == 10 or None, what="labour from the crew")
    shot(page, "prices")
    box.locator(".cv-dialog-foot button", has_text="Close").click()

    desk.api.post("/api/docs/%s/review/takeoff/scale" % desk.doc, {"set": desk.api.get("/api/docs/%s/review" % desk.doc)["sets"][0]["id"], "pages": [1], "scale": 100})
    measure = desk.open("Measure")
    measure.get_by_label("Item", exact=True).fill("Oak floor")
    measure.get_by_label("Item", exact=True).press("Enter")
    desk.tool("Area")
    desk.click((100, 100), (200, 100), (200, 200), (100, 200))
    page.keyboard.press("Enter")
    item = desk.wait(1)[0]
    assert abs(item["quantity"] - 100) < 0.5 and item["unit_cost"] == 60.5 and item["labour"] == 10
    page.keyboard.press("Escape")

    desk.open("Items").locator("tbody tr").first.click()
    more = desk.open("More about the picked item")
    more.get_by_label("Left out when this alternate is taken").fill("Carpet")
    more.get_by_label("Left out when this alternate is taken").press("Enter")
    alternates = desk.open("Alternates")
    alternates.get_by_label("In the bid").wait_for()
    until(lambda: bid(desk)["alternates"] and bid(desk)["alternates"][0]["price"] < 0, what="the price of the alternate")
    alternates.locator("td.take-num", has_text="-").wait_for()

    money = desk.open("Bid")
    money.get_by_role("button", name="Add a markup").click()
    money.locator("input[aria-label='Markup or tax']").nth(3).wait_for()
    assert [x["name"] for x in bid(desk)["lines"]] == ["Overhead", "Contingency", "Profit", "Tax"]
    shot(page, "bid")
    money.get_by_role("button", name="Bid letter...").click()
    letter = dialog(page, "Bid Letter")
    letter.get_by_label("Client", exact=True).fill("Harbour Trust")
    letter.get_by_label("Not included, one per line").fill("Permits")
    shot(page, "letter")
    letter.get_by_role("button", name="Save as PDF or Word...").click()
    target = tmp_path / "bid.pdf"
    choose(page, "Save Bid Letter", target)
    letter.locator(".tk-say", has_text="bid.pdf").wait_for()
    assert target.read_bytes()[:5] == b"%PDF-"


def test_quantities_of_a_drawing_file_are_ticked_and_looked_at(desk, tmp_path):  # noqa: F811
    page = desk.page
    path = tmp_path / "wiring.dxf"
    ents = "".join("0\nLINE\n8\nCABLE\n10\n0\n20\n%d\n11\n5000\n21\n%d\n" % (y, y) for y in range(0, 3000, 1000)) + "0\nLINE\n8\nGRID\n10\n0\n20\n0\n11\n100\n21\n0\n"
    path.write_text("0\nSECTION\n2\nHEADER\n9\n$INSUNITS\n70\n4\n0\nENDSEC\n0\nSECTION\n2\nENTITIES\n%s0\nENDSEC\n0\nEOF\n" % ents)
    items = desk.open("Items")
    items.get_by_role("button", name="Quantities from a file...").click()
    choose(page, "Choose a Drawing or Model", path)
    box = dialog(page, "Quantities From File")
    row = box.locator("tbody tr", has_text="CABLE, length")
    row.get_by_text("15.00 m").wait_for()
    row.get_by_label("Take").check()
    shot(page, "file")
    box.get_by_role("button", name="Add to the takeoff (1)").click()
    assert desk.wait(1)[0]["quantity"] == 15
    items.get_by_text("1 made by the program and not looked at yet").wait_for()
    items.get_by_role("button", name="All are right").click()
    until(lambda: takeoff(desk)["unseen"] == 0 or None, what="everything looked at")
    items.get_by_role("button", name="All are right").wait_for(state="hidden")
    items.get_by_role("button", name="Read the files again").click()
    items.get_by_text("0 changed, 1 the same").wait_for()


def test_two_quotes_side_by_side_and_one_is_used(desk):  # noqa: F811
    page = desk.page
    money = desk.open("Bid")
    money.get_by_role("button", name="Compare quotes...").click()
    box = dialog(page, "Compare Quotes")
    for bidder, amount in (("North", "1200"), ("South", "1100")):
        box.get_by_label("Trade", exact=True).first.fill("Air")
        n = len(desk.api.get("/api/docs/%s/review/takeoff/quotes" % desk.doc)["trades"] and desk.api.get("/api/docs/%s/review/takeoff/quotes" % desk.doc)["trades"][0]["quotes"])
        box.get_by_role("button", name="Add a quote").click()
        until(lambda: box.locator("tbody tr").count() == n + 1 or None, what="a new quote")
        row = box.locator("tbody tr").last
        row.get_by_label("Bidder").fill(bidder)
        row.get_by_label("Bidder").press("Enter")
        until(lambda: any(q["bidder"] == bidder for q in desk.api.get("/api/docs/%s/review/takeoff/quotes" % desk.doc)["trades"][0]["quotes"]) or None, what=bidder)
        row = box.locator("tbody tr").last
        row.get_by_label("Amount").fill(amount)
        row.get_by_label("Amount").press("Enter")
        until(lambda: any(q["level"] == float(amount) for q in desk.api.get("/api/docs/%s/review/takeoff/quotes" % desk.doc)["trades"][0]["quotes"]) or None, what=amount)
    until(lambda: box.locator("tbody tr.is-best input[aria-label='Bidder']").input_value() == "South" or None, what="the lowest quote")
    box.locator("tbody tr.is-best").get_by_label("In the bid").check()
    until(lambda: bid(desk)["direct"] == 1100 or None, what="the quote in the bid")
    shot(page, "quotes")


def test_the_price_of_a_picked_item_is_in_view_and_the_panel_is_short(desk, page):  # noqa: F811
    sid = desk.api.get("/api/docs/%s/review" % desk.doc)["sets"][0]["id"]
    desk.api.post("/api/docs/%s/review/takeoff/scale" % desk.doc, {"set": sid, "pages": [1], "scale": 100})
    for i in range(12):
        desk.api.post("/api/docs/%s/review/takeoff/items" % desk.doc, {"set": sid, "page": 1, "kind": "count", "pts": [[100 + 5 * i, 100]], "name": "Lamp %d" % i})
    row = desk.panel.locator(".take-items tbody tr", has_text="Lamp 3")
    row.click()
    cost = desk.panel.locator(".take-sec", has=page.locator(".u8-sec-title", has_text="Picked item")).get_by_label("Unit cost", exact=True).first

    def seen():
        a, b = cost.bounding_box(), page.viewport_size
        return bool(a and 0 < a["y"] < b["height"] - 60) and cost.evaluate("(n) => { const r = n.getBoundingClientRect(); const h = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2); return h === n; }")

    until(lambda: seen() or None, what="the price field in view")
    shot(page, "picked")
    cost.fill("25")
    cost.press("Enter")
    until(lambda: takeoff(desk)["total"] == 25 or None, what="the price")
    assert desk.panel.evaluate("(n) => { const s = [...n.querySelectorAll('.take-sec')]; return s.at(-1).getBoundingClientRect().bottom - s[0].getBoundingClientRect().top; }") < 2600
