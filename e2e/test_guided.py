"""Guided in the real window: turned on in Preferences, it explains a tool, says what a command wants, finds things by plain words and shows the window."""
import json
import os
import urllib.request

from conftest import API
from helpers import until


def shot(page, name: str) -> None:
    if os.environ.get("FORMCAD_SHOTS"):
        page.wait_for_timeout(400)
        page.screenshot(path=os.path.join(os.environ["FORMCAD_SHOTS"], name + ".png"))


def text(page, sel: str) -> str:
    return page.locator(".cv-guided " + sel).inner_text().strip()



def test_guided_explains_finds_and_shows_the_window(page, api):
    page.locator(".cv-home [data-cmd=prefs-guided]").click()
    choice = page.locator(".cv-prefs-page[data-section=Guided] select")
    choice.wait_for(state="visible", timeout=8000)
    shot(page, "guided-settings")
    choice.select_option("new")
    page.keyboard.press("Escape")
    api.post("/api/docs", {"name": "Plan"})
    card = page.locator(".cv-guided")
    card.wait_for(state="visible", timeout=15000)
    size = card.bounding_box()
    until(lambda: page.locator(".cv-guided-row").count() >= 3, 8, what="things to start with")
    shot(page, "guided-idle")

    line = page.locator(".cv-ts:not([hidden]) [data-tool='x:line']")
    line.hover()
    until(lambda: "LINE" in text(page, ".cv-guided-type") and text(page, ".cv-guided-place"), 8, what="what the line tool is")
    assert text(page, ".cv-guided-text") and card.bounding_box() == size
    shot(page, "guided-tool")

    line.click()
    until(lambda: "Click a place in the drawing" in text(page, ".cv-guided-hint"), 8, what="what the command wants")
    shot(page, "guided-running")
    page.keyboard.press("Escape")

    box = page.locator(".cv-guided input")
    box.fill("round corner")
    until(lambda: "Fillet" in page.locator(".cv-guided-row").first.inner_text(), 5, what="the tool for a round corner")
    shot(page, "guided-search")
    box.press("Enter")
    ring = page.locator(".cv-guided-ring")
    ring.wait_for(state="visible", timeout=3000)
    assert text(page, ".cv-guided-title") == "Fillet" and card.bounding_box() == size

    page.locator(".cv-guided-left").click()
    seen = []
    while text(page, ".cv-guided-right") in ("Next", "Done"):
        name = text(page, ".cv-guided-title")
        seen.append(name)
        shot(page, "guided-round-%d" % len(seen))
        assert ring.is_visible() and card.bounding_box() == size, name
        page.locator(".cv-guided-right").click()
        if len(seen) > 8:
            break
    assert seen[0] == "Menus" and "Drawing area" in seen and "Command line" in seen and len(seen) >= 5
    assert not ring.is_visible()

    page.locator(".cv-guided-off").click()
    assert not card.is_visible()


def test_the_card_for_people_who_know_cad_is_smaller_and_names_what_to_type(page, api):
    page.evaluate("() => localStorage.setItem('formCAD.prefs', JSON.stringify({ ...JSON.parse(localStorage.getItem('formCAD.prefs') || '{}'), guided: 'expert' }))")
    api.post("/api/docs", {"name": "Plan"})
    page.reload()
    card = page.locator(".cv-guided.is-expert")
    card.wait_for(state="visible", timeout=60000)
    until(lambda: any("LINE" in r for r in page.locator(".cv-guided-row").all_inner_texts()), 8, what="the names to type")
    shot(page, "guided-expert")
    page.locator(".cv-ts:not([hidden]) [data-tool='x:line']").click()
    until(lambda: text(page, ".cv-guided-title") == "Line", 8, what="the running command")
    assert text(page, ".cv-guided-hint") == ""


def agent(api, **args) -> dict:
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "formcad_guide", "arguments": args}}).encode()
    ask = urllib.request.Request(API + "/mcp", data=body, method="POST", headers={"X-FormCAD-Token": api.token, "Content-Type": "application/json", "MCP-Protocol-Version": "2025-06-18"})
    with urllib.request.urlopen(ask, timeout=30) as r:
        got = json.load(r)["result"]
    return {"failed": bool(got.get("isError")), "said": got["content"][0]["text"], **(got.get("structuredContent") or {})}


def test_an_agent_points_at_a_tool_in_the_window_and_changes_nothing(page, api):
    assert "start page" in agent(api, what="show", words="line")["said"]
    api.post("/api/docs", {"name": "Plan"})
    page.locator(".cv-home").wait_for(state="hidden", timeout=15000)
    card, ring = page.locator(".cv-guided"), page.locator(".cv-guided-ring")
    assert not card.is_visible()

    found = agent(api, what="find", words="round a corner")["found"]
    assert found[0]["command"] == "x:fillet" and found[0]["menu"] == "Modify" and "FILLET" in found[0]["type"]
    shown = agent(api, what="show", command="line", text="Press this to start your wall.")
    assert not shown["failed"], shown["said"]
    assert shown["on_screen"] and shown["shown"]["name"] == "Line"
    assert ring.is_visible() and "Press this to start your wall." in card.inner_text() and "An agent shows you this." in card.inner_text()
    box, tool = ring.bounding_box(), page.locator(".cv-ts:not([hidden]) [data-tool='x:line']").bounding_box()
    assert abs(box["x"] - tool["x"]) < 2 and abs(box["width"] - tool["width"]) < 2
    shot(page, "guided-agent")
    assert agent(api, what="show", part="Command line")["shown"] == "Command line"
    assert "Menus" in agent(api, what="show", part="Kitchen")["said"]
    assert agent(api, what="round")["round"][0] == "Menus"
    assert agent(api, what="clear")["cleared"] and not card.is_visible() and not ring.is_visible()
    assert page.evaluate("() => JSON.parse(localStorage.getItem('formCAD.prefs') || '{}').guided || 'off'") == "off"
    assert not api.entities()
