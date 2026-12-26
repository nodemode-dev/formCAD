import os
import json
from test_small_screens import screen, project, area, write_set
from PIL import Image
OUT = os.environ.get("SHOTS", "/tmp/s14")
def test_shots(screen, api, tmp_path):
    page, (w, h) = screen, screen.size
    os.makedirs(OUT, exist_ok=True)
    got = []
    def shot(n):
        page.wait_for_timeout(500); p = "%s/%dx%d-%s.png" % (OUT, w, h, n); page.screenshot(path=p); got.append(p)
    page.evaluate("async () => { const s=window.formcadShell; const d=await s.docStore.create(); await s.docStore.activate?.(d.id); }")
    api.post("/api/docs/%s/command" % page.evaluate("()=>window.formcadShell.docStore.activeId"), {"command": "rectang", "args": {"first": [0,0], "other": [400,250]}})
    page.evaluate("()=>window.formcadShell.commands.run('zoom-fit')"); shot("1draft")
    page.evaluate("async () => { await window.formcadShell.docStore.create('part'); await window.formcadShell.view3d().with3d(() => {}); }"); page.wait_for_timeout(800); shot("2part")
    page.evaluate("() => window.formcadShell.commands.run('dx-push')"); shot("3push")
    project(page, api, "House"); area(page, "model"); shot("4build")
    area(page, "site"); shot("5site")
    doc = project(page, api, "Review")
    api.post("/api/docs/%s/review/sets" % doc, {"path": str(write_set(tmp_path / "set.pdf", 6, 12))})
    area(page, "review"); page.wait_for_timeout(2500); shot("6review")
    page.locator(".cv-brand").evaluate("(b)=>b.click()"); shot("7home")
    ims = [Image.open(p) for p in got]
    cols = 4 if h > w else 2
    rows = -(-len(ims)//cols)
    sheet = Image.new("RGB", (cols*(w+8), rows*(h+8)), "red")
    for i, m in enumerate(ims): sheet.paste(m, ((i%cols)*(w+8), (i//cols)*(h+8)))
    sheet.save("%s/all-%dx%d.png" % (OUT, w, h))
