import datetime
import json
import math
import os
import re

from app.cam import lathe_words, limits
from app.cam import toolpath as T
from app.cam.limits import CamError
from app.core import config

ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}$")
VARS = {"program", "date", "units", "units_code", "tool", "name", "h", "d", "rpm", "code", "f", "x", "y", "z", "a", "b", "c", "i", "j", "k", "r", "q", "p", "seconds", "text", "pos", "line", "slot", "n", "setup", "op", "cx", "cy", "cz", "xy", "comp", "ipa", "iz", "top", "clear", "depth", "first", "cf", "ms", "pname", "tol", "zw", "abc", "home", "second", "chip", "vec", "xyz"}
TEMPLATE_KEYS = ("cycle_at", "helix_cw", "helix_ccw", "header", "footer", "tool_change", "spindle_cw", "spindle_ccw", "spindle_off", "coolant_flood", "coolant_mist", "coolant_off", "rapid", "feed", "arc_cw", "arc_ccw", "dwell", "cycle_start", "cycle_drill", "cycle_dwell", "cycle_peck", "cycle_chip", "cycle_cancel", "wcs", "comp_left", "comp_right", "comp_off", "comment", "stop_optional", "stop_hard", "plane_xy", "plane_zx", "plane_yz", "setup_start", "op_start", "approach", "approach_tilted", "retract", "rapid_tilted", "feed_tilted")
LIST_KEYS = ("approach", "approach_tilted", "retract","header", "footer", "tool_change", "setup_start", "op_start", "arc_cw", "arc_ccw", "spindle_cw", "spindle_ccw", "dwell", "wcs", "helix_cw", "helix_ccw", "cycle_drill", "cycle_dwell", "cycle_peck", "cycle_chip", "cycle_at")
COMP_WORDS = {"off": "", "left": "", "right": ""}
CAP_KEYS = {"arcs": bool, "helix": bool, "cycles": list, "cycle_modal": bool, "cutter_comp": bool, "tool_length": bool, "tool_change": bool, "wcs": list, "rotary": bool, "planes": bool, "line_numbers": bool, "feed_modal": bool, "laser": bool}
TOKEN = re.compile(r"\{([a-z_]+)\}")
EXPANDERS: dict = {}
EXTRA_VARS: set = set()


class PostError(CamError):
    pass


def shipped_dir() -> str:
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "cam", "posts")


def user_dir() -> str:
    folder = config.data_dir() / "cam" / "posts"
    folder.mkdir(parents=True, exist_ok=True)
    return str(folder)


def register_expander(name: str, fn) -> None:
    EXPANDERS[name] = fn


def register_variable(name: str) -> None:
    EXTRA_VARS.add(name)


def check_template(key: str, text) -> None:
    if not isinstance(text, str):
        raise PostError("Template %s must be text." % key)
    depth = 0
    for ch in text:
        if ch == "[":
            depth += 1
            if depth > 1:
                raise PostError("Template %s nests optional parts; use one level." % key)
        elif ch == "]":
            depth -= 1
            if depth < 0:
                raise PostError("Template %s has a closing bracket with no opening." % key)
    if depth != 0:
        raise PostError("Template %s has an unclosed optional part." % key)
    for name in TOKEN.findall(text):
        if name not in VARS and name not in EXTRA_VARS:
            raise PostError("Template %s uses an unknown variable {%s}." % (key, name))
    stripped = TOKEN.sub("", text).replace("[", "").replace("]", "")
    if "{" in stripped or "}" in stripped:
        raise PostError("Template %s has an unmatched brace." % key)


