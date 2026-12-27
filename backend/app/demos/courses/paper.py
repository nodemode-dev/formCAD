from app.demos.courses import samples as P
from app.demos.courses.kit import Course, Desk, Lesson, Step

X0, X1, Y0, Y1 = P.LEFT + P.WALL, P.RIGHT - P.WALL, P.TOP + P.WALL, P.FOOT - P.WALL


def look(d: Desk) -> dict:
    return d.get("/review")


def load(*issues):
    def setup(d: Desk) -> None:
        for moved in issues:
            d.post("/review/sets", {"path": P.plan_pdf(moved)})
    return setup


def at(d: Desk, n: int = 0) -> dict:
    return {"set": look(d)["sets"][n]["id"], "page": 1}


def marks(d: Desk, *kinds) -> list:
    return [m for m in look(d)["marks"] if not kinds or m["kind"] in kinds]


def mark(kind: str, pts, text: str = "", n: int = 0):
    def do(d: Desk) -> None:
        d.post("/review/marks", {**at(d, n), "kind": kind, "pts": [list(p) for p in pts], "text": text})
    return do


def room_checked(d: Desk) -> bool:
    return any(abs(float(m.get("value") or 0) - 3360) < 60 for m in marks(d, "dimension"))


def settle(d: Desk) -> None:
    d.patch("/review/marks/%s" % marks(d)[0]["id"], {"status": "Accepted"})


def answer(d: Desk) -> None:
    d.patch("/review/marks/%s" % marks(d)[0]["id"], {"reply": "Moved by 600 mm in the next issue."})


def replies(d: Desk) -> int:
    return sum(1 for m in marks(d) for r in m.get("replies") or [] if not r.get("status"))


def marked_pdf(d: Desk) -> None:
    d.post("/review/sets/%s/annotated" % look(d)["sets"][0]["id"], {"path": d.target("Studio plan, reviewed.pdf")})


MARKUP = Lesson(
    "markup", "Mark up a drawing", "Put a cloud round a problem, say what is wrong and send the PDF back.",
    template="review", name="Review of a plan", area="review", setup=load(False),
    steps=(
        Step("Draw a cloud", "Choose Cloud and click two corners round the partition in the middle of the plan.",
             lambda d: bool(marks(d, "cloud")), mark("cloud", ((132, 118), (150, 150)), "Partition too close to the window"), (), "tr-cloud", ((132, 118), (150, 150))),
        Step("Say what is wrong", "Choose Callout, click the partition, then click where the words belong. Type your note and press Enter.",
             lambda d: bool(marks(d, "callout", "text", "note", "textbox")), mark("callout", ((141, 140), (215, 95)), "Move 600 mm to the right"), ("Move 600 mm to the right",), "tr-callout", ((141, 140), (215, 95))),
        Step("Set the scale", "Choose Set Scale and type 50, as the title of the sheet says. Sizes on the sheet are then true sizes.",
             lambda d: abs(float(page(d).get("scale") or 0) - 50) < 0.5, lambda d: set_scale(d), ("50",), "tr-scale"),
        Step("Check a size", "Choose Dimension and click across the large room on the left, from the inside of the outer wall to the partition. It is 3360 wide.",
             room_checked, mark("dimension", ((X0, 175), (P.PART, 175))), (), "tr-dimension", ((X0, 175), (P.PART, 175))),
        Step("Save the marked PDF", "Choose Save Marked PDF. Your notes are real PDF comments that every PDF reader shows.",
             lambda d: bool(d.files(".pdf")), marked_pdf, (), "tr-save-pdf", writes=True),
    ))


def one_note(d: Desk) -> None:
    load(False)(d)
    mark("cloud", ((132, 118), (150, 150)), "Partition too close to the window")(d)


ANSWER = Lesson(
    "answer", "Answer comments", "Reply to a comment, give it a status and turn one into a task.",
    template="review", name="Answers", area="review", setup=one_note,
    steps=(
        Step("Reply to the cloud", "Click the red cloud. In the Review panel type an answer and press Reply.",
             lambda d: replies(d) > 0, answer, (), "panel:bimreview", ((132, 118),)),
        Step("Set its status", "Set Status to Accepted. The markup list can show only what is still open.",
             lambda d: any(m["status"] not in ("", "Open") for m in marks(d)), settle, (), "panel:bimreview"),
        Step("Make a task of it", "Under New item in the Review panel write a title and press Pin on the sheet, then click the place.",
             lambda d: bool(look(d)["punch"]), lambda d: d.post("/review/punch", {**at(d), "title": "Move the partition", "at": [141, 140], "assignee": "Site"}), ("Move the partition",), "panel:bimreview#Pin on the sheet", ((141, 140),)),
        Step("Send the PDF with the answers", "Choose Save Marked PDF. Replies and status travel inside the file.",
             lambda d: bool(d.files(".pdf")), marked_pdf, (), "tr-save-pdf", writes=True),
    ))


REVIEW = Course("review", "Drawing review", "Mark up a PDF, answer comments and send the file back.",
                "You have a marked PDF that any reader opens, with replies and status inside. Drop your own drawing set on the window to start.", (MARKUP, ANSWER))


