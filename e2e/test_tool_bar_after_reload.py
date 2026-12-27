"""After a reload the tool bar of the open drawing has every tool it had before."""
from helpers import until

NAMES = "() => [...document.querySelectorAll('.cv-ts:not([hidden]) [data-tool]')].map((n) => n.dataset.tool)"


def test_the_part_tools_are_all_there_after_a_reload(page, api):
    api.post("/api/docs", {"name": "Bracket", "template": "part"})
    until(lambda: {"pt-extrude", "pt-fillet"} <= set(page.evaluate(NAMES)), 15, what="the tools of a part")
    before = page.evaluate(NAMES)
    page.reload()
    page.wait_for_selector(".cv-app", timeout=60000)
    until(lambda: page.evaluate(NAMES) == before, 15, what="the same tools again")