def validate(spec: dict) -> dict:
    if not isinstance(spec, dict):
        raise PostError("A post is an object.")
    pid = spec.get("id")
    if not isinstance(pid, str) or not ID_RE.match(pid):
        raise PostError("A post id is 1 to 40 lowercase letters, digits, dashes or underscores.")
    out = {"id": pid, "name": str(spec.get("name") or pid)[:80], "version": 1, "extension": str(spec.get("extension") or ".nc"), "description": str(spec.get("description") or "")[:300]}
    if not re.match(r"^\.[a-z0-9]{1,5}$", out["extension"]):
        raise PostError("The file extension must look like .nc.")
    caps = spec.get("caps") or {}
    outc = {}
    for k, typ in CAP_KEYS.items():
        v = caps.get(k, False if typ is bool else [])
        if not isinstance(v, typ):
            raise PostError("Capability %s has the wrong type." % k)
        outc[k] = v
    outc["cycles"] = [c for c in outc["cycles"] if c in ("drill", "dwell", "peck", "chip")]
    outc["wcs"] = [int(s) for s in outc["wcs"] if isinstance(s, int) and 1 <= s <= 9]
    out["caps"] = outc
    num = spec.get("number") or {}
    dec = num.get("decimals", 3)
    adec = num.get("arc_decimals", 4)
    if not (isinstance(dec, int) and isinstance(adec, int) and 0 <= dec <= 6 and 0 <= adec <= 6):
        raise PostError("Decimals must be whole numbers from 0 to 6.")
    prefix = num.get("prefix", "N")
    if not isinstance(prefix, str) or not re.fullmatch(r"[A-Za-z]{0,2}", prefix):
        raise PostError("A line number prefix is up to two letters.")
    start = num.get("start", None)
    if start is not None and not (isinstance(start, int) and 0 <= start <= 99999):
        raise PostError("The first line number is a whole number from 0 to 99999.")
    out["number"] = {"decimals": dec, "arc_decimals": adec, "trim": bool(num.get("trim", True)), "prefix": prefix, "start": start, "step": int(num.get("step", 0) or 0),
                     "plus": bool(num.get("plus", False)), "point": bool(num.get("point", False)), "inch_feed": float(num.get("inch_feed", 1.0))}
    axes = {"x": "X", "y": "Y", "z": "Z", "a": "A", "b": "B", "c": "C"}
    axes.update(spec.get("axes") or {})
    for k, v in axes.items():
        if not isinstance(v, str) or not re.match(r"^[A-Za-z]$", v):
            raise PostError("Axis letters are single letters.")
    out["axes"] = axes
    codes = spec.get("wcs_codes") or ["G54", "G55", "G56", "G57", "G58", "G59", "G59.1", "G59.2", "G59.3"]
    if not isinstance(codes, list) or not all(isinstance(c, str) and re.fullmatch(r"[A-Za-z0-9. ]{1,11}", c) for c in codes):
        raise PostError("WCS codes are a list of short codes of letters, digits and points.")
    out["wcs_codes"] = codes
    uc = spec.get("units_codes") or {"mm": "G21", "in": "G20"}
    out["units_codes"] = {"mm": str(uc.get("mm", "G21")), "in": str(uc.get("in", "G20"))}
    if not all(re.fullmatch(r"[A-Za-z0-9. ]{1,11}", c) for c in out["units_codes"].values()):
        raise PostError("Unit codes are short codes of letters, digits and points.")
    tpl = spec.get("templates")
    if not isinstance(tpl, dict):
        raise PostError("A post needs templates.")
    ot = {}
    for k, v in tpl.items():
        if k not in TEMPLATE_KEYS:
            raise PostError("%s is not a template name." % k)
        if k in LIST_KEYS:
            if isinstance(v, str) and (k == "wcs" or k.startswith("cycle_")):
                check_template(k, v)
                ot[k] = v
                continue
            if isinstance(v, str):
                v = [v]
            if not isinstance(v, list):
                raise PostError("Template %s must be a list of lines." % k)
            for line in v:
                check_template(k, line)
            if len(v) > 200:
                raise PostError("Template %s has too many lines." % k)
        else:
            check_template(k, v)
        ot[k] = v
    for need in ("rapid", "feed"):
        if need not in ot:
            raise PostError("A post needs a %s template." % need)
    if outc["arcs"] and not (("arc_cw" in ot) and ("arc_ccw" in ot)):
        raise PostError("A post with arcs needs arc_cw and arc_ccw templates.")
    for kind in outc["cycles"]:
        if "cycle_" + kind not in ot:
            raise PostError("The cycle %s needs a cycle_%s template." % (kind, kind))
    if outc["cycle_modal"] and "cycle_at" not in ot:
        raise PostError("A post that calls a cycle at each position needs a cycle_at template.")
    words = spec.get("comp_words") or {}
    if not isinstance(words, dict) or any(k not in COMP_WORDS or not re.fullmatch(r"[A-Z0-9]{0,4}", str(v)) for k, v in words.items()):
        raise PostError("The compensation words are short codes for off, left and right.")
    out["comp_words"] = {**COMP_WORDS, **words}
    out["templates"] = ot
    if spec.get("lathe"):
        if spec["lathe"] != "system-a":
            raise PostError("The only lathe dialect besides the LinuxCNC one is system-a.")
        out["lathe"] = "system-a"
    vec = spec.get("vector")
    if vec:
        words = vec.get("words") if isinstance(vec, dict) else None
        if not isinstance(words, list) or len(words) != 3 or not all(re.fullmatch(r"[A-Z]{1,2}(3=)?", str(q)) for q in words) or not {"rapid_tilted", "feed_tilted", "approach_tilted"} <= set(ot):
            raise PostError("A post with a tool direction needs three words for it and the templates rapid_tilted, feed_tilted and approach_tilted.")
        out["vector"] = {"words": words, "scale": float(vec.get("scale", 1.0)), "decimals": min(max(int(vec.get("decimals", 6)), 3), 8)}
    for extra in ("laser_power",):
        if extra in spec:
            out[extra] = spec[extra]
    return out


