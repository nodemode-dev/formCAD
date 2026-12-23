import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
NOTE = "the BIM worker is not published yet"


def test_the_readme_says_that_ifc_needs_a_worker_as_long_as_none_is_published():
    published = bool(json.loads((REPO / "backend/app/data/bim-licence.json").read_text(encoding="utf-8"))["files"])
    readme = (REPO / "README.md").read_text(encoding="utf-8")
    manual = (REPO / "docs/MANUAL.md").read_text(encoding="utf-8")
    assert "IFC4" in readme
    assert (NOTE in readme) is not published, "README.md, 'IFC in the installed app': the note stands there exactly while bim-licence.json lists no files"
    assert ("No BIM worker has been published yet" in manual) is not published, "docs/MANUAL.md 25.1, 'The BIM worker in this version', has to change with bim-licence.json"
