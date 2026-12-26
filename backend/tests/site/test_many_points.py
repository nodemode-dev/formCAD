import numpy as np
import pytest

from app.site import store, survey, tin


def test_a_very_large_survey_is_thinned_without_sinking_and_says_so(monkeypatch):
    monkeypatch.setattr(survey, "MAX_TIN", 4000)
    monkeypatch.setattr(tin, "MAX_TIN", 4000)
    rng = np.random.default_rng(4)
    xy = rng.uniform(0, 1e5, (30000, 2))
    z = 5000 + rng.uniform(-100, 100, len(xy))
    St = store.blank()
    survey.add(St, [{"name": str(i), "code": "GS", "x": x, "y": y, "z": h} for i, ((x, y), h) in enumerate(zip(xy.tolist(), z.tolist()), 1)])
    s = survey.surface(St, "", {})
    assert s["thinned_from"] == 30000 and s["points"] <= 2100
    assert store.tin_of(St, s["id"])["verts"][:, 2].mean() == pytest.approx(5000, abs=6)


def test_a_survey_that_fits_keeps_every_point():
    rng = np.random.default_rng(5)
    St = store.blank()
    survey.add(St, [{"name": str(i), "x": float(x), "y": float(y), "z": 0.0} for i, (x, y) in enumerate(rng.uniform(0, 1e5, (3000, 2)))])
    s = survey.surface(St, "", {})
    assert s["points"] == 3000 and "thinned_from" not in s
