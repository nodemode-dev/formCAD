import pytest


def test_copied_objects_paste_into_another_drawing_with_their_layer_and_block_and_undo_takes_them_out(docs):
    source, target = docs(), docs()
    source.command("layer", name="Walls", color=1)
    source.set_var("CLAYER", "Walls")
    source.type("LINE", "10,20", "40,20", "")
    source.type("CIRCLE", "0,0", "3")
    line = source.entities("line")[0]["handle"]
    source.command("block", name="Bolt", handles=[source.entities("circle")[0]["handle"]], base=[0, 0])
    insert = source.entities("insert")[0]["handle"]

    source.command("copybase", handles=[line, insert], base=[10, 20])
    target.command("pasteclip", point=[100, 100])

    pasted = target.entities("line")[0]
    assert pasted["start"][:2] == pytest.approx([100, 100]) and pasted["end"][:2] == pytest.approx([130, 100])
    assert pasted["layer"] == "Walls"
    placed = target.entities("insert")[0]
    assert placed["block"] == "Bolt" and placed["position"][:2] == pytest.approx([90, 80])
    assert [c["radius"] for c in target.entities("circle")] == [3.0]

    target.undo()
    assert target.entities() == []
