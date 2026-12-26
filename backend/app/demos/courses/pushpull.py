from app.demos.courses import solids as S
from app.demos.courses.kit import Course, Desk, Lesson, Step


def solids(d: Desk) -> list:
    return S.bodies(d)


def first(d: Desk) -> int:
    return solids(d)[0]["handle"]


def biggest(d: Desk) -> dict:
    return max(solids(d), key=lambda b: S.extent(b)[0] * S.extent(b)[1] * S.extent(b)[2])


def volumes(d: Desk) -> list:
    return sorted(round(S.mass(d, b["handle"])["volume"], 3) for b in solids(d))


def drawings(d: Desk) -> list:
    return d.get("/direct")["drawings"]


def ground_rect(d: Desk) -> None:
    d.cmd("facedraw", plane=S.GROUND, shapes=[{"type": "poly", "points": [[0, 0, 0], [120, 0, 0], [120, 80, 0], [0, 80, 0]]}])


def raise_it(d: Desk) -> None:
    row = drawings(d)[-1]
    d.cmd("facepull", sketch=row["id"], at=[60, 40, 0], distance=50)


def rim(d: Desk) -> None:
    h = first(d)
    pid, at = S.face(d, h, (0, 0, 1))
    x, y, _z = S.extent(solids(d)[0])
    z = at[2]
    ring = [[at[0] - x / 2 + 3, at[1] - y / 2 + 3, z], [at[0] + x / 2 - 3, at[1] - y / 2 + 3, z], [at[0] + x / 2 - 3, at[1] + y / 2 - 3, z], [at[0] - x / 2 + 3, at[1] + y / 2 - 3, z]]
    d.cmd("facedraw", body=h, face=pid, shapes=[{"type": "poly", "points": ring}])


def push_in(d: Desk) -> None:
    b = solids(d)[0]
    m, z = S.middle(b), b["summary"]["bbox"][5]
    d.cmd("facepull", sketch=drawings(d)[-1]["id"], at=[m[0], m[1], z], distance=-(S.extent(b)[2] - 3))


def is_hollow(d: Desk) -> bool:
    if not solids(d):
        return False
    b = biggest(d)
    x, y, z = S.extent(b)
    return S.mass(d, b["handle"])["volume"] < 0.6 * x * y * z


def soften(d: Desk) -> None:
    h = first(d)
    x, y, z = S.extent(solids(d)[0])
    outer = [e for e in S.edges(d, h, S.upright) if abs(abs(e["start"][2] - e["end"][2]) - z) < 1e-6]
    d.cmd("roundedge", body=h, edges=[e["pid"] for e in outer], size=5)


def rounder(d: Desk) -> bool:
    return any(f["surface"] == "cylinder" for b in solids(d) for f in S.shape(d, b["handle"])["faces"])


def second_box(d: Desk) -> None:
    x = biggest(d)["summary"]["bbox"][3] + 20
    S.block(d, x, 0, 120, 80, 3)


def box_stl(d: Desk) -> None:
    d.cmd("export", path=d.target("Box with a lid.stl"))


def model_file(d: Desk) -> bool:
    return bool(d.files(".stl", ".3mf", ".step", ".stp", ".glb", ".obj"))


BOX = Lesson(
    "box", "A box with a lid", "Draw a rectangle on the ground, pull it up, push the inside down and add a lid.",
    template="part", name="Box with a lid", kernel=True,
    steps=(
        Step("Draw on the ground", "Choose Rectangle in the list on the right. Click a corner on the ground, move the pointer, type 120,80 and press Enter.",
             lambda d: bool(drawings(d)) or bool(solids(d)), ground_rect, ("120,80",), "dx-rect", ((0, 0, 0), (120, 80, 0))),
        Step("Pull it up", "Push or pull faces is on by itself after drawing; choose it only when it is not lit. Click the rectangle, type 50 and press Enter.",
             lambda d: bool(solids(d)) and S.extent(biggest(d))[2] > 5, raise_it, ("50",), "dx-push", ((60, 40, 0), (60, 40, 50))),
        Step("Draw the rim", "Choose Offset outline, click the top face, type 3 and press Enter. The line inside is the edge of the wall.",
             lambda d: is_hollow(d) or bool(drawings(d)), rim, ("3",), "dx-offset", ((60, 40, 50), (30, 40, 50))),
        Step("Push the inside down", "With Push or pull faces lit, click the area inside the rim, type -47 and press Enter. A floor of 3 stays.",
             is_hollow, push_in, ("-47",), "dx-push", ((60, 40, 50), (60, 40, 3))),
        Step("Round the outside corners", "Choose Round edge, click an upright corner, type 5 and press Enter. Shift adds more edges.",
             rounder, soften, ("5",), "dx-round", ((0, 0, 25), (120, 0, 25), (120, 80, 25))),
        Step("Add the lid beside it", "Choose Rectangle and draw a second one of 120,80 on the ground behind the box, clear of its walls. Then click it, type 3 and press Enter.",
             lambda d: len(solids(d)) > 1, second_box, ("120,80", "3"), "dx-rect", ((0, 200, 0), (120, 280, 0))),
        Step("Send it to a printer", "Choose Export and give the file a name ending in .stl or .3mf.",
             model_file, box_stl, (), "x:export", writes=True),
    ))


def house_box(d: Desk) -> None:
    S.block(d, 0, 0, 8000, 6000, 2800)


