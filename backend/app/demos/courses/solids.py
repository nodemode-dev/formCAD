from app.demos.courses.kit import Desk, LessonError

GROUND = {"origin": [0, 0, 0], "normal": [0, 0, 1], "x": [1, 0, 0]}


def bodies(d: Desk) -> list:
    return [b for b in d.get("/solids")["bodies"] if b.get("visible", True)]


def mass(d: Desk, handle: int) -> dict:
    return d.get("/solids/%d/massprops" % handle)


def volume(d: Desk) -> float:
    return sum(mass(d, b["handle"])["volume"] for b in bodies(d))


def extent(b: dict) -> tuple:
    lo, hi = b["summary"]["bbox"][:3], b["summary"]["bbox"][3:]
    return tuple(hi[i] - lo[i] for i in range(3))


def middle(b: dict) -> tuple:
    lo, hi = b["summary"]["bbox"][:3], b["summary"]["bbox"][3:]
    return tuple((hi[i] + lo[i]) / 2 for i in range(3))


def face(d: Desk, handle: int, way) -> tuple:
    """The outermost flat face that looks in a direction, with its middle."""
    best = None
    count = next((b["summary"]["faces"] for b in bodies(d) if b["handle"] == handle), 0)
    for pid in range(1, 4 * count + 20):
        try:
            f = d.get("/direct/face/%d/%d" % (handle, pid))
        except LessonError:
            continue
        n = f.get("normal")
        if n and sum(a * b for a, b in zip(n, way)) > 0.999:
            reach = sum(a * b for a, b in zip(f["center"], way))
            if best is None or reach > best[0] + 1e-6:
                best = (reach, pid, f["center"])
    if best is None:
        raise LessonError("There is no flat face to work on there. Undo the last change, or start the lesson again.")
    return best[1], best[2]


def sketch(d: Desk, *drawing, **where) -> str:
    """Draw a whole sketch and close it; answers its name."""
    d.cmd("partsketch", **where)
    for name, args in drawing:
        d.cmd(name, **args)
    d.cmd("partsketchdone")
    return d.features("sketch")[-1]["id"]


def shape(d: Desk, handle: int) -> dict:
    from app.automation.views.topology import topology

    return topology(d.doc, handle, "both", limit=2000)


def edges(d: Desk, handle: int, test) -> list:
    return [e for e in shape(d, handle)["edges"] if test(e)]


def upright(e: dict) -> bool:
    a, b = e.get("start"), e.get("end")
    return e["curve"] == "line" and bool(a and b) and abs(a[0] - b[0]) < 1e-6 and abs(a[1] - b[1]) < 1e-6 and abs(a[2] - b[2]) > 1e-6


def block(d: Desk, x: float, y: float, dx: float, dy: float, dz: float, z: float = 0.0) -> int:
    plane = {"origin": [0, 0, z], "normal": [0, 0, 1], "x": [1, 0, 0]}
    ring = [[x, y, z], [x + dx, y, z], [x + dx, y + dy, z], [x, y + dy, z]]
    before = {b["handle"] for b in bodies(d)}
    d.cmd("facedraw", plane=plane, shapes=[{"type": "poly", "points": ring}], pull=dz)
    return next(iter({b["handle"] for b in bodies(d)} - before), bodies(d)[-1]["handle"])


def painted(d: Desk) -> bool:
    got = d.get("/direct")
    return bool(got.get("paint")) or any(i.get("paint") for i in got["items"]) or any(b.get("rgb") for b in bodies(d))
