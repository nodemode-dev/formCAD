"""The user coordinate system: a plan coordinate system with its own origin and direction. Objects stay in world coordinates; typed points and angles are read in it."""

import math
from dataclasses import dataclass

EPS = 1e-9
WORLD_AXES = ([1.0, 0.0, 0.0], [0.0, 1.0, 0.0])


@dataclass(frozen=True)
class Plane:
    x: float = 0.0
    y: float = 0.0
    z: float = 0.0
    angle: float = 0.0

    def to_world(self, p) -> list:
        c, s = math.cos(self.angle), math.sin(self.angle)
        z = float(p[2]) if len(p) > 2 else 0.0
        return [self.x + p[0] * c - p[1] * s, self.y + p[0] * s + p[1] * c, self.z + z]

    def from_world(self, p) -> list:
        c, s = math.cos(self.angle), math.sin(self.angle)
        dx, dy = p[0] - self.x, p[1] - self.y
        z = float(p[2]) if len(p) > 2 else 0.0
        return [dx * c + dy * s, dy * c - dx * s, z - self.z]

    def turn(self, v) -> list:
        c, s = math.cos(self.angle), math.sin(self.angle)
        return [v[0] * c - v[1] * s, v[0] * s + v[1] * c, float(v[2]) if len(v) > 2 else 0.0]

    def turn_back(self, v) -> list:
        return Plane(angle=-self.angle).turn(v)

    @property
    def world(self) -> bool:
        return abs(self.x) < EPS and abs(self.y) < EPS and abs(self.z) < EPS and abs(math.remainder(self.angle, 2 * math.pi)) < 1e-12

    def axes(self) -> tuple:
        c, s = math.cos(self.angle), math.sin(self.angle)
        c, s = (0.0 if abs(v) < 1e-15 else v for v in (c, s))
        return [c, s, 0.0], [-s if s else 0.0, c, 0.0]


WORLD = Plane()


def prefix(doc) -> str:
    """Model space and the layouts each keep a coordinate system of their own."""
    return "P" if doc.tab != "model" and not doc.active_vp else ""


def flat(x_axis, y_axis) -> bool:
    try:
        x = [float(v) for v in x_axis]
        y = [float(v) for v in y_axis]
    except (TypeError, ValueError):
        return False
    if len(x) < 2 or len(y) < 2 or not all(math.isfinite(v) for v in x + y):
        return False
    tilt = abs(x[2]) if len(x) > 2 else 0.0
    tilt += abs(y[2]) if len(y) > 2 else 0.0
    n = math.hypot(x[0], x[1])
    return tilt < 1e-6 and n > 1e-6 and x[0] * y[1] - x[1] * y[0] > 0


def of(origin, x_axis, y_axis):
    """The plane of three stored values, or None when they are tilted out of the plan or damaged."""
    if not flat(x_axis, y_axis):
        return None
    try:
        o = [float(v) for v in origin] + [0.0, 0.0, 0.0]
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(v) for v in o):
        return None
    return Plane(o[0], o[1], o[2], math.atan2(float(x_axis[1]), float(x_axis[0])))


def current(doc) -> Plane:
    h = doc.drawing.header
    pre = prefix(doc)
    x = h.get(pre + "UCSXDIR")
    if x is None:
        return WORLD
    return of(h.get(pre + "UCSORG") or [0.0, 0.0, 0.0], x, h.get(pre + "UCSYDIR") or WORLD_AXES[1]) or WORLD


def put(doc, plane: Plane, name: str = "") -> None:
    from app.sysvars import registry as sv

    d = doc.drawing
    pre = prefix(doc)
    old = current(doc)
    x, y = plane.axes()
    d.set_header(pre + "UCSORG", [plane.x, plane.y, plane.z])
    d.set_header(pre + "UCSXDIR", x)
    d.set_header(pre + "UCSYDIR", y)
    d.set_header(pre + "UCSNAME", name)
    d.set_header("WORLDUCS", 1 if plane.world else 0)
    turned = math.degrees(plane.angle - old.angle)
    if abs(turned) > 1e-12:
        ang = math.remainder(float(sv.get_var(doc, "SNAPANG")) + turned, 360.0)
        sv.set_var(doc, "SNAPANG", 0.0 if abs(ang) < 1e-9 else ang)
    base = sv.get_var(doc, "SNAPBASE")
    if abs(base[0] - old.x) < EPS and abs(base[1] - old.y) < EPS:
        sv.set_var(doc, "SNAPBASE", [plane.x, plane.y])


def info(doc) -> dict:
    p = current(doc)
    return {"origin": [p.x, p.y, p.z], "angle": math.degrees(p.angle), "world": p.world, "name": str(doc.drawing.header.get(prefix(doc) + "UCSNAME", "") or "")}
