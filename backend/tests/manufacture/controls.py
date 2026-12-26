"""A strict reader of machine programs, written from the public word address standard (ISO 6983, RS274) and the published word lists of each control family.

It shares no code with the app. It keeps the state a control keeps (modes, plane, units, offsets, length, compensation, spindle, coolant, position)
and lists everything a control would stop at or take differently from what was meant. Lengths come back in millimetres."""
import math
import re

WORD = re.compile(r"([A-Z])([-+]?(?:\d+\.\d*|\.\d+|\d+))")
AXES = "XYZABC"
MOTION = {"G0", "G1", "G2", "G3"}
CYCLES = {"G73": "chip", "G81": "drill", "G82": "dwell", "G83": "peck"}
GROUPS = [MOTION | set(CYCLES) | {"G80", "G33", "G32"}, {"G17", "G18", "G19"}, {"G20", "G21"}, {"G90", "G91"}, {"G93", "G94", "G95"}, {"G96", "G97"}, {"G40", "G41", "G42"}, {"G43", "G43.4", "G49"}, {"G98", "G99"}, {"G7", "G8"}, {"G90.1", "G91.1"}, {"G61", "G64"}, {"M3", "M4", "M5"}]
WCS = ["G54", "G55", "G56", "G57", "G58", "G59", "G59.1", "G59.2", "G59.3"]
BASE = MOTION | {"G4", "G17", "G18", "G19", "G20", "G21", "G40", "G80", "G90", "G91", "G94"} | set(WCS[:6])
FULL = BASE | set(CYCLES) | {"G41", "G42", "G43", "G49", "G98", "G99", "G28", "G53"}
MCODES = {"M0", "M1", "M2", "M3", "M4", "M5", "M7", "M8", "M9", "M30"}
FAMILIES = {
    "fanuc": {"g": FULL | {"G43.4"}, "m": MCODES | {"M6"}, "point": True, "percent": True, "o": True, "length": True, "dwell": "ms", "home": "G28", "slots": 6},
    "haas": {"g": FULL, "m": MCODES | {"M6"}, "point": True, "percent": True, "o": True, "length": True, "dwell": "ms", "home": "G53", "slots": 6},
    "linuxcnc": {"g": FULL | set(WCS) | {"G64", "G61", "G90.1", "G91.1", "G93", "G95", "G96", "G97", "G7", "G8", "G33"}, "m": MCODES | {"M6"}, "length": True, "dwell": "s", "slots": 9},
    "mach3": {"g": FULL | {"G90.1", "G91.1", "G93", "G61", "G64"}, "m": MCODES | {"M6"}, "length": True, "dwell": "s", "slots": 6},
    "grbl": {"g": BASE | {"G91.1", "G49", "G93", "G28", "G53"}, "m": MCODES, "length": False, "dwell": "s", "slots": 6, "line": 78},
}


