from app.demos.courses import samples
from app.demos.courses.kit import Course, Desk, Lesson, Step

M = 1000.0


def site(d: Desk) -> dict:
    return d.get("/site")


def bring_points(d: Desk) -> None:
    d.cmd("surveyfile", path=samples.ground_csv(), unit="Metres")


def ground(d: Desk) -> str:
    return site(d)["surfaces"][0]["id"]


def finer(d: Desk) -> None:
    d.post("/site/show", {"contour": 500})


def report_volume(d: Desk) -> None:
    d.post("/site/pads", {"type": "pad", "name": "House", "outline": PAD, "z": 52.0 * M, "surface": ground(d)})


PAD = [[60 * M, 50 * M], [80 * M, 50 * M], [80 * M, 65 * M], [60 * M, 65 * M]]


def balance(d: Desk) -> None:
    d.post("/site/pads/%s/balance" % site(d)["pads"][0]["id"], {})


def pad_level(d: Desk) -> dict:
    return {p["id"]: p["z"] for p in site(d)["pads"]}


def moved_pad(d: Desk) -> bool:
    was = d.mark.get("was") or {}
    return any(k in was and was[k] != z for k, z in pad_level(d).items())


def land_file(d: Desk) -> None:
    d.post("/site/landxml/export", {"path": d.target("Site.xml")})


GROUND = Lesson(
    "ground", "From survey points to a pad", "Turn a points file into ground, place a building pad and find the level where cut equals fill.",
    template="civil", name="Ground and pad", area="site",
    steps=(
        Step("Bring in the points", "Choose Survey Points and open the file below. It has a number, east, north and level in metres for each point.",
             lambda d: bool(site(d)["surfaces"]), bring_points, ("file:ground",), "tr-survey"),
        Step("Show finer contours", "In the Site panel open Ground, type 500 as Contour interval and press Enter.",
             lambda d: site(d)["contour"] != d.mark.get("was"), finer, ("500",), "panel:bimsite#Contour interval (mm)", mark=lambda d: site(d)["contour"]),
        Step("Place a building pad", "Under Grading give the outline below, type 52000 as Level and press Add and measure. You see the cut and the fill.",
             lambda d: bool(site(d)["pads"]), report_volume, ("60000,50000", "80000,50000", "80000,65000", "60000,65000", "52000"), "panel:bimsite#Add and measure", ((60 * M, 50 * M, 52 * M), (80 * M, 50 * M, 52 * M), (80 * M, 65 * M, 52 * M), (60 * M, 65 * M, 52 * M))),
        Step("Balance cut and fill", "Press Balance cut and fill. The pad moves to the level where the soil dug out fills the low side.",
             moved_pad, balance, (), "panel:bimsite#Balance cut and fill", mark=pad_level),
        Step("Export the site", "Choose Map and press Export LandXML. Other civil programs read the ground from it.",
             lambda d: bool(d.files(".xml", ".dxf", ".ifc")), land_file, (), "panel:bimsite#Export LandXML...", writes=True),
    ))


def with_ground(d: Desk) -> None:
    bring_points(d)


def road(d: Desk) -> None:
    d.post("/site/do/alignment_save", {"name": "Access road", "corners": [{"x": 5 * M, "y": 10 * M}, {"x": 60 * M, "y": 30 * M, "radius": 30 * M}, {"x": 115 * M, "y": 75 * M}]})


def line(d: Desk) -> dict:
    return site(d)["alignments"][0]


def grade(d: Desk) -> None:
    a = line(d)
    long = a["stations"][-1]
    z = [samples.level(5, 10) * M, samples.level(115, 75) * M]
    d.post("/site/do/alignment_save", {"id": a["id"], "name": a["name"], "corners": [{"x": 5 * M, "y": 10 * M}, {"x": 60 * M, "y": 30 * M, "radius": 30 * M}, {"x": 115 * M, "y": 75 * M}], "profile": [[0, z[0]], [long, z[1]]]})


