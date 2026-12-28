import json
import zipfile


def test_a_project_of_a_newer_version_says_so_when_it_opens(docs, tmp_path, engine):
    doc = docs()
    doc.type("LINE", "0,0", "30,40", "")
    path = tmp_path / "a.fcad"
    doc.save(path)
    doc.close(force=False)
    said = engine.post("/api/docs/open", {"path": str(path)})
    assert "notice" not in said
    engine.post("/api/docs/%s/close" % said["id"], {"force": True})
    with zipfile.ZipFile(path) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    man = json.loads(parts["manifest.json"])
    man["app"]["version"] = "99.1.0"
    parts["manifest.json"] = json.dumps(man).encode()
    with zipfile.ZipFile(path, "w") as z:
        for name, data in parts.items():
            z.writestr(name, data)
    assert "FormCAD 99.1.0" in engine.post("/api/docs/open", {"path": str(path)})["notice"]