class Step:
    def __init__(self, kind, start, end, feed, line, **more):
        self.kind, self.start, self.end, self.feed, self.line = kind, tuple(start), tuple(end), feed, line
        self.centre = more.get("centre")
        self.plane = more.get("plane", 17)
        self.abc = more.get("abc", (0.0, 0.0, 0.0))
        self.comp = more.get("comp")
        self.tool = more.get("tool")
        self.cycle = more.get("cycle", False)
        self.coolant = more.get("coolant")
        self.rpm = more.get("rpm", 0.0)
        self.slot = more.get("slot")
        self.turn = more.get("turn")

    def points(self, tol=0.002):
        if self.kind not in (2, 3):
            return [self.start, self.end]
        a, b, c = {17: (0, 1, 2), 18: (2, 0, 1), 19: (1, 2, 0)}[self.plane]
        r = math.hypot(self.start[a] - self.centre[a], self.start[b] - self.centre[b])
        t0 = math.atan2(self.start[b] - self.centre[b], self.start[a] - self.centre[a])
        sweep = self.sweep()
        n = max(4, int(abs(sweep) / (2 * math.acos(max(0.0, 1 - tol / max(r, tol * 1.01))))) + 1)
        out = []
        for k in range(n + 1):
            p = [0.0, 0.0, 0.0]
            p[a] = self.centre[a] + r * math.cos(t0 + sweep * k / n)
            p[b] = self.centre[b] + r * math.sin(t0 + sweep * k / n)
            p[c] = self.start[c] + (self.end[c] - self.start[c]) * k / n
            out.append(tuple(p))
        out[-1] = self.end
        return out

    def sweep(self):
        if self.turn is not None:
            return self.turn
        a, b = {17: (0, 1), 18: (2, 0), 19: (1, 2)}[self.plane]
        t0 = math.atan2(self.start[b] - self.centre[b], self.start[a] - self.centre[a])
        t1 = math.atan2(self.end[b] - self.centre[b], self.end[a] - self.centre[a])
        if math.hypot(self.start[a] - self.end[a], self.start[b] - self.end[b]) < 1e-9:
            return 2 * math.pi if self.kind == 3 else -2 * math.pi
        s = (t1 - t0) % (2 * math.pi)
        return s if self.kind == 3 else s - 2 * math.pi