def items(d: Desk, kind: str = "") -> list:
    return [i for i in look(d)["takeoff"]["items"] if not kind or i["kind"] == kind]


def page(d: Desk) -> dict:
    return look(d)["sets"][0]["pages"][0]


def set_scale(d: Desk) -> None:
    d.post("/review/sets/%s/pages/1/calibrate" % look(d)["sets"][0]["id"], {"scale": 50})


def measure(kind: str, name: str, pts, **more):
    def do(d: Desk) -> None:
        d.post("/review/takeoff/items", {**at(d), "kind": kind, "name": name, "pts": [list(p) for p in pts], **more})
    return do


FLOOR = ((X0, Y0), (P.PART, Y0), (P.PART, Y1), (X0, Y1))
CORNERS = ((X0, Y0), (X1, Y0), (X1, Y1), (X0, Y1))


def book(d: Desk) -> None:
    d.post("/review/takeoff/export", {"path": d.target("Takeoff.xlsx")})


MEASURE = Lesson(
    "measure", "Measure a plan", "Set the scale, then take off an area, a length and a count.",
    template="takeoff", name="Takeoff of a plan", area="takeoff", setup=load(False),
    steps=(
        Step("Set the scale", "Choose Set Scale and type 50, as the title of the sheet says. If a sheet has no scale, pick two points and type the length you know.",
             lambda d: abs(float(page(d).get("scale") or 0) - 50) < 0.5, set_scale, ("50",), "tr-scale"),
        Step("Measure the floor", "Choose Area, click the corners of the large room and press Enter.",
             lambda d: bool(items(d, "area")), measure("area", "Floor", FLOOR), (), "tr-surface", FLOOR),
        Step("Measure the skirting", "Choose Length, click along the walls of the room and press Enter.",
             lambda d: bool(items(d, "length")), measure("length", "Skirting", FLOOR), (), "tr-length", FLOOR),
        Step("Count the corners", "Choose Count and click each corner of the house once, then press Enter. Doors, lamps and sockets are counted the same way.",
             lambda d: bool(items(d, "count")), measure("count", "Corner beads", CORNERS), (), "tr-count", CORNERS),
        Step("Export the quantities", "Choose Export Takeoff and save a spreadsheet.",
             lambda d: bool(d.files(".xlsx", ".csv")), book, (), "tr-export-takeoff", writes=True),
    ))


def measured(d: Desk) -> None:
    """Names of their own, so that the lesson leaves the prices of a real floor alone; a price kept from an earlier try is taken off."""
    load(False)(d)
    set_scale(d)
    measure("area", "Studio floor", FLOOR)(d)
    measure("length", "Studio skirting", FLOOR)(d)
    for i in items(d):
        if any(float(i.get(k) or 0) for k in ("unit_cost", "waste")):
            d.patch("/review/takeoff/items/%s" % i["id"], {"unit_cost": 0, "waste": 0})


def price(d: Desk) -> None:
    for kind, cost in (("area", 42.0), ("length", 9.5)):
        d.patch("/review/takeoff/items/%s" % items(d, kind)[0]["id"], {"unit_cost": cost, "waste": 5})


def cut_hole(d: Desk) -> None:
    i = items(d, "area")[0]
    d.patch("/review/takeoff/items/%s" % i["id"], {"holes": [[[90, 130], [100, 130], [100, 140], [90, 140]]]})


def rates(d: Desk) -> dict:
    return look(d)["takeoff"]["bid"]


def set_rates(d: Desk) -> None:
    d.call("PUT", "/review/takeoff/bid", {"overhead": 12, "profit": 6, "tax": 20})


BID = Lesson(
    "bid", "From quantities to a price", "Give items a price, take a shaft out of the floor and add overhead, profit and tax.",
    template="takeoff", name="Estimate", area="takeoff", setup=measured,
    steps=(
        Step("Give the items a price", "Click the floor in the list of the Takeoff panel, type 42 as Unit cost and 5 as Waste. Do the same for the skirting with 9.5.",
             lambda d: any(float(i.get("unit_cost") or 0) > 0 for i in items(d)), price, ("42", "5", "9.5"), "panel:bimtakeoff"),
        Step("Take a shaft out of the floor", "Click the floor, choose Cut Out and draw the shaft inside it. The area and the price go down.",
             lambda d: any(i.get("holes") for i in items(d, "area")), cut_hole, (), "tr-hole", ((90, 130), (100, 130), (100, 140), (90, 140))),
        Step("Add overhead, profit and tax", "In the Takeoff panel open Bid. In the list of markups type 12 for Overhead, 6 for Profit and 20 for Tax, each in the column %.",
             lambda d: rates(d) != d.mark.get("was"), set_rates, ("12", "6", "20"), "panel:bimtakeoff#Markup or tax", mark=rates),
        Step("Export the estimate", "Choose Export Takeoff. The workbook holds quantities, prices and the bid.",
             lambda d: bool(d.files(".xlsx", ".csv")), book, (), "tr-export-takeoff", writes=True),
    ))

TAKEOFF = Course("takeoff", "Takeoff and estimating", "Measure areas, lengths and counts on a PDF and turn them into a price.",
                 "You have measured quantities and a priced workbook. Open your own plans and set their scale to do the same.", (MEASURE, BID))