def corridor(d: Desk) -> None:
    d.post("/site/do/corridor_make", {"alignment": line(d)["id"], "assembly": {"lane": 3000, "lanes": 2, "shoulder": 500, "side_slope": 2}, "step": 5000})


def earthworks(d: Desk) -> None:
    d.post("/site/do/table_export", {"table": "earthwork", "path": d.target("Earthworks.csv"), "of": site(d)["corridors"][0]["id"]})


ROAD = Lesson(
    "road", "A road on the ground", "Draw the line of a road, give it levels and build it with its slopes.",
    template="civil", name="Access road", area="site", setup=with_ground,
    steps=(
        Step("Draw the line of the road", "Choose Roads, press Draw alignment and click the points of the road in the view. Press Enter at the end.",
             lambda d: bool(site(d)["alignments"]), road, (), "panel:bimsite#Draw alignment", ((5 * M, 10 * M, 51 * M), (60 * M, 30 * M, 53 * M), (115 * M, 75 * M, 56 * M))),
        Step("Give it levels", "Under Corners and profile press Follow the ground, or type stations and levels, then press Save.",
             lambda d: any(a["profile"] for a in site(d)["alignments"]), grade, (), "panel:bimsite#Follow the ground"),
        Step("Build the road", "Under Road along an alignment type the lane width in metres and press Make road. The side slopes run out to the ground.",
             lambda d: bool(site(d)["corridors"]), corridor, ("3",), "panel:bimsite#Make road"),
        Step("Save the earthworks", "Press Save the volumes by station. The table lists the cut and the fill along the road.",
             lambda d: bool(d.files(".csv")), earthworks, (), "panel:bimsite#Save the volumes by station...", writes=True),
    ))


def manhole(name: str, x: float, y: float):
    def do(d: Desk) -> None:
        d.post("/site/structures", {"at": [x * M, y * M], "name": name})
    return do


def two_manholes(d: Desk) -> None:
    manhole("MH1", 90, 60)(d)
    manhole("MH2", 45, 40)(d)


def pipe(d: Desk) -> None:
    a, b = sorted(site(d)["structures"], key=lambda s: -s["rim"])[:2]
    d.post("/site/pipes", {"from": a["id"], "to": b["id"], "diameter": 300})


def storm(d: Desk) -> None:
    d.post("/site/rain", {"cell": 2000, "pond": 50})


WATER = Lesson(
    "water", "Drains and rain", "Place two manholes, join them with a pipe and see where rain runs.",
    template="civil", name="Drainage", area="site", setup=with_ground,
    steps=(
        Step("Place two manholes", "Choose Water. Under Storm and sanitary press Place structure and click once on high ground and once lower down.",
             lambda d: len(site(d)["structures"]) >= 2, two_manholes, (), "panel:bimsite#Place structure", ((90 * M, 60 * M, 55 * M), (45 * M, 40 * M, 53 * M))),
        Step("Join them with a pipe", "Choose the higher one as Pipe from and the lower one as Pipe to, type 300 as diameter and press Add pipe.",
             lambda d: bool(site(d)["pipes"]), pipe, ("300",), "panel:bimsite#Add pipe", ((90 * M, 60 * M, 55 * M), (45 * M, 40 * M, 53 * M))),
        Step("Let it rain", "Under Rain and routes press Run rain. The lines show where water runs and the pools where it stays.",
             lambda d: bool(site(d)["rain"]), storm, (), "panel:bimsite#Run rain"),
        Step("Export the site", "Choose Map and press Export LandXML. Other civil programs read the ground and the pipes from it.",
             lambda d: bool(d.files(".xml", ".dxf", ".ifc")), land_file, (), "panel:bimsite#Export LandXML...", writes=True),
    ))

COURSE = Course("civil", "Civil", "Ground from survey points, a pad, a road and drains.",
                "You have a site with a balanced pad, a road and drains, and a LandXML file for other programs. Bring in your own survey to go on.", (GROUND, ROAD, WATER))
