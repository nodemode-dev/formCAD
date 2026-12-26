import re

import pytest

from helpers import new_drawing, until


@pytest.fixture(autouse=True)
def not_hosting(api):
    yield
    api.call("DELETE", "/api/team/host")


def section(page, name):
    root = page.locator("[data-panel='team'] .u8-sec", has_text=re.compile("^" + name)).first
    if "is-folded" in (root.get_attribute("class") or ""):
        root.locator(".u8-sec-head").click()
    return root


def choose(root, label, value):
    root.locator(".cv-field", has_text=label).locator("select").evaluate("(s, v) => { s.value = v; s.dispatchEvent(new Event('input', { bubbles: true })); s.dispatchEvent(new Event('change', { bubbles: true })); }", value)


def test_host_copies_an_invitation_and_the_drawing_is_shared_from_the_team_panel(page, api):
    page.context.grant_permissions(["clipboard-read", "clipboard-write"])
    new_drawing(page, api)
    page.evaluate("document.dispatchEvent(new CustomEvent('formcad:ui', { detail: { action: 'panel:reveal:team' } }))")
    join = section(page, "Team server")
    join.get_by_label("Your name").fill("Ana")
    host = section(page, "Host on this computer")
    choose(host, "Who can join", "127.0.0.1")
    host.get_by_label("Port").fill("8317")
    host.get_by_role("button", name="Start hosting").click()
    until(lambda: "Hosting project" in host.inner_text(), 15, what="the server")
    until(lambda: "This project shares nothing yet" in join.inner_text(), 15, what="joining by itself")
    host.get_by_role("button", name="Copy invitation to look").click()
    until(lambda: page.evaluate("navigator.clipboard.readText()").startswith("formcad-team:"), 5, what="the invitation")
    look = page.evaluate("navigator.clipboard.readText()")
    now = section(page, "This drawing")
    now.get_by_role("button", name="Share this drawing").click()
    until(lambda: now.locator(".lv-now.is-live").count() == 1, 15, what="sharing")
    until(lambda: "Signed in as Ana" in join.inner_text(), 10, what="the list")
    assert api.post("/api/team/join", {"url": look, "user": "Ana"})["role"] == "viewer"
    choose(join, "Known servers", "")
    field = join.get_by_label("Invitation or server address")
    field.fill("https://10.0.0.9:8295")
    assert join.get_by_label("Token from the host").is_visible()
    field.fill(look)
    assert not join.get_by_label("Token from the host").is_visible()
    host.get_by_role("button", name="Stop").click()
    until(lambda: "Not hosting" in host.inner_text(), 10, what="stopping")
    assert not host.get_by_role("button", name="Copy invitation to look").is_visible()
