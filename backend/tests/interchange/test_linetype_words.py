import re


def _pattern(path, name):
    rows = path.read_text(encoding="utf-8", errors="replace").splitlines()
    pairs = [(rows[i].strip(), rows[i + 1].strip()) for i in range(0, len(rows) - 1, 2)]
    start = next(i for i, p in enumerate(pairs) if p == ("2", name) and ("0", "LTYPE") in pairs[max(0, i - 6):i])
    end = next(i for i in range(start, len(pairs)) if pairs[i][0] == "0")
    return pairs[start:end]


def test_words_inside_a_linetype_are_written_to_dxf_and_come_back(doc, docs, tmp_path):
    doc.command("linetype", contents='*PIPE,Pipe --- AB ---\nA,20,-6,["AB",Standard,S=3,R=0,X=-5.5,Y=-1.5],-1\n', load="*")
    doc.set_var("CELTYPE", "PIPE")
    doc.type("LINE", "0,0", "200,0", "")
    path = tmp_path / "pipe.dxf"
    doc.post("/interchange/export", {"path": str(path), "format": "dxf"})

    pairs = _pattern(path, "PIPE")
    assert [float(v) for c, v in pairs if c == "49"] == [20.0, -6.0, -1.0]
    assert [v for c, v in pairs if c == "9"] == ["AB"]
    assert [int(v) & 2 for c, v in pairs if c == "74"] == [0, 2, 0]
    assert [float(v) for c, v in pairs if c == "46"] == [3.0]

    plain = tmp_path / "plain.dxf"
    plain.write_text(re.sub(r"FORMCAD", "OTHERAPP", path.read_text(encoding="utf-8")), encoding="utf-8")
    back = docs.open(plain)
    letters = [r for r in back.snapshot()["tables"]["linetypes"] if r["name"] == "PIPE"][0]
    assert [e.get("text") for e in letters["elements"] if e.get("text")] == ["AB"]
