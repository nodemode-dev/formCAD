import pytest

from app.services import kernel as service
from tests.solids import kit

pytestmark = pytest.mark.kernel


@pytest.fixture()
def old(kernel, monkeypatch):
    """A worker that answers as release 8.0.1 did: a mirror of a body without Merge comes back without the original."""
    real, seen = service.call, []

    def call(method, params=None, timeout=30.0):
        out = real(method, params, timeout)
        if method == "feature_mirror" and params.get("mode") == "body":
            seen.append(bool(params.get("merge")))
            if not params.get("merge"):
                alone = real("transform", {"id": params["id"], "translate": [-2 * params["plane"]["normal"][0] * (10.0 - params["plane"]["origin"][0]), 0, 0]})
                return {**out, "id": alone["id"], "summary": alone["summary"], "history": {"inputs": [{**out["history"]["inputs"][0], "role": "instance"}]}}
        return out

    monkeypatch.setattr(service, "call", call)
    return seen


def mirrored(doc, at):
    kit.metric(doc)
    kit.box(doc, 20, 20, 20)
    return kit.add(doc, "mirror", {"mode": "body", "plane": {"origin": [at, 0, 0], "normal": [1, 0, 0]}})["state"]


def test_an_old_kernel_still_keeps_the_original_beside_a_mirror_image_apart_from_it(old, doc):
    state = mirrored(doc, -5)
    assert state["status"] == "ok" and old == [False, True]
    assert kit.volume(doc) == pytest.approx(16000.0, rel=1e-9)
    assert kit.extents(doc) == pytest.approx(([-30.0, 0.0, 0.0], [20.0, 20.0, 20.0]), abs=1e-6)


def test_an_old_kernel_is_refused_where_the_image_touches_and_nothing_is_lost(old, doc):
    state = mirrored(doc, 0)
    assert state["status"] in ("failed", "error") and "newer kernel" in state["message"]
    assert kit.volume(doc) == pytest.approx(8000.0, rel=1e-9)
