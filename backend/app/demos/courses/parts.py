from app.demos.courses import solids as S
from app.demos.courses.kit import Course, Desk, Lesson, Step


def drawing(d: Desk) -> bool:
    return d.space.startswith("sketch:")


def sketches(d: Desk) -> int:
    return len(d.features("sketch"))


def outline(d: Desk) -> bool:
    here = d.ents(space=d.space) if drawing(d) else []
    closed = any(e.kind == "lwpolyline" and e.closed for e in here)
    return closed or any(e.kind in ("circle", "ellipse") for e in here) or sum(e.kind in ("line", "arc") for e in here) > 2


def start_top(d: Desk) -> None:
    d.cmd("partsketch", plane="XY", enter=True)


def start_front(d: Desk) -> None:
    d.cmd("partsketch", plane="XZ", enter=True)


def rectangle(d: Desk) -> None:
    d.cmd("rectang", p1=[0, 0], p2=[80, 50])


def finish(d: Desk) -> None:
    d.cmd("partsketchdone")


def last_sketch(d: Desk) -> str:
    return d.features("sketch")[-1]["id"]


def pull_up(d: Desk) -> None:
    d.cmd("featextrude", sketch=last_sketch(d), params={"depth1": 12})


def body(d: Desk) -> int:
    return S.bodies(d)[0]["handle"]


def start_on_top(d: Desk) -> None:
    pid, _at = S.face(d, body(d), (0, 0, 1))
    d.cmd("partsketch", face={"body": body(d), "pid": pid}, enter=True)


def mark_hole(d: Desk) -> None:
    d.cmd("point", point=[20, 25])


def marked(d: Desk) -> bool:
    return (drawing(d) and any(e.kind in ("point", "circle") for e in d.ents(space=d.space))) or drilled(d)


def drill(d: Desk) -> None:
    d.cmd("hole", sketch=last_sketch(d), params={"diameter": 10, "end": "through"})


def drilled(d: Desk) -> bool:
    return bool(d.good("hole", "extrude_cut"))


def fillet(d: Desk, radius: float, edges: list) -> None:
    d.cmd("featadd", type="fillet", params={"radius": radius}, refs={"edges": [{"kind": "edge", "body": body(d), "pid": e["pid"]} for e in edges]})


def round_edge(d: Desk) -> None:
    e = min(S.edges(d, body(d), S.upright), key=lambda e: e["mid"][0] + e["mid"][1])
    fillet(d, 8, [e])


def depths(d: Desk) -> list:
    return [[f["id"], f["params"].get("depth1")] for f in d.good("extrude")]


def deeper(d: Desk) -> None:
    f = d.good("extrude")[0]
    d.cmd("featedit", id=f["id"], params={"depth1": 20 if f["params"].get("depth1") != 20 else 24})


def changed(d: Desk) -> bool:
    now = depths(d)
    return bool(now) and now != d.mark.get("was") and all((f.get("state") or {}).get("status") != "error" for f in d.features())


def part_file(name: str):
    def do(d: Desk) -> None:
        d.cmd("export", path=d.target(name))
    return do


def model_file(d: Desk) -> bool:
    return bool(d.files(".step", ".stp", ".stl", ".3mf", ".iges", ".igs", ".x_t", ".glb", ".obj"))


START = "Every shape begins as a flat sketch. Choose Start Sketch, then Top plane."
FINISH = "Choose Finish Sketch. The view goes back to 3D."

BRACKET = Lesson(
    "bracket", "Make a bracket", "Sketch, extrude, hole and fillet, change a size, then export it.",
    template="part", name="My first bracket", kernel=True,
    steps=(
        Step("Start a sketch", START, lambda d: drawing(d) or sketches(d) > 0, start_top, (), "pt-sketch"),
        Step("Draw the outline", "Choose Rectangle and type the two corners below, each followed by Enter. Clicking two corners works too.",
             lambda d: outline(d) or bool(d.good("extrude")), rectangle, ("0,0", "80,50"), "x:rectang", ((0, 0), (80, 50))),
        Step("Finish the sketch", FINISH, lambda d: not drawing(d) and sketches(d) > 0, finish, (), "pt-finish-sketch"),
        Step("Give it height", "Choose Extrude. The panel on the left shows the sketch; type 12 for Depth and press OK.",
             lambda d: bool(d.good("extrude")), pull_up, ("12",), "pt-extrude"),
        Step("Sketch on the top face", "Click the top face so that it lights up, then choose Start Sketch. A sketch can lie on any flat face.",
             lambda d: sketches(d) > 1, start_on_top, (), "pt-sketch", ((40, 25, 12),)),
        Step("Mark the centre of the hole", "Choose Point and click where the hole belongs, or type the point below. Press Escape when it is placed.",
             marked, mark_hole, ("20,25",), "x:point", ((20, 25),)),
        Step("Finish the sketch", "Choose Finish Sketch again.", lambda d: not drawing(d) and sketches(d) > 1, finish, (), "pt-finish-sketch"),
        Step("Drill the hole", "Choose Hole Builder. Type 10 for Diameter, set End condition to Through and press OK.",
             drilled, drill, ("10",), "pt-hole"),
        Step("Round an edge", "Click the upright edge at the left corner so that it lights up, choose Fillet, type 8 for Radius and press OK.",
             lambda d: bool(d.good("fillet")), round_edge, ("8",), "pt-fillet", ((0, 0, 6),)),
        Step("Change a size", "Double-click the extrude in the Features list, type another Depth and press OK. The hole and the rounded edge follow.",
             changed, deeper, ("20",), "panel:features", mark=depths),
        Step("Export it", "Choose Export and give the file a name ending in .step for another CAD program or .stl for a 3D printer.",
             model_file, part_file("My first bracket.step"), (), "x:export", writes=True),
    ))