def _read(path: str) -> dict:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return validate(json.load(fh))
    except (OSError, ValueError) as err:
        raise PostError("The post file %s cannot be read: %s" % (os.path.basename(path), err))


def proof_of(pid: str) -> str:
    """What has been checked of a shipped post, and what has not."""
    with open(os.path.join(os.path.dirname(shipped_dir()), "post-proof.json"), "r", encoding="utf-8") as fh:
        return json.load(fh).get(pid, "")


def list_posts() -> list:
    out = {}
    for folder, source in ((shipped_dir(), "shipped"), (user_dir(), "user")):
        if not os.path.isdir(folder):
            continue
        for name in sorted(os.listdir(folder)):
            if not name.endswith(".json"):
                continue
            try:
                spec = _read(os.path.join(folder, name))
            except PostError:
                continue
            if spec["id"] in out and source == "user":
                continue
            out[spec["id"]] = {"id": spec["id"], "name": spec["name"], "extension": spec["extension"], "description": spec["description"], "source": source, "caps": spec["caps"], "proof": proof_of(spec["id"]) if source == "shipped" else "Your own post. Check its programs before you machine."}
    return list(out.values())


def load(pid: str) -> dict:
    if not ID_RE.match(str(pid)):
        raise PostError("There is no post called %s." % pid)
    for folder in (shipped_dir(), user_dir()):
        path = os.path.join(folder, pid + ".json")
        if os.path.isfile(path):
            return _read(path)
    raise PostError("There is no post called %s." % pid)


def load_raw(pid: str) -> dict:
    spec = load(pid)
    spec["source"] = "shipped" if os.path.isfile(os.path.join(shipped_dir(), pid + ".json")) else "user"
    return spec


def save_user(spec: dict) -> dict:
    clean = validate(spec)
    if os.path.isfile(os.path.join(shipped_dir(), clean["id"] + ".json")):
        raise PostError("%s is a shipped post and cannot be replaced; give your copy another id." % clean["id"])
    path = os.path.join(user_dir(), clean["id"] + ".json")
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(clean, fh, indent=1)
    os.replace(tmp, path)
    return clean


def delete_user(pid: str) -> None:
    if os.path.isfile(os.path.join(shipped_dir(), pid + ".json")):
        raise PostError("A shipped post cannot be removed.")
    path = os.path.join(user_dir(), pid + ".json") if ID_RE.match(pid) else ""
    if not path or not os.path.isfile(path):
        raise PostError("There is no user post called %s." % pid)
    os.remove(path)


def render(key: str, text: str, vars_: dict) -> str:
    out = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "[":
            j = text.index("]", i)
            seg = text[i + 1 : j]
            drop = False

            def sub(m):
                nonlocal drop
                v = vars_.get(m.group(1))
                if v is None or v == "":
                    drop = True
                    return ""
                return str(v)

            r = TOKEN.sub(sub, seg)
            if not drop:
                out.append(r)
            i = j + 1
        else:
            j = i
            while j < n and text[j] != "[":
                j += 1
            out.append(TOKEN.sub(lambda m: "" if vars_.get(m.group(1)) is None else str(vars_.get(m.group(1))), text[i:j]))
            i = j
    return re.sub(r"\s+$", "", "".join(out))


