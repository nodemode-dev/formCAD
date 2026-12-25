"""Markups as real annotations: what other programs find in the file."""

import json

import numpy as np
import pypdfium2 as pdfium
import pytest
from pypdf import PdfReader

from tests.review import pdfs
from tests.review.pdfs import MM

W, H = 420.0, 297.0
KINDS = {
    "cloud": ([[50, 50], [90, 80]], "/Square"), "rect": ([[100, 50], [140, 80]], "/Square"), "ellipse": ([[150, 50], [190, 80]], "/Circle"), "polygon": ([[200, 50], [240, 50], [220, 80]], "/Polygon"),
    "polyline": ([[250, 50], [270, 80], [290, 50]], "/PolyLine"), "line": ([[300, 50], [340, 80]], "/Line"), "arrow": ([[350, 50], [390, 80]], "/Line"), "ink": ([[50, 100], [60, 110], [70, 100], [80, 110]], "/Ink"),
    "highlight": ([[100, 100], [140, 106]], "/Highlight"), "underline": ([[150, 100], [190, 106]], "/Underline"), "strikeout": ([[200, 100], [240, 106]], "/StrikeOut"), "squiggly": ([[250, 100], [290, 106]], "/Squiggly"),
    "text": ([[300, 100]], "/FreeText"), "textbox": ([[50, 130], [110, 150]], "/FreeText"), "callout": ([[130, 160], [160, 135]], "/FreeText"), "stamp": ([[220, 130]], "/Stamp"), "note": ([[320, 130]], "/Text"),
    "dimension": ([[50, 180], [150, 180]], "/Line"), "area": ([[170, 180], [230, 180], [230, 220], [170, 220]], "/Polygon"), "perimeter": ([[250, 180], [290, 180], [290, 210]], "/PolyLine"),
    "angle": ([[310, 180], [330, 210], [360, 210]], "/PolyLine"), "volume": ([[50, 230], [90, 230], [90, 260]], "/Polygon"), "count": ([[120, 240], [130, 240], [140, 240]], "/Ink"), "link": ([[200, 240], [240, 250]], "/Link"),
}


def make_all(doc, sid, page=1):
    out = {}
    for kind, (pts, _sub) in KINDS.items():
        more = {"stamp": {"text": "Approved"}, "link": {"url": "https://example.org/a"}, "volume": {"depth": 200}}.get(kind, {} if kind in ("dimension", "area", "perimeter", "angle", "count") else {"text": "Say %s" % kind})
        out[kind] = pdfs.mark(doc, sid, kind, pts, page, subject="Check %s" % kind, colour="blue", **more)
    return out


def annots(path, page=0):
    return [a.get_object() for a in PdfReader(str(path)).pages[page].get("/Annots", [])]


def mm_box(rect, h=H):
    x0, y0, x1, y1 = (float(v) for v in rect)
    return x0 / MM, h - y1 / MM, x1 / MM, h - y0 / MM


def picture(path, page=0, scale=1.0, **kw):
    pdf = pdfium.PdfDocument(str(path))
    try:
        return np.asarray(pdf[page].render(scale=scale, rev_byteorder=True, **kw).to_numpy())[:, :, :3].astype(int)
    finally:
        pdf.close()


def add_calibrated(doc, path):
    sid = pdfs.add_set(doc, path)
    doc.post("/review/sets/%s/pages/1/calibrate" % sid, {"scale": 100, "all_pages": True})
    return sid


