import copy
import math

from app.mold.settings import MoldError, number
from app.solid import planes, work
from app.solid.work import SolidError

HEADER = "MOLDFITTINGS"
SIDES = ("core", "cavity")
LIMIT = 200
FAR = 4.0
KINDS = {
    "channel": {"side": "core", "points": None, "level": None, "diameter": 8.0, "through": True, "wall": None},
    "pin": {"points": None, "diameter": 4.0, "clearance": 0.02, "head_diameter": None, "head_height": None},
    "sprue": {"points": None, "diameter": 3.0, "taper": 3.0, "slug": 0.0},
    "runner": {"points": None, "diameter": 5.0, "side": "both"},
    "gate": {"points": None, "width": 3.0, "thickness": 1.0, "side": "cavity"},
}
LABELS = {"channel": "Cooling channel", "pin": "Ejector pins", "sprue": "Sprue", "runner": "Runner", "gate": "Gate"}
NEED = {"channel": 2, "pin": 1, "sprue": 1, "runner": 2, "gate": 2}


def blank(d) -> dict:
    return {"next": 1 + (getattr(d, "id_base", None) or 0), "items": {}}


def header(d) -> dict:
    raw = d.header.get(HEADER)
    return copy.deepcopy(raw) if isinstance(raw, dict) else blank(d)


def items(d) -> dict:
    raw = d.header.get(HEADER)
    return raw.get("items", {}) if isinstance(raw, dict) else {}


def points_of(raw, need, what) -> list:
    if not isinstance(raw, (list, tuple)) or not raw:
        raise MoldError("%s needs points." % what)
    if not isinstance(raw[0], (list, tuple)):
        raw = [raw]
    out = []
    for p in raw:
        if len(p) not in (2, 3):
            raise MoldError("A point has two numbers on the parting plane, or three in the model.")
        out.append([number(c, "a point") for c in p])
    if len(out) < need:
        raise MoldError("%s needs at least %d points." % (what, need))
    if len(out) > 500:
        raise MoldError("%s takes up to 500 points." % what)
    return out


def clean(kind, given, old=None) -> dict:
    if kind not in KINDS:
        raise MoldError("A mold fitting is one of %s." % ", ".join(KINDS))
    what = LABELS[kind]
    rec = dict(old or KINDS[kind], kind=kind)
    bad = [k for k in given if k not in KINDS[kind] and k not in ("kind", "id", "label")]
    if bad:
        raise MoldError("%s has no value %s; it takes %s." % (what, ", ".join(sorted(bad)), ", ".join(KINDS[kind])))
    for key, val in given.items():
        if key == "points":
            rec[key] = points_of(val, NEED[kind], what)
        elif key == "side":
            allowed = SIDES + (("both",) if kind == "runner" else ())
            if val not in allowed:
                raise MoldError("The side is %s." % " or ".join(allowed))
            rec[key] = val
        elif key == "through":
            rec[key] = bool(val)
        elif key in ("diameter", "width", "thickness"):
            rec[key] = number(val, "The %s" % key, 1e-3, 1e4)
        elif key == "taper":
            rec[key] = number(val, "The included taper angle", 0.1, 30.0)
        elif key in ("clearance", "slug"):
            rec[key] = number(val, "The %s" % key, 0.0, 1e4)
        elif key in ("level", "wall", "head_diameter", "head_height"):
            rec[key] = number(val, "The %s" % key.replace("_", " "), 1e-3, 1e5, True)
        elif key == "label":
            rec[key] = str(val or "")[:80]
    if not rec.get("points"):
        raise MoldError("%s needs points." % what)
    if kind == "channel" and rec["level"] is None:
        rec["level"] = 2.5 * rec["diameter"]
    if kind == "gate" and len(rec["points"]) != 2:
        raise MoldError("A gate runs from one point on the runner to one point on the part.")
    if kind == "pin" and rec["head_diameter"] is not None and rec["head_diameter"] <= rec["diameter"]:
        raise MoldError("The head of an ejector pin is wider than the pin.")
    return rec


