"""What still stands of the stock: where an operation has to start, and whether a rapid move of a finished program reaches metal."""
import math
import time

from app.cam import geom, model
from app.cam.limits import CamError

SECONDS = 20.0
CELLS = 160_000
SAYS = "goes %.3g mm deep in rapid into material that still stands, near X%.3f Y%.3f Z%.3f. Start it higher or run the operation that clears this place first."
UNKNOWN = "The rapid moves could not be compared with the stock. Simulate the setup before you machine."


SIMULATED: dict = {}


def remember(doc, ops, collisions) -> None:
    """Keeps which toolpaths a simulation saw go in rapid into the stock, tilted ones too, so that an export can say it."""
    from app.cam import gen

    for op in ops:
        rows = [r for r in collisions or [] if r.get("kind") == "rapid_in_stock" and r.get("op") == op["id"]]
        have = gen.cached(doc.id, op["id"])
        if rows and have:
            SIMULATED[(doc.id, op["id"])] = (have[0], rows[0]["at"])
        else:
            SIMULATED.pop((doc.id, op["id"]), None)


def simulated(doc, oid) -> str:
    from app.cam import gen

    seen, have = SIMULATED.get((doc.id, oid)), gen.cached(doc.id, oid)
    if not seen or not have or seen[0] != have[0]:
        return ""
    return "%s went in rapid into material in the last simulation, near X%.3f Y%.3f Z%.3f. Look at its collisions before you machine." % (oid, *seen[1])


def swept(rings, size) -> list:
    """What a cutter that stays inside the rings reaches of them."""
    fine = min(0.002, 0.01 * size)
    return geom.offset(geom.offset(rings, -0.5 * size, arc_tol=fine), 0.5 * size, arc_tol=fine)


def disc(x, y, d) -> list:
    n = 48
    return [(x + 0.5 * d * math.cos(2 * math.pi * k / n), y + 0.5 * d * math.sin(2 * math.pi * k / n)) for k in range(n)]


def cleared_by(doc, setup, op):
    """The area an operation takes away and how deep, or None for one that is not counted on."""
    kind, p, h = op["type"], op.get("params") or {}, op.get("heights") or {}
    if not op.get("enabled", True) or kind not in ("face", "pocket", "bore", "drill"):
        return None
    try:
        size = float(model.get_tool(doc.drawing, op["tool"])["diameter"])
        if kind == "face":
            top = h["top"] if h.get("top") is not None else model.stock_box(doc, setup)["max"][2]
            if (op.get("geometry") or {}).get("kind", "stock") != "stock":
                return None
            return model.stock_polygon(doc, setup), h["bottom"] if h.get("bottom") is not None else top - p["depth"]
        if h.get("bottom") is None:
            return None
        if kind == "pocket":
            rings = model.build_region(doc, setup, op["geometry"], size / 2.0, h["bottom"] + 0.05)
            left = float(p.get("stock_to_leave_xy") or 0.0)
            return swept(geom.offset(rings, -left) if left else rings, size), h["bottom"] + float(p.get("stock_to_leave_z") or 0.0)
        across = float(p["diameter"]) if kind == "bore" else size
        spots = model.build_points(doc, setup, op["geometry"])
        return geom.union([disc(q["x"], q["y"], across) for q in spots], []), h["bottom"]
    except (CamError, KeyError, TypeError, ValueError):
        return None


class Standing:
    """The stock as the operations before leave it."""

    def __init__(self, doc, setup):
        self.doc, self.setup = doc, setup
        self.top = float(model.stock_box(doc, setup)["max"][2])
        self.block = model.stock_polygon(doc, setup)
        self.gone = []
        for oid in setup["ops"]:
            self.took(model.get_op(doc.drawing, oid))

    def took(self, op) -> None:
        got = cleared_by(self.doc, self.setup, op)
        if got and got[0]:
            self.gone.append((geom.offset(got[0], 0.02), float(got[1])))

    def start(self, area, wanted: float) -> float:
        """The lowest height at or above the wanted one over which nothing stands in the area."""
        if wanted >= self.top - 1e-6:
            return wanted
        area = geom.intersection(area, self.block)
        for level in sorted({wanted, *(z for _, z in self.gone if wanted < z < self.top)}):
            left = area
            for rings, z in self.gone:
                if z <= level + 0.01:
                    left = geom.difference(left, rings)
            if not left or not geom.offset(left, -0.01):
                return level
        return self.top


