"""Steps done by hand, with file names of one's own, are noticed; the card of a new lesson starts clean and says what a course on solids needs."""
import re

from helpers import until
from test_courses import begin, card, help_me, shot, title


def save_as(page, button: str, name: str) -> None:
    page.locator(".bim-panel button:visible", has_text=re.compile("^" + re.escape(button) + "$")).first.click()
    dialog = page.locator(".cv-scrim:not([hidden]) .cv-dialog").last
    dialog.locator("input[type=text]").first.fill(name)
    dialog.locator("button").last.click()


def test_the_files_of_the_shop_are_noticed_under_any_name(page, tmp_path):
    begin(page, "steel", "Place four columns")
    page.get_by_role("button", name="Lessons").click()
    page.locator(".cv-guide-row").nth(1).click()
    until(lambda: title(page) == "Number the parts", 15, what="the second lesson")
    help_me(page)
    help_me(page)
    page.get_by_role("button", name="Show me").click()
    save_as(page, "Export project lists...", str(tmp_path / "Meine Liste.xlsx"))
    until(lambda: title(page) == "Write the machine files", 8, what="the list is noticed")
    save_as(page, "Export NC1...", str(tmp_path / "Maschine 7"))
    until(lambda: title(page) == "Finished", 8, what="the machine files are noticed")
    assert len(list((tmp_path / "Maschine 7").glob("*.nc1"))) >= 4


def test_the_card_of_another_course_starts_without_the_last_step(page):
    begin(page, "plan", "Draw the outside")
    help_me(page)
    assert page.locator(".cv-guide-was").inner_text() == "Done: Draw the outside of the walls"
    page.get_by_role("button", name="Lessons").click()
    page.locator(".cv-guide-row").nth(1).click()
    until(lambda: title(page).startswith("Round all corners"), 10, what="the other lesson")
    assert page.locator(".cv-guide-was").inner_text() == ""


def test_the_first_step_on_solids_says_what_the_kernel_is_and_how_large(page, api):
    said = {"message": ""}
    begin(page, "bracket", "Start a sketch")
    if api.get("/api/kernel/status")["available"]:
        until(lambda: "700 MB" in page.locator(".cv-guide-was").inner_text(), 5, what="the size of the kernel that is here")
    shot(page, "kernel-here")

    def without(route):
        got = route.fetch()
        body = got.json()
        (body["kernel"] if "kernel" in body else body).update({"available": False, "installing": False, **said})
        route.fulfill(response=got, json=body)

    def quiet(ws):
        server = ws.connect_to_server()
        server.on_message(lambda m: None if '"kernel"' in str(m) else ws.send(m))

    page.route_web_socket(re.compile("/api/"), quiet)
    page.route("**/api/capabilities", without)
    page.route("**/api/kernel/status", without)
    page.route("**/api/kernel/install", without)
    page.reload()
    need = page.locator(".cv-guide-need")
    until(lambda: need.is_visible(), 15, what="the line on the kernel")
    shot(page, "kernel-missing")
    assert title(page) == "Start a sketch" and "180 MB" in need.inner_text() and "700 MB" in need.inner_text()
    said["message"] = "This computer is offline. Connect it to the internet and try again."
    need.get_by_role("button", name="Install kernel").click()
    until(lambda: "offline" in page.locator(".cv-guide-was").inner_text(), 10, what="why it did not come")
    shot(page, "kernel-offline")
    assert "180 MB" in need.inner_text() and "700 MB" in need.inner_text() and need.get_by_role("button", name="Install kernel").is_visible()
    assert page.locator(".cv-guide-text").evaluate("n => n.clientHeight >= 30 && n.getBoundingClientRect().bottom <= n.parentElement.getBoundingClientRect().bottom + 1")
    box, line = card(page).bounding_box(), need.bounding_box()
    assert line["y"] + line["height"] <= box["y"] + box["height"]
