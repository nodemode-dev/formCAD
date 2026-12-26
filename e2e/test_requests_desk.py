"""Requests, review rounds and the shared file, done with the mouse and the keys beside the drawing set."""
import re

from helpers import until
from test_review_daily import desk, twelve, window  # noqa: F401


class Panel:
    def __init__(self, desk):
        self.desk, self.page = desk, desk.page
        self.page.evaluate("() => window.localStorage.removeItem('formCAD.myName')")
        self.page.evaluate("() => document.dispatchEvent(new CustomEvent('formcad:ui', { detail: { action: 'panel:reveal:bimrequests' } }))")
        self.root = self.page.locator('[data-panel="bimrequests"] .rfi-panel')
        self.root.wait_for(state="visible")

    def papers(self) -> dict:
        return {x["number"]: x for x in self.desk.api.get("/api/docs/%s/requests" % self.desk.doc)["items"]}

    def field(self, label: str):
        return self.root.locator(".cv-field:visible", has=self.page.locator("span", has_text=re.compile("^%s$" % re.escape(label)))).locator("input, textarea, select").last

    def fill(self, label: str, text: str):
        f = self.field(label)
        f.fill(text)
        f.press("Tab")

    def button(self, label: str, nth: int = 0):
        return self.root.get_by_role("button", name=label, exact=True).locator("visible=true").nth(nth)

    def row(self, no: str):
        return self.root.locator(".rfi-row", has_text=no)

    def head(self) -> str:
        return self.root.locator(".rfi-head").inner_text()


def test_a_question_from_a_markup_is_answered_closed_and_found_again_from_the_sheet(desk):
    p, page = Panel(desk), desk.page
    mark = desk.api.post("/api/docs/%s/review/marks" % desk.doc, {"set": desk.sid, "page": 1, "kind": "cloud", "pts": [[120, 120], [180, 170]], "text": "Duct"})["result"]["id"]
    desk.wait(1)
    page.evaluate("(id) => { window.formcadP16.bim.rsel = { kind: 'mark', id }; window.formcadP16.bim.emit(); }", mark)
    p.button("Request").click()
    p.fill("Title", "Duct through beam")
    p.fill("Question", "May it pass?")
    p.fill("Who answers", "Anna Berg")
    p.button("Send").click()
    x = until(lambda: p.papers().get("RFI-001"), what="the request in the engine")
    assert (x["status"], x["links"][0]["kind"], x["links"][0]["place"]["mark"]) == ("Open", "mark", mark)
    until(lambda: "Anna Berg to answer" in p.row("RFI-001").inner_text(), what="who is next in the list")
    p.fill("Answer", "Yes, in the middle.")
    p.button("Give the answer").click()
    until(lambda: p.papers()["RFI-001"]["status"] == "Answered", what="the answer")
    until(lambda: "Yes, in the middle." in p.root.locator(".rfi-talk").inner_text(), what="the answer in the panel")
    p.button("Close").click()
    until(lambda: p.papers()["RFI-001"]["status"] == "Closed", what="the closed request")
    p.root.get_by_role("tab", name=re.compile("^All")).click()
    p.row("RFI-001").click()
    until(lambda: not p.root.locator(".rfi-head").is_visible(), what="nothing selected")
    desk.go(4)
    page.evaluate("(id) => { window.formcadP16.bim.rsel = { kind: 'mark', id }; window.formcadP16.bim.emit(); }", mark)
    until(lambda: "RFI-001" in p.head(), what="the request of the picked markup")
    desk.go(4)
    p.root.locator(".rfi-link [data-a=go]").click()
    until(lambda: page.evaluate("() => window.formcadP16.bim.rpage") == 1, what="the sheet of the markup")
    page.keyboard.press("Escape")


def test_a_round_is_reviewed_and_a_submittal_is_stamped_on_its_sheet(desk):
    p = Panel(desk)
    p.button("Review round").click()
    p.fill("Title", "50 % set")
    p.fill("Reviewers, separated by commas", "Eva, Omar")
    p.button("Send").click()
    until(lambda: p.papers().get("RR-001", {}).get("status") == "In review", what="the round")
    assert until(lambda: p.field("Reviewer").input_value(), what="the next reviewer") == "Eva"
    p.button("My review is done").click()
    until(lambda: p.papers()["RR-001"]["turn"]["who"] == ["Omar"], what="Eva is done")
    p.button("Submittal").click()
    p.fill("Title", "Railing")
    p.fill("Reviewers, separated by commas", "Eva")
    p.button("Send").click()
    until(lambda: "SUB-001" in p.papers() and "SUB-001" in p.head(), what="the submittal")
    p.field("Stamp").select_option("Approved as noted")
    p.fill("Note", "Paint it")
    p.button("Give the stamp").click()
    until(lambda: p.papers()["SUB-001"]["status"] == "Returned", what="the stamp")
    m = desk.wait(1)[0]
    assert (m["kind"], m["text"], m["page"]) == ("stamp", "Approved as noted", 1) and m["subject"].startswith("SUB-001 R0 · Eva")


def test_a_shared_file_brings_the_answer_of_somebody_else_by_itself(desk):
    p = Panel(desk)
    p.button("Request").click()
    p.fill("Title", "Level of slab")
    p.fill("Question", "Which level?")
    p.fill("Who answers", "Eva")
    p.button("Send").click()
    until(lambda: "RFI-001" in p.papers(), what="the request")
    p.button("Start a shared file...").click()
    path = desk.folder / "job.fcreview"
    desk.path(path)
    until(lambda: path.is_file(), what="the shared file")
    other = desk.api.post("/api/docs", {"template": "bim", "name": "Eva"})["id"]
    desk.page.wait_for_timeout(300)
    try:
        desk.api.post("/api/docs/%s/requests/share" % other, {"path": str(path), "who": "Eva"})
        desk.api.post("/api/docs/%s/requests/RFI-001/do/answer" % other, {"text": "+3.20", "who": "Eva"})
        desk.api.post("/api/docs/%s/requests/share" % other, {"who": "Eva"})
    finally:
        desk.api.post("/api/docs/%s/close" % other, {"force": True})
    desk.page.wait_for_function("(id) => window.formcadP16.bim.docId === id && window.formcadP16.bim.loaded", arg=desk.doc, timeout=15000)
    until(lambda: p.papers()["RFI-001"]["status"] == "Answered", 25, what="the answer by itself")
