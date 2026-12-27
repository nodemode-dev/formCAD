import re
import shutil

import pytest

from conftest import READY
from helpers import until
from review_set import write_set

SHOWN = "() => document.querySelector('[role=tab][data-area].is-on, [data-area].is-on')?.dataset.area"


@pytest.mark.parametrize("area", ["review", "takeoff"])
def test_a_review_project_comes_back_on_its_sheet_after_a_crash_and_a_reload(page, api, data_dir, tmp_path, area):
    doc = api.post("/api/docs", {"template": area})
    api.post("/api/docs/%s/review/sets" % doc["id"], {"path": str(write_set(tmp_path / "plans.pdf", 2, 10))})
    api.post("/api/docs/autosave/now")
    folder = data_dir / "Autosave"
    copy = next(p for p in folder.glob("*.sv$"))
    kept = tmp_path / "copy"
    shutil.copy(copy, kept)
    api.close_all()
    shutil.copy(kept, folder / re.sub(r"_\d+-[0-9a-f]+_", "_999999-abc_", copy.name))
    for step in ("recovery", "reload"):
        page.reload()
        page.wait_for_selector(READY)
        if step == "recovery":
            page.locator(".rc-row [data-act='open']").first.click()
        until(lambda: page.evaluate(SHOWN) == area, 10, what="the %s sheet after the %s" % (area, step))
        until(lambda: page.get_by_text("A-102").count() > 0, 10, what="the sheets after the %s" % step)
        page.wait_for_timeout(700)
        assert page.evaluate(SHOWN) == area