class Writer:
    def __init__(self, spec: dict, options: dict):
        self.spec = spec
        self.caps = spec["caps"]
        self.tpl = spec["templates"]
        self.opt = options
        self.units = options.get("units", "mm")
        self.scale = 1.0 if self.units == "mm" else 1.0 / 25.4
        self.lines: list = []
        self.warnings: list = []
        self.last: dict = {}
        self.last_f = None
        self.plane = "xy"
        self.in_cycle = False
        self.cycle = None
        self.comp = "off"
        num = spec["number"]
        self.nstep = int(options.get("line_step", num.get("step") or 10))
        self.n = num["start"] - self.nstep if num.get("start") is not None else 0
        self.prefix = num.get("prefix", "N")
        self.numbers = bool(options.get("line_numbers", self.caps["line_numbers"]))
        program = clean_text(str(options.get("program") or "FORMCAD"))[:60]
        self.base = {"program": program, "pname": re.sub(r"[^A-Za-z0-9_-]+", "_", program).strip("_") or "FORMCAD", "date": clean_text(str(options.get("date") or ""))[:40], "units": self.units, "units_code": spec["units_codes"][self.units], "tol": "0.01" if self.units == "mm" else "0.0004"}
        self.fresh = False
        self.code = ""
        self.spin = None
        self.coolant = "off"
        self.coolant_due = None
        self.abc = (0.0, 0.0, 0.0)
        self.length = {}

    def fmt(self, v: float, arc: bool = False) -> str:
        dec = self.spec["number"]["arc_decimals"] if arc else self.spec["number"]["decimals"]
        if self.units == "in":
            dec = min(dec + 1, 6)
        s = "%.*f" % (dec, v * self.scale)
        if s.startswith("-") and float(s) == 0.0:
            s = s[1:]
        if self.spec["number"]["trim"] and "." in s:
            s = s.rstrip("0").rstrip(".")
            if s in ("", "-"):
                s = "0"
        if self.spec["number"].get("point") and "." not in s:
            s += "."
        if self.spec["number"].get("plus") and not s.startswith("-"):
            s = "+" + s
        return s

    def rate(self, v: float) -> str:
        return self.fmt(v * (self.spec["number"].get("inch_feed", 1.0) if self.units == "in" else 1.0))

    def angle(self, v: float) -> str:
        s = ("%.*f" % (self.spec["number"]["decimals"], v)).rstrip("0").rstrip(".")
        s = "0" if s in ("", "-", "-0") else s
        if self.spec["number"].get("point") and "." not in s:
            s += "."
        return "+" + s if self.spec["number"].get("plus") and not s.startswith("-") else s

    def speed(self, rpm: float) -> str:
        """Controls take a whole spindle speed; a laser power or a very slow spindle keeps its decimals."""
        return "%g" % rpm if self.caps["laser"] or rpm < 10 else "%d" % round(rpm)

    def has(self, key: str, word: str) -> bool:
        text = self.tpl.get(key) or []
        return any(word in t for t in (text if isinstance(text, list) else [text]))

    def vector(self, opts: dict) -> str:
        """The tool direction in the part, for controls that turn their own axes to it."""
        v = self.spec.get("vector")
        if not v:
            return ""
        plus = self.spec["number"].get("plus")
        return " ".join(w + ("%+.*f" if plus else "%.*f") % (v["decimals"], q * v["scale"] + 0.0) for w, q in zip(v["words"], opts.get("ax") or (0.0, 0.0, 1.0)))

    def all_words(self, target: dict) -> str:
        for k in "xyz":
            self.last[k] = self.fmt(target[k])
        return " ".join(self.spec["axes"][k] + self.last[k] for k in "xyz")

    def quiet(self) -> None:
        if self.coolant != "off":
            self.put("coolant_off")
            self.coolant = "off"

    def approach(self, m, opts: dict, tilted: bool, abc) -> None:
        """The first move after a tool change: over the start first and then down, or up first on a control with no change height."""
        words = {"x": self.fmt(m[1]), "y": self.fmt(m[2]), "z": self.fmt(m[3])}
        ax = self.spec["axes"]
        v = {k + "w": ax[k] + s for k, s in words.items()}
        v = {"xy": "%s %s" % (v["xw"], v["yw"]), "zw": v["zw"], "h": self.length.get("h", ""), "abc": "", "vec": self.vector(opts), "code": self.code}
        if abc is not None:
            v["abc"] = " ".join(ax[k] + self.angle(q) for k, q in zip("abc", abc) if k != "b" or abs(q) > 1e-9)
            self.last.update({k: self.angle(q) for k, q in zip("abc", abc)})
        self.put("approach_tilted" if tilted and "approach_tilted" in self.tpl else "approach", v)
        self.last.update(words)

    def put(self, key: str, vars_=None, extra=None) -> None:
        text = self.tpl.get(key)
        if text is None:
            return
        v = dict(self.base)
        v["comp"] = self.spec["comp_words"][self.comp]
        v.update(vars_ or {})
        if isinstance(v.get("f"), str):
            v["f"] = v["f"].lstrip("+")
        for t in text if isinstance(text, list) else [text]:
            line = render(key, t, v)
            if line == "":
                continue
            self.emit(line)

    def emit(self, line: str) -> None:
        if self.numbers and not line.startswith(" ") and (self.prefix == "" or not line.startswith(("%", "(", ";", "O"))):
            self.n += self.nstep
            if self.prefix and self.n > 99999:
                self.n = self.nstep
            line = "%s%d %s" % (self.prefix, self.n, line)
        self.lines.append(line)

    def pos_words(self, target: dict) -> str:
        words = []
        ax = self.spec["axes"]
        for k in ("x", "y", "z", "a", "b", "c"):
            if k not in target:
                continue
            s = self.fmt(target[k]) if k in "xyz" else self.angle(target[k])
            if k == "b" and abs(target[k]) < 1e-9 and self.last.get(k) is None:
                continue
            if self.last.get(k) != s:
                words.append(ax[k] + s)
                self.last[k] = s
        return " ".join(words)

    def reset_modal(self) -> None:
        self.last = {}
        self.last_f = None

    def end_cycle(self) -> None:
        if self.in_cycle:
            self.put("cycle_cancel")
        self.in_cycle = False
        self.cycle = None

    def modal_cycle(self, m, top, initial) -> None:
        """Define a drilling cycle when its numbers change, then call it at the position. Between holes the tool stays at the height it came from."""
        _, kind, x, y, zb, r, q, p, f = m[:9]
        home = max(r, r if initial is None else initial)
        if top is None or not zb < top < r - 1e-6:
            top = r - min(1.0, (r - zb) / 2.0)
        numbers = (kind, zb, r, q, p, f, top, home)
        if not self.in_cycle or numbers != self.cycle:
            self.end_cycle()
            step = q if kind in ("peck", "chip") and q else top - zb
            self.put("cycle_" + kind, {"z": self.fmt(zb), "r": self.fmt(r), "home": self.fmt(home), "second": self.fmt(home - top).lstrip("+"), "top": self.fmt(top), "clear": self.fmt(r - top).lstrip("+"), "depth": self.fmt(zb - top), "q": self.fmt(min(step, top - zb)).lstrip("+"), "first": self.fmt(max(top - step, zb)), "p": "%g" % (p or 0.0), "cf": self.rate(f).lstrip("+"), "chip": "0.2" if self.units == "mm" else "0.008"})
            self.cycle = numbers
            self.in_cycle = True
            self.last_f = None
        self.last["x"], self.last["y"] = self.fmt(x), self.fmt(y)
        self.put("cycle_at", {"x": self.last["x"], "y": self.last["y"]})
        self.last.pop("z", None)


