"""Text of an SVG file as drawing text: one object for each run of characters with its own place, size or colour."""

import math
import re

from app.interchange import svg_style

CAP = 0.72
WIDE = 0.55
SEEN = ("fill", "stroke", "color", "text-anchor", "dominant-baseline", "visibility")
SIZES = {"xx-small": 9, "x-small": 10, "small": 13, "medium": 16, "large": 18, "x-large": 24, "xx-large": 32}


def size_of(look, parent, length):
    s = str(look.get("font-size") or "").strip().lower()
    if s in SIZES:
        return float(SIZES[s])
    try:
        if s.endswith("%"):
            return parent * float(s[:-1]) / 100.0
        if s.endswith("em") and not s.endswith("rem"):
            return parent * float(s[:-2])
    except ValueError:
        return parent
    v = length(s) if s else None
    return v if v else parent


def first(text, size, length):
    """The first number of a list of places, in user units."""
    got = re.split(r"[\s,]+", str(text or "").strip())[0]
    if not got:
        return None
    if got.endswith("em"):
        try:
            return float(got[:-2]) * size
        except ValueError:
            return None
    return length(got)


def runs(el, look, sheet, tag, length, keep=False):
    """[(x, y, characters, look, size)] in user units, y down."""
    out = []
    pen = [first(el.get("x"), 16.0, length) or 0.0, first(el.get("y"), 16.0, length) or 0.0]

    def put(text, here, size, space):
        if not text:
            return
        text = text.replace("\n", " ").replace("\t", " ")
        if not space:
            text = re.sub(r" +", " ", text)
            if not out or out[-1][5] or out[-1][2].endswith(" "):
                text = text.lstrip(" ")
        if not text:
            return
        last = out[-1] if out else None
        if last and not last[5] and all(last[3].get(k) == here.get(k) for k in SEEN) and last[4] == size:
            last[2] += text
        else:
            out.append([pen[0], pen[1], text, here, size, False])
        pen[0] += WIDE * size * len(text)

    def walk(node, here, size, space, depth):
        space = space or node.get("{http://www.w3.org/XML/1998/namespace}space") == "preserve"
        if depth:
            x, y = first(node.get("x"), size, length), first(node.get("y"), size, length)
            dx, dy = first(node.get("dx"), size, length), first(node.get("dy"), size, length)
            if out and (x is not None or y is not None or dy or dx):
                out[-1][5] = True
            pen[0], pen[1] = pen[0] if x is None else x, pen[1] if y is None else y
        else:
            dx, dy = first(node.get("dx"), size, length), first(node.get("dy"), size, length)
        pen[0] += dx or 0.0
        pen[1] += dy or 0.0
        put(node.text, here, size, space)
        for ch in node:
            t = tag(ch)
            if t in ("tspan", "a", "textpath") and depth < 16:
                look2 = svg_style.held(here, ch, t, sheet)
                if (ch.get("display") or svg_style.pairs(ch.get("style")).get("display")) != "none":
                    walk(ch, look2, size_of(look2, size, length) if look2.get("font-size") != here.get("font-size") else size, space, depth + 1)
            put(ch.tail, here, size, space)

    walk(el, look, size_of(look, 16.0, length), keep, 0)
    return [r[:5] for r in out if r[2].strip()]


def entities(el, m, look, sheet, tag, length, apply):
    from app.doc.entities import Text

    out = []
    across, up = math.hypot(m[0], m[1]), math.hypot(m[2], m[3])
    if across < 1e-12 or up < 1e-12:
        return out
    turn = math.atan2(m[1], m[0])
    for x, y, text, here, size in runs(el, look, sheet, tag, length):
        text = text.rstrip()
        base = str(here.get("dominant-baseline") or "").lower()
        y += CAP * size * (0.5 if base in ("middle", "central") else 1.0 if base in ("hanging", "text-before-edge") else 0.0)
        p = apply(m, x, y)
        side = {"middle": 1, "end": 2}.get(str(here.get("text-anchor") or "").lower(), 0)
        e = Text(position=[p[0], p[1], 0.0], height=CAP * size * up, text=text, rotation=turn, width_factor=max(0.1, min(10.0, across / up)), halign=side)
        if side:
            e.align_point = [p[0], p[1], 0.0]
        rgb = svg_style.colour(here.get("fill") or "black", svg_style.colour(here.get("color")))
        if rgb == "none":
            rgb = svg_style.colour(here.get("stroke") or "none")
            if rgb == "none":
                continue
        e.color = svg_style.ink(rgb) if rgb else 256
        out.append(e)
    return out
