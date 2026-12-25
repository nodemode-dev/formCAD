import csv
import math
import re
import zipfile
from xml.etree import ElementTree

import pytest
from pypdf import PdfReader, PdfWriter

from tests.building.test_review_takeoff import H, MM, box, sheet

X = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


class Live(str):
    pass


class Book:
    """Reads a workbook with nothing but the file format, and works its formulas out again."""

    def __init__(self, path):
        self.cells, self.shown = {}, {}
        with zipfile.ZipFile(path) as z:
            names = [s.get("name") for s in ElementTree.fromstring(z.read("xl/workbook.xml")).iter(X + "sheet")]
            for i, name in enumerate(names, 1):
                for c in ElementTree.fromstring(z.read("xl/worksheets/sheet%d.xml" % i)).iter(X + "c"):
                    f, v, t = c.find(X + "f"), c.find(X + "v"), c.find(X + "is/" + X + "t")
                    self.shown[name, c.get("r")] = t.text if t is not None else float(v.text)
                    self.cells[name, c.get("r")] = Live(f.text) if f is not None else self.shown[name, c.get("r")]
        self.names = names

    def get(self, name, ref):
        v = self.cells.get((name, ref), 0.0)
        return self.work(name, str(v)) if isinstance(v, Live) else v

    def span(self, name, a, b):
        col, lo, hi = re.sub(r"\d", "", a), int(re.sub(r"\D", "", a)), int(re.sub(r"\D", "", b))
        return [self.get(name, "%s%d" % (col, i)) for i in range(lo, hi + 1)]

    def work(self, name, f):
        m = re.fullmatch(r"SUMPRODUCT\(EXACT\(Takeoff!(\w+)\$(\d+):\w+\$(\d+),(\w+)\)\*Takeoff!(\w+)\$\d+:\w+\$\d+\)", f)
        if m:
            k, lo, hi, key, v = m.groups()
            want = self.get(name, key)
            return sum(b for a, b in zip(self.span("Takeoff", k + lo, k + hi), self.span("Takeoff", v + lo, v + hi)) if a == want)
        f = re.sub(r"SUM\((\w+):(\w+)\)", lambda m: repr(sum(self.span(name, *m.groups()))), f)
        f = re.sub(r"\b[A-Z]{1,2}\d+\b", lambda m: "(%r)" % self.get(name, m.group()), f)
        return self.choose(f) if f.startswith("IF(") else eval(f, {"ROUND": lambda v, n: math.floor(v * 10 ** n + 0.5 + 1e-7) / 10 ** n})

    @staticmethod
    def choose(f):
        test, yes, no = re.fullmatch(r"IF\((.*?)>0,(ROUNDUP\(ROUND\(.*,9\),0\)\*\([^)]*\)),(.*)\)", f).groups()
        up = re.fullmatch(r"ROUNDUP\(ROUND\((.*),9\),0\)\*(.*)", yes)
        return math.ceil(round(eval(up[1]), 9)) * eval(up[2]) if eval(test) > 0 else eval(no)


@pytest.fixture()
def job(doc, tmp_path):
    sid = doc.post("/review/sets", {"path": sheet(tmp_path / "ground.pdf", box(60, 60, 340, 220))})["result"]["id"]
    doc.post("/review/takeoff/scale", {"set": sid, "pages": [1], "scale": 100})

    def item(kind, pts, **more):
        return doc.post("/review/takeoff/items", {"set": sid, "page": 1, "kind": kind, "pts": pts, **more})["result"]["id"]

    item("area", [[60, 60], [160, 60], [160, 220], [60, 220]], name="Tiles", trade="Finishes", storey="Ground", unit_cost=21.35, labour=9.9, waste=8, pack=1.44, times=2, colour="3", holes=[[[80, 80], [100, 80], [100, 100], [80, 100]]],
         formulas=[{"name": "Grout", "expr": "a*0.35", "unit": "kg", "unit_cost": 1.115, "labour": 0.333, "pack": 5}])
    item("length", [[60, 60], [173, 60]], name="Pipe <50 & \"up\"", trade="finishes", unit_cost=0.0125, labour=0.0125)
    item("count", [[200, 100], [220, 100], [240, 100]], name="=Socket", unit_cost=4)
    return sid


def test_the_workbook_works_out_to_the_same_money(doc, job, tmp_path):
    path = tmp_path / "job.xlsx"
    total = doc.post("/review/takeoff/book/export", {"path": str(path)})["total"]
    assert total == doc.get("/review")["takeoff"]["total"]
    b = Book(path)
    for (name, ref), v in b.cells.items():
        if isinstance(v, Live):
            assert b.work(name, str(v)) == pytest.approx(b.shown[name, ref], abs=1e-6), (name, ref, v)
    area = 10 * 16 - 4
    boxes = math.ceil(round(area * 2 * 1.08 / 1.44, 9))
    assert b.get("Takeoff", "O2") == pytest.approx(boxes * 1.44)
    end = next(r for (n, r), v in b.cells.items() if n == "Takeoff" and v == "Total")
    assert b.get("Takeoff", "T" + end[1:]) == pytest.approx(total, abs=1e-6)
    ends = {n: next(r[1:] for (m, r), v in b.cells.items() if m == n and v == w) for n, w in (("By trade", "Total"), ("By storey", "Total"), ("Bid", "Direct cost"))}
    assert all(b.get(n, "D" + r) == pytest.approx(total, abs=1e-6) for n, r in ends.items())
    b.cells["Takeoff", "P2"] = 0.0
    assert b.get("By trade", "D" + ends["By trade"]) == pytest.approx(total - round(boxes * 1.44 * 21.35, 2), abs=1e-6)


