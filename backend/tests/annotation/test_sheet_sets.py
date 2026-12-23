import io
import shutil
import unicodedata
import zipfile

import pypdf
import pytest

from app.sheetset.publish import FACES
from app.text.fonts import registry


@pytest.fixture
def house(engine, tmp_path):
    folder = tmp_path / "house"
    folder.mkdir()
    base = engine.new_doc(template="drawing-mm-a3")
    base.type("LINE", "0,0", "50,50", "")
    base.save(folder / "grid.fcad")
    base.close()
    where = str(folder / "house.fcset")

    def act(action, **args):
        return engine.post("/api/sheetsets", {"path": where, "action": action, "args": args})

    act("new", name="House", props={"client": "Lake Trust"})
    for name in ("plans", "details"):
        d = engine.new_doc(template="drawing-mm-a3")
        d.command("xattach", path=str(folder / "grid.fcad"))
        d.command("layout", action="set", name="Layout1")
        d.command("style", name="Title", font=next((f for f in FACES if registry.find(f) is not None), "txt"))
        d.command("text", text="No %{sheet:number} %{sheet:title} for %{set:client}", point=[100, 20], height=5, style="Title")
        d.command("layout", action="delete", name="Layout2")
        d.save(folder / (name + ".fcad"))
        d.close()
        act("add", file=str(folder / (name + ".fcad")), group=name)
    act("renumber", sheets=["plans", "details"], start="A-101")
    act("edit", sheet="A-101", title="Ground floor")
    act("edit", sheet="A-102", title="Stair")
    return folder, where, act


def test_a_published_sheet_set_is_one_pdf_with_an_index_that_links_to_each_sheet(engine, house):
    folder, where, _act = house
    engine.post("/api/sheetsets/publish", {"path": where, "out": str(folder / "house.pdf")})
    pdf = pypdf.PdfReader(io.BytesIO((folder / "house.pdf").read_bytes()))
    words = [unicodedata.normalize("NFKC", p.extract_text()) for p in pdf.pages]
    assert len(words) == 3
    assert "Ground floor" in words[0] and "Stair" in words[0]
    assert "No A-101 Ground floor for Lake Trust" in words[1]
    assert "No A-102 Stair for Lake Trust" in words[2]
    pages = [p.indirect_reference.idnum for p in pdf.pages]
    targets = {a.get_object()["/Dest"][0].idnum for a in pdf.pages[0]["/Annots"]}
    assert targets == {pages[1], pages[2]}


def test_a_sheet_set_package_holds_every_file_the_sheets_need(engine, house, tmp_path):
    folder, where, act = house
    engine.post("/api/sheetsets/package", {"path": where, "out": str(tmp_path / "house.zip")})
    with zipfile.ZipFile(tmp_path / "house.zip") as z:
        z.extractall(tmp_path / "moved")
    shutil.rmtree(folder)
    moved = next((tmp_path / "moved").rglob("*.fcset"))
    checked = engine.post("/api/sheetsets", {"path": str(moved), "action": "check", "args": {}})
    assert checked["problems"] == []
    (moved.parent / "grid.fcad").unlink()
    again = engine.post("/api/sheetsets", {"path": str(moved), "action": "check", "args": {}})
    assert any("grid.fcad" in p["text"] for p in again["problems"])
