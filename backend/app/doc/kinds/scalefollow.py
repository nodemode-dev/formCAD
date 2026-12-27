"""The scale written in a title block or under a viewport follows the scale of the viewport."""
import math
import re

from app.doc import commit_hooks

PRIORITY = 40
WORDS = r"(?:scale|scales|massstab|maßstab|m|echelle|échelle|escala|scala|schaal|skala|masstab)"
SCALE_TAG = re.compile(r"(?:^|[^a-z])" + WORDS + r"s?\d*(?:$|[^a-z])", re.I)
ALONE = re.compile(r"^\s*(?:\(?\s*" + WORDS + r"\s*[:=.]?\s*)?[(]?\s*%s\s*[)]?\s*$", re.I)
UNIT_MM = {1: 25.4, 2: 304.8, 3: 1609344.0, 4: 1.0, 5: 10.0, 6: 1000.0, 7: 1000000.0, 10: 914.4, 14: 100.0}


def forms(d, model_per_paper: float, paper_mm: float) -> list:
    """The ways a scale is written: as a plain ratio, by its name in the scale list, and with the unit of the drawing counted in."""
    from app.doc import viewports

    unit = UNIT_MM.get(int(d.header.get("INSUNITS", 0) or 0), paper_mm)
    return [viewports.ratio_text(model_per_paper), viewports.scale_name(d, model_per_paper), viewports.ratio_text(float("%.9g" % (model_per_paper * unit / paper_mm)))]


def written(form: str) -> str:
    return r"\s*".join(re.escape(p) for p in re.split(r"\s+|(?<=:)|(?=:)", form) if p)


def renewed(text: str, old: list, new: list, alone: bool):
    for was, now in zip(old, new):
        pat = written(was)
        if alone:
            if re.match(ALONE.pattern % pat, text, re.I):
                return re.sub(r"(?<![\d.])" + pat + r"(?![\d.])", lambda _m: now, text)
        elif re.search(r"(?<![\d.:])" + pat + r"(?![\d.:])", text):
            return re.sub(r"(?<![\d.:])" + pat + r"(?![\d.:])", lambda _m: now, text)
    return None


def windows(d, space: str) -> list:
    return [e for e in d.entities(space) if e.kind == "viewport" and e.on and e.visible and e.width > 0 and e.height > 0]


def main_window(d, space: str):
    return max(windows(d, space), key=lambda v: v.width * v.height, default=None)


def paper_mm(d, space: str) -> float:
    from app.doc import layouts

    try:
        return layouts.unit_mm(d, layouts.page_setup(d, space.split(":", 1)[1]))
    except layouts.LayoutError:
        return 1.0 if d.metric else 25.4


def main_scale(d, space: str) -> str:
    vp = main_window(d, space)
    if vp is None:
        return ""
    ratio, name, _true = forms(d, vp.scale, paper_mm(d, space))
    return name or ratio


def gap(vp, p) -> float:
    dx = max(abs(p[0] - vp.center[0]) - vp.width / 2.0, 0.0)
    dy = max(abs(p[1] - vp.center[1]) - vp.height / 2.0, 0.0)
    return math.hypot(dx, dy)


def follow(doc, tx) -> None:
    d = doc.drawing
    moved: dict = {}
    fresh = set()
    for key in list(tx.before.keys()):
        e = d.ents.get(key[1]) if key[0] == "e" else None
        if e is None or e.kind != "viewport" or not str(e.owner).startswith("layout:"):
            continue
        was = tx.before.trait(key, "scale")
        if was is None:
            fresh.add(e.owner)
        elif abs(was - e.scale) > 1e-12 * max(1.0, abs(e.scale)):
            moved.setdefault(e.owner, []).append((e, float(was)))
    for space, seen in moved.items():
        mm = paper_mm(d, space)
        big = main_window(d, space)
        told = {e.handle: (forms(d, was, mm), forms(d, e.scale, mm)) for e, was in seen}
        shown = windows(d, space)
        done = 0
        for ent in list(d.entities(space)):
            if ("e", ent.handle) in tx.before:
                continue
            if ent.kind == "insert" and big is not None and big.handle in told:
                for k, a in enumerate(ent.attributes):
                    got = renewed(str(a["value"]), *told[big.handle], False) if SCALE_TAG.search(str(a["tag"])) else None
                    if got is not None and got != a["value"]:
                        d.modify(ent.handle).attributes[k]["value"] = got
                        done += 1
            elif ent.kind in ("text", "mtext") and shown:
                key = "text" if ent.kind == "text" else "contents"
                p = ent.position
                near = min(shown, key=lambda v: gap(v, p))
                got = renewed(getattr(ent, key), *told[near.handle], True) if near.handle in told else None
                if got is not None and got != getattr(ent, key):
                    setattr(d.modify(ent.handle), key, got)
                    done += 1
        runner = getattr(doc, "runner", None)
        if done and runner is not None:
            runner.log("The scale written on the sheet follows the viewport.")
    for space in fresh:
        fill_blank(d, space)


def fill_blank(d, space: str) -> None:
    """A title block of FormCAD that was placed before the first viewport gets the scale of that viewport."""
    from app.drawann import titleblock

    for ent in list(d.entities(space)):
        if ent.kind != "insert" or ent.block.upper() != titleblock.BLOCK:
            continue
        for k, a in enumerate(ent.attributes):
            if a["tag"] == "SCALE" and not str(a["value"]).strip():
                d.modify(ent.handle).attributes[k]["value"] = main_scale(d, space)


commit_hooks.register(PRIORITY, follow)
