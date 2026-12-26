"""The look of SVG elements: colours, line widths, fills and type, from attributes, style texts and simple style rules."""

import colorsys
import re

from app.doc.tables import LINEWEIGHTS

HELD = ("fill", "stroke", "stroke-width", "color", "font-size", "font-family", "font-weight", "font-style", "text-anchor", "dominant-baseline", "visibility", "letter-spacing")
WORDS = {
    "black": "000000", "white": "ffffff", "red": "ff0000", "lime": "00ff00", "green": "008000", "blue": "0000ff", "yellow": "ffff00", "cyan": "00ffff", "aqua": "00ffff", "magenta": "ff00ff", "fuchsia": "ff00ff",
    "gray": "808080", "grey": "808080", "silver": "c0c0c0", "maroon": "800000", "olive": "808000", "navy": "000080", "purple": "800080", "teal": "008080", "orange": "ffa500", "brown": "a52a2a", "pink": "ffc0cb",
    "gold": "ffd700", "darkgray": "a9a9a9", "darkgrey": "a9a9a9", "lightgray": "d3d3d3", "lightgrey": "d3d3d3", "dimgray": "696969", "dimgrey": "696969", "darkred": "8b0000", "darkgreen": "006400", "darkblue": "00008b",
    "crimson": "dc143c", "tomato": "ff6347", "coral": "ff7f50", "salmon": "fa8072", "khaki": "f0e68c", "indigo": "4b0082", "violet": "ee82ee", "skyblue": "87ceeb", "steelblue": "4682b4", "royalblue": "4169e1",
    "dodgerblue": "1e90ff", "lightblue": "add8e6", "turquoise": "40e0d0", "forestgreen": "228b22", "seagreen": "2e8b57", "limegreen": "32cd32", "lightgreen": "90ee90", "chocolate": "d2691e", "sienna": "a0522d", "tan": "d2b48c",
    "beige": "f5f5dc", "ivory": "fffff0", "lavender": "e6e6fa", "orangered": "ff4500", "darkorange": "ff8c00", "whitesmoke": "f5f5f5", "gainsboro": "dcdcdc", "slategray": "708090", "slategrey": "708090",
}
NUMBER = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
RULE = re.compile(r"([^{}]+)\{([^{}]*)\}")


def colour(text, current=""):
    """A colour as #rrggbb, "none" when nothing is painted, or "" when it cannot be told (a gradient, for example)."""
    s = str(text or "").strip().lower()
    if s in ("none", "transparent"):
        return "none"
    if s == "currentcolor":
        return current
    if s.startswith("#"):
        h = s[1:]
        if len(h) in (3, 4):
            h = "".join(c * 2 for c in h[:3])
        return "#" + h[:6] if re.fullmatch(r"[0-9a-f]{6}(?:[0-9a-f]{2})?", h) else ""
    if s in WORDS:
        return "#" + WORDS[s]
    v = NUMBER.findall(s)
    if s.startswith("rgb") and len(v) >= 3:
        k = 2.55 if "%" in s else 1.0
        return "#%02x%02x%02x" % tuple(min(255, max(0, round(float(x) * k))) for x in v[:3])
    if s.startswith("hsl") and len(v) >= 3:
        return "#%02x%02x%02x" % tuple(round(255 * c) for c in colorsys.hls_to_rgb(float(v[0]) % 360 / 360, min(1.0, float(v[2]) / 100), min(1.0, float(v[1]) / 100)))
    return ""


def pairs(text) -> dict:
    out = {}
    for part in str(text or "").split(";"):
        if ":" in part:
            k, v = part.split(":", 1)
            out[k.strip().lower()] = v.replace("!important", "").strip()
    return out


class Sheet:
    """Style rules by element, class or id. Rules that depend on where an element stands are counted, not used."""

    def __init__(self):
        self.rules, self.unread = {}, 0

    def add(self, text) -> None:
        text = re.sub(r"/\*.*?\*/", "", str(text or ""), flags=re.S)
        for heads, body in RULE.findall(text):
            for head in heads.split(","):
                head = head.strip()
                if re.fullmatch(r"\*|[\w-]+|[.#][\w-]+|[\w-]+\.[\w-]+", head):
                    self.rules.setdefault(head.lower() if head[0] not in ".#" else head, {}).update(pairs(body))
                elif not head.startswith("@"):
                    self.unread += 1

    def of(self, tag, el) -> dict:
        if not self.rules:
            return {}
        out = {}
        names = (el.get("class") or "").split()
        for key in ["*", tag] + ["." + n for n in names] + ["%s.%s" % (tag, n) for n in names] + ["#" + (el.get("id") or "")]:
            out.update(self.rules.get(key) or {})
        return out


def held(parent: dict, el, tag: str, sheet: Sheet) -> dict:
    """What an element looks like: its parent's look, its attributes, the rules, then its own style text."""
    given = {k: el.get(k) for k in HELD if el.get(k) is not None}
    given.update(sheet.of(tag, el))
    given.update(pairs(el.get("style")))
    out = dict(parent)
    out.update({k: v for k, v in given.items() if k in HELD and v != "inherit"})
    return out


def weight(mm: float) -> int:
    """The nearest line weight of a drawing, in hundredths of a millimetre."""
    return min(LINEWEIGHTS, key=lambda w: abs(w - mm * 100.0))


def ink(rgb: str):
    """The colour as a drawing keeps it. Black and white become the colour that shows on every background."""
    return 7 if rgb in ("#000000", "#ffffff") else rgb.upper()