class Control:
    def __init__(self, text, family, home=300.0):
        self.f = FAMILIES[family]
        self.family = family
        self.faults, self.steps, self.stops = [], [], []
        self.pos = [None, None, None]
        self.abc = [0.0, 0.0, 0.0]
        self.home = home
        self.mode = {"units": None, "dist": None, "plane": None, "motion": None, "comp": None, "ret": "G98", "arc": "G91.1", "frev": False}
        self.slot = None
        self.feed = self.rpm = 0.0
        self.spin = None
        self.coolant = set()
        self.tool = self.length = None
        self.cycle = {}
        self.initial = None
        self.ended = False
        lines = text.split("\n")
        if lines and lines[-1] == "":
            lines.pop()
        if self.f.get("percent") and (lines[0] != "%" or lines[-1] != "%"):
            self.faults.append((0, "the program is not framed by percent signs"))
        numbered = [ln for ln in lines if ln[:1] == "N"]
        self.numbers = [int(re.match(r"N(\d+)", ln).group(1)) for ln in numbered]
        for i, raw in enumerate(lines, 1):
            self.block(i, raw)
        if not self.ended:
            self.fault(len(lines), "the program does not end")
        if self.spin:
            self.fault(len(lines), "the spindle still turns at the end")
        if self.coolant:
            self.fault(len(lines), "the coolant still runs at the end")

    def fault(self, i, text):
        self.faults.append((i, text))

    def block(self, i, raw):
        if not raw.isascii():
            return self.fault(i, "a sign outside ASCII")
        if raw == "%" and self.f.get("percent"):
            return None
        if self.ended:
            return self.fault(i, "text after the end")
        if re.search(r"\([^)]*\(", raw) or raw.count("(") != raw.count(")"):
            self.fault(i, "nested or open comment")
        line = re.sub(r"\([^)]*\)", "", raw).strip()
        if not line:
            return None
        if self.f.get("o") and i == 2:
            if not re.fullmatch(r"O\d{4,5}", line):
                self.fault(i, "the second line is not a program number")
            return None
        line = re.sub(r"^N\d+\s*", "", line)
        if len(line) > self.f.get("line", 128):
            self.fault(i, "the line is too long")
        text = line.replace(" ", "")
        words = WORD.findall(text)
        if "".join(a + b for a, b in words) != text:
            return self.fault(i, "cannot be read: %s" % line)
        g, m, w = [], [], {}
        for a, v in words:
            if a in "GM":
                code = a + v
                code = re.sub(r"^([GM])0+(\d)", r"\1\2", code)
                (g if a == "G" else m).append(code)
                if code not in self.f[a.lower()]:
                    self.fault(i, "unknown code %s" % code)
            elif a in w:
                self.fault(i, "%s twice" % a)
            else:
                w[a] = v
        for grp in GROUPS:
            if len([c for c in g + m if c in grp]) > 1:
                self.fault(i, "two codes of one group: %s" % line)
        self.run(i, g, m, w, line)
        return None

    def number(self, i, a, w, length=True):
        v = w[a]
        k = 25.4 if self.mode["units"] == "G20" else 1.0
        if length and self.f.get("point") and "." not in v and float(v) != 0.0:
            self.fault(i, "%s%s has no decimal point, so the control takes it as the smallest step" % (a, v))
            return float(v) * (0.001 if k == 1.0 else 0.00254)
        return float(v) * k if length else float(v)

    def run(self, i, g, m, w, line):
        md = self.mode
        for c in g:
            if c in ("G20", "G21"):
                if self.steps:
                    self.fault(i, "the units change after the first move")
                md["units"] = c
        if self.f["g"] & {"G95"}:
            if "G95" in g:
                md["frev"] = True
            if "G94" in g:
                md["frev"] = False
        if "F" in w:
            self.feed = float(w["F"]) * (25.4 if md["units"] == "G20" else 1.0)
            if self.feed <= 0:
                self.fault(i, "feed of zero")
        if "S" in w:
            self.rpm = float(w["S"])
            if self.f.get("point") and "." in w["S"]:
                self.fault(i, "a spindle speed with decimals")
        if "M6" in m:
            if "T" not in w:
                self.fault(i, "tool change without a tool")
            if self.spin or self.coolant:
                self.fault(i, "tool change with the spindle or coolant on")
            if self.f.get("home") and self.pos[2] != self.home:
                self.fault(i, "tool change away from the change height")
            self.tool = int(float(w.get("T", 0)))
            self.length = None
        for c in m:
            if c in ("M3", "M4"):
                if not self.rpm:
                    self.fault(i, "spindle start without a speed")
                self.spin = c
            elif c == "M5":
                self.spin = None
            elif c in ("M7", "M8"):
                self.coolant.add(c)
            elif c == "M9":
                self.coolant.clear()
            elif c in ("M0", "M1"):
                self.stops.append((i, c, tuple(self.pos), bool(self.spin)))
            elif c in ("M2", "M30"):
                self.ended = True
        if "G4" in g:
            v = w.get("P")
            if v is None or self.f["dwell"] == "ms" and "." in v or set(w) - {"P"}:
                self.fault(i, "a dwell without a proper time")
            else:
                self.steps.append(Step("dwell", self.pos, self.pos, float(v) / (1000.0 if self.f["dwell"] == "ms" else 1.0), i))
            return
        for c in g:
            if c in ("G17", "G18", "G19"):
                if md["comp"] and c != md["plane"]:
                    self.fault(i, "plane change with compensation on")
                md["plane"] = c
            elif c in ("G90", "G91"):
                md["dist"] = c
            elif c in ("G90.1", "G91.1"):
                md["arc"] = c
            elif c in ("G98", "G99"):
                md["ret"] = c
            elif c in WCS:
                if md["comp"]:
                    self.fault(i, "offset change with compensation on")
                self.slot = WCS.index(c) + 1
            elif c in ("G41", "G42"):
                if md["plane"] != "G17":
                    self.fault(i, "compensation outside the XY plane")
                if "D" not in w:
                    self.fault(i, "compensation without a D number")
                md["comp"] = c
                self.comp_new = True
            elif c == "G40":
                md["comp"] = None
            elif c in ("G43", "G43.4"):
                if "H" not in w or self.tool is None:
                    self.fault(i, "tool length without a number or a tool")
                self.length = int(float(w.get("H", 0)))
            elif c == "G49":
                self.length = None
            elif c == "G64" and "P" in w:
                w.pop("P")
        axes = [a for a in AXES if a in w]
        if "G28" in g:
            if md["dist"] != "G91" or axes != ["Z"] or float(w["Z"]) != 0.0:
                self.fault(i, "a reference return that first moves elsewhere")
            self.move_z_home(i)
            return
        if "G53" in g:
            if md["dist"] != "G90" or "G0" not in g:
                self.fault(i, "machine coordinates need G90 and G0")
            if "Z" in w:
                self.move_z_home(i)
            elif self.pos[2] != self.home:
                self.fault(i, "a sideways machine move below the change height")
            md["motion"] = "G0"
            return
        for c in g:
            if c in MOTION or c in CYCLES or c in ("G33", "G32"):
                md["motion"] = c
                if c in CYCLES:
                    self.cycle = {}
                    self.initial = self.pos[2]
            elif c == "G80":
                md["motion"] = None
        offs = [a for a in "IJK" if a in w]
        if not axes and not (offs and md["motion"] in ("G2", "G3")):
            if any(c in MOTION or c in CYCLES for c in g):
                self.fault(i, "a motion word that moves nothing: %s" % line)
            return
        if md["motion"] is None:
            self.fault(i, "axis words without a motion mode")
            return
        for need, name in ((md["units"], "units"), (md["dist"], "distance mode"), (md["plane"], "plane"), (self.slot, "work offset")):
            if need is None:
                self.fault(i, "a move before the %s" % name)
        if md["dist"] == "G91":
            self.fault(i, "a move in incremental mode")
        if self.f["length"] and self.length is None and "Z" in w:
            self.fault(i, "a Z move without the tool length")
        if md["motion"] in CYCLES:
            return self.drill(i, w)
        end = list(self.pos)
        abc = list(self.abc)
        for a in axes:
            if a in "XYZ":
                end["XYZ".index(a)] = self.number(i, a, w)
            else:
                if self.f.get("point") and "." not in w[a] and float(w[a]) != 0.0:
                    self.fault(i, "%s has no decimal point" % a)
                abc["ABC".index(a)] = float(w[a])
        kind = {"G0": 0, "G1": 1, "G2": 2, "G3": 3, "G32": 33, "G33": 33}[md["motion"]]
        if kind:
            self.cutting(i)
        elif md["comp"]:
            self.fault(i, "a rapid with compensation on")
        centre = None
        plane = int(md["plane"][1:]) if md["plane"] else 17
        if kind in (2, 3):
            if getattr(self, "comp_new", False):
                self.fault(i, "compensation starts on an arc")
            centre = self.centre(i, w, offs, end, plane)
            if centre is None:
                return None
        if axes and any(a in "XYZ" for a in axes):
            self.comp_new = False
        self.add(kind, end, i, centre=centre, plane=plane, abc=tuple(abc))
        self.abc = abc
        return None

    def centre(self, i, w, offs, end, plane):
        a, b, letters = {17: (0, 1, "IJ"), 18: (2, 0, "KI"), 19: (1, 2, "JK")}[plane]
        if None in self.pos:
            self.fault(i, "an arc before the position is known")
            return None
        if any(o not in letters for o in offs) or not offs:
            self.fault(i, "an arc with the wrong centre words for its plane")
            return None
        c = list(self.pos)
        for o in offs:
            c["IJK".index(o)] += self.number(i, o, w)
        r0 = math.hypot(self.pos[a] - c[a], self.pos[b] - c[b])
        r1 = math.hypot(end[a] - c[a], end[b] - c[b])
        if r0 < 1e-6 or abs(r0 - r1) > 0.005:
            self.fault(i, "the ends of an arc lie on different radii: %.4f and %.4f" % (r0, r1))
        return c

    def cutting(self, i):
        if not self.spin:
            self.fault(i, "a cutting move with the spindle off")
        if self.feed <= 0:
            self.fault(i, "a cutting move without a feed")

    def add(self, kind, end, i, **more):
        self.steps.append(Step(kind, self.pos, end, self.feed, i, comp=self.mode["comp"], tool=self.tool, rpm=self.rpm, slot=self.slot, coolant=bool(self.coolant), **{"abc": tuple(self.abc), **more}))
        self.pos = list(end)

    def move_z_home(self, i):
        self.add(0, [self.pos[0], self.pos[1], self.home], i)

    def drill(self, i, w):
        kind = CYCLES[self.mode["motion"]]
        self.cutting(i)
        for a in "ZRQP":
            if a in w:
                self.cycle[a] = float(w[a]) if a == "P" else self.number(i, a, w)
        need = {"drill": "ZR", "dwell": "ZRP", "peck": "ZRQ", "chip": "ZRQ"}[kind]
        if any(a not in self.cycle for a in need):
            return self.fault(i, "a cycle without %s" % need)
        if kind in ("peck", "chip") and self.cycle["Q"] <= 0:
            return self.fault(i, "a peck of nothing")
        if self.mode["plane"] != "G17":
            self.fault(i, "a drilling cycle outside the XY plane")
        if self.mode["comp"]:
            self.fault(i, "a drilling cycle with compensation on")
        x = self.number(i, "X", w) if "X" in w else self.pos[0]
        y = self.number(i, "Y", w) if "Y" in w else self.pos[1]
        z, r = self.cycle["Z"], self.cycle["R"]
        if z >= r:
            self.fault(i, "a hole bottom above the retract plane")
        if self.pos[2] is None or self.pos[2] < r - 1e-9:
            self.fault(i, "a drilling cycle that starts below its retract plane")
        self.add(0, [x, y, self.pos[2]], i, cycle=True)
        self.add(0, [x, y, r], i, cycle=True)
        self.add(1, [x, y, z], i, cycle=kind)
        if kind == "dwell":
            self.steps.append(Step("dwell", self.pos, self.pos, self.cycle["P"] / (1000.0 if self.f["dwell"] == "ms" else 1.0), i))
        self.add(0, [x, y, max(self.initial, r) if self.mode["ret"] == "G98" else r], i, cycle=True)
        return None


