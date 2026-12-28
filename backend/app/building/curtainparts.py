"""A curtain wall as its separate parts: posts, rails and panels that touch and do not overlap."""
import math

from app.building import model as M

DEPTH = 150.0
GLASS = 24.0
BOX = ((0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7), (0, 1, 5), (0, 5, 4), (1, 2, 6), (1, 6, 5), (2, 3, 7), (2, 7, 6), (3, 0, 4), (3, 4, 7))


FILLS = ("glass", "solid", "open")


def panels(raw, rows: int, cols: int) -> dict:
    """The panels that differ from plain glass, by "row-column" counted from the bottom and from the start. Rows as {row, col, kind} are taken too."""
    if not raw:
        return {}
    if isinstance(raw, list):
        raw = {"%s-%s" % (r.get("row"), r.get("col")): {k: v for k, v in r.items() if k not in ("row", "col")} for r in raw if isinstance(r, dict)}
    if not isinstance(raw, dict):
        raise M.BuildingError("Give panels by row and column from the bottom and the start, as in {\"2-3\": \"solid\"}.")
    out = {}
    for key, v in raw.items():
        at = str(key).strip().split("-")
        if len(at) != 2 or not all(a.strip().isdigit() for a in at) or not all(int(a) for a in at):
            raise M.BuildingError("%s names no panel. Give row and column from the bottom and the start, as in 2-3." % key)
        row, col = int(at[0]), int(at[1])
        v = {"kind": v} if isinstance(v, str) else v if isinstance(v, dict) else {}
        kind = str(v.get("kind") or "").lower()
        if kind not in FILLS:
            raise M.BuildingError("A panel is glass, solid or open.")
        bad = [k for k in v if k not in ("kind", "thickness", "material")]
        if bad:
            raise M.BuildingError("%s is not a value of a panel. The values are kind, material, thickness." % bad[0])
        rec = {"kind": kind}
        if kind != "open":
            rec["thickness"] = M.num(v.get("thickness") or (60.0 if kind == "solid" else GLASS), "thickness", 1, 1000)
            if v.get("material"):
                rec["material"] = str(v["material"])[:80]
        if row <= rows and col <= cols and rec != {"kind": "glass", "thickness": GLASS}:
            out["%d-%d" % (row, col)] = rec
    return out


def filled(e: dict, row: int, col: int) -> dict:
    return (e.get("panels") or {}).get("%d-%d" % (row, col)) or {"kind": "glass", "thickness": GLASS}


def spoken(e: dict) -> str:
    """The panels as one line, for the data of an IFC file."""
    return "; ".join(" ".join(x for x in (k, v["kind"], "%g" % v["thickness"] if "thickness" in v else "", v.get("material", "")) if x) for k, v in (e.get("panels") or {}).items())


def heard(line: str) -> dict:
    out = {}
    for item in str(line or "").split(";"):
        w = item.split(None, 3)
        if len(w) >= 2:
            out[w[0]] = {"kind": w[1], **({"thickness": float(w[2])} if len(w) > 2 else {}), **({"material": w[3]} if len(w) > 3 else {})}
    return out


def parts(h: dict, e: dict) -> list:
    """Rows {id, kind, size, verts, tris}; the size is width, height and depth in mm. A panel says what fills it."""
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
            fill = filled(e, j + 1, i + 1)
            if fill["kind"] == "open":
                continue
            before = len(out)
            box("P%d-%d" % (j + 1, i + 1), "panel", w * i + m / 2.0, w * (i + 1) - m / 2.0, t * j + m / 2.0, t * (j + 1) - m / 2.0, fill["thickness"])
            for p in out[before:]:
                p["fill"] = fill
    return out