def whole(v, default) -> int:
    try:
        n = int(v)
    except (TypeError, ValueError):
        return int(default)
    return n if 0 <= n <= 9999 else int(default)


def clean_text(text: str) -> str:
    t = re.sub(r"[()\r\n;%]", " ", str(text))
    t = "".join(c if 32 <= ord(c) < 127 else "?" for c in t)
    return re.sub(r"\s+", " ", t).strip()[:80]


def expand_arcs(moves: list, tol: float) -> list:
    out = []
    pos = None
    for m in moves:
        if m[0] == "arc" and pos is not None:
            opts = T.opts_of(m)
            for p in T.arc_points(pos, m, tol):
                n = ["feed", p[0], p[1], p[2], m[8]]
                if opts:
                    n.append(opts)
                out.append(n)
            pos = tuple(m[2:5])
            continue
        out.append(m)
        if m[0] in ("rapid", "feed"):
            pos = tuple(m[1:4])
        elif m[0] == "arc":
            pos = tuple(m[2:5])
        elif m[0] == "cycle":
            pos = (m[2], m[3], m[5])
    return out


def expand_cycles(moves: list, allowed: list) -> list:
    out = []
    pos = None
    for m in moves:
        if m[0] == "cycle" and m[1] not in allowed:
            _, kind, x, y, zb, r, q, p, f = m[:9]
            top = max(pos[2] if pos is not None else r, r)
            out.append(["rapid", x, y, top])
            if top > r + 1e-9:
                out.append(["rapid", x, y, r])
            if kind in ("drill", "dwell"):
                out.append(["feed", x, y, zb, f, {"k": "plunge"}])
                if kind == "dwell" and p:
                    out.append(["dwell", p])
            else:
                z = r
                step = q if q and q > 0 else (r - zb)
                while z > zb + 1e-9:
                    nz = max(z - step, zb)
                    if z < r - 1e-9 and kind == "peck":
                        out.append(["rapid", x, y, min(z + 0.254, r)])
                    out.append(["feed", x, y, nz, f, {"k": "plunge"}])
                    if kind == "chip" and nz > zb + 1e-9:
                        out.append(["rapid", x, y, min(nz + 0.5, r)])
                    elif kind == "peck" and nz > zb + 1e-9:
                        out.append(["rapid", x, y, r])
                    z = nz
            out.append(["rapid", x, y, top])
            pos = (x, y, top)
            continue
        out.append(m)
        if m[0] in ("rapid", "feed"):
            pos = tuple(m[1:4])
        elif m[0] == "arc":
            pos = tuple(m[2:5])
        elif m[0] == "cycle":
            pos = (m[2], m[3], m[5])
    return out