def cutting_points(steps, tol=0.002):
    out = []
    for s in steps:
        if s.kind in (1, 2, 3, 33):
            pts = s.points(tol)
            out.append(pts)
    return out


class Block:
    """A block of stock on a grid that remembers how deep it has been cut under a flat ended tool."""

    def __init__(self, lo, hi, cell=0.5):
        import numpy as np

        self.np, self.cell, self.lo, self.top = np, cell, lo, hi[2]
        nx, ny = int(round((hi[0] - lo[0]) / cell)), int(round((hi[1] - lo[1]) / cell))
        self.x = lo[0] + (np.arange(nx) + 0.5) * cell
        self.y = lo[1] + (np.arange(ny) + 0.5) * cell
        self.z = np.full((nx, ny), float(hi[2]))

    def pass_over(self, points, radius, cut):
        """The deepest the tool goes into standing material along the points; the material is taken away when the move cuts."""
        np, worst = self.np, 0.0
        for a, b in zip(points, points[1:]):
            n = max(1, int(math.dist(a, b) / self.cell) + 1)
            for k in range(n + 1):
                p = [a[q] + (b[q] - a[q]) * k / n for q in range(3)]
                if p[2] >= self.top - 1e-9:
                    continue
                i0, i1 = np.searchsorted(self.x, (p[0] - radius, p[0] + radius))
                j0, j1 = np.searchsorted(self.y, (p[1] - radius, p[1] + radius))
                if i0 == i1 or j0 == j1:
                    continue
                part = self.z[i0:i1, j0:j1]
                under = (self.x[i0:i1, None] - p[0]) ** 2 + (self.y[None, j0:j1] - p[1]) ** 2 < (radius - (0.0 if cut else 0.75 * self.cell)) ** 2
                if not under.any():
                    continue
                worst = max(worst, float((part[under] - p[2]).max()))
                if cut:
                    part[under] = np.minimum(part[under], p[2])
        return worst


