"""Whether the solids the kernel made are the ones the file describes: valid, closed, and of the same volume."""

import math

from app.interchange.brep import measure
from app.param.units import mm_per_unit
from app.solid import work

SHARE = 0.01
MOST = 400


def bodies_of(node, out=None):
    """The bodies of a product tree in the order the kernel gives them back."""
    out = [] if out is None else out
    out += [b for b in node.bodies if b.lumps or b.sheets]
    for c in node.children:
        bodies_of(c, out)
    return out


def paired(bodies, ents):
    """Each body of the file with the entities made of it, or None when they cannot be told apart."""
    for split in (False, True):
        wide = [len(b.lumps) if split and not b.sheets and len(b.lumps) > 1 else 1 for b in bodies]
        if sum(wide) == len(ents):
            out, i = [], 0
            for b, n in zip(bodies, wide):
                out.append((b, ents[i:i + n]))
                i += n
            return out
    return None


def held(d, e, closely=False):
    """The volume the kernel finds, in cubic millimetres. Its quick way can be three percent off on a thread."""
    way = ("body_props", {"eps": 1e-3}) if closely else ("mass_properties", {})
    try:
        v = work.kcall(way[0], {"id": work.worker_id(d, e), **way[1]}, work.LONG).get("volume")
    except work.SolidError:
        return None
    return float(v) if v is not None and math.isfinite(v) else None


def sound(e) -> bool:
    s = e.summary or {}
    return bool(s.get("valid")) and (not s.get("solids") or bool(s.get("closed")))


def number(d, v) -> str:
    from app.interchange.fileunits import document_unit

    return "%.6g %s³" % (v / mm_per_unit(d) ** 3, document_unit(d)[0])


def compare(d, bodies, ents, keep=False) -> dict:
    """What does not agree, as {"bodies", "compared", "bad": [{"name", "handles", "why", "file", "made"}]}."""
    out = {"bodies": len(ents), "compared": 0, "bad": [], "open": sum(1 for e in ents if not (e.summary or {}).get("solids"))}
    pairs = paired(bodies, ents) if bodies is not None else None
    if pairs is None:
        pairs = [(None, [e]) for e in ents]
    seen, spent = {}, 0
    for body, got in pairs:
        key = id(body) if body is not None else None
        if key is not None and key in seen:
            row = seen[key]
            if row:
                row["handles"] += [e.handle for e in got]
            else:
                out["compared"] += 1 if row is False else 0
            continue
        fine = all(sound(e) for e in got)
        want = None
        if body is not None and body.lumps and not keep and (spent < MOST or not fine):
            want = measure.volume(body)
            spent += 1
        row = None
        if not fine:
            row = {"why": "damaged", "file": want and want[0], "made": None}
        elif want is not None:
            room = max(SHARE * want[0], 3.0 * want[1])
            for closely in (False, True):
                made = [held(d, e, closely) for e in got]
                if None in made or abs(sum(made) - want[0]) <= room:
                    break
            if None not in made:
                row = False
                if abs(sum(made) - want[0]) > room:
                    row = {"why": "volume", "file": want[0], "made": sum(made)}
        elif body is not None and not body.lumps and body.extra.get("kind") == "solid":
            row = {"why": "open", "file": None, "made": None}
        if key is not None:
            seen[key] = row
        if row:
            row.update(name=got[0].name or "A body", handles=[e.handle for e in got])
            out["bad"].append(row)
        elif row is False:
            out["compared"] += 1
    return out


def said(d, res, report) -> None:
    for row in res["bad"][:12]:
        many = " (%d places)" % len(row["handles"]) if len(row["handles"]) > 1 else ""
        size = " By its faces in the file it holds about %s." % number(d, row["file"]) if row["file"] else ""
        if row["why"] == "damaged":
            text = '"%s"%s came in damaged and did not pass the kernel\'s check: its volume and anything made of it can be wrong.%s' % (row["name"], many, size)
        elif row["why"] == "open":
            text = '"%s"%s is a solid in the file but came in as surfaces that do not close, so it has no volume.' % (row["name"], many)
        else:
            text = '"%s"%s came in with the wrong size: it holds %s, but its faces in the file enclose about %s, %.0f percent %s.' % (
                row["name"], many, number(d, row["made"]), number(d, row["file"]), 100.0 * abs(row["made"] / row["file"] - 1.0), "less" if row["made"] < row["file"] else "more")
        report.warn(text + " Save it as STEP in the program that made it and compare.")
    if len(res["bad"]) > 12:
        report.warn("%d more bodies did not come in as the file describes them." % (len(res["bad"]) - 12))
    if res["compared"]:
        report.note("Compared with the file: the volume of %d solid%s agrees." % (res["compared"], "" if res["compared"] == 1 else "s"))
    if res.get("open"):
        report.note("%d bod%s an open surface in the file and %s no volume." % (res["open"], "y is" if res["open"] == 1 else "ies are", "has" if res["open"] == 1 else "have"))
    report.extra["check"] = res