def test_the_csv_adds_up_and_starts_no_formula_in_a_spreadsheet(doc, job, tmp_path):
    path = tmp_path / "job.csv"
    total = doc.post("/review/takeoff/book/export", {"path": str(path)})["total"]
    rows = list(csv.DictReader(path.read_text(encoding="utf-8-sig").splitlines()))
    assert sum(round(float(r["Total"]) * 100) for r in rows[:-1]) == round(float(rows[-1]["Total"]) * 100) == round(total * 100)
    assert {r["Item"] for r in rows} >= {"'=Socket", "Tiles: Grout"}
    old = tmp_path / "old.csv"
    doc.post("/review/takeoff/export", {"path": str(old)})
    rows = list(csv.DictReader(old.read_text(encoding="utf-8").splitlines()))
    assert sum(round(float(r["Total"]) * 100) for r in rows[:-1]) == round(float(rows[-1]["Total"]) * 100)


def test_the_coloured_pdf_shows_each_measurement_where_it_lies(doc, job, tmp_path):
    import pypdfium2

    path = tmp_path / "job.pdf"
    got = doc.post("/review/takeoff/book/export", {"path": str(path)})
    assert (got["sheets"], got["pages"]) == (1, 2)
    text = [p.extract_text() for p in PdfReader(str(path)).pages]
    assert "Tiles" in text[0] and "312.00 m²" in text[0] and "=Socket" in text[0]
    assert "{:,.2f}".format(got["total"]) in text[1]
    img = pypdfium2.PdfDocument(str(path))[0].render(scale=2).to_pil().convert("RGB")

    def at(x, y):
        return img.getpixel((round(x * MM * 2), round(y * MM * 2)))

    inside, hole, outside, dot = at(150, 200), at(90, 90), at(300, 200), at(220, 100)
    assert hole == outside == (255, 255, 255)
    assert inside[1] > inside[0] + 25 and inside[1] > inside[2]
    assert max(dot) - min(dot) > 60


def test_a_turned_page_and_letters_of_another_script_are_coloured_in_place(doc, tmp_path):
    import pypdfium2

    plain = sheet(tmp_path / "plain.pdf", box(60, 60, 340, 220))
    w = PdfWriter(clone_from=plain)
    w.pages[0].rotate(90)
    w.write(str(tmp_path / "turned.pdf"))
    sid = doc.post("/review/sets", {"path": str(tmp_path / "turned.pdf")})["result"]["id"]
    page = doc.get("/review")["sets"][0]["pages"][0]
    assert page["w"] == pytest.approx(H, abs=0.1)
    doc.post("/review/takeoff/scale", {"set": sid, "pages": [1], "scale": 50})
    doc.post("/review/takeoff/items", {"set": sid, "page": 1, "kind": "area", "pts": [[100, 300], [200, 300], [200, 400], [100, 400]], "name": "Πάτωμα Ω"})
    path = tmp_path / "out.pdf"
    doc.post("/review/takeoff/book/export", {"path": str(path)})
    img = pypdfium2.PdfDocument(str(path))[0].render(scale=1).to_pil().convert("RGB")
    assert img.getpixel((round(110 * MM), round(390 * MM))) != (255, 255, 255)
    assert img.getpixel((round(110 * MM), round(290 * MM))) == (255, 255, 255)
    assert "?" not in PdfReader(str(path)).pages[0].extract_text()


@pytest.mark.parametrize("unit,metres", [("in", 0.0254), ("m", 1.0)])
def test_a_drawing_file_is_measured_in_its_own_units(doc, tmp_path, unit, metres):
    import ezdxf

    d = ezdxf.new()
    d.header["$INSUNITS"] = {"in": 1, "m": 6}[unit]
    d.modelspace().add_lwpolyline([(0, 0), (300, 0), (300, 200), (0, 200)], close=True)
    d.saveas(tmp_path / "part.dxf")
    sid = doc.post("/review/sets", {"path": str(tmp_path / "part.dxf")})["result"]["id"]
    pg = doc.get("/review")["sets"][0]["pages"][0]
    k = pg["unit"]
    x0, y0 = -pg["window"][0] * k, pg["h"] + pg["window"][1] * k
    pts = [[x0, y0], [x0 + 300 * k, y0], [x0 + 300 * k, y0 - 200 * k], [x0, y0 - 200 * k]]
    for p in pts:
        near = doc.get("/review/sets/%s/pages/1/snap" % sid, x=p[0], y=p[1], r=1)["snap"]
        assert near["kind"] == "end" and near["gap"] < 0.01
    doc.post("/review/takeoff/items", {"set": sid, "page": 1, "kind": "area", "pts": pts, "name": "Plate"})
    assert doc.get("/review")["takeoff"]["items"][0]["quantity"] == pytest.approx(60000 * metres ** 2, rel=1e-4)
    out = tmp_path / "plate.pdf"
    assert doc.post("/review/takeoff/book/export", {"path": str(out)})["sheets"] == 1
    assert "Plate" in PdfReader(str(out)).pages[0].extract_text()
