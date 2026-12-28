"""Scripts as offices keep them: every option of -LAYER in one run, on one line or on many."""


def rows(doc):
    return {r["name"]: r for r in doc.snapshot()["tables"]["layers"]}


def test_a_long_layer_script_runs_to_its_end(doc):
    script = """; office layers
-LAYER
Make
A-WALL
Color 1 A-WALL
LType Continuous A-WALL
LWeight 0.5 A-WALL
New
A-DOOR,A-ROOM NAMES,TEMP
Color
Truecolor
10,20,30
A-DOOR
Color 3 "A-ROOM NAMES"
Description
Doors and frames
A-DOOR
TRansparency 40 A-DOOR
Plot No TEMP
Freeze TEMP
LOck A-DOOR
rEconcile *
MAterial Global A-DOOR
Rename
TEMP
A-NOTE
Set 0

LINE 0,0 10,0

(command "_.-LAYER" "_S" "A-WALL" "")
CIRCLE 0,0 5
"""
    doc.command("script", data=script)
    state = doc.state()
    assert not state["active"] and "script" not in state, state["history"][-5:]
    got = rows(doc)
    assert got["A-WALL"]["color"] == 1 and got["A-WALL"]["lineweight"] == 50
    assert got["A-DOOR"]["color"] == "#0A141E" and got["A-DOOR"]["locked"] and got["A-DOOR"]["transparency"] == 40
    assert got["A-DOOR"]["description"] == "Doors and frames"
    assert got["A-ROOM NAMES"]["color"] == 3
    assert "TEMP" not in got and got["A-NOTE"]["frozen"] and not got["A-NOTE"]["plot"]
    assert doc.only("line")["layer"] == "0" and doc.only("circle")["layer"] == "A-WALL"


def test_a_layer_mistake_names_its_line_and_the_script_goes_on(doc):
    doc.command("script", data="LINE 0,0 1,0\n\n-LAYER\nColor 1 NOPE\nColor banana\nMake GOOD\n\nCIRCLE 0,0 2\n")
    state = doc.state()
    said = "\n".join(state["history"])
    assert "line 4: Cannot find layer \"NOPE\"." in said
    assert "line 5: Invalid color." in said
    assert "GOOD" in rows(doc) and doc.only("circle")["layer"] == "GOOD"


def test_an_unknown_command_stops_the_script_at_its_line(doc):
    doc.command("script", data="LINE 0,0 1,0\n\nFROBNICATE\nCIRCLE 0,0 2\n")
    assert "stopped at line 3" in "\n".join(doc.state()["history"])
    doc.type("RESUME")
    assert doc.kinds() == {"line": 1, "circle": 1}


def test_layer_options_on_one_typed_line(doc):
    doc.type("-LAYER", "N A,B C 2 A OFF B ")
    got = rows(doc)
    assert got["A"]["color"] == 2 and not got["B"]["on"] and doc.idle()
