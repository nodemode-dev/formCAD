from app.demos.courses import solids as S
from app.demos.courses.kit import Course, Desk, Lesson, Step
from app.demos.courses.parts import part_file


def bracket(d: Desk) -> None:
    """A wall hook as it hangs: its long arm reaches out and would need supports if it were printed like this."""
    ring = [[0, 0, 0], [6, 0, 0], [6, 0, 44], [46, 0, 44], [46, 0, 50], [0, 0, 50]]
    d.cmd("facedraw", plane={"origin": [0, 0, 0], "normal": [0, -1, 0], "x": [1, 0, 0]}, shapes=[{"type": "poly", "points": ring}], at=[3, 0, 20], pull=20)


def body(d: Desk) -> int:
    return S.bodies(d)[0]["handle"]


def data(d: Desk) -> dict:
    return d.get("/additive")


def profile(d: Desk) -> None:
    if not data(d)["profiles"]:
        d.post("/additive/profiles", {"name": "Standard", "settings": {}})


def plates(d: Desk) -> list:
    return data(d)["plates"]


def new_plate(d: Desk) -> None:
    profile(d)
    d.post("/additive/plates", {"bodies": [body(d)], "profile": data(d)["profiles"][0]["id"]})


def turned(d: Desk) -> bool:
    return any(i.get("orient") for p in plates(d) for i in p["items"])


def lay_down(d: Desk) -> None:
    ranked = d.post("/additive/orient", {"bodies": [body(d)]})["candidates"]
    best = next(c for c in ranked if c["rotation"] != [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0])
    d.post("/additive/plates/%s/orient" % plates(d)[0]["id"], {"bodies": [body(d)], "rotation": best["rotation"]})


def sliced(d: Desk) -> bool:
    return any(p.get("last") and not p.get("stale") for p in plates(d))


def slice_it(d: Desk) -> None:
    d.post("/additive/plates/%s/slice" % plates(d)[0]["id"], {})


def write_plate(d: Desk) -> None:
    d.post("/additive/plates/%s/export" % plates(d)[0]["id"], {"kind": "3mf", "path": d.target("Wall hook.3mf")})


HOOK = Lesson(
    "hook", "Print a wall hook", "Lay a part on the print bed, turn it so that it needs no supports, and write the file for the printer.",
    template="part", name="Wall hook", kernel=True, setup=bracket,
    steps=(
        Step("Put it on a plate", "Open the Print panel, press New profile and then New plate. The plate shows where the part will lie.",
             lambda d: bool(plates(d)), new_plate, (), "panel:additive#New plate"),
        Step("Turn it the best way", "Press Rank orientations. The list shows support volume and height for each side; choose one that lays the hook on its side and press Use.",
             turned, lay_down, (), "panel:additive#Rank orientations"),
        Step("Slice it", "Press Slice. You see the printing time, the filament and the layers.",
             sliced, slice_it, (), "panel:additive#Slice"),
        Step("Write the file for the printer", "Choose 3MF build plate for a slicer or G-code for the machine, then press Export.",
             lambda d: bool(d.files(".3mf", ".gcode")), write_plate, (), "panel:additive#Export...", writes=True),
    ))


def thin_box(d: Desk) -> None:
    S.block(d, 0, 0, 60, 40, 25)


def rounded(d: Desk) -> bool:
    return any(f["surface"] == "cylinder" for b in S.bodies(d) for f in S.shape(d, b["handle"])["faces"])


def round_uprights(d: Desk) -> None:
    d.cmd("roundedge", body=body(d), edges=[e["pid"] for e in S.edges(d, body(d), S.upright)], size=4)


def hollow(d: Desk) -> bool:
    b = S.bodies(d)[0]
    x, y, z = S.extent(b)
    return S.mass(d, b["handle"])["volume"] < 0.6 * x * y * z


def shell_it(d: Desk) -> None:
    d.cmd("shell", body=body(d), faces=[S.face(d, body(d), (0, 0, 1))[0]], value=1.6)


def chamfered(d: Desk) -> bool:
    return any(f["surface"] == "cone" or (f["surface"] == "plane" and 0.1 < abs((f.get("normal") or [0, 0, 1])[2]) < 0.99) for b in S.bodies(d) for f in S.shape(d, b["handle"])["faces"])


def foot_chamfer(d: Desk) -> None:
    low = S.edges(d, body(d), lambda e: e["curve"] == "line" and max(e["start"][2], e["end"][2]) < 1e-6)
    d.cmd("roundedge", body=body(d), edges=[low[0]["pid"]], size=0.6, kind="chamfer")


THIN = Lesson(
    "ready", "Make a part ready to print", "Round corners, an even wall and a small bevel at the foot make prints strong and clean.",
    template="part", name="Tray", kernel=True, setup=thin_box,
    steps=(
        Step("Round the upright corners", "Choose Round edge, click an upright edge, add the others with Shift, type 4 and press Enter. Round corners print faster and do not lift from the bed.",
             rounded, round_uprights, ("4",), "dx-round", ((0, 0, 12), (60, 0, 12), (60, 40, 12))),
        Step("Give it an even wall", "Press Escape to put the tool down. Click the top face, choose Shell, type 1.6 for Thickness and press OK. That is four lines of a 0.4 nozzle.",
             hollow, shell_it, ("1.6",), "pt-shell", ((30, 20, 25),)),
        Step("Bevel the foot", "Choose Chamfer edge, click a bottom edge, type 0.6 and press Enter. The first layer is pressed wide; the bevel hides it.",
             chamfered, foot_chamfer, ("0.6",), "dx-chamfer", ((30, 0, 0),)),
        Step("Export it for the slicer", "Choose Export and give the file a name ending in .3mf or .stl. A 3MF file also carries the unit.",
             lambda d: bool(d.files(".3mf", ".stl")), part_file("Tray.3mf"), (), "x:export", writes=True),
    ))

COURSE = Course("print", "3D printing", "Get a part ready, lay it on the bed the best way and write the file for the printer.",
                "You have a print file that needs no supports and a tray with walls that suit the nozzle. Check them in your slicer and print.", (THIN, HOOK))
