from app.demos.courses import samples
from app.demos.courses.kit import Course, Desk, Lesson, Step, near, size


def circles(d: Desk) -> list:
    return d.ents("circle")


def plates(d: Desk) -> list:
    return [e for e in d.ents("lwpolyline") if e.closed]


def one_line(d: Desk) -> None:
    d.cmd("circle", center=[50, 30], radius=12)


def run_script(d: Desk) -> None:
    with open(samples.plate_script(), encoding="utf-8") as fh:
        text = fh.read()
    d.cmd("rectang", p1=[0, 0], p2=[100, 60]) if not text else _lines(d, text)


def _lines(d: Desk, text: str) -> None:
    from app.automation import ops
    from app.demos.courses.kit import LessonError

    got = ops.run_script_text(d.doc, text)
    if not got["ok"]:
        raise LessonError(got["error"] or "The script did not finish.")


def count(d: Desk) -> int:
    return len(d.ents())


def undo(d: Desk) -> None:
    d.doc.do_undo(1)


LINES = Lesson(
    "lines", "Lines instead of clicks", "Everything you click can also be typed, kept in a file and run again.",
    name="Typed commands", view={"x": 50, "y": 30, "height": 110},
    steps=(
        Step("Type a whole command", "Click the command line and type the line below, then press Enter. A space stands for Enter.",
             lambda d: any(near(e.radius, 12, 0.01) for e in circles(d)), one_line, ("CIRCLE 50,30 12",), "", ((50, 30), (62, 30))),
        Step("Run a file of commands", "In the Tools menu choose Run Script, give it the file below and press Run. It draws a plate with four holes; any text editor can change it.",
             lambda d: bool(plates(d)) and len(circles(d)) >= 5, run_script, ("file:script",), "x:script", ((0, 0), (100, 60))),
    ))


def draw_plate(d: Desk) -> None:
    d.cmd("rectang", p1=[0, 0], p2=[100, 60])
    for x, y in ((12, 12), (88, 12), (88, 48), (12, 48)):
        d.cmd("circle", center=[x, y], radius=5)


def is_plate(d: Desk) -> bool:
    return any(near(max(size(e)), 100, 0.5) and near(min(size(e)), 60, 0.5) for e in plates(d)) and len(circles(d)) >= 4


def radii(d: Desk) -> list:
    return sorted(round(float(e.radius), 4) for e in circles(d))


def bigger(d: Desk) -> None:
    d.cmd("properties.set", handles=[e.handle for e in circles(d)], radius=6)


def sizes(d: Desk) -> None:
    d.cmd("dimlinear", **{"from": [0, 0], "to": [100, 0], "location": [50, -15]})


def agent_pdf(d: Desk) -> None:
    d.cmd("export", path=d.target("Plate by an agent.pdf"))


ASK = Lesson(
    "ask", "Let an agent draw", "Ask an agent in plain words, check what it did and keep the result.",
    name="Plate by an agent", view={"x": 50, "y": 30, "height": 110}, vars={"DIMSCALE": 1.5},
    steps=(
        Step("Ask for a plate", "Open the Agent Dock, start an agent and ask it with the words below. FormCAD asks you before anything changes. Without an agent, Do it for me draws the same plate.",
             is_plate, draw_plate, ("Draw a plate of 100 by 60 with a hole of 10 in each corner, 12 from the edges",), "agent-dock"),
        Step("Ask for a change", "Ask the agent to make the holes 12 wide.",
             lambda d: bool(circles(d)) and radii(d) != d.mark.get("was"), bigger, ("Make the four holes 12 wide",), "agent-dock", mark=radii),
        Step("Check its work", "Measure it yourself: choose Linear Dimension and click the two lower corners. An agent's drawing is checked like any other.",
             lambda d: bool(d.ents("dimension")), sizes, ("0,0", "100,0", "50,-15"), "x:dimlinear", ((0, 0), (100, 0), (50, -15))),
        Step("Keep the result", "Ask for a PDF or choose Export. What you do not like is one Undo away.",
             lambda d: bool(d.files(".pdf", ".dxf", ".dwg", ".svg", ".png")), agent_pdf, (), "x:export", writes=True),
    ))

COURSE = Course("agents", "Agents and scripts", "Type and script commands, and let an agent do the drawing while you check it.",
                "You can type, script and ask. Settings, Agents says which folders an agent may use and when it has to ask.", (LINES, ASK))
