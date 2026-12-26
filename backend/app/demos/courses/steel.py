import os

from app.demos.courses.kit import Course, Desk, Lesson, Step

CONCRETE = {"kind": "rect", "w": 300, "d": 500}
SQUARE = ((0, 0), (6000, 0), (6000, 6000), (0, 6000))


def add(d: Desk, **what) -> dict:
    return d.post("/building/elements", what)


def columns(d: Desk) -> None:
    for at in ([0, 0], [6000, 0], [0, 6000], [6000, 6000]):
        add(d, kind="column", at=at, height=4000, profile="HEA200", material="Steel S355")


def beams(d: Desk) -> None:
    for a, b in (((0, 0), (6000, 0)), ((6000, 0), (6000, 6000)), ((6000, 6000), (0, 6000)), ((0, 6000), (0, 0))):
        add(d, kind="beam", start=list(a), end=list(b), z=4000, profile="IPE300", material="Steel S355")


def connect(d: Desk) -> None:
    d.post("/building/steel/autopilot", {})


def numbered(d: Desk) -> bool:
    return bool(d.get("/building/steel/marks").get("numbered"))


def number(d: Desk) -> None:
    d.post("/building/steel/marks", {})


def parts_list(d: Desk) -> None:
    d.post("/building/steel/lists/export", {"path": d.target("Steel list.xlsx")})


FRAME = Lesson(
    "frame", "A steel frame", "Columns on a grid, beams between them, and every joint made in one step.",
    template="steel", name="Steel frame", area="steel",
    steps=(
        Step("Place four columns", "Choose Column and click four crossings of the grid that make a square. Press Escape when they stand.",
             lambda d: len(d.building("column")) >= 4, columns, (), "tr-column", ((0, 0, 0), (6000, 0, 0), (6000, 6000, 0), (0, 6000, 0))),
        Step("Join them with beams", "Choose Beam. Every beam takes two clicks, on one column and on the next. Go all the way round, so that four beams stand at the top.",
             lambda d: len(d.building("beam")) >= 4, beams, (), "tr-beam", tuple((x, y, 4000) for a, b in zip(SQUARE, SQUARE[1:] + SQUARE[:1]) for x, y in (a, b))),
        Step("Connect every joint", "Choose Connections and press Connect every joint. Plates, bolts, welds and base plates appear, and the beams are cut to fit.",
             lambda d: bool(d.building("connection")), connect, (), "panel:bimsteel#Connect every joint"),
    ))


def frame(d: Desk) -> None:
    columns(d)
    beams(d)
    connect(d)


def shop_sheets(d: Desk) -> None:
    d.post("/building/steel/part-sheets", {})


def nc_files(d: Desk) -> None:
    d.post("/building/steel/nc1", {"folder": os.path.dirname(d.target("part.nc1"))})


SHOP = Lesson(
    "shop", "Drawings and files for the shop", "Number the parts, draw them, and write the lists and machine files.",
    template="steel", name="Shop data", area="steel", setup=frame,
    steps=(
        Step("Number the parts", "Choose Shop and Site and press Number the parts. Equal parts share a mark, so the shop makes them together.",
             numbered, number, (), "panel:bimsteel#Number the parts"),
        Step("Draw the parts", "Press Draw every part and member. Every plate and member gets a sheet with its holes and sizes.",
             lambda d: bool(d.get("/sheets")["sheets"]), shop_sheets, (), "panel:bimsteel#Draw every part and member"),
        Step("Export the steel list", "Press Export project lists. You get members, plates and bolts with their weights.",
             lambda d: bool(d.files(".xlsx", ".csv")), parts_list, (), "panel:bimsteel#Export project lists...", writes=True),
        Step("Write the machine files", "Press Export NC1 and choose a folder. A beam line or a plate cutter reads one file for each mark.",
             lambda d: bool(d.files(".nc1")), nc_files, (), "panel:bimsteel#Export NC1...", writes=True),
    ))


def beam(d: Desk) -> None:
    add(d, kind="beam", start=[0, 0], end=[5000, 0], z=3000, material="Concrete", profile=CONCRETE)


def bars(d: Desk) -> None:
    host = next(e for e in d.building("beam"))
    d.post("/building/steel/rebar/place", {"host": host["id"]})


def metres(d: Desk) -> float:
    return round(float(d.get("/building/steel/schedule")["total_m"]), 3)


def longer(d: Desk) -> None:
    d.patch("/building/elements/%s" % d.building("beam")[0]["id"], {"end": [6500, 0]})


def bar_list(d: Desk) -> None:
    d.post("/building/steel/schedule/export", {"path": d.target("Bending schedule.xlsx")})


BARS = Lesson(
    "bars", "Bars in a concrete beam", "Place a cage, make the beam longer and see the bars follow.",
    template="steel", name="Reinforced beam", area="steel", setup=beam,
    steps=(
        Step("Place the bars", "Click the beam, choose Bars and press Place bars in the host. Main bars and links come with their cover.",
             lambda d: bool(d.building("rebar")), bars, (), "panel:bimsteel#Place bars in the host", ((2500, 0, 3000),)),
        Step("Make the beam longer", "Choose the tab Model, then Plan. Click the beam and drag the square at its right end further to the right. The bars follow.",
             lambda d: metres(d) > (d.mark.get("was") or 0) + 0.1, longer, (), "area:model", ((5000, 0, 3000), (6500, 0, 3000)), mark=metres),
        Step("Export the bending schedule", "Under Bars press Export schedule. It lists every shape with its length, number and weight.",
             lambda d: bool(d.files(".xlsx", ".csv")), bar_list, (), "panel:bimsteel#Export schedule...", writes=True),
    ))

COURSE = Course("steel", "Steel and rebar", "Build a frame, connect it, reinforce a beam and write the files for the shop.",
                "You have a connected frame with marks, shop drawings, machine files and a bending schedule. Your own grid and sections work the same way.", (FRAME, SHOP, BARS))