def test_every_kind_is_an_annotation_of_its_own_type_in_its_place_and_can_be_seen(doc, tmp_path):
    src, out = tmp_path / "a.pdf", tmp_path / "b.pdf"
    src.write_bytes(pdfs.sheets())
    sid = add_calibrated(doc, src)
    made = make_all(doc, sid)
    doc.post("/review/sets/%s/annotated" % sid, {"path": str(out)})
    assert out.read_bytes().startswith(src.read_bytes())
    found = {str(a["/Subj"])[6:]: a for a in annots(out)}
    assert set(found) == set(KINDS)
    clean, full = picture(out, may_draw_forms=False, draw_annots=False), picture(out)
    for kind, (pts, sub) in KINDS.items():
        a = found[kind]
        assert a["/Subtype"] == sub, kind
        assert a["/T"] == made[kind]["author"] and str(a["/CreationDate"]).startswith("D:20")
        box = mm_box(a["/Rect"])
        for x, y in pts:
            assert box[0] - 0.01 <= x <= box[2] + 0.01 and box[1] - 0.01 <= y <= box[3] + 0.01, kind
        y0, y1, x0, x1 = (int(v * MM) for v in (box[1], box[3], box[0], box[2]))
        assert (full[y0:y1, x0:x1] != clean[y0:y1, x0:x1]).any(axis=2).sum() > 10, kind
    line = [float(v) for v in found["arrow"]["/L"]]
    assert line == pytest.approx([350 * MM, (H - 50) * MM, 390 * MM, (H - 80) * MM], abs=0.01)
    assert list(found["arrow"]["/LE"]) == ["/ClosedArrow", "/None"]
    q = [float(v) for v in found["highlight"]["/QuadPoints"]]
    assert q == pytest.approx([100 * MM, (H - 100) * MM, 140 * MM, (H - 100) * MM, 100 * MM, (H - 106) * MM, 140 * MM, (H - 106) * MM], abs=0.01)
    assert found["dimension"]["/IT"] == "/LineDimension" and found["dimension"]["/Contents"] == "10000 mm"
    scale = found["dimension"]["/Measure"]["/X"][0].get_object()
    assert scale["/U"] == "mm" and 100 * MM * float(scale["/C"]) == pytest.approx(10000, rel=1e-5)
    assert found["area"]["/Contents"] == "24.00 m\u00b2" and found["area"]["/IT"] == "/PolygonDimension"
    assert found["perimeter"]["/Contents"] == "7000 mm" and found["volume"]["/Contents"] == "1.20 m\u00b3" and found["count"]["/Contents"] == "3"
    assert found["angle"]["/Contents"] == "123.7\u00b0"
    assert found["callout"]["/IT"] == "/FreeTextCallout" and [float(v) for v in found["callout"]["/CL"][:2]] == pytest.approx([130 * MM, (H - 160) * MM], abs=0.01)
    assert found["link"]["/A"]["/URI"] == "https://example.org/a"


def test_a_file_that_is_opened_again_gives_the_same_markups_and_saving_them_doubles_nothing(doc, docs, tmp_path):
    src, out = tmp_path / "a.pdf", tmp_path / "b.pdf"
    src.write_bytes(pdfs.sheets())
    sid = add_calibrated(doc, src)
    made = make_all(doc, sid)
    styled = {"width": 1.2, "opacity": 0.5, "fill": "#ffee00", "dash": "dash", "locked": True, "group": "north"}
    doc.patch("/review/marks/%s" % made["rect"]["id"], styled)
    doc.patch("/review/marks/%s" % made["cloud"]["id"], {"group": "north"})
    doc.patch("/review/marks/%s" % made["cloud"]["id"], {"reply": "Why?"})
    doc.patch("/review/marks/%s" % made["cloud"]["id"], {"status": "Accepted"})
    doc.post("/review/sets/%s/annotated" % sid, {"path": str(out)})
    other = docs()
    again = add_calibrated(other, out)
    back = {m["subject"][6:]: m for m in pdfs.marks(other, again)}
    now = {m["subject"][6:]: m for m in pdfs.marks(doc, sid)}
    assert set(back) == set(KINDS)
    for kind, m in back.items():
        for k in ("kind", "text", "colour", "author", "when", "status", "width", "opacity", "fill", "dash", "locked", "value", "unit", "url"):
            assert m.get(k) == now[kind].get(k), (kind, k)
        assert np.allclose(m["pts"], now[kind]["pts"], atol=0.002), kind
    assert back["rect"]["group"] == back["cloud"]["group"]
    assert [r["text"] for r in back["cloud"]["replies"]] == ["Why?", "Status set to Accepted."]
    before = out.read_bytes()
    done = other.post("/review/sets/%s/annotated" % again, {"path": str(out)})
    assert (done["added"], done["changed"], done["removed"], done["kept"]) == (0, 0, 0, len(KINDS))
    assert out.read_bytes() == before


