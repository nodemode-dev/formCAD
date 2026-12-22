import math

import pytest

MM = 72.0 / 25.4


def _pdf(path):
    k = 0.5522847498
    x, y, r = 60 * MM, 40 * MM, 10 * MM
    ring = "%f %f m %f %f %f %f %f %f c %f %f %f %f %f %f c %f %f %f %f %f %f c %f %f %f %f %f %f c h S" % (
        x + r, y, x + r, y + k * r, x + k * r, y + r, x, y + r, x - k * r, y + r, x - r, y + k * r, x - r, y,
        x - r, y - k * r, x - k * r, y - r, x, y - r, x + k * r, y - r, x + r, y - k * r, x + r, y)
    body = ("0.5 w %f %f m %f %f l S %s" % (10 * MM, 10 * MM, 40 * MM, 50 * MM, ring)).encode()
    parts = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %f %f] /Contents 4 0 R /Resources << >> >>" % (100 * MM, 80 * MM),
        b"<< /Length %d >>\nstream\n" % len(body) + body + b"\nendstream",
    ]
    out = b"%PDF-1.4\n"
    at = []
    for n, part in enumerate(parts, 1):
        at.append(len(out))
        out += b"%d 0 obj\n" % n + part + b"\nendobj\n"
    table = len(out)
    out += b"xref\n0 5\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % a for a in at)
    path.write_bytes(out + b"trailer << /Size 5 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % table)
    return str(path)


def test_a_pdf_page_imported_at_1_to_100_becomes_a_line_and_a_circle_of_the_real_size(mm, tmp_path):
    mm.command("pdfimport", path=_pdf(tmp_path / "plan.pdf"), scale="1:100", point=[0, 0])
    line, circle = mm.entities("line")[0], mm.entities("circle")[0]
    assert math.dist(line["start"], line["end"]) == pytest.approx(5000.0, abs=0.05)
    assert sorted([line["start"][:2], line["end"][:2]]) == [pytest.approx([1000, 1000], abs=0.05), pytest.approx([4000, 5000], abs=0.05)]
    assert circle["radius"] == pytest.approx(1000.0, abs=0.5)
    assert circle["center"][:2] == pytest.approx([6000, 4000], abs=0.5)


def test_a_line_drawn_between_the_ends_of_a_pdf_line_has_its_true_length(mm, tmp_path):
    mm.command("pdfattach", path=_pdf(tmp_path / "plan.pdf"), point=[0, 0], scale=100)
    mm.type("LINE", "end")
    mm.point(1030, 980, snap={"aperture": 100})
    mm.type("end")
    mm.point(3970, 5030, snap={"aperture": 100})
    mm.type("")
    drawn = mm.only("line")
    assert math.dist(drawn["start"], drawn["end"]) == pytest.approx(5000.0, abs=0.05)
