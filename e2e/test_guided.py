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
    box.press("ArrowDown")
    page.keyboard.press("ArrowDown")
    assert page.evaluate("[...document.querySelectorAll('.cv-guided-row')].indexOf(document.activeElement)") == 1
    page.keyboard.press("ArrowUp")
    page.keyboard.press("ArrowUp")
    assert page.evaluate("document.activeElement === document.querySelector('.cv-guided input')")
    box.press("Enter")
    ring = page.locator(".cv-guided-ring")
    ring.wait_for(state="visible", timeout=3000)
    assert text(page, ".cv-guided-title") == "Fillet" and card.bounding_box() == size

    page.locator(".cv-guided-right", has_text="Use it").click()
    until(lambda: api.state()["active"] and "Click" in text(page, ".cv-guided-hint"), 8, what="the tool the card started")
    page.keyboard.press("Escape")
    page.keyboard.press("Escape")
    page.locator(".cv-guided-left", has_text="Show me around").click()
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


WISHES = (
    ("drawing", "cut off the lines that stick out past the corner", "x:trim"),
    ("drawing", "draw a box 40 by 40 and put a line across the middle", "x:rectang x:line"),
    ("part", "hollow out the box so the walls are 2 mm thick and it is open at the top", "pt-shell"),
    ("part", "how heavy is this in steel", "pt-mass"),
    ("bim", "put a door 90 cm wide in the middle of the north wall", "p16-draw-door"),
    ("bim", "the carpenter wants a list of every window with width and height", "dock-panel-bimdata"),
)


def test_whole_sentences_find_the_tool_and_the_card_lies_beside_the_drawing(page, api):
    page.evaluate("() => localStorage.setItem('formCAD.prefs', JSON.stringify({ ...JSON.parse(localStorage.getItem('formCAD.prefs') || '{}'), guided: 'new' }))")
    page.reload()
    page.wait_for_selector(".cv-app", timeout=60000)
    box, open_kind = page.locator(".cv-guided input"), ""
    for kind, wish, right in WISHES:
        if kind != open_kind:
            api.post("/api/docs", {"name": kind, **({} if kind == "drawing" else {"template": kind})})
            page.locator(".cv-guided").wait_for(state="visible", timeout=20000)
            page.wait_for_timeout(1500)
            open_kind = kind
            card, view = page.locator(".cv-guided").bounding_box(), page.locator(".cv-stage").bounding_box()
            assert view["x"] + view["width"] <= card["x"] + 1, (kind, card, view)
        box.fill(wish)
        until(lambda: set(page.evaluate("() => [...document.querySelectorAll('.cv-guided-row')].slice(0, 3).map((r) => r.dataset.found)")) & set(right.split()), 6, what="%s: %s" % (kind, wish))
        shot(page, "guided-wish-" + kind)
        box.press("Escape")


def test_in_a_narrow_window_the_card_folds_while_a_tool_runs(page, api):
    page.set_viewport_size({"width": 1000, "height": 700})
    page.evaluate("() => localStorage.setItem('formCAD.prefs', JSON.stringify({ ...JSON.parse(localStorage.getItem('formCAD.prefs') || '{}'), guided: 'new' }))")
    page.reload()
    page.wait_for_selector(".cv-app", timeout=60000)
    api.post("/api/docs", {"name": "Plan"})
    card = page.locator(".cv-guided")
    card.wait_for(state="visible", timeout=20000)
    assert card.bounding_box()["height"] < 60
    page.locator(".cv-guided-fold").click()
    whole = card.bounding_box()["height"]
    page.locator(".cv-cmd-input").fill("LINE")
    page.locator(".cv-cmd-input").press("Enter")
    until(lambda: card.bounding_box()["height"] < 60 < whole, 8, what="the folded card")
    page.keyboard.press("Escape")
    until(lambda: card.bounding_box()["height"] == whole, 8, what="the open card")


def test_a_wish_in_words_leads_to_the_finished_thing(page, api):
    """What a person new to CAD does: say it, press Use it, follow the card."""
    page.evaluate("() => localStorage.setItem('formCAD.prefs', JSON.stringify({ ...JSON.parse(localStorage.getItem('formCAD.prefs') || '{}'), guided: 'new' }))")
    page.reload()
    page.wait_for_selector(".cv-app", timeout=60000)
    card, box = page.locator(".cv-guided"), page.locator(".cv-guided input")

    def begin(kind, wish):
        doc = api.post("/api/docs", {"name": kind, **({} if kind == "drawing" else {"template": kind})})["id"]
        card.wait_for(state="visible", timeout=20000)
        page.wait_for_timeout(1500)
        say(wish)
        return doc

    def say(wish):
        box.fill(wish)
        page.locator(".cv-guided-row").first.wait_for()
        page.wait_for_timeout(300)
        box.press("Enter")
        page.locator(".cv-guided-right", has_text="Use it").click()

    begin("drawing", "a board 120 by 60")
    until(lambda: api.state()["active"] and "Click a place in the drawing" in text(page, ".cv-guided-hint"), 8, what="the rectangle to wait")
    line = page.locator(".cv-cmd-input")
    for typed in ("0,0", "120,60"):
        line.fill(typed)
        line.press("Enter")
        page.wait_for_timeout(200)
    shape = until(lambda: api.entities(), 8, what="the board")
    assert len(shape) == 1
    say("the corners of the board should be soft")
    until(lambda: api.state()["active"] and api.state()["command"] == "FILLET", 8, what="the fillet to wait")
    page.keyboard.press("Escape")

    doc = begin("bim", "four outside walls ten by eight metres")
    page.wait_for_function("() => document.querySelector('.bim-tool.is-on')?.dataset.tool === 'wallbox'", timeout=8000)
    assert text(page, ".cv-guided-hint") or text(page, ".cv-guided-text")
    page.wait_for_function("() => !!window.formcadP16?.bimStage?.plan?.data", timeout=20000)
    r = page.locator(".bim-plan-host").bounding_box()
    page.mouse.click(r["x"] + r["width"] * 0.3, r["y"] + r["height"] * 0.6)
    page.mouse.move(r["x"] + r["width"] * 0.5, r["y"] + r["height"] * 0.4, steps=3)
    page.keyboard.type("10000,8000")
    page.keyboard.press("Enter")
    walls = until(lambda: (lambda w: w if len(w) == 4 else None)([e for e in api.get("/api/docs/%s/building" % doc)["elements"] if e["kind"] == "wall"]), 10, what="four walls")
    assert {round(w["length_m"]) for w in walls} == {10, 8}