def add(d, body: dict) -> dict:
    head = header(d)
    if len(head["items"]) >= LIMIT:
        raise MoldError("A mold holds up to %d fittings." % LIMIT)
    rec = clean(str(body.get("kind") or ""), body)
    rec["id"] = "M%d" % head["next"]
    head["items"][rec["id"]] = rec
    head["next"] += 1
    d.set_header(HEADER, head)
    return rec


def change(d, fid: str, body: dict) -> dict:
    head = header(d)
    old = head["items"].get(fid)
    if old is None:
        raise MoldError("There is no mold fitting %s." % fid)
    if body.get("kind") not in (None, old["kind"]):
        raise MoldError("The kind of a fitting stays; add another one.")
    head["items"][fid] = clean(old["kind"], body, old)
    d.set_header(HEADER, head)
    return head["items"][fid]


def remove(d, fid: str) -> None:
    head = header(d)
    if head["items"].pop(fid, None) is None:
        raise MoldError("There is no mold fitting %s." % fid)
    d.set_header(HEADER, head)


class Shop:
    """Cuts the fittings into the two halves. Lengths are in mm, points lie on the parting plane."""

    def __init__(self, pull, height, s, core, cavity, part):
        self.n = planes.unit(pull)
        self.origin = [c * height for c in self.n]
        basis = planes.on_face(self.origin, self.n)
        self.x, self.y = basis["x"], basis["y"]
        self.s = s
        self.steel = {"core": core, "cavity": cavity}
        self.whole = dict(self.steel)
        self.part = part
        self.made = []
        self.melt = []
        self.pins = []
        self.holes = []
        self.notes = []
        spans = [self.reach(core), self.reach(cavity)]
        self.bottom, self.top = min(a for a, _b in spans), max(b for _a, b in spans)
        self.size = FAR * max(abs(self.top - self.bottom), *(b - a for a, b in zip(self.box(core)[:3], self.box(core)[3:])))

    def call(self, method, params):
        out = work.kcall(method, params, work.LONG)
        if out.get("id"):
            self.made.append(out["id"])
        return out

    def box(self, wid):
        return work.kcall("shape_summary", {"id": wid}, work.SHORT)["summary"]["bbox"]

    def reach(self, wid):
        b = self.box(wid)
        base = planes.dot(self.origin, self.n)
        low = sum(self.n[i] * (b[i] if self.n[i] > 0 else b[i + 3]) for i in range(3)) - base
        high = sum(self.n[i] * (b[i + 3] if self.n[i] > 0 else b[i]) for i in range(3)) - base
        return low, high

    def at(self, p, z=0.0):
        """A point in mm, z above the parting plane; three numbers are a model point dropped onto the plane."""
        q = [c * self.s for c in p]
        if len(q) == 3:
            u, v = planes.dot(q, self.x), planes.dot(q, self.y)
        else:
            u, v = q
        ou, ov = planes.dot(self.origin, self.x), planes.dot(self.origin, self.y)
        return [self.origin[i] + self.x[i] * (u - ou) + self.y[i] * (v - ov) + self.n[i] * z for i in range(3)]

    def cylinder(self, a, b, r):
        way = [b[i] - a[i] for i in range(3)]
        length = math.sqrt(sum(c * c for c in way))
        if length < 1e-6:
            raise MoldError("Two points of a fitting are the same.")
        return self.call("primitive", {"kind": "cylinder", "origin": a, "axis": [c / length for c in way], "radius": r, "height": length})["id"]

    def ball(self, a, r):
        return self.call("primitive", {"kind": "sphere", "origin": a, "axis": self.n, "radius": r})["id"]

    def bool(self, op, base, tools):
        """The result of a boolean, or None when nothing is left."""
        try:
            return self.call("boolean", {"op": op, "base": base, "tools": tools})["id"]
        except SolidError as err:
            if op != "fuse" and "empty" in str(err):
                return None
            raise

    def volume(self, wid) -> float:
        if wid is None:
            return 0.0
        return float(work.kcall("body_props", {"id": wid}, work.SHORT).get("volume") or 0.0)

    def join(self, parts):
        return parts[0] if len(parts) == 1 else self.bool("fuse", parts[0], parts[1:])

    def carve(self, side, tool):
        before = self.volume(self.steel[side])
        cut = self.bool("cut", self.steel[side], [tool])
        if cut is None:
            raise MoldError("A fitting takes the whole %s away." % side)
        self.steel[side] = cut
        return before - self.volume(cut)

    def channel(self, rec) -> dict:
        side, r = rec["side"], rec["diameter"] * self.s / 2.0
        z = rec["level"] * self.s * (-1.0 if side == "core" else 1.0)
        if not self.bottom < z < self.top:
            raise MoldError("The %s is not deep enough for a channel at that level." % side)
        pts = [self.at(p, z) for p in rec["points"]]
        if rec["through"]:
            pts[0] = self.beyond(pts[1], pts[0])
            pts[-1] = self.beyond(pts[-2], pts[-1])

        def tube(radius):
            parts = [self.cylinder(a, b, radius) for a, b in zip(pts, pts[1:])] + [self.ball(p, radius) for p in pts[1:-1]]
            return self.join(parts)

        wall = (rec["wall"] if rec["wall"] is not None else rec["diameter"] / 2.0) * self.s
        tool = tube(r)
        if self.bool("common", self.part, [tool]) is not None:
            raise MoldError("The cooling channel runs through the part; put it further from the parting plane.")
        if wall > 0 and self.bool("common", self.part, [tube(r + wall)]) is not None:
            self.notes.append("%s comes closer to the part than %g." % (rec["id"], wall / self.s))
        for name, hole in self.holes:
            if self.bool("common", hole, [tool]) is not None:
                self.notes.append("%s meets %s." % (rec["id"], name))
        self.holes.append((rec["id"], tool))
        return {"removed": self.carve(side, tool)}

    def beyond(self, a, b):
        way = [b[i] - a[i] for i in range(3)]
        n = math.sqrt(sum(c * c for c in way)) or 1.0
        return [b[i] + way[i] / n * self.size for i in range(3)]

    def pin(self, rec) -> dict:
        r, gap = rec["diameter"] * self.s / 2.0, rec["clearance"] * self.s
        head_r = (rec["head_diameter"] or 1.8 * rec["diameter"]) * self.s / 2.0
        head_h = (rec["head_height"] or 0.6 * rec["diameter"]) * self.s
        removed = 0.0
        for k, p in enumerate(rec["points"]):
            name = rec["id"] if len(rec["points"]) == 1 else "%s pin %d" % (rec["id"], k + 1)
            low, high = self.at(p, self.bottom), self.at(p, self.top)
            full = self.cylinder(low, high, r)
            if self.bool("common", self.part, [full]) is None:
                self.notes.append("%s does not touch the part." % name)
            body = self.bool("common", self.whole["core"], [full])
            if body is None:
                raise MoldError("%s misses the core." % name)
            head = self.cylinder(low, self.at(p, self.bottom - head_h), head_r)
            self.pins.append(self.join([body, head]))
            tool = self.cylinder(low, high, r + gap)
            for other, hole in self.holes:
                if self.bool("common", hole, [tool]) is not None:
                    self.notes.append("%s meets %s." % (name, other))
            self.holes.append((name, tool))
            removed += self.carve("core", tool)
        return {"removed": removed}

    def sprue(self, rec) -> dict:
        removed = 0.0
        for p in rec["points"]:
            r = rec["diameter"] * self.s / 2.0
            wide = r + self.top * math.tan(math.radians(rec["taper"] / 2.0))
            tool = self.call("primitive", {"kind": "cone", "origin": self.at(p, self.top), "axis": [-c for c in self.n], "radius1": r, "radius2": wide, "height": self.top})["id"]
            gone = self.carve("cavity", tool)
            if gone <= 0.0:
                raise MoldError("The sprue misses the cavity block; move its point inside, or widen the margin of the block.")
            removed += gone
            self.melt.append(tool)
            if rec["slug"]:
                well = self.cylinder(self.at(p), self.at(p, -rec["slug"] * self.s), wide)
                removed += self.carve("core", well)
                self.melt.append(well)
        return {"removed": removed}

    def runner(self, rec) -> dict:
        r = rec["diameter"] * self.s / 2.0
        pts = [self.at(p) for p in rec["points"]]
        tube = self.join([self.cylinder(a, b, r) for a, b in zip(pts, pts[1:])] + [self.ball(p, r) for p in pts])
        return self.flow(rec, tube)

    def flow(self, rec, tool) -> dict:
        removed = 0.0
        for side in SIDES if rec["side"] == "both" else (rec["side"],):
            piece = self.bool("common", self.slab(side), [tool])
            if piece is None:
                continue
            removed += self.carve(side, piece)
            self.melt.append(piece)
        return {"removed": removed}

    def slab(self, side):
        """Everything on one side of the parting plane inside the block."""
        up = side == "cavity"
        half = self.size
        height = self.top if up else -self.bottom
        loops = [{"vertices": [[-half, -half, 0.0], [half, -half, 0.0], [half, half, 0.0], [-half, half, 0.0]], "outer": True}]
        centre = [sum(b[i] + b[i + 3] for b in (self.box(self.whole["core"]),)) / 2.0 for i in range(3)]
        lift = planes.dot([centre[i] - self.origin[i] for i in range(3)], self.n)
        base = [centre[i] - self.n[i] * lift for i in range(3)]
        return self.call("primitive", {"kind": "extrude", "loops": loops, "plane": {"origin": base, "normal": self.n, "xdir": self.x}, "height": height if up else -height})["id"]

    def gate(self, rec) -> dict:
        a, b = (self.at(p) for p in rec["points"])
        way = [b[i] - a[i] for i in range(3)]
        length = math.sqrt(sum(c * c for c in way))
        if length < 1e-6:
            raise MoldError("The two points of a gate are the same.")
        along = [c / length for c in way]
        w = rec["width"] * self.s / 2.0
        t = rec["thickness"] * self.s * (1.0 if rec["side"] == "cavity" else -1.0)
        loops = [{"vertices": [[0.0, -w, 0.0], [length, -w, 0.0], [length, w, 0.0], [0.0, w, 0.0]], "outer": True}]
        tool = self.call("primitive", {"kind": "extrude", "loops": loops, "plane": {"origin": a, "normal": self.n, "xdir": along}, "height": t})["id"]
        if not self.touches(tool, along, length):
            self.notes.append("%s does not reach the part." % rec["id"])
        removed = self.carve(rec["side"], tool)
        self.melt.append(tool)
        return {"removed": removed}

    def touches(self, tool, along, length) -> bool:
        step = 1e-3 * self.s
        nudged = self.call("transform", {"id": tool, "matrix": [1, 0, 0, along[0] * step, 0, 1, 0, along[1] * step, 0, 0, 1, along[2] * step]})["id"]
        return self.bool("common", self.part, [nudged]) is not None


