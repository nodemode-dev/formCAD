from app.demos.courses.kit import Course, Desk, Lesson, LessonError, Step

CORNERS = ((0, 0), (8000, 0), (8000, 6000), (0, 6000))


def lowest(d: Desk) -> str:
    return min(d.get("/building")["storeys"], key=lambda s: s["elevation"])["id"]


def add(d: Desk, **what) -> dict:
    return d.post("/building/elements", what)


def ring(d: Desk, storey: str = "") -> None:
    for a, b in zip(CORNERS, CORNERS[1:] + CORNERS[:1]):
        add(d, kind="wall", start=list(a), end=list(b), storey=storey or lowest(d))


def long_wall(d: Desk) -> str:
    walls = d.building("wall")
    if not walls:
        raise LessonError("There is no wall yet. Draw one first.")
    return max(walls, key=lambda w: w["length_m"])["id"]


def over_walls(kind: str, **more):
    def do(d: Desk) -> None:
        d.post("/building/from-walls", {"kind": kind, "storey": lowest(d), **more})
    return do


def openings(d: Desk) -> None:
    wall = long_wall(d)
    add(d, kind="door", host=wall, at=2000)


def window(d: Desk) -> None:
    add(d, kind="window", host=long_wall(d), at=5500)


def ifc(d: Desk) -> None:
    d.post("/building/export", {"path": d.target("My first house.ifc")})


HOUSE = Lesson(
    "house", "A house in five minutes", "Walls, a floor, a door, a window and a roof.",
    template="bim", name="My first house", area="model",
    steps=(
        Step("Draw the walls", "Choose Wall and click a first corner. Point to the right, type 8000 and press Enter; go on with 6000, 8000 and 6000 until the outline is closed. Press Escape.",
             lambda d: len(d.building("wall")) >= 4, ring, ("8000", "6000", "8000", "6000"), "p16-draw-wall", tuple((x, y, 0) for x, y in CORNERS + CORNERS[:1])),
        Step("Add the floor", "In the Building model panel choose Floor from walls and click inside the house. Drawing a slab corner by corner works too.",
             lambda d: bool(d.building("slab")), over_walls("slab"), (), "tool:wallfloor", ((4000, 3000, 0),)),
        Step("Put in a door", "Choose Door and click the long wall where it belongs. The wall opens by itself.",
             lambda d: bool(d.building("door")), openings, (), "p16-draw-door", ((2000, 0, 0),)),
        Step("Put in a window", "Choose Window and click the same wall further along.",
             lambda d: bool(d.building("window")), window, (), "p16-draw-window", ((5500, 0, 1000),)),
        Step("Cover it with a roof", "Click a wall. In the Picked element panel, under Floor, ceiling or roof from walls, set Make to Roof and press From all walls. Roof shape is set in the Building model panel.",
             lambda d: bool(d.building("roof")), over_walls("roof", roof="gable"), (), "panel:bimpick#From all walls", ((4000, 3000, 3000),)),
    ))


def plain_house(d: Desk) -> None:
    ring(d)
    over_walls("slab")(d)
    openings(d)
    window(d)
    add(d, kind="wall", start=[5000, 0], end=[5000, 6000], storey=lowest(d), thickness=100)
    add(d, kind="door", host=d.building("wall")[-1]["id"], at=3000)


def rooms(d: Desk) -> None:
    d.post("/building/spaces", {"storey": lowest(d)})


def names(d: Desk) -> list:
    table = d.get("/building/schedules/space")
    at = [c["key"] for c in table["columns"]].index("name")
    return sorted(str(r["cells"][at]) for r in table["rows"])


def name_rooms(d: Desk) -> None:
    for e, name in zip(sorted(d.building("space"), key=lambda e: e["id"]), ("Living room", "Bedroom")):
        d.patch("/building/elements/%s" % e["id"], {"name": name})


def door_widths(d: Desk) -> list:
    with d.doc.lock:
        from app.building import model as M

        return sorted(e["width"] for e in M.header(d.doc.drawing)["elements"].values() if e["kind"] == "door")


def wide_door(d: Desk) -> None:
    d.patch("/building/schedules/door", {"id": d.building("door")[0]["id"], "key": "width", "value": 1000})


def room_list(d: Desk) -> None:
    d.post("/building/schedules/space/export", {"path": d.target("Rooms.xlsx")})


ROOMS = Lesson(
    "rooms", "Rooms and lists", "Find the rooms, name them, change a door in its list and export the areas.",
    template="bim", name="Rooms and lists", area="data", setup=plain_house,
    steps=(
        Step("Find the rooms", "Open the Building model panel and press Spaces from walls. Every closed room gets a number and an area.",
             lambda d: len(d.building("space")) >= 2, rooms, (), "panel:bimbuild#Spaces from walls"),
        Step("Name the rooms", "In the Building data panel set Schedule to Spaces and type a name for each room in the list.",
             lambda d: names(d) != d.mark.get("was"), name_rooms, ("Living room", "Bedroom"), "panel:bimdata", mark=names),
        Step("Make a door wider", "Set Schedule to Doors and type 1000 as the width of a door. The model follows the list.",
             lambda d: door_widths(d) != d.mark.get("was"), wide_door, ("1000",), "panel:bimdata", mark=door_widths),
        Step("Export the room list", "Set Schedule to Spaces again and press Export. The areas arrive in a spreadsheet.",
             lambda d: bool(d.files(".xlsx", ".csv")), room_list, (), "panel:bimdata#Export...", writes=True),
    ))


def full_house(d: Desk) -> None:
    plain_house(d)
    over_walls("roof", roof="gable")(d)
    rooms(d)


def sheets(d: Desk) -> list:
    return d.get("/sheets")["sheets"]


def views(d: Desk) -> list:
    return d.get("/sheets")["views"]


def sheet_set(d: Desk) -> None:
    d.post("/sheets/auto", {})


def cut(d: Desk) -> None:
    d.post("/sheets/views", {"type": "section", "p0": [3000, -2000], "p1": [3000, 8000], "scale": 50, "name": "Cross section"})


def publish(d: Desk) -> None:
    d.post("/sheets/publish", {"format": "pdf", "path": d.target("My first house.pdf")})


SHEETS = Lesson(
    "sheets", "Plans, sections and sheets", "Let the model draw its own plans, sections and elevations, and publish them.",
    template="bim", name="Sheets of a house", area="sheets", setup=full_house,
    steps=(
        Step("Make the sheet set", "Open the Sheets panel and press Make sheet set. Plans, elevations, a section and lists come straight from the model.",
             lambda d: bool(sheets(d)), sheet_set, (), "panel:bimsheets#Make sheet set"),
        Step("Add a section of your own", "Set Add a view to Section, type the section line below and press Add view to this sheet.",
             lambda d: sum(v["type"] == "section" for v in views(d)) > (d.mark.get("was") or 0), cut, ("3000,-2000; 3000,8000",), "panel:bimsheets#Add view to this sheet", mark=lambda d: sum(v["type"] == "section" for v in views(d))),
        Step("Publish the set", "Choose PDF, one file and press Publish. Change the model later and publish again: every sheet follows.",
             lambda d: bool(d.files(".pdf")), publish, (), "panel:bimsheets#Publish...", writes=True),
    ))

COURSE = Course("building", "Buildings", "Draw a house, name its rooms, and let it draw its own plans and lists.",
                "You have a house, a room list with areas and a set of sheets that follow every change. Export the model as IFC to share it.", (HOUSE, ROOMS, SHEETS))
