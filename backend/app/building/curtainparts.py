"""A curtain wall as its separate parts: posts, rails and panels that touch and do not overlap."""
import math

from app.building import model as M

DEPTH = 150.0
GLASS = 24.0
BOX = ((0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7), (0, 1, 5), (0, 5, 4), (1, 2, 6), (1, 6, 5), (2, 3, 7), (2, 7, 6), (3, 0, 4), (3, 4, 7))


def parts(h: dict, e: dict) -> list:
    """Rows {id, kind, size, verts, tris}; the size is width, height and depth in mm."""
    a, b, z = e["start"], e["end"], M.base_z(h, e)
    L, H = math.dist(a, b), float(e["height"])
    u = ((b[0] - a[0]) / L, (b[1] - a[1]) / L)
    m, cols, rows = float(e["mullion"]), int(e["cols"]), int(e["rows"])
    w, t = L / cols, H / rows
    out = []

    def box(eid: str, kind: str, x0: float, x1: float, z0: float, z1: float, deep: float) -> None:
        if x1 - x0 < 0.5 or z1 - z0 < 0.5:
            return
        foot = [(x0, -deep / 2.0), (x1, -deep / 2.0), (x1, deep / 2.0), (x0, deep / 2.0)]
        verts = [[round(a[0] + u[0] * x - u[1] * y, 4), round(a[1] + u[1] * x + u[0] * y, 4), round(z + q, 4)] for q in (z0, z1) for x, y in foot]
        out.append({"id": "%s:%s" % (e["id"], eid), "kind": kind, "size": [x1 - x0, z1 - z0, deep], "verts": verts, "tris": [list(f) for f in BOX]})

    for i in range(cols + 1):
        box("V%d" % (i + 1), "mullion", w * i - m / 2.0, w * i + m / 2.0, 0.0, H, DEPTH)
    for j in range(rows + 1):
        for i in range(cols):
            box("H%d-%d" % (j + 1, i + 1), "transom", w * i + m / 2.0, w * (i + 1) - m / 2.0, t * j - m / 2.0, t * j + m / 2.0, DEPTH)
    for j in range(rows):
        for i in range(cols):
            box("P%d-%d" % (j + 1, i + 1), "panel", w * i + m / 2.0, w * (i + 1) - m / 2.0, t * j + m / 2.0, t * (j + 1) - m / 2.0, GLASS)
    return out