def gable(d: Desk) -> None:
    b = biggest(d)["summary"]["bbox"]
    plane = {"origin": [b[0], b[1], b[5]], "normal": [1, 0, 0], "x": [0, 1, 0]}
    ring = [[b[0], b[1], b[5]], [b[0], b[4], b[5]], [b[0], (b[1] + b[4]) / 2, b[5] + 2200]]
    d.cmd("facedraw", plane=plane, shapes=[{"type": "poly", "points": ring}], pull=b[3] - b[0])


def tall(d: Desk) -> bool:
    return bool(solids(d)) and max(b["summary"]["bbox"][5] for b in solids(d)) > 4000


def on_wall(d: Desk, x: float, z: float, w: float, h: float) -> None:
    low = min(solids(d), key=lambda b: b["summary"]["bbox"][2])
    pid, at = S.face(d, low["handle"], (0, -1, 0))
    y = at[1]
    d.cmd("facedraw", body=low["handle"], face=pid, shapes=[{"type": "poly", "points": [[x, y, z], [x + w, y, z], [x + w, y, z + h], [x, y, z + h]]}])


def door_line(d: Desk) -> None:
    on_wall(d, 1200, 0, 1000, 2100)


def push_door(d: Desk) -> None:
    d.cmd("facepull", sketch=drawings(d)[-1]["id"], at=[1700, 0, 1000], distance=-300)


def paint_roof(d: Desk) -> None:
    roof = max(solids(d), key=lambda b: b["summary"]["bbox"][5])
    d.cmd("paintface", bodies=[roof["handle"]], whole=True, color=[0.67, 0.29, 0.2])


def house_file(d: Desk) -> None:
    d.cmd("export", path=d.target("Small house.glb"))


HOUSE = Lesson(
    "house", "A small house", "Pull up a house, give it a roof and a door, and paint it.",
    template="part", name="Small house", kernel=True,
    steps=(
        Step("Pull up the walls", "Draw a rectangle of 8000,6000 on the ground, then push or pull it up by 2800.",
             lambda d: bool(solids(d)) and S.extent(biggest(d))[2] > 1000, house_box, ("8000,6000", "2800"), "dx-rect", ((0, 0, 0), (8000, 6000, 0), (4000, 3000, 2800))),
        Step("Put the roof on", "Choose Line and draw a triangle over the end wall: from corner to corner and up to a ridge 2200 above the middle. Pull it along the house by 8000.",
             tall, gable, ("2200", "8000"), "dx-line", ((8000, 0, 2800), (8000, 6000, 2800), (8000, 3000, 5000))),
        Step("Draw the door", "Choose Rectangle and draw on the front wall, 1000 wide and 2100 high, from the ground up.",
             lambda d: bool(drawings(d)), door_line, ("1000,2100",), "dx-rect", ((1200, 0, 0), (2200, 0, 2100))),
        Step("Push the door in", "With Push or pull faces lit, click the door, type -300 and press Enter.",
             lambda d: volumes(d) != d.mark.get("was"), push_door, ("-300",), "dx-push", ((1700, 0, 1000),), mark=volumes),
        Step("Paint the roof", "Choose Paint, pick a colour and click the roof.",
             S.painted, paint_roof, (), "dx-paint", ((4000, 1500, 3900),)),
        Step("Keep a model to show", "Choose Export and give the file a name ending in .glb. Phones and web pages show it in 3D.",
             model_file, house_file, (), "x:export", writes=True),
    ))


def one_post(d: Desk) -> None:
    S.block(d, 0, 0, 100, 100, 2400)


def component(d: Desk) -> None:
    d.cmd("component", handles=[first(d)], name="Post")


def instances(d: Desk) -> list:
    return [i for i in d.get("/direct")["items"] if i.get("kind") in ("instance", "component") or i.get("kids")]


def copies(d: Desk) -> None:
    lib = d.get("/direct")["library"][0]
    for y in (1000, 2000):
        d.cmd("compplace", component=lib["id"], at=[50, y, 0], degrees=0)


def trim_all(d: Desk) -> None:
    h = d.get("/direct")["items"][0]["kids"][0]["handle"]
    d.cmd("pushpull", body=h, faces=[S.face(d, h, (0, 0, 1))[0]], distance=-300)


def heights(d: Desk) -> list:
    return sorted(round(S.extent(b)[2], 3) for b in solids(d))


POSTS = Lesson(
    "copies", "Copies that follow", "Turn a post into a component, place copies and change all of them at once.",
    template="part", name="Posts", kernel=True, setup=one_post,
    steps=(
        Step("Make it a component", "In the Outliner click the post in the list under Model, then press Component.",
             lambda d: bool(d.get("/direct")["library"]), component, (), "panel:direct#Component"),
        Step("Place two copies", "In the Outliner press the new component under Components, then click the ground where each copy belongs.",
             lambda d: len(solids(d)) >= 3, copies, (), "panel:direct", ((50, 1000, 0), (50, 2000, 0))),
        Step("Change one, change all", "Turn the mouse wheel over the top of one post until you see its top face well. Choose Push or pull faces, click that face, type -300 and press Enter. Every copy follows.",
             lambda d: heights(d) != d.mark.get("was") and len(set(heights(d))) == 1, trim_all, ("-300",), "dx-push", ((50, 50, 2400),), mark=heights),
    ))

COURSE = Course("pushpull", "Push and pull", "Draw on any face, pull it into shape and use copies that follow.",
                "You have a box to print, a house to show and components that change together. Any face can be pushed or pulled from here.", (BOX, HOUSE, POSTS))
