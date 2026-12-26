"""Turning moves in the words of a Fanuc-style lathe (G code system A): X is a diameter, G99 feeds per revolution, G50 caps the speed under G96 and G32 cuts threads."""
from app.cam import toolpath as T
from app.cam.limits import CamError


def expand(moves: list, spec: dict, opt: dict):
    if spec.get("lathe") != "system-a" or not any(m[0] in T.MOTION for m in moves):
        return None
    if opt.get("units", "mm") != "mm":
        raise CamError("Turning programs are written in millimetres only.")
    if opt.get("diameter_mode", True) is False:
        raise CamError("%s takes X as a diameter." % spec["name"])
    dec = spec["number"]["decimals"]

    def num(v):
        s = ("%.*f" % (dec, v)).rstrip("0")
        return "0." if s in ("-0.", "0.") else s

    out, last = [], {}
    for m in moves:
        kind, o = m[0], T.opts_of(m)
        if kind == "spindle" and m[2] != "off":
            css, turn = o.get("css"), "M3" if m[2] == "cw" else "M4"
            if css:
                out.append(["raw", "G50 S%d" % round(css["max_rpm"])])
                out.append(["raw", "G96 S%d %s" % (round(css["vc"]), turn)])
            else:
                out.append(["raw", "G97 S%d %s" % (round(m[1]), turn)])
        elif kind == "arc":
            raise CamError("%s writes straight moves only; arcs are not used by the turning operations." % spec["name"])
        elif kind in ("rapid", "feed"):
            if kind == "feed" and "fpr" not in o:
                raise CamError("%s is a lathe post; this move has no feed per revolution. Use turning operations with it." % spec["name"])
            words = []
            for letter, v in (("X", m[1] * 2.0), ("Z", m[3])):
                s = num(v)
                if last.get(letter) != s:
                    words.append(letter + s)
                    last[letter] = s
            if not words:
                continue
            if kind == "rapid":
                out.append(["raw", "G0 " + " ".join(words)])
                continue
            f = ("%.4f" % o.get("sync", o["fpr"])).rstrip("0")
            code = "G32" if "sync" in o else "G1"
            if last.get("F") != (code, f):
                words.append("F" + f)
                last["F"] = (code, f)
            out.append(["raw", code + " " + " ".join(words)])
        else:
            if kind == "tool":
                last = {}
            out.append(m)
    return out