ORDER = ("sprue", "runner", "gate", "pin", "channel")


def cut(d, pull, height_mm, core, cavity, part):
    """The two halves with every fitting cut in, the pins, the shot, and what happened to each fitting."""
    todo = sorted(items(d).values(), key=lambda r: (ORDER.index(r["kind"]), r["id"]))
    if not todo:
        return None
    s = work.mm(d)
    shop = Shop(pull, height_mm, s, core, cavity, part)
    rows = []
    for rec in todo:
        try:
            got = getattr(shop, rec["kind"])(rec)
            rows.append({"id": rec["id"], "kind": rec["kind"], "ok": True, "message": "", "removed": got["removed"] / s ** 3})
        except (MoldError, SolidError) as err:
            rows.append({"id": rec["id"], "kind": rec["kind"], "ok": False, "message": str(err), "removed": 0.0})
    feed = None
    if shop.melt:
        feed = shop.join(list(dict.fromkeys(shop.melt)))
        feed = shop.bool("cut", feed, [part])
    out = {"core": shop.steel["core"], "cavity": shop.steel["cavity"], "pins": shop.pins, "feed": feed, "feed_volume": shop.volume(feed) / s ** 3, "rows": rows, "notes": shop.notes}
    keep = {out["core"], out["cavity"], feed, *shop.pins}
    out["spare"] = [w for w in dict.fromkeys(shop.made) if w not in keep]
    return out
