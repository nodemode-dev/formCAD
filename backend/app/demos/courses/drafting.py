from app.demos.courses.kit import Course, Desk, Lesson, Step, box, near, size

PLAN_VIEW = {"x": 3000, "y": 2000, "height": 6400}
PLATE_VIEW = {"x": 70, "y": 40, "height": 150}
SHEET_VIEW = {"x": 210, "y": 148.5, "height": 340}
PLAN_VARS = {"DIMSCALE": 50, "TEXTSIZE": 150}


def loops(d: Desk) -> list:
    return [e for e in d.ents("lwpolyline") if e.closed and len(e.vertices) > 2]


def inside(a, b) -> bool:
    return a[0] > b[0] and a[1] > b[1] and a[2] < b[2] and a[3] < b[3]


def walls(d: Desk) -> tuple:
    """The outside and the inside of the walls, the largest pair that lies one in the other."""
    boxes = sorted(((box(e), e) for e in loops(d)), key=lambda r: -(r[0][2] - r[0][0]) * (r[0][3] - r[0][1]))
    for i, (a, outer) in enumerate(boxes):
        for b, inner in boxes[i + 1:]:
            if inside(b, a):
                return outer, inner
    return None, None


def draw_outline(d: Desk) -> None:
    d.cmd("rectang", p1=[0, 0], p2=[6000, 4000])


def draw_thickness(d: Desk) -> None:
    b = box(loops(d)[0])
    d.cmd("offset", handle=loops(d)[0].handle, distance=200, side=[(b[0] + b[2]) / 2, (b[1] + b[3]) / 2])


def draw_partition(d: Desk) -> None:
    b = box(walls(d)[1])
    x = b[0] + 0.6 * (b[2] - b[0])
    d.cmd("line", points=[[x, b[1]], [x, b[3]]])


def dim_long(d: Desk) -> None:
    b = box(walls(d)[0] or loops(d)[0])
    d.cmd("dimlinear", **{"from": [b[0], b[1]], "to": [b[2], b[1]], "location": [(b[0] + b[2]) / 2, b[1] - 500]})


def dim_short(d: Desk) -> None:
    b = box(walls(d)[0] or loops(d)[0])
    d.cmd("dimlinear", **{"from": [b[0], b[1]], "to": [b[0], b[3]], "location": [b[0] - 500, (b[1] + b[3]) / 2]})


def name_room(d: Desk) -> None:
    b = box(walls(d)[1] or loops(d)[0])
    d.cmd("mtext", point=[b[0] + 400, (b[1] + b[3]) / 2], contents="Studio")


def plan_pdf(d: Desk) -> None:
    d.cmd("export", path=d.target("My first plan.pdf"))


PLAN = Lesson(
    "plan", "Draw a small plan", "Walls, a partition, dimensions and a room name, then a file to send.",
    name="My first plan", view=PLAN_VIEW, vars=PLAN_VARS,
    steps=(
        Step("Draw the outside of the walls", "Choose Rectangle, then type the two corners below. Clicking two corners works too. Units are millimetres.",
             lambda d: len(loops(d)) > 0, draw_outline, ("0,0", "6000,4000"), "x:rectang", ((0, 0), (6000, 4000))),
        Step("Give the walls a thickness", "Choose Offset and type 200. Click the outline, then click anywhere inside it. Press Enter to finish.",
             lambda d: walls(d)[0] is not None, draw_thickness, ("200",), "x:offset", ((3000, 0), (3000, 2000))),
        Step("Divide the room", "Choose Line and type the two points below, then press Enter once more to stop. That is a partition.",
             lambda d: any(e.kind == "line" or not e.closed for e in d.ents("line", "lwpolyline")), draw_partition, ("3600,200", "3600,3800"), "x:line", ((3600, 200), (3600, 3800))),
        Step("Dimension the long side", "Choose Linear Dimension. Click the two lower corners of the outline, then click below it to place the number.",
             lambda d: len(d.ents("dimension")) > 0, dim_long, ("0,0", "6000,0", "3000,-500"), "x:dimlinear", ((0, 0), (6000, 0), (3000, -500))),
        Step("Dimension the short side", "The same again for the two left corners, placed to the left of the plan.",
             lambda d: len(d.ents("dimension")) > 1, dim_short, ("0,0", "0,4000", "-500,2000"), "x:dimlinear", ((0, 0), (0, 4000), (-500, 2000))),
        Step("Name a room", "Choose Multiline Text, click two corners of a box inside the plan, type a name and press OK.",
             lambda d: len(d.ents("mtext", "text")) > 0, name_room, (), "x:mtext", ((600, 2400), (3000, 1600))),
        Step("Export it", "Choose Export and give the file a name ending in .pdf to print or send it, or .dxf for another program.",
             lambda d: bool(d.files(".pdf", ".dxf", ".dwg", ".svg", ".png")), plan_pdf, (), "x:export", writes=True),
    ))


