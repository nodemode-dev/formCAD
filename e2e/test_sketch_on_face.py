import pytest
from helpers import until

PICK = """
(p) => {
  const vp = window.formcadView3d.vp, q = vp.project(p), f = vp.look(q.x, q.y).face;
  if (!f || Math.hypot(...f.point.map((v, i) => v - p[i])) > 0.1) return false;
  vp.setSelection({ bodies: [], edges: [], faces: [{ body: f.body.data.id, face: f.face }] }, true);
  return true;
}
"""

OPEN = """
() => {
  const b = window.formcadView3d.sketchBackdrop, s = window.formcadShell.docStore.current()?.space ?? '';
  return s.startsWith('sketch:') && !!b.now && b.frames > 0;
}
"""

SHOWN = """
() => {
  const c = document.querySelector('.cv-canvas-part'), w = c.width, h = c.height, k = document.createElement('canvas');
  k.width = w; k.height = h;
  const g = k.getContext('2d');
  g.drawImage(c, 0, 0);
  const d = g.getImageData(0, 0, w, h).data;
  let x0 = w, y0 = h, x1 = -1, y1 = -1;
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) if (d[(y * w + x) * 4 + 3] > 63) { x0 = Math.min(x0, x); x1 = Math.max(x1, x + 1); y0 = Math.min(y0, y); y1 = Math.max(y1, y + 1); }
  const r = w / c.clientWidth;
  return [x0 / r, y0 / r, x1 / r, y1 / r];
}
"""


def run(api, doc, command, **args):
    out = api.post("/api/docs/%s/command" % doc, {"command": command, "args": args})
    assert not out.get("error"), out
    return out["result"]


def block(page, api):
    page.set_default_timeout(60000)
    page.evaluate("async () => { await window.formcadShell.docStore.create('part'); }")
    page.evaluate("async () => { await window.formcadShell.view3d().with3d(() => {}); }")
    doc = api.active()
    ring = [[0, 0, 0], [80.3, 0, 0], [80.3, 50, 0], [0, 50, 0]]
    ground = {"origin": [0, 0, 0], "normal": [0, 0, 1], "x": [1, 0, 0]}
    run(api, doc, "facedraw", plane=ground, shapes=[{"type": "poly", "points": ring}, {"type": "circle", "c": [20, 25, 0], "r": 6}], at=[60, 40, 0], pull=30)
    page.wait_for_function("() => window.formcadView3d.vp.bodyViews.size === 1")
    page.evaluate("() => window.formcadView3d.vp.zoomExtents(false)")
    return doc


def sketch_at(page, point):
    page.wait_for_function(PICK, arg=point)
    page.evaluate("() => window.formcadShell.commands.run('pt-sketch')")
    page.wait_for_function(OPEN)
    page.wait_for_timeout(300)


def on_screen(page, u, v):
    return page.evaluate("([u, v]) => window.formcadCanvas.screenFromWorld(u, v)", [u, v])


def in_register(page, box):
    page.evaluate("() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))")
    left, top = on_screen(page, box[0], box[3])
    right, bottom = on_screen(page, box[2], box[1])
    assert page.evaluate(SHOWN) == pytest.approx([left, top, right, bottom], abs=1.0)


def test_the_part_stays_in_register_behind_a_sketch_on_its_side_and_the_earlier_view_comes_back(page, api):
    block(page, api)
    camera = page.evaluate("() => window.formcadView3d.vp.getCamera()")
    sketch_at(page, [40, 0, 12])
    assert page.evaluate("() => window.formcadView3d.on") is False
    got = page.evaluate("() => { const n = window.formcadView3d.sketchBackdrop.now; return { normal: n.normal, p: n.outline.flatMap((s) => s.p) }; }")
    assert got["normal"] == pytest.approx([0, -1, 0])
    us, vs = [p[0] for p in got["p"]], [p[1] for p in got["p"]]
    box = [min(us), min(vs), max(us), max(vs)]
    assert sorted([box[2] - box[0], box[3] - box[1]]) == pytest.approx([30, 80.3])
    page.evaluate("() => { window.formcadView3d.sketchBackdrop.now.outline = []; window.formcadView3d.sketchBackdrop.schedule(); }")
    in_register(page, box)
    host = page.locator(".cv-canvas-top").bounding_box()
    page.mouse.move(host["x"] + 300, host["y"] + 200)
    page.mouse.wheel(0, 240)
    in_register(page, box)
    page.wait_for_timeout(300)
    in_register(page, box)
    page.evaluate("() => window.formcadCanvas.panBy(-37, 23)")
    in_register(page, box)
    page.locator(".dx-turn").click()
    page.wait_for_function("() => window.formcadView3d.on")
    page.evaluate("() => window.formcadView3d.vp.showStandardView('top')")
    page.locator(".dx-turn").click()
    page.wait_for_function("() => !window.formcadView3d.on")
    in_register(page, box)
    page.locator(".pt-sk-done").click()
    page.wait_for_function("() => window.formcadView3d.on")
    after = page.evaluate("() => window.formcadView3d.vp.getCamera()")
    assert after["position"] == pytest.approx(camera["position"]) and after["projection"] == camera["projection"]
    assert page.evaluate("() => window.formcadView3d.sketchBackdrop.now") is None


def test_a_sketch_snaps_to_the_corners_and_hole_centres_of_the_part_exactly(page, api):
    doc = block(page, api)
    sketch_at(page, [60, 40, 30])
    frame = page.evaluate("() => { const n = window.formcadView3d.sketchBackdrop.now; return [n.origin, n.x, n.y]; }")

    def flat(p):
        d = [p[i] - frame[0][i] for i in range(3)]
        return [sum(d[i] * frame[k][i] for i in range(3)) for k in (1, 2)]

    corner, centre = flat([80.3, 50, 30]), flat([20, 25, 30])
    host = page.locator(".cv-canvas-top").bounding_box()
    box = page.locator(".cv-cmd-input")
    for line in ("SNAPMODE", "0", "OSMODE", "4133", "LINE"):
        box.fill(line)
        box.press("Enter")
        page.wait_for_timeout(120)
    until(lambda: api.state()["active"], what="the line command")
    rim = [centre[0] + 6, centre[1]]
    for aim, near in ((corner, (4, 3)), (centre, (3, -4))):
        if aim is centre:
            x, y = on_screen(page, *rim)
            page.mouse.move(host["x"] + x, host["y"] + y, steps=3)
            page.wait_for_timeout(200)
        x, y = on_screen(page, *aim)
        page.mouse.move(host["x"] + x + near[0], host["y"] + y + near[1], steps=4)
        page.wait_for_timeout(250)
        page.mouse.down()
        page.mouse.up()
        page.wait_for_timeout(250)
    page.keyboard.press("Escape")
    drawn = until(lambda: [e for e in api.entities("line")], what="the line")
    assert drawn[0]["start"][:2] == pytest.approx(corner, abs=1e-9)
    assert drawn[0]["end"][:2] == pytest.approx(centre, abs=1e-9)
