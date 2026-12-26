import math
import os

from app.core import config
from app.demos.courses import drafting
from app.demos.courses.kit import Desk

LEFT, RIGHT, TOP, FOOT = 70.0, 190.0, 107.0, 187.0
WALL = 4.0
PART = 141.2


def folder():
    path = config.data_dir() / "Lessons"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _keep(name: str, make) -> str:
    path = folder() / name
    if not path.is_file() or path.stat().st_size == 0:
        part = folder() / ("." + str(os.getpid()) + " " + name)
        make(str(part))
        os.replace(part, path)
    return str(path)


def plan_pdf(moved: bool = False) -> str:
    """The plan of the drafting course on an A3 sheet at 1:50; the later issue has its partition moved and a second one added."""
    def make(path: str) -> None:
        from app.doc import templates
        from app.doc.document import Document
        from app.doc.model import Drawing

        spec = templates.lookup("drawing-mm-a3")
        drawing = Drawing(True)
        templates.apply(drawing, spec)
        d = Desk(Document(drawing, "Plan", "", "drawing", True))
        for name, value in drafting.PLAN_VARS.items():
            d.cmd("setvar", name=name, value=value)
        for step in drafting.PLAN.steps[:-1]:
            step.do(d)
        if moved:
            wall = next(e for e in d.ents("line"))
            d.cmd("move", handles=[wall.handle], delta=[600, 0])
            d.cmd("line", points=[[200, 2600], [2200, 2600]])
        for step in drafting.SHEET.steps[:3]:
            step.do(d)
        d.cmd("viewport.set", handle=drafting.ports(d)[0].handle, viewCenter=[3000, 2000], scaleText="1:50")
        d.cmd("text", point=[250, 40], height=5, text="Studio plan, 1:50, issue %s" % ("B" if moved else "A"))
        d.cmd("export", path=path)

    return _keep("Studio plan, issue %s.pdf" % ("B" if moved else "A"), make)


def level(x: float, y: float) -> float:
    return 50.0 + 0.05 * x + 0.02 * y + 0.8 * math.sin(x / 20.0) * math.cos(y / 25.0)


def ground() -> list:
    return [(x, y, level(x, y)) for x in range(0, 121, 10) for y in range(0, 91, 10)]


def ground_csv() -> str:
    def make(path: str) -> None:
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("Point,Easting,Northing,Elevation,Code\n")
            for n, (x, y, z) in enumerate(ground(), 1):
                fh.write("%d,%.3f,%.3f,%.3f,GS\n" % (n, x, y, z))

    return _keep("Ground points.csv", make)


def plate_script() -> str:
    def make(path: str) -> None:
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("RECTANG\n0,0\n100,60\n" + "".join("CIRCLE\n%d,%d\n5\n" % p for p in ((12, 12), (88, 12), (88, 48), (12, 48))))

    return _keep("Plate with holes.scr", make)