def plate(d: Desk) -> None:
    d.cmd("rectang", p1=[0, 0], p2=[120, 80])
    d.cmd("circle", center=[20, 20], radius=6)


def rounded(d: Desk) -> bool:
    return any(sum(1 for v in e.vertices if abs(v.get("bulge") or 0.0) > 1e-9) >= 4 for e in loops(d))


def round_corners(d: Desk) -> None:
    d.cmd("fillet", radius=10, handle=loops(d)[0].handle, polyline=True)


def holes(d: Desk) -> list:
    return d.ents("circle")


def across(d: Desk) -> None:
    b = box(loops(d)[0])
    x = (b[0] + b[2]) / 2
    d.cmd("mirror", handles=[holes(d)[0].handle], p1=[x, b[1]], p2=[x, b[3]])


def upwards(d: Desk) -> None:
    b = box(loops(d)[0])
    y = (b[1] + b[3]) / 2
    d.cmd("mirror", handles=[c.handle for c in holes(d)], p1=[b[0], y], p2=[b[2], y])


def longer(d: Desk) -> None:
    b = box(loops(d)[0])
    d.cmd("stretch", window=[[(b[0] + b[2]) / 2 + 10, b[1] - 10], [b[2] + 10, b[3] + 10]], delta=[40, 0])


def stretched(d: Desk) -> bool:
    if not loops(d):
        return False
    w = size(loops(d)[0])[0]
    right = box(loops(d)[0])[2]
    return w > 121 and sum(1 for c in holes(d) if right - c.center[0] < 60) >= 2


def dim_hole(d: Desk) -> None:
    c = holes(d)[0]
    x, y = float(c.center[0]), float(c.center[1])
    d.cmd("dimdiameter", handle=c.handle, pick=[x + c.radius, y], location=[x - 40, y - 40])


PLATE = Lesson(
    "plate", "Change a plate", "Round corners, mirror holes and make the plate longer without drawing it again.",
    name="Plate", view=PLATE_VIEW, setup=plate, vars={"DIMSCALE": 1.5},
    steps=(
        Step("Round all corners at once", "Choose Fillet and type the lines below: R and 10 set the radius, P rounds a whole outline. Then click the plate.",
             rounded, round_corners, ("R", "10", "P"), "x:fillet", ((60, 0),)),
        Step("Mirror the hole across", "Choose Mirror, click the edge of the hole and press Enter. Type the two points of the middle line, then press Enter to keep the first hole.",
             lambda d: len(holes(d)) >= 2, across, ("60,0", "60,80"), "x:mirror", ((26, 20), (60, 0), (60, 80))),
        Step("Mirror both holes up", "The same again: Mirror, click both holes, Enter, the two points below and Enter once more.",
             lambda d: len(holes(d)) >= 4, upwards, ("0,40", "120,40"), "x:mirror", ((26, 20), (106, 20), (0, 40), (120, 40))),
        Step("Make the plate 40 longer", "Choose Stretch. Drag a window from the upper right to the lower left over the right half, press Enter, then type the two points below. The holes go along.",
             stretched, longer, ("0,0", "40,0"), "x:stretch", ((130, 95), (70, -15), (0, 0), (40, 0))),
        Step("Write the size of the hole", "Choose Diameter Dimension, click a hole and place the number outside the plate.",
             lambda d: any(e.dim_type == "diameter" for e in d.ents("dimension")), dim_hole, (), "x:dimdiameter", ((26, 20), (-20, -20))),
    ))


def two_walls(d: Desk) -> None:
    draw_outline(d)
    draw_thickness(d)


def has_layer(d: Desk) -> bool:
    return any(str(l["name"]).lower() == "walls" for l in d.get("/layers")["layers"])


def make_layer(d: Desk) -> None:
    d.cmd("layer.new", name="Walls", color=1)


def to_layer(d: Desk) -> None:
    d.cmd("chprop", handles=[e.handle for e in loops(d)], layer="Walls")


def fill_walls(d: Desk) -> None:
    d.cmd("hatch", handles=[e.handle for e in walls(d)], pattern="ANSI31", scale=50)


def doors(d: Desk) -> list:
    return [e for e in d.ents("insert") if e.block.lower() == "door"]


def put_doors(d: Desk) -> None:
    for x in (1000, 3500):
        d.cmd("insert", name="Door", point=[x, 200])


def door_lines(d: Desk) -> None:
    d.cmd("line", points=[[7000, 0], [7000, 900]])
    d.cmd("arc", center=[7000, 0], start=[7900, 0], end=[7000, 900])


def walls_and_door(d: Desk) -> None:
    two_walls(d)
    door_lines(d)


def block_from_door(d: Desk) -> None:
    d.cmd("block", name="Door", base=[7000, 0], mode="convert", handles=[e.handle for e in d.ents("line", "arc")])


