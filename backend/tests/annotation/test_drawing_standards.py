def test_a_standards_fix_brings_a_layer_back_to_the_office_colour_and_undo_restores_it(docs, tmp_path):
    office, drawing = docs(), docs()
    office.command("layer", name="A-WALL", color=1)
    standard = str(tmp_path / "office.fcstandard")
    office.command("standards", action="save", path=standard, name="Office")
    drawing.command("layer", name="A-WALL", color=5)
    drawing.command("standards", action="link", standard=standard)

    def colour():
        return next(r["color"] for r in drawing.snapshot()["tables"]["layers"] if r["name"] == "A-WALL")

    found = drawing.command("standards", action="check")["result"]["problems"]
    wall = [p for p in found if "A-WALL" in p["text"]]
    assert len(wall) == 1
    drawing.command("standards", action="fix", ids=[wall[0]["id"]])
    assert colour() == 1
    assert not [p for p in drawing.command("standards", action="check")["result"]["problems"] if "A-WALL" in p["text"]]
    drawing.undo()
    assert colour() == 5