def turn_of(m) -> tuple:
    return tuple(float(v) for v in T.opts_of(m).get("abc") or (0.0, 0.0, 0.0))


def turned_over(a: dict, b: dict) -> bool:
    """Whether the part has to be clamped again between two setups of a mill, because it stands another way or the same work offset gets another zero point."""
    if a.get("machine") not in (None, "mill3", "mill5") or b.get("machine") not in (None, "mill3", "mill5") or (a.get("machine_profile") or {}).get("mode") or (b.get("machine_profile") or {}).get("mode"):
        return False
    p, q = a["wcs"], b["wcs"]

    def unlike(k, default):
        return math.dist(p.get(k) or default, q.get(k) or default) > 1e-6

    return unlike("z", [0, 0, 1]) or unlike("x", [1, 0, 0]) or (p.get("slot", 1) == q.get("slot", 1) and (p.get("origin_on") != q.get("origin_on") or unlike("origin", [0, 0, 0])))


def generate(items: list, post_id: str, options=None) -> dict:
    spec = load(post_id)
    opt = dict(options or {})
    if opt.get("units", "mm") not in ("mm", "in"):
        raise PostError("Units must be mm or in.")
    w = Writer(spec, opt)
    caps = spec["caps"]
    arc_tol = float(opt.get("arc_tolerance", 0.005))
    w.put("header")
    cur_setup = None
    before = None
    last_tool = None
    tilts = caps["rotary"] and any(T.opts_of(m).get("abc") for item in items for m in item["toolpath"].moves)
    comments = opt.get("comments", True)
    total_moves = 0
    for item in items:
        setup = item["setup"]
        op = item["op"]
        moves = [list(m) for m in item["toolpath"].moves]
        total_moves += len(moves)
        limits.need(total_moves, "moves", "Post input")
        if not caps["arcs"]:
            moves = expand_arcs(moves, arc_tol)
        moves = expand_cycles(moves, caps["cycles"])
        moves = lathe_words.expand(moves, spec, opt) or moves
        for name, fn in EXPANDERS.items():
            moves = fn(moves, spec, opt) or moves
        if cur_setup != setup["id"]:
            slot = int(setup["wcs"].get("slot", 1))
            if caps["wcs"] and slot not in caps["wcs"]:
                raise PostError("%s cannot select work coordinate slot %d (it has %d to %d)." % (spec["name"], slot, min(caps["wcs"]), max(caps["wcs"])))
            if not caps["wcs"] and slot != 1:
                raise PostError("%s has no work coordinate selection." % spec["name"])
            if before is not None and turned_over(before, setup):
                if w.spin:
                    w.put("spindle_off")
                w.quiet()
                w.put("retract")
                w.put("comment", {"text": "Move the part to setup %s and set %s again" % (setup["id"], spec["wcs_codes"][slot - 1] if caps["wcs"] else "the zero point")})
                w.put("stop_hard")
                w.spin = None
                last_tool = None
            elif before is not None:
                if "retract" in w.tpl:
                    w.put("retract")
                else:
                    w.warnings.append("%s does not know a safe machine height: check the way from setup %s to setup %s." % (spec["name"], before["id"], setup["id"]))
            before = setup
            w.fresh = "approach" in w.tpl and bool(w.length)
            if comments:
                w.put("comment", {"text": clean_text("Setup %s %s" % (setup["id"], setup.get("label") or ""))})
            w.put("setup_start", {"setup": setup["id"], "slot": slot})
            if caps["wcs"]:
                w.code = spec["wcs_codes"][slot - 1]
                w.put("wcs", {"code": w.code, "slot": slot})
            w.reset_modal()
            cur_setup = setup["id"]
        w.put("op_start", {"op": op["id"]})
        pos = None
        same_tool = False
        initial = None
        for m in moves:
            kind = m[0]
            if w.coolant_due and kind not in ("tool", "spindle", "comment") and not (kind == "raw" and ("M3" in str(m[1]) or "M4" in str(m[1]))):
                w.put("coolant_" + w.coolant_due)
                w.coolant, w.coolant_due = w.coolant_due, None
            if kind != "cycle":
                initial = None
            if kind in ("rapid", "feed", "arc") and not w.fresh and pos is None and tilts and turn_of(m) != w.abc:
                w.put("retract")
                w.last = {}
                w.fresh = "approach" in w.tpl
            if kind == "rapid" and w.fresh:
                abc = turn_of(m) if tilts else None
                if T.opts_of(m).get("abc") and not caps["rotary"]:
                    raise PostError("%s has no rotary axes; this toolpath uses a tilted tool." % spec["name"])
                w.approach(m, T.opts_of(m), bool(abc) and any(abs(q) > 1e-9 for q in abc), abc)
                w.fresh = False
                w.abc = abc or w.abc
                pos = tuple(m[1:4])
                continue
            if kind in ("rapid", "feed"):
                if w.in_cycle:
                    w.put("cycle_cancel")
                    w.in_cycle = False
                tgt = {"x": m[1], "y": m[2], "z": m[3]}
                opts = T.opts_of(m)
                if opts.get("abc") and spec.get("vector"):
                    w.abc = turn_of(m)
                    line = {"xyz": w.all_words(tgt), "vec": w.vector(opts), "f": ""}
                    if line["xyz"] + line["vec"] == w.last.get("line"):
                        continue
                    if kind == "feed" and w.last_f != m[4]:
                        line["f"] = w.rate(m[4])
                        w.last_f = m[4]
                    w.put(kind + "_tilted", line)
                    w.last["line"] = line["xyz"] + line["vec"]
                    pos = tuple(m[1:4])
                    continue
                if opts.get("abc") and caps["rotary"]:
                    tgt.update({"a": opts["abc"][0], "b": opts["abc"][1], "c": opts["abc"][2]})
                    w.abc = turn_of(m)
                elif opts.get("abc") or opts.get("ax") and any(abs(v) > 1e-9 for v in (opts.get("ax") or [0, 0, 1])[:2]):
                    raise PostError("%s has no rotary axes; this toolpath uses a tilted tool." % spec["name"])
                words = w.pos_words(tgt)
                if kind == "rapid":
                    if words:
                        w.put("rapid", {"pos": words})
                else:
                    if not words:
                        pos = tuple(m[1:4])
                        continue
                    fs = w.rate(m[4]) if (not caps["feed_modal"] or w.last_f != m[4]) else ""
                    w.last_f = m[4]
                    w.put("feed", {"pos": words, "f": fs})
                pos = tuple(m[1:4])
            elif kind == "arc":
                if w.in_cycle:
                    w.put("cycle_cancel")
                    w.in_cycle = False
                plane = m[9]
                if plane != "xy" and not caps["planes"]:
                    raise PostError("%s cannot arc outside the XY plane." % spec["name"])
                if plane != w.plane:
                    w.put("plane_" + plane)
                    w.plane = plane
                if pos is None:
                    raise PostError("An arc cannot be the first move.")
                if abs(m[4] - pos[2]) > 1e-9 and plane == "xy" and not caps["helix"]:
                    raise PostError("%s cannot cut helical arcs." % spec["name"])
                ia, ib = {"xy": (0, 1), "zx": (2, 0), "yz": (1, 2)}[plane]
                same_end = w.fmt(m[2 + ia]) == w.fmt(pos[ia]) and w.fmt(m[2 + ib]) == w.fmt(pos[ib])
                if same_end and abs(T.arc_sweep(pos, m)) < math.pi:
                    words = w.pos_words({"x": m[2], "y": m[3], "z": m[4]})
                    if words:
                        w.put("feed", {"pos": words, "f": w.rate(m[8]) if (not caps["feed_modal"] or w.last_f != m[8]) else ""})
                        w.last_f = m[8]
                    pos = tuple(m[2:5])
                    continue
                words = w.pos_words({"x": m[2], "y": m[3], "z": m[4]})
                offs = [m[5 + q] - pos[q] for q in range(3)]
                vars_ = {"pos": words, "i": "", "j": "", "k": "", "cx": w.fmt(m[5], True), "cy": w.fmt(m[6], True), "cz": w.fmt(m[7], True)}
                for q, letter in enumerate("ijk"):
                    if q in (ia, ib):
                        vars_[letter] = w.fmt(offs[q], True)
                fs = w.rate(m[8]) if (not caps["feed_modal"] or w.last_f != m[8]) else ""
                w.last_f = m[8]
                vars_["f"] = fs
                vars_["xy"] = "%s%s %s%s" % (spec["axes"]["x"], w.fmt(m[2]), spec["axes"]["y"], w.fmt(m[3]))
                turn = "cw" if m[1] == "cw" else "ccw"
                if plane == "xy" and abs(m[4] - pos[2]) > 1e-9 and "helix_" + turn in w.tpl:
                    vars_["ipa"] = "%+.4f" % math.degrees(T.arc_sweep(pos, m))
                    grid = spec["number"]["decimals"] + (1 if w.units == "in" else 0)
                    vars_["iz"] = w.fmt((round(m[4] * w.scale, grid) - round(pos[2] * w.scale, grid)) / w.scale)
                    w.put("helix_" + turn, vars_)
                else:
                    w.put("arc_" + turn, vars_)
                pos = tuple(m[2:5])
            elif kind == "cycle":
                _, ck, x, y, zb, r, q, p, f = m[:9]
                if w.plane != "xy":
                    w.put("plane_xy")
                    w.plane = "xy"
                if initial is None:
                    initial = pos[2] if pos is not None else r
                if caps["cycle_modal"]:
                    w.modal_cycle(m, (item["toolpath"].meta or {}).get("top"), initial)
                    pos = (x, y, max(initial, r))
                    continue
                if not w.in_cycle:
                    w.put("cycle_start")
                w.in_cycle = True
                fs = w.rate(f) if (not caps["feed_modal"] or w.last_f != f) else ""
                w.last_f = f
                w.put("cycle_" + ck, {"x": w.fmt(x), "y": w.fmt(y), "z": w.fmt(zb), "r": w.fmt(r), "q": w.fmt(q) if q else "", "p": ("%g" % p) if p else "", "seconds": ("%g" % p) if p else "", "ms": "%d" % round((p or 0.0) * 1000.0), "f": fs})
                w.last["x"] = w.fmt(x)
                w.last["y"] = w.fmt(y)
                w.last.pop("z", None)
                pos = (x, y, r if w.has("cycle_start", "G99") else max(initial, r))
            elif kind == "dwell":
                w.put("dwell", {"seconds": "%g" % m[1], "ms": "%d" % round(m[1] * 1000.0)})
            elif kind == "tool":
                if w.in_cycle:
                    w.put("cycle_cancel")
                    w.in_cycle = False
                tool_rec = item.get("tool") or {}
                same_tool = m[1] == last_tool and "tool_change" in w.tpl
                if same_tool:
                    continue
                if comments:
                    w.put("comment", {"text": clean_text("T%d %s" % (m[1], m[3]))})
                w.quiet()
                if caps["tool_change"] or "tool_change" in w.tpl:
                    w.length = {"h": whole(tool_rec.get("length_offset"), m[1])}
                    w.put("tool_change", {"tool": m[1], "slot": "%02d" % m[1], "name": clean_text(m[3]), "h": w.length["h"], "d": whole(tool_rec.get("diameter_offset"), m[1]), "rpm": w.speed(m[2])})
                    w.fresh = "approach" in w.tpl
                    w.spin = None
                last_tool = m[1]
                w.coolant_due = tool_rec.get("coolant") if tool_rec.get("coolant") in ("flood", "mist") and "coolant_" + tool_rec["coolant"] in w.tpl else None
                w.reset_modal()
            elif kind == "spindle":
                if m[2] == "off":
                    w.put("spindle_off")
                    w.spin = None
                elif not (same_tool and w.spin == (w.speed(m[1]), m[2])):
                    w.spin = (w.speed(m[1]), m[2])
                    w.put("spindle_cw" if m[2] == "cw" else "spindle_ccw", {"rpm": w.spin[0]})
            elif kind == "coolant":
                w.put({"flood": "coolant_flood", "mist": "coolant_mist", "off": "coolant_off"}[m[1]])
            elif kind == "wcs":
                w.put("wcs", {"code": spec["wcs_codes"][int(m[1]) - 1], "slot": int(m[1])})
                w.reset_modal()
            elif kind == "comp":
                if not caps["cutter_comp"]:
                    raise PostError("%s cannot do cutter compensation; use computer compensation on the operation." % spec["name"])
                w.comp = m[1] if m[1] in ("left", "right") else "off"
                w.put("comp_off" if m[1] == "off" else "comp_left" if m[1] == "left" else "comp_right", {"d": m[2]})
            elif kind == "comment":
                if comments:
                    w.put("comment", {"text": clean_text(m[1])})
            elif kind == "stop":
                w.put("stop_optional" if m[1] == "optional" else "stop_hard")
            elif kind == "raw":
                if w.in_cycle:
                    w.put("cycle_cancel")
                    w.in_cycle = False
                w.emit(str(m[1]))
                w.reset_modal()
            else:
                raise PostError("The post does not know the move type %s." % kind)
    if w.in_cycle:
        w.put("cycle_cancel")
    if w.coolant != "off" and not w.has("footer", "M9") and not w.has("footer", "M09"):
        w.quiet()
    w.put("footer")
    limits.need(len(w.lines), "export_lines", "Program")
    text = "\n".join(w.lines) + "\n"
    return {"text": text, "lines": len(w.lines), "warnings": w.warnings, "extension": spec["extension"], "post": spec["id"], "units": w.units}