def test_saving_into_the_same_file_twice_after_edits_undo_and_removal_keeps_one_of_each(doc, tmp_path):
    src = tmp_path / "a.pdf"
    src.write_bytes(pdfs.sheets(2))
    sid = pdfs.add_set(doc, src)
    a, b = pdfs.mark(doc, sid, "rect", [[50, 50], [90, 80]], text="one"), pdfs.mark(doc, sid, "ellipse", [[50, 90], [90, 120]], 2, text="two")
    save = lambda: doc.post("/review/sets/%s/annotated" % sid, {"path": str(src)})
    save()
    doc.patch("/review/marks/%s" % a["id"], {"pts": [[60, 55], [100, 85]]})
    save()
    c = pdfs.mark(doc, sid, "cloud", [[150, 50], [190, 80]], text="three")
    save()
    doc.undo()
    assert c["id"] not in [m["id"] for m in pdfs.marks(doc, sid)]
    save()
    assert [str(x["/Contents"]) for x in annots(src)] == ["one"]
    assert mm_box(annots(src)[0]["/Rect"])[0] == pytest.approx(60, abs=1.0)
    doc.redo()
    doc.engine.delete(doc.url("/review/marks/%s" % b["id"]))
    save()
    assert [str(x["/Contents"]) for x in annots(src)] == ["one", "three"] and annots(src, 1) == []


@pytest.mark.parametrize("turn", [0, 90, 180, 270])
def test_a_mark_on_a_turned_and_cropped_page_lands_where_it_is_seen(doc, tmp_path, turn):
    src, out = tmp_path / "a.pdf", tmp_path / "b.pdf"
    src.write_bytes(pdfs.sheets(page=b"/Rotate %d /CropBox [100 50 1000 700]" % turn))
    sid = pdfs.add_set(doc, src)
    pdfs.mark(doc, sid, "rect", [[40, 60], [80, 110]], fill="red", colour="red")
    pdfs.mark(doc, sid, "text", [[100, 60]], text="WWWWWWWW", colour="blue")
    doc.post("/review/sets/%s/annotated" % sid, {"path": str(out)})
    px = picture(out, scale=1.0)
    red = np.argwhere((px == (255, 0, 0)).all(axis=2)) / MM
    assert red.min(axis=0) == pytest.approx([60, 40], abs=0.8) and red.max(axis=0) == pytest.approx([110, 80], abs=0.8)
    blue = np.argwhere((px[:, :, 2] > 200) & (px[:, :, 0] < 120)) / MM
    span = blue.max(axis=0) - blue.min(axis=0)
    assert span[1] > 5 * span[0] and blue.min(axis=0) == pytest.approx([61, 101], abs=1.5)