def rapid_hits(doc, items, check=None) -> dict:
    """The deepest rapid move into standing stock of each operation, in program order: {op: (depth, x, y, z)}. Tilted and turning operations are left out."""
    import numpy as np

    from app.cam3d.cutters import Cutter
    from app.cam3d.dexel import DexelStock
    from app.cam3d.segments import Segments, from_moves
    from app.cam3d.simulate import ring_mask, tool_obj

    out, unknown = {}, []
    started = time.monotonic()
    groups = {}
    for item in items:
        if item["setup"].get("machine") in ("mill3", "mill5"):
            groups.setdefault(item["setup"]["id"], []).append(item)
    for rows in groups.values():
        setup = rows[0]["setup"]
        rows = [r for r in rows if not any(isinstance(m[-1], dict) and (m[-1].get("abc") or m[-1].get("live") or m[-1].get("probe") or m[-1].get("expr")) for m in r["toolpath"].moves)]
        if not rows:
            continue
        try:
            sb = model.stock_box(doc, setup)
            lo, hi = sb["min"], sb["max"]
            thin = min(float(r["tool"].get("diameter") or 6.0) for r in rows)
            wide = max(float(r["tool"].get("diameter") or 6.0) for r in rows)
            cell = max(thin / 8.0, wide / 40.0, math.sqrt(max((hi[0] - lo[0]) * (hi[1] - lo[1]), 1e-6) / CELLS), 0.05)
            rings = model.stock_polygon(doc, setup)
            round_ = (setup.get("stock") or {}).get("kind") in ("cylinder", "tube")
            stock = DexelStock(lo, hi, cell, (lambda X, Y: ring_mask(rings, X, Y)) if round_ else None)
            for r in rows:
                cutter = Cutter.from_tool(tool_obj(r["tool"]))
                seg = Segments()
                from_moves(seg, r["toolpath"].moves, 0, arc_tol=cell * 0.25)
                if not seg.count:
                    continue
                a = seg.arrays()
                worst = None
                for P, order, rapid in chunks(a, cell, min(60_000, max(3000, int(1.0e7 / (2 * stock.window(cutter.R) + 1) ** 2)))):
                    if check:
                        check()
                    if time.monotonic() - started > SECONDS:
                        raise CamError(UNKNOWN)
                    if rapid.any():
                        deep = stock.rapids_into(P[rapid], order[rapid], P[~rapid], order[~rapid], cutter)
                        i = int(np.argmax(deep))
                        if deep[i] > 0.05 and (worst is None or deep[i] > worst[0]):
                            worst = (float(deep[i]), *(float(v) for v in P[rapid][i]))
                    if (~rapid).any():
                        stock.cut(P[~rapid], cutter, 0.01, order[~rapid], True)
                if worst:
                    out[r["op"]["id"]] = worst
        except (CamError, ValueError, MemoryError):
            unknown.append(setup["id"])
    if unknown:
        out[""] = unknown
    return out


def chunks(a, cell, size):
    """Points along the segments in the order the tool takes them, a part at a time. The first point of the path counts too."""
    import numpy as np

    n = np.maximum(np.ceil(np.linalg.norm(a["p1"] - a["p0"], axis=1) / (cell * 0.5)).astype(np.int64), 1)
    cs = np.cumsum(n)
    s0, base = 0, 1
    yield a["p0"][:1], np.zeros(1, dtype=np.int64), np.ones(1, dtype=bool)
    while s0 < len(n):
        s1 = min(max(int(np.searchsorted(cs, (cs[s0 - 1] if s0 else 0) + size, side="right")), s0 + 1), len(n))
        cnt = n[s0:s1]
        sid = np.repeat(np.arange(s0, s1), cnt)
        t = (np.arange(len(sid)) - np.repeat(np.cumsum(cnt) - cnt, cnt) + 1.0) / np.repeat(cnt, cnt)
        yield a["p0"][sid] + (a["p1"][sid] - a["p0"][sid]) * t[:, None], base + np.arange(len(sid)), a["rapid"][sid]
        base += len(sid)
        s0 = s1


def warnings_for(doc, items, check=None) -> dict:
    """Texts for the operations whose rapid moves reach metal: {op: text}; the key "" holds one for the whole program."""
    hits = rapid_hits(doc, items, check)
    lost = hits.pop("", None)
    out = {oid: "%s %s" % (oid, SAYS % hit) for oid, hit in hits.items()}
    if lost:
        out[""] = UNKNOWN
    return out
