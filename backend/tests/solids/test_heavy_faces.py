import json
import math
import subprocess
import time

import pytest

from app.services import kernel as service

pytestmark = pytest.mark.kernel


def script(repo, body: str) -> dict:
    """Runs a few lines against the worker's own modules; the last line printed is the answer."""
    command = service.resolve()[0]
    if len(command) < 2 or not command[1].endswith("formcad_kernel.py"):
        pytest.skip("the worker is a frozen build")
    head = "import sys, json\nsys.path.insert(0, %r)\n" % str(repo / "kernel")
    done = subprocess.run([command[0], "-c", head + body], capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr[-1500:]
    return json.loads(done.stdout.strip().splitlines()[-1])


def comb(teeth: int) -> list:
    out = []
    for i in range(teeth):
        x = 2.0 * i
        out += [[x, -20.0], [x + 1, -20.0], [x + 1, 0.0], [x + 2, 0.0]] if i == 0 else [[x, 0.0], [x, -20.0], [x + 1, -20.0], [x + 1, 0.0]]
    end = 2.0 * teeth
    return [p for i, p in enumerate(out + [[end, 0.0], [end, 10.0], [0.0, 10.0]]) if i == 0 or p != out[i - 1 if i < len(out) else -1]]


def solid(service, loops, height=8.0):
    return service.call("primitive", {"kind": "extrude", "loops": loops, "height": height}, 120.0)


def shoelace(points) -> float:
    return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(points, points[1:] + points[:1]))) / 2


def test_a_comb_with_two_thousand_edges_is_made_and_written_to_step_quickly(kernel, tmp_path):
    points = comb(500)
    began = time.monotonic()
    made = solid(kernel, [{"vertices": points}])
    assert time.monotonic() - began < 60.0
    s = made["summary"]
    assert (s["solids"], s["faces"], s["valid"], s["closed"]) == (1, len(points) + 2, True, True)
    volume = kernel.call("mass_properties", {"id": made["id"], "density": 1.0}, 60.0)["volume"]
    assert volume == pytest.approx(shoelace(points) * 8.0, rel=1e-6)
    path = str(tmp_path / "comb.step")
    kernel.call("save_step", {"path": path, "bodies": [{"id": made["id"], "name": "comb"}]}, 60.0)
    began = time.monotonic()
    back = kernel.call("xde_read", {"path": path}, 120.0)["bodies"]
    assert time.monotonic() - began < 60.0
    assert len(back) == 1 and back[0]["summary"]["valid"] and back[0]["summary"]["faces"] == len(points) + 2
    assert kernel.call("mass_properties", {"id": back[0]["id"], "density": 1.0}, 60.0)["volume"] == pytest.approx(volume, rel=1e-6)


def test_a_plate_with_many_round_holes_has_the_right_volume(kernel):
    n = 20
    holes = [{"circle": {"c": [2 + 4 * i, 2 + 4 * k], "r": 1.2}, "outer": False} for i in range(n) for k in range(n)]
    made = solid(kernel, [{"vertices": [[0, 0], [4 * n, 0], [4 * n, 4 * n], [0, 4 * n]]}] + holes, 3.0)
    assert made["summary"]["valid"] and made["summary"]["faces"] == n * n + 6
    assert kernel.call("mass_properties", {"id": made["id"], "density": 1.0}, 60.0)["volume"] == pytest.approx(3.0 * ((4 * n) ** 2 - n * n * math.pi * 1.44), rel=1e-6)


def test_a_long_outline_that_crosses_itself_is_not_called_valid(kernel):
    points = comb(120)
    points[200] = [points[200][0] - 30.0, points[200][1] - 4.0]
    try:
        made = solid(kernel, [{"vertices": points}])
    except service.KernelError:
        return
    assert not made["summary"]["valid"]


def test_a_shape_that_is_proven_valid_is_valid_for_the_library_too(repo, kernel):
    got = script(repo, """
import math, random
import kernel_check as kc, kernel_ops as ops
from OCP.BRepCheck import BRepCheck_Analyzer
R = random.Random(11)
def ring(n, cx, cy, r, b, jit):
    out = []
    for i in range(n):
        a = 2 * math.pi * i / n; q = r * R.uniform(1 - jit, 1 + jit)
        out.append([cx + q * math.cos(a), cy + q * math.sin(a), R.uniform(-b, b) if R.random() < .5 else 0.0])
    return out
wrong = missed = good = bad = 0
for _ in range(220):
    loops = [{'vertices': ring(R.randint(3, 9), 0, 0, 10, R.choice([0, .2, .8, 2]), R.choice([0, .4, .9])), 'outer': True}]
    for _k in range(R.randint(0, 3)):
        c = [R.uniform(-8, 8), R.uniform(-8, 8)]
        loops.append({'circle': {'c': c, 'r': R.uniform(.5, 3)}, 'outer': False} if R.random() < .5 else {'vertices': ring(R.randint(3, 6), *c, R.uniform(.5, 3), R.choice([0, .5]), .3), 'outer': False})
    try:
        s = ops.make_primitive({'kind': 'extrude', 'loops': loops, 'height': 3, 'plane': {'origin': [1, 2, 3], 'normal': [.3, .2, .9], 'xdir': [1, 0, 0]}})
    except Exception:
        continue
    library = BRepCheck_Analyzer(s).IsValid()
    try:
        kc.prove(s, [f for f in kc.explore(s, kc.TopAbs_FACE) if kc.BRepAdaptor_Surface(ops.TopoDS.Face(f)).GetType() == kc.GeomAbs_Plane]); mine = True
    except kc.Unsure:
        mine = False
    good += library; bad += not library
    wrong += mine and not library; missed += library and not mine
print(json.dumps([wrong, missed, good, bad]))
""")
    wrong, missed, good, bad = got
    assert wrong == 0 and missed == 0
    assert good > 40 and bad > 10