def test_markups_of_another_program_are_read_shown_once_changed_and_otherwise_left_alone(doc, tmp_path):
    look = pdfs.stream(b"0 0.5 1 rg 0 0 200 60 re f", b"/Type /XObject /Subtype /Form /BBox [0 0 200 60]")
    head = b"<< /Type /Annot /P 3 0 R /F 4 /T (Ann) /CreationDate (D:20240305101500+01'00') /M (D:20240306101500+01'00') "
    more = [head + b"/Subtype /Square /Rect [100 100 200 180] /C [0 0.5 0] /BS << /W 3 >> /Contents (wall) /Subj (Box) /NM (n1) >>",
            head + b"/Subtype /Stamp /Rect [300 300 500 360] /Contents (LOGO) /AP << /N 12 0 R >> /NM (n2) /Vendor (kept) >>",
            head + b"/Subtype /Text /Rect [0 0 20 20] /IRT 6 0 R /Contents (agree) /NM (n3) /F 30 >>",
            head + b"/Subtype /Text /Rect [0 0 20 20] /IRT 8 0 R /State (Accepted) /StateModel (Review) /Contents (Accepted by Ann) /NM (n4) /F 30 >>",
            b"<< /Type /Annot /Subtype /Popup /Parent 6 0 R /Rect [600 100 700 200] >>", head + b"/Subtype /Link /Rect [10 10 60 30] /Dest [3 0 R /Fit] >>", look,
            head + b"/Subtype /Highlight /Rect [60 57 160 72] /C [1 1 0] /QuadPoints [60 72 160 72 60 57 160 57] /NM (n5) >>"]
    src = tmp_path / "a.pdf"
    src.write_bytes(pdfs.sheets(page=b"/Annots [6 0 R 7 0 R 8 0 R 9 0 R 10 0 R 11 0 R 13 0 R]", more=more))
    sid = pdfs.add_set(doc, src)
    got = {m["nm"]: m for m in pdfs.marks(doc, sid)}
    assert set(got) == {"n1", "n2", "n5"}
    box = got["n1"]
    assert (box["kind"], box["text"], box["subject"], box["author"], box["status"], box["colour"]) == ("rect", "wall", "Box", "Ann", "Accepted", "#008000")
    assert box["pts"] == pytest.approx(np.array([[100 / MM, H - 180 / MM], [200 / MM, H - 100 / MM]]), abs=0.01) and box["width"] == pytest.approx(3 / MM, abs=0.01)
    assert box["when"] == "2024-03-05T10:15:00+01:00" and [r["text"] for r in box["replies"]] == ["agree", "Accepted by Ann"]
    assert np.allclose(got["n5"]["pts"], [[60 / MM, H - 72 / MM], [160 / MM, H - 72 / MM], [160 / MM, H - 57 / MM], [60 / MM, H - 57 / MM]], atol=0.01)
    r = doc.engine.raw("GET", doc.url("/review/sets/%s/pages/1.png?dpi=72" % sid))
    from app.output import pngwrite  # noqa: F401
    (tmp_path / "p.png").write_bytes(r.content)
    from app.doc import underlays

    px = underlays.decode_png(r.content)[:, :, :3].astype(int)
    h = px.shape[0]
    assert (px[h - 340:h - 320, 350:450] == 255).all()
    pic = underlays.decode_png(doc.engine.raw("GET", doc.url("/review/marks/%s/look.png" % got["n2"]["id"])).content)
    assert pic.shape[1] / pic.shape[0] == pytest.approx(200 / 60, abs=0.05) and abs(pic[pic.shape[0] // 2, pic.shape[1] // 2].astype(int) - (0, 128, 255, 255)).max() <= 2

    x, y = got["n2"]["pts"][0], got["n2"]["pts"][1]
    doc.patch("/review/marks/%s" % got["n2"]["id"], {"pts": [[x[0] + 10, x[1]], [y[0] + 10, y[1]]]})
    doc.patch("/review/marks/%s" % box["id"], {"reply": "done"})
    done = doc.post("/review/sets/%s/annotated" % sid, {"path": str(src)})
    assert (done["added"], done["changed"], done["removed"]) == (0, 1, 0)
    now = {str(a.get("/NM", a["/Subtype"])): a for a in annots(src)}
    assert {"n1", "n2", "n3", "n4", "n5", "/Popup", "/Link"} <= set(now) and len(now) == 8
    assert [float(v) for v in now["n2"]["/Rect"]] == pytest.approx([300 + 10 * MM, 300, 500 + 10 * MM, 360], abs=0.02)
    assert now["n2"]["/Vendor"] == "kept" and now["n2"]["/AP"]["/N"].get_data() == b"0 0.5 1 rg 0 0 200 60 re f"
    new = next(a for k, a in now.items() if a.get("/Contents") == "done")
    assert new["/IRT"].get_object()["/NM"] == "n1"

    doc.engine.delete(doc.url("/review/marks/%s" % box["id"]))
    doc.post("/review/sets/%s/annotated" % sid, {"path": str(src)})
    assert sorted(str(a.get("/NM", a["/Subtype"])) for a in annots(src)) == ["/Link", "n2", "n5"]


def test_several_changes_are_one_step_and_a_wrong_one_changes_nothing(doc, tmp_path):
    src = tmp_path / "a.pdf"
    src.write_bytes(pdfs.sheets())
    sid = pdfs.add_set(doc, src)
    first = pdfs.mark(doc, sid, "rect", [[50, 50], [90, 80]])
    add = {"op": "add", "set": sid, "page": 1, "kind": "line", "pts": [[1, 1], [9, 9]]}
    r = doc.engine.raw("POST", doc.url("/review/marks/batch"), json={"ops": [add, {"op": "delete", "id": first["id"]}, {"op": "edit", "id": "K999", "text": "x"}]})
    assert r.status_code == 400 and "Change 3" in r.json()["detail"]
    assert [m["id"] for m in pdfs.marks(doc)] == [first["id"]]
    doc.post("/review/marks/batch", {"ops": [add, add, {"op": "delete", "id": first["id"]}]})
    assert [m["kind"] for m in pdfs.marks(doc)] == ["line", "line"]
    doc.undo()
    assert [m["id"] for m in pdfs.marks(doc)] == [first["id"]]


def test_measured_markups_follow_a_corrected_scale(doc, tmp_path):
    src = tmp_path / "a.pdf"
    src.write_bytes(pdfs.sheets())
    sid = add_calibrated(doc, src)
    pdfs.mark(doc, sid, "dimension", [[50, 50], [150, 50]])
    pdfs.mark(doc, sid, "area", [[50, 50], [150, 50], [150, 150], [50, 150]], text="Hall")
    doc.post("/review/sets/%s/pages/1/calibrate" % sid, {"scale": 50})
    d, a = pdfs.marks(doc)
    assert (d["value"], d["text"]) == (5000.0, "5000 mm") and a["text"] == "Hall"


def test_a_sheet_with_another_scale_up_than_across_measures_each_way_on_its_own(doc, tmp_path):
    src, out = tmp_path / "a.pdf", tmp_path / "b.pdf"
    src.write_bytes(pdfs.sheets())
    sid = pdfs.add_set(doc, src)
    doc.post("/review/takeoff/scale", {"set": sid, "pages": [1], "scale": 100, "up": 50})
    assert pdfs.mark(doc, sid, "dimension", [[50, 50], [80, 130]])["value"] == 5000.0
    assert pdfs.mark(doc, sid, "area", [[0, 0], [100, 0], [100, 100], [0, 100]])["value"] == 50.0
    assert doc.post("/review/sets/%s/pages/1/verify-scale" % sid, {"points": [[50, 50], [80, 130]], "distance": 5000})["ok"]
    doc.post("/review/sets/%s/pages/1/scale-region" % sid, {"box": [[200, 100], [300, 200]], "scale": 20})
    r = doc.engine.raw("POST", doc.url("/review/marks"), json={"set": sid, "page": 1, "kind": "dimension", "pts": [[150, 150], [250, 150]]})
    assert r.status_code == 400 and "another scale" in r.json()["detail"]
    doc.post("/review/sets/%s/annotated" % sid, {"path": str(out)})
    me = annots(out)[0]["/Measure"]
    assert float(me["/X"][0]["/C"]) == pytest.approx(2 * float(me["/Y"][0]["/C"]), rel=1e-6)


def test_the_takeoff_goes_out_as_coloured_sheets_also_through_the_old_route(doc, tmp_path):
    src, out = tmp_path / "a.pdf", tmp_path / "take.pdf"
    src.write_bytes(pdfs.sheets())
    sid = add_calibrated(doc, src)
    doc.post("/review/takeoff/items", {"kind": "area", "name": "Floor", "set": sid, "page": 1, "pts": [[50, 50], [150, 50], [150, 150], [50, 150]]})
    assert doc.post("/review/takeoff/export", {"path": str(out)})["sheets"] == 1
    assert "Floor" in " ".join(p.extract_text() for p in PdfReader(str(out)).pages)