def rapids_through_material(steps, lo, hi, radii, tol=0.01):
    block, bad = Block(lo, hi), []
    for s in steps:
        if s.kind == "dwell" or None in s.start or None in s.end:
            continue
        r = radii[s.tool] if s.tool in radii else max(radii.values())
        depth = block.pass_over(s.points(0.01), r, s.kind != 0)
        if s.kind == 0 and depth > tol:
            bad.append((s.line, round(depth, 3)))
    return bad


class Sinumerik(Control):
    """The ISO words of a Sinumerik mill with MCALL drilling cycles. The words after a cycle are RTP, RFP, SDIS, DP, DPR and then DTB, or FDEP to VARI."""

    CODES = {"G0", "G1", "G2", "G3", "G4", "G17", "G18", "G19", "G40", "G41", "G42", "G54", "G55", "G56", "G57", "G90", "G94", "G700", "G710"}

    def __init__(self, text, home=300.0):
        self.called = None
        FAMILIES["sinumerik"] = {"g": self.CODES | {"G20", "G21", "G43"}, "m": MCODES | {"M6"}, "length": True, "dwell": "s", "slots": 4}
        super().__init__(text, "sinumerik", home)

    def block(self, i, raw):
        line = raw.split(";", 1)[0].strip()
        if not line:
            return None
        if self.ended:
            return self.fault(i, "text after the end")
        if line == "G0 SUPA Z0":
            return self.move_z_home(i)
        if line == "D1":
            if self.tool is None:
                self.fault(i, "an offset without a tool")
            self.length = 1
            return None
        if line == "MCALL":
            if self.called is None:
                self.fault(i, "a cycle ends that was never started")
            self.called = None
            return None
        if line.startswith("MCALL "):
            m = re.fullmatch(r"MCALL CYCLE(81|82|83)\(([-\d.,]*)\)", line)
            if not m:
                return self.fault(i, "cannot be read: %s" % line)
            v = [float(q) if q else None for q in m.group(2).split(",")]
            k = 25.4 if self.mode["units"] == "G20" else 1.0
            back, face, gap, deep = (q * k for q in v[:4])
            if len(v) != {"81": 4, "82": 6, "83": 12}[m.group(1)] or not back >= face + gap - 1e-6 > face > deep or gap <= 0:
                self.fault(i, "a cycle with wrong numbers: %s" % line)
            if m.group(1) == "83" and not deep - 1e-6 <= v[5] * k < face:
                self.fault(i, "a first depth outside the hole")
            kind = {"81": "drill", "82": "dwell", "83": "peck" if v[-1] else "chip"}[m.group(1)]
            self.called = (kind, face + gap, deep, back)
            return None
        g = re.match(r"G4 F([\d.]+)$", line)
        if g:
            self.steps.append(Step("dwell", self.pos, self.pos, float(g.group(1)), i))
            return None
        for code in re.findall(r"G\d+", line):
            if code not in self.CODES:
                self.fault(i, "unknown code %s" % code)
        line = line.replace("G710", "G21").replace("G700", "G20")
        line = re.sub(r"\b(G4[12])\b", r"\1 D1", line)
        super().block(i, line)
        if self.called and self.steps[-1].line == i and "X" in line:
            kind, r, z, back = self.called
            self.cutting(i)
            x, y, _ = self.pos
            self.add(0, [x, y, r], i, cycle=True)
            self.add(1, [x, y, z], i, cycle=kind)
            self.add(0, [x, y, back], i, cycle=True)
        return None