def profile(d: Desk) -> None:
    d.cmd("pline", vertices=[[0, 0], [22, 0], [22, 6], [12, 10], [12, 26], [0, 26]], closed=True)


def turn(d: Desk) -> None:
    d.cmd("featrevolve", sketch=last_sketch(d))


def knob_edge(d: Desk) -> None:
    ring = [e for e in S.shape(d, body(d))["edges"] if e["curve"] == "circle" and e.get("closed")]
    top = max(ring, key=lambda e: e["mid"][2])
    fillet(d, 3, [top])


KNOB = Lesson(
    "knob", "Turn a knob", "Draw half a profile, turn it round its axis and round the top.",
    template="part", name="Knob", kernel=True,
    steps=(
        Step("Sketch on the front plane", "Choose Start Sketch, then Front plane. The upright axis of the sketch is the axis of the knob.",
             lambda d: drawing(d) or sketches(d) > 0, start_front, (), "pt-sketch"),
        Step("Draw half the profile", "Choose Polyline. Start at 0,0 and type 22,0, then 22,6, 12,10, 12,26 and 0,26, each with Enter. Type C to close it.",
             lambda d: outline(d) or bool(d.good("revolve")), profile, ("0,0", "22,0", "22,6", "12,10", "12,26", "0,26", "C"), "x:pline", ((0, 0), (22, 0), (22, 6), (12, 10), (12, 26), (0, 26))),
        Step("Finish the sketch", FINISH, lambda d: not drawing(d) and sketches(d) > 0, finish, (), "pt-finish-sketch"),
        Step("Turn it round the axis", "Choose Revolve and press OK. A full turn is 360 degrees.",
             lambda d: bool(d.good("revolve")), turn, (), "pt-revolve"),
        Step("Round the top", "Click the round edge at the top, choose Fillet, type 3 for Radius and press OK.",
             lambda d: bool(d.good("fillet")), knob_edge, ("3",), "pt-fillet", ((12, 0, 26),)),
        Step("Export it", "Choose Export and give the file a name ending in .step or .stl.",
             model_file, part_file("Knob.step"), (), "x:export", writes=True),
    ))


def housing(d: Desk) -> None:
    start_top(d)
    d.cmd("rectang", p1=[0, 0], p2=[90, 60])
    finish(d)
    d.cmd("featextrude", sketch=last_sketch(d), params={"depth1": 30})


def round_corners(d: Desk) -> None:
    fillet(d, 6, S.edges(d, body(d), S.upright))


def hollow(d: Desk) -> None:
    d.cmd("featadd", type="shell", params={"thickness": 2.5}, refs={"faces": [{"kind": "face", "body": body(d), "pid": S.face(d, body(d), (0, 0, 1))[0]}]})


HOUSING = Lesson(
    "housing", "Hollow out a housing", "Round the corners of a block and make it a shell with an even wall.",
    template="part", name="Housing", kernel=True, setup=housing,
    steps=(
        Step("Round the four corners", "Hold Shift and click the three upright edges you can see; turn the view with the middle mouse button to add the one behind. Then choose Fillet, type 6 for Radius and press OK.",
             lambda d: bool(d.good("fillet")), round_corners, ("6",), "pt-fillet", ((0, 0, 15), (90, 0, 15), (90, 60, 15))),
        Step("Make it hollow", "Click the top face, choose Shell, type 2.5 for Thickness and press OK. The clicked face stays open.",
             lambda d: bool(d.good("shell")), hollow, ("2.5",), "pt-shell", ((45, 30, 30),)),
        Step("Make the wall thicker", "Double-click the shell in the Features list, type 3 for Thickness and press OK.",
             lambda d: bool(d.good("shell")) and [f["params"].get("thickness") for f in d.good("shell")] != d.mark.get("was"),
             lambda d: d.cmd("featedit", id=d.good("shell")[0]["id"], params={"thickness": 3 if d.good("shell")[0]["params"].get("thickness") != 3 else 2}), ("3",), "panel:features",
             mark=lambda d: [f["params"].get("thickness") for f in d.good("shell")]),
        Step("Export it", "Choose Export and give the file a name ending in .step for another CAD program or .stl for a 3D printer.",
             model_file, part_file("Housing.step"), (), "x:export", writes=True),
    ))

COURSE = Course("bracket", "Parts", "Sketch, extrude, turn, hollow out and change parts that remember every size.",
                "You have three parts that follow every change of size, and files other programs can open. Double-click any feature to go on with them.", (BRACKET, KNOB, HOUSING))
