import numpy as np
import pytest

from app.services import bim, kernel
from app.solve import batch, lite, numeric
from app.web import bim_inproc, limits, reader


def test_the_ifc_reader_of_the_page_answers_without_starting_a_program(monkeypatch):
    for name in ("kernel", "resolve", "_worker", "_info", "_failed_at", "_found", "_message"):
        monkeypatch.setattr(bim, name, getattr(bim, name))
    monkeypatch.setattr(kernel.subprocess, "Popen", lambda *a, **k: pytest.fail("a program was started"))
    assert not reader.install()
    bim.kernel = limits.Stand(kernel, Worker=bim_inproc.InProcess)
    bim.resolve = lambda: (["inprocess:/bim/formcad_bim.py"], "/bim/formcad_bim.py", "browser")
    bim._worker, bim._info, bim._failed_at = None, None, 0.0
    assert reader.install()
    monkeypatch.setitem(bim_inproc.STATE, "ready", False)
    assert bim.probe(True) is None and bim_inproc.MISSING in bim._message
    monkeypatch.setitem(bim_inproc.STATE, "ready", True)
    monkeypatch.setattr(bim_inproc.InProcess, "call", lambda self, method, params=None, timeout=30.0: {"ifcopenshell": "0.9"})
    assert bim.probe(True) == {"ifcopenshell": "0.9"}


@pytest.fixture()
def plain(monkeypatch):
    monkeypatch.setattr(batch, "sp", batch.sp)
    monkeypatch.setattr(numeric, "sp", numeric.sp)
    monkeypatch.setattr(numeric, "spl", numeric.spl)
    return lite.install


def test_a_sketch_solves_the_same_without_scipy(engine, plain):
    def sizes():
        doc = engine.new_doc(template="part")
        frame = {"origin": [0, 0, 0], "normal": [0, 0, 1], "x": [1, 0, 0]}
        doc.command("facedraw", plane=frame, shapes=[{"type": "poly", "points": [[0, 0, 0], [40, 0, 0], [40, 30, 0], [0, 30, 0]]}, {"type": "circle", "c": [20, 15, 0], "r": 5}])
        return doc.get("/part")["features"][0]["state"]["status"], doc

    first = sizes()[0]
    plain()
    assert (sizes()[0], first) == ("ok", "ok")


def test_the_plain_matrices_give_what_scipy_gives(plain):
    import scipy.sparse as sp
    import scipy.sparse.linalg as spl

    rng = np.random.default_rng(4)
    a = rng.normal(size=(6, 9)) * (rng.random((6, 9)) < 0.6)
    r, c = np.nonzero(a)
    ours, real = lite.csr_matrix((a[r, c], (r, c)), (6, 9)), sp.csr_matrix(a)
    assert (ours.indptr.tolist(), ours.indices.tolist(), ours.data.tolist()) == (real.indptr.tolist(), real.indices.tolist(), real.data.tolist())
    w, b = rng.random(9), rng.normal(size=6)
    full = lambda m, k: (m @ k.diags(w) @ m.T).tocsc() + 0.01 * k.identity(6, format="csc")
    assert lite.splu(full(ours, lite)).solve(b) == pytest.approx(spl.splu(full(real, sp)).solve(b), rel=1e-9)
    twice = np.vstack([a[:3], a[0] - 2 * a[1]])
    real_mix = numeric.combinations(sp.csr_matrix(twice), [3])
    plain()
    ours_mix = numeric.combinations(lite.Matrix(twice), [3])
    assert ours_mix[1] == pytest.approx(real_mix[1])
    assert ours_mix[0][3][0].tolist() == real_mix[0][3][0].tolist() == [0, 1]
    assert ours_mix[0][3][1] == pytest.approx(real_mix[0][3][1])
    assert numeric.echelon(ours)[0] == numeric.echelon(real)[0] == np.linalg.matrix_rank(a)
    with pytest.raises(RuntimeError):
        lite.splu(lite.Matrix(np.ones((3, 3))))


def test_a_placement_becomes_a_right_angled_frame():
    from types import SimpleNamespace as S

    m = reader.frame(S(Location=S(Coordinates=(5.0, 6.0, 7.0)), Axis=S(DirectionRatios=(0.0, 2.0, 0.0)), RefDirection=S(DirectionRatios=(3.0, 3.0, 0.0))))
    assert m == pytest.approx(np.array([[1, 0, 0, 5], [0, 0, 1, 6], [0, -1, 0, 7], [0, 0, 0, 1]], dtype=float))
    flat = reader.frame(S(Location=S(Coordinates=(1.0, 2.0)), RefDirection=S(DirectionRatios=(0.0, 1.0))))
    assert flat == pytest.approx(np.array([[0, -1, 0, 1], [1, 0, 0, 2], [0, 0, 1, 0], [0, 0, 0, 1]], dtype=float))