class Conversational(Control):
    """Plain language blocks: numbered from zero without a gap, positions with a sign, FMAX for one block only, feeds of an inch program in tenths of an inch."""

    XYZ = r"(?: X([-+][\d.]+))?(?: Y([-+][\d.]+))?(?: Z([-+][\d.]+))?(?: A([-+][\d.]+))?(?: C([-+][\d.]+))?"

    def __init__(self, text, home=300.0):
        FAMILIES["conversational"] = {"g": set(), "m": set(), "length": False}
        self.home, self.family = home, "conversational"
        self.f = FAMILIES["conversational"]
        self.faults, self.steps, self.stops = [], [], []
        self.pos, self.abc = [None, None, None], [0.0, 0.0, 0.0]
        self.mode = {"comp": None}
        self.feed = self.rpm = 0.0
        self.spin = self.tool = self.slot = None
        self.coolant, self.ended = set(), False
        self.cc = self.called = None
        lines = text.rstrip("\n").split("\n")
        blocks = []
        for ln in lines:
            if ln.startswith("  "):
                blocks[-1][1] += ln
            else:
                blocks.append([len(blocks), ln])
        first = re.fullmatch(r"0 BEGIN PGM ([\w-]+) (MM|INCH)", blocks[0][1])
        if not first or blocks[-1][1] != "%d END PGM %s %s" % (len(blocks) - 1, first.group(1), first.group(2)):
            self.fault(0, "the program is not framed by BEGIN PGM and END PGM")
        self.k = 25.4 if first and first.group(2) == "INCH" else 1.0
        self.kf = 2.54 if self.k > 1 else 1.0
        for n, ln in blocks[1:-1]:
            m = re.match(r"(\d+) (.*)", ln)
            if not m or int(m.group(1)) != n:
                self.fault(n, "a block number out of order")
                continue
            self.one(n, m.group(2))
        if not self.ended or self.spin or self.coolant:
            self.fault(len(blocks), "the program ends with something running")

    def one(self, i, s):
        if s.startswith(";"):
            return None
        m = re.fullmatch(r"TOOL CALL (\d+) Z", s)
        if m:
            if self.spin or self.coolant or self.pos[2] != self.home:
                self.fault(i, "tool change with something running or away from the change height")
            self.tool = int(m.group(1))
            return None
        m = re.fullmatch(r"TOOL CALL Z S(\d+)", s)
        if m:
            self.rpm = float(m.group(1))
            return None
        m = re.fullmatch(r"CYCL DEF 247 .*Q339=(\d+) .*", s)
        if m:
            self.slot = int(m.group(1))
            return None
        if s.startswith("CYCL DEF 9."):
            m = re.fullmatch(r"CYCL DEF 9.1 DWELL ([\d.]+)", s)
            if m:
                self.steps.append(Step("dwell", self.pos, self.pos, float(m.group(1)), i))
            elif s != "CYCL DEF 9.0 DWELL TIME":
                self.fault(i, "cannot be read: %s" % s)
            return None
        m = re.match(r"CYCL DEF (200|203) ", s)
        if m:
            q = {a: b for a, b in re.findall(r"Q(\d+)=(\S+)", s)}
            need = ["200", "201", "206", "202", "210", "203", "204", "211"] + (["212", "213", "205", "208", "256"] if m.group(1) == "203" else [])
            if sorted(q) != sorted(need):
                return self.fault(i, "a cycle with the wrong parameters")
            top, gap, deep, back = (float(q[a]) * self.k for a in ("203", "200", "201", "204"))
            if gap <= 0 or deep >= 0 or back < gap - 1e-6 or float(q["202"]) <= 0:
                self.fault(i, "a cycle with wrong numbers")
            kind = "chip" if m.group(1) == "203" else "dwell" if float(q["211"]) else "peck" if float(q["202"]) * self.k < -deep - 1e-6 else "drill"
            self.called = (kind, top + gap, top + deep, top + back, float(q["206"]) * self.kf)
            return None
        m = re.fullmatch(r"L((?: M\d+)+)", s)
        if m:
            for c in m.group(1).split():
                if c in ("M3", "M4"):
                    if not self.rpm:
                        self.fault(i, "spindle start without a speed")
                    self.spin = c
                elif c == "M5":
                    self.spin = None
                elif c in ("M7", "M8"):
                    self.coolant.add(c)
                elif c == "M9":
                    self.coolant.clear()
                elif c in ("M0", "M1"):
                    self.stops.append((i, c, tuple(self.pos), bool(self.spin)))
                elif c in ("M2", "M30"):
                    self.ended = True
                elif c not in ("M128", "M129"):
                    self.fault(i, "unknown code %s" % c)
            return None
        if s == "L Z+0 R0 FMAX M91":
            return self.move_z_home(i)
        m = re.fullmatch("L" + self.XYZ + r"(?: (R0|RL|RR))?(?: (FMAX|F[\d.]+))?( M99)?", s)
        if m and any(m.groups()[:5]):
            v = m.groups()
            end = [self.pos[q] if v[q] is None else float(v[q]) * self.k for q in range(3)]
            abc = (self.abc[0] if v[3] is None else float(v[3]), 0.0, self.abc[2] if v[4] is None else float(v[4]))
            if v[5]:
                self.mode["comp"] = None if v[5] == "R0" else v[5]
            if self.tool is None or self.slot is None:
                self.fault(i, "a move before the tool and the datum")
            if v[6] == "FMAX":
                self.add(0, end, i, abc=abc)
            else:
                if v[6]:
                    self.feed = float(v[6][1:]) * self.kf
                self.cutting(i)
                self.add(1, end, i, abc=abc)
            self.abc = list(abc)
            if v[7]:
                if self.called is None:
                    return self.fault(i, "a cycle call without a cycle")
                kind, r, z, back, f = self.called
                self.add(0, [end[0], end[1], r], i, cycle=True)
                self.cutting(i)
                was, self.feed = self.feed, f
                self.add(1, [end[0], end[1], z], i, cycle=kind)
                self.feed = was
                self.add(0, [end[0], end[1], back], i, cycle=True)
            return None
        m = re.fullmatch(r"CC X([-+][\d.]+) Y([-+][\d.]+)", s)
        if m:
            self.cc = (float(m.group(1)) * self.k, float(m.group(2)) * self.k)
            return None
        m = re.fullmatch(r"C X([-+][\d.]+) Y([-+][\d.]+) DR([-+])(?: F([\d.]+))?", s)
        if m:
            if m.group(4):
                self.feed = float(m.group(4)) * self.kf
            end = [float(m.group(1)) * self.k, float(m.group(2)) * self.k, self.pos[2]]
            c = [*self.cc, self.pos[2]]
            if abs(math.dist(self.pos[:2], c[:2]) - math.dist(end[:2], c[:2])) > 0.01:
                self.fault(i, "the ends of an arc lie on different radii")
            self.cutting(i)
            self.add(3 if m.group(3) == "+" else 2, end, i, centre=c)
            return None
        m = re.fullmatch(r"CP IPA([-+][\d.]+) IZ([-+][\d.]+) DR([-+])(?: F([\d.]+))?", s)
        if m:
            if m.group(4):
                self.feed = float(m.group(4)) * self.kf
            turn, rise = math.radians(float(m.group(1))), float(m.group(2)) * self.k
            if (turn > 0) != (m.group(3) == "+"):
                self.fault(i, "a helix that turns against its angle")
            a = math.atan2(self.pos[1] - self.cc[1], self.pos[0] - self.cc[0]) + turn
            r = math.dist(self.pos[:2], self.cc)
            self.cutting(i)
            self.add(3 if turn > 0 else 2, [self.cc[0] + r * math.cos(a), self.cc[1] + r * math.sin(a), self.pos[2] + rise], i, centre=[*self.cc, self.pos[2]], turn=turn)
            return None
        return self.fault(i, "cannot be read: %s" % s)


def read(text, family):
    return {"sinumerik": Sinumerik, "conversational": Conversational}.get(family, lambda t: Control(t, family))(text)
