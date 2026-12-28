import shutil
from pathlib import Path

from helpers import until

OLD = Path(__file__).resolve().parents[1] / "fixtures" / "old-solid-0.86.0.fcad"


def test_a_file_with_an_old_solid_says_in_the_window_that_it_was_built_again(page, api, tmp_path):
    path = tmp_path / "old.fcad"
    shutil.copy(OLD, path)
    page.evaluate("async (p) => { await window.formcadShell.docStore.openPath(p); }", str(path))
    page.locator(".cv-toast", has_text="built again").wait_for(timeout=20000)
    doc = page.evaluate("() => window.formcadShell.docStore.activeId")
    assert api.post("/api/docs/%s/bodies/massprops" % doc, {})["volume"] == 120000
    until(lambda: page.evaluate("() => window.formcadShell.docStore.current().dirty"), 10, what="the mark of a changed file")
