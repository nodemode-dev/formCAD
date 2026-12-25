"""How a layout viewport looks at the model when that is not straight from above with north up."""
import math

TOP = (0.0, 0.0, 1.0)
SIDE = 1e-6


def axes(direction) -> tuple:
    n = [float(v) for v in direction]
    size = math.sqrt(sum(v * v for v in n))
    if size < 1e-12:
        n, size = list(TOP), 1.0
    n = [v / size for v in n]
    if math.hypot(n[0], n[1]) < 1e-9:
        x = [1.0, 0.0, 0.0] if n[2] > 0 else [-1.0, 0.0, 0.0]
    else:
        q = math.hypot(n[0], n[1])
        x = [-n[1] / q, n[0] / q, 0.0]
    y = [n[1] * x[2] - n[2] * x[1], n[2] * x[0] - n[0] * x[2], n[0] * x[1] - n[1] * x[0]]
    return x, y


def of(vp) -> dict:
    v = vp.extra.get("view") if isinstance(vp.extra, dict) else None
    return v if isinstance(v, dict) else {}


def linear(direction, twist: float) -> tuple:
    """The part of the view that turns model x, y into view x, y, as a, b, c, d of x' = a x + c y and y' = b x + d y."""
    x, y = axes(direction)
    ct, st = math.cos(twist), math.sin(twist)
    return (ct * x[0] - st * y[0], st * x[0] + ct * y[0], ct * x[1] - st * y[1], st * x[1] + ct * y[1])


def plan(vp) -> tuple:
    """The same for a viewport. The ground seen edge on has no size, so such a view is drawn from above."""
    v = of(vp)
    if not v:
        return (1.0, 0.0, 0.0, 1.0)
    m = linear(v.get("direction", TOP), float(v.get("twist", 0.0)))
    return m if abs(m[0] * m[3] - m[1] * m[2]) > SIDE else (1.0, 0.0, 0.0, 1.0)


def back(vp) -> tuple:
    """From view x, y to model x, y."""
    a, b, c, d = plan(vp)
    det = a * d - b * c
    return (d / det, -b / det, -c / det, a / det)


def from_file(target, direction, twist: float, centre) -> tuple:
    """The model point in the middle of the view, and what to keep with the viewport."""
    x, y = axes(direction)
    ct, st = math.cos(twist), math.sin(twist)
    u, v = centre[0] * ct + centre[1] * st, -centre[0] * st + centre[1] * ct
    at = [target[i] + x[i] * u + y[i] * v for i in range(3)]
    flat = math.hypot(float(direction[0]), float(direction[1])) <= 1e-9 * abs(float(direction[2]) or 1.0) and direction[2] > 0
    look = {}
    if abs(math.remainder(twist, 2.0 * math.pi)) > 1e-12:
        look["twist"] = float(twist)
    if flat:
        return [at[0], at[1], 0.0], look
    look.update(direction=[float(c) for c in direction], target=[float(c) for c in at])
    m = linear(direction, 0.0)
    if abs(m[0] * m[3] - m[1] * m[2]) <= SIDE:
        return [at[0], at[1], 0.0], look
    det = m[0] * m[3] - m[1] * m[2]
    p, q = sum(x[i] * at[i] for i in range(3)), sum(y[i] * at[i] for i in range(3))
    return [(m[3] * p - m[2] * q) / det, (m[0] * q - m[1] * p) / det, 0.0], look


def to_file(vp) -> dict:
    """Target, direction, twist in radians and view centre for a file."""
    v = of(vp)
    twist, direction = float(v.get("twist", 0.0)), v.get("direction", list(TOP))
    x, y = axes(direction)
    at = [vp.view_center[0], vp.view_center[1], 0.0]
    m = linear(direction, 0.0)
    if "target" in v and abs(m[0] * m[3] - m[1] * m[2]) <= SIDE:
        at = v["target"]
    u, w = sum(x[i] * at[i] for i in range(3)), sum(y[i] * at[i] for i in range(3))
    ct, st = math.cos(twist), math.sin(twist)
    return {"target": (0.0, 0.0, 0.0), "direction": tuple(direction), "twist": twist, "center": (u * ct - w * st, u * st + w * ct)}
