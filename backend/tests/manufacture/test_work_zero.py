"""The work zero lies where its name says, seen along the tool, also for a setup from the side or from below."""
import numpy as np
import pytest

from app.cam import model as cam

LO, HI = np.array([0.0, 0.0, 0.0]), np.array([100.0, 60.0, 20.0])


@pytest.mark.parametrize("z,x", [([0, 0, 1], [1, 0, 0]), ([0, 0, -1], [1, 0, 0]), ([1, 0, 0], [0, 1, 0]), ([0, -1, 0], [1, 0, 0])])
def test_the_corner_and_the_top_are_those_of_the_setup(monkeypatch, z, x):
    monkeypatch.setattr(cam, "model_bounds_mm", lambda doc, setup: (LO, HI))
    for on in ("stock_top_min", "stock_top_center", "stock_bottom_min", "model"):
        setup = {"wcs": {"origin_on": on, "z": z, "x": x}, "stock": {"kind": "from_model"}}
        box = cam.stock_box(None, setup)
        lo, hi = np.round(box["min"], 9), np.round(box["max"], 9)
        assert (lo[2] if on == "stock_bottom_min" else hi[2]) == 0
        assert np.allclose(lo[:2] + hi[:2] if on == "stock_top_center" else lo[:2], 0)