LAYERS = Lesson(
    "layers", "Layers, hatches and blocks", "Put walls on a layer of their own, fill them and reuse one door everywhere.",
    name="Layers and blocks", view={"x": 3900, "y": 2000, "height": 6400}, setup=walls_and_door, vars=PLAN_VARS,
    steps=(
        Step("Make a layer for the walls", "Open Layers, press the plus button and name the new layer Walls. A layer gives everything on it one colour and one switch.",
             has_layer, make_layer, ("Walls",), "x:layer"),
        Step("Put the walls on it", "Click both outlines of the walls, then choose Walls as their layer in the Properties panel.",
             lambda d: walls(d)[0] is not None and all(e.layer.lower() == "walls" for e in walls(d)), to_layer, (), "panel:properties", ((3000, 0), (3000, 200))),
        Step("Fill the walls", "Choose Hatch and type 50 for Scale. Press Add: Pick points, click between the two outlines and press Enter, then press OK.",
             lambda d: len(d.ents("hatch")) > 0, fill_walls, ("50",), "x:hatch", ((3000, 100),)),
        Step("Turn the door into a block", "In the Draw menu choose Block, Make and name it Door. Its base point is the hinge below; its objects are the line and the arc on the right.",
             lambda d: len(doors(d)) > 0 or any(b["name"].lower() == "door" for b in d.get("/blocks")["blocks"]), block_from_door, ("Door", "7000,0"), "x:block", ((7000, 0), (7900, 0))),
        Step("Place the door twice", "In the Insert menu choose Block, pick Door, press Insert and give the first point below. Enter, pressed three times, keeps its size and angle. Do the same for the second. Change the block later and every door follows.",
             lambda d: len(doors(d)) >= 2, put_doors, ("1000,200", "3500,200"), "x:insert", ((1000, 200), (3500, 200))),
    ))


def sheet(d: Desk) -> str:
    return d.space if d.space.startswith("layout:") else "layout:Layout1"


def ports(d: Desk) -> list:
    return [e for e in d.ents("viewport", space=sheet(d))]


def finished_plan(d: Desk) -> None:
    for step in PLAN.steps[:-1]:
        step.do(d)
    d.cmd("setvar", name="TEXTSIZE", value=5)


def go_sheet(d: Desk) -> None:
    d.cmd("layout.set", name="Layout1")


def cut_window(d: Desk) -> None:
    d.cmd("mview", corners=[[30, 60], [230, 240]])


def scale_window(d: Desk) -> None:
    d.cmd("viewport.set", handle=ports(d)[0].handle, scaleText="1:50")


def scaled(d: Desk) -> bool:
    return any(near(e.scale, 50, 1e-3) for e in ports(d))


def sheet_title(d: Desk) -> None:
    d.cmd("text", point=[250, 260], height=5, text="Studio plan, 1:50")


def sheet_pdf(d: Desk) -> None:
    d.cmd("export", path=d.target("Studio plan.pdf"))


SHEET = Lesson(
    "sheet", "A sheet at a true scale", "Show the plan on an A3 sheet at 1:50, add a title and plot it.",
    name="Plan on a sheet", view=PLAN_VIEW, setup=finished_plan, vars=PLAN_VARS,
    steps=(
        Step("Go to the sheet", "Click the tab Layout1 below the drawing. The model is what you drew at full size; a layout is the paper it is shown on.",
             lambda d: d.space.startswith("layout:"), go_sheet, (), "tab:Layout1"),
        Step("Open a window onto the plan", "Type MVIEW in the command line and give the two corners below, each followed by Enter.",
             lambda d: len(ports(d)) > 0, cut_window, ("MVIEW", "30,60", "230,240"), "", ((30, 60), (230, 240))),
        Step("Set its scale to 1:50", "Click the edge of the window. Its scale stands below the sheet at the right, beside the word PAPER: click it and choose 1:50. One millimetre on paper is then 50 in the building.",
             scaled, scale_window, ("1:50",), "layout:scale", ((30, 150),)),
        Step("Write the title", "Choose Multiline Text, click two corners of a box at the upper right of the sheet, type the name of the plan and press OK.",
             lambda d: len(d.ents("mtext", "text", space=sheet(d))) > 0, sheet_title, (), "x:mtext", ((250, 270), (380, 250))),
        Step("Make the PDF", "Choose Plot or Export and save the sheet as a PDF. A ruler on the print shows the true size.",
             lambda d: bool(d.files(".pdf")), sheet_pdf, (), "x:plot", writes=True),
    ))

COURSE = Course("plan", "Drafting", "Draw a plan, change it, use layers and blocks, and plot it to scale.",
                "You have a dimensioned plan, a block of your own and a PDF at 1:50. Those are the everyday steps of every drawing.", (PLAN, PLATE, LAYERS, SHEET))
