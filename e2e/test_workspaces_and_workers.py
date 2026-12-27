import pytest

from conftest import READY
from helpers import in_view, new_drawing, panel_label, pick_workspace, until

WORKSPACES = ["Drafting", "Part", "Assembly", "Surface", "Form", "Drawing", "Graph", "Manufacture", "Simulate", "Render", "Electronics", "BIM"]


def test_every_workspace_in_the_picker_can_be_chosen_without_error_and_is_kept_after_a_reload(page, api):
    new_drawing(page, api)
    for name in WORKSPACES[1:] + WORKSPACES[:1]:
        pick_workspace(page, name)
        page.wait_for_timeout(300)
    pick_workspace(page, "Render")
    page.reload()
    page.wait_for_selector(READY, timeout=60000)
    assert page.locator(".cv-dd-btn.cv-tt-select .cv-dd-label").inner_text() == "Render"


@pytest.mark.parametrize("workspace, panel, title", [
    ("Form", "form", "Form"),
    ("Manufacture", "camsim", "Simulation"),
    ("Simulate", "simresult", "Simulation results"),
])
def test_choosing_a_workspace_brings_its_own_panel_into_view(page, api, workspace, panel, title):
    new_drawing(page, api)
    assert not in_view(page, panel)
    pick_workspace(page, workspace)
    until(lambda: in_view(page, panel), 5, what="%s panel in view" % panel)
    assert panel_label(page, panel) == title


FIELDS = """() => [...document.querySelectorAll('.cv-group[data-panel^=bim]:not(.is-away) .cv-field')].map((f) => {
  const i = f.querySelector('input, select, textarea');
  return i && [f.querySelector('span')?.textContent, i.type === 'checkbox' ? i.checked : i.value, f.offsetHeight > 0];
}).filter(Boolean)"""
CHANGE = """() => { for (const f of document.querySelectorAll('.cv-group[data-panel^=bim]:not(.is-away) .cv-field')) {
  const i = f.querySelector('input:not([disabled]), select:not([disabled])');
  if (!i || (i.tagName === 'SELECT' && i.options.length < 2)) continue;
  if (i.type === 'checkbox') i.checked = !i.checked; else if (i.tagName === 'SELECT') i.selectedIndex = i.options.length - 1; else i.value = '7';
  i.dispatchEvent(new Event('change', { bubbles: true }));
} }"""


def test_a_new_building_project_starts_with_the_same_fields_as_the_one_before_it_did(page, api):
    def project(name):
        doc = api.post("/api/docs", {"template": "bim", "name": name})["id"]
        page.wait_for_function("(n) => document.querySelector('.cv-tab.is-active')?.textContent.includes(n)", arg=name, timeout=15000)
        page.wait_for_selector(".bim-tab[data-area=steel]", timeout=15000)
        return doc

    def fields(area):
        page.locator(".bim-tab[role=tab][data-area=%s]" % area).click()
        page.wait_for_timeout(900)
        return page.evaluate(FIELDS)

    areas = ("steel", "site", "systems")
    project("First")
    first = {a: fields(a) for a in areas}
    assert ["Self-weight of members", True] in [f[:2] for f in first["steel"]] and sum(map(len, first.values())) > 200
    for a in areas:
        fields(a)
        page.evaluate(CHANGE)
        page.wait_for_timeout(400)
        assert page.evaluate(FIELDS) != first[a]
    project("Second")
    assert {a: fields(a) for a in areas} == first


def test_the_studies_panel_shows_the_mesher_version_the_engine_reports(page, api):
    doc = new_drawing(page, api)
    reported = api.get("/api/docs/%s/sim/status" % doc)
    pick_workspace(page, "Simulate")
    note = page.locator(".sm-mesher")
    until(lambda: note.inner_text().strip(), 10, what="mesher note")
    if reported["available"]:
        assert note.inner_text().strip() == "Mesher %s" % reported["version"]
    else:
        assert "not installed" in note.inner_text()
        assert page.get_by_role("button", name="Install mesher").is_visible()


def test_the_status_bar_kernel_button_shows_the_kernel_state_the_engine_reports(page, api):
    reported = api.get("/api/kernel/status")
    new_drawing(page, api)
    button = page.locator(".cv-st-kernel")
    text = until(lambda: button.inner_text().strip(), 10, what="kernel text")
    if reported["available"]:
        assert text in {("Kernel %s" % (v or "")).strip() for v in (reported["version"], api.get("/api/kernel/status")["version"])}
        assert button.is_disabled()
        assert "is-ready" in button.get_attribute("class")
    else:
        assert text == "Install kernel" and button.is_enabled()
