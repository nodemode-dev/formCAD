"""Reads a STEP or IGES file through the kernel and adds what the kernel leaves out: names, colours of faces, and a check of
the solids against the volumes the file states."""

import os
import tempfile
import time

from app.interchange import stepfacts, stepnames
from app.solid import work

SLOW = 60.0
MAX_ROWS = 40000


def _written(tmp, name, text):
    at = os.path.join(tmp, name)
    with open(at, "wb") as fh:
        fh.write(text.encode("latin-1"))
    return at


def kernel_read(path, step, unit, pmi, mm):
    """(what the kernel read, colours by body and face or None when they are not known, the volumes the file states)."""
    facts = stepfacts.read(path) if step else None
    if facts is None:
        res = work.kcall("xde_read", {"path": path, "unit": unit, "pmi": pmi}, work.LONG)
        return tidy(res), None, []
    with tempfile.TemporaryDirectory(prefix="fcstepr_") as tmp:
        text, count = facts.named()
        at = _written(tmp, os.path.basename(path), text) if count else path
        begun = time.monotonic()
        res = tidy(work.kcall("xde_read", {"path": at, "unit": unit, "pmi": pmi}, work.LONG))
        painted = None
        if time.monotonic() - begun < SLOW:
            two = facts.by_colour()
            painted = {} if two is None and not facts.painted()[0] else None
            if two is not None:
                if count:
                    two = stepfacts.Facts(two[0]).named()[0], two[1]
                try:
                    painted = colours(res, _written(tmp, "colours.step", two[0]), two[1], unit)
                except work.SolidError:
                    painted = None
    return res, painted, facts.volumes(mm)


def tidy(res):
    for b in res["bodies"]:
        b["name"] = "" if stepfacts.auto(b.get("name")) else stepnames.whole(b.get("name") or "")
        b["path"] = [stepnames.whole(p) for p in b.get("path") or [] if not stepfacts.auto(p)]
    return res


def geometry(wid, count):
    return [work.kcall("geometry", {"id": wid, "face": i}, work.LONG) for i in range(count)]


def colours(res, path, rows, unit):
    """{number of the body: [[face, red, green, blue]]}, by laying the coloured faces of a second reading over the first."""
    other = work.kcall("xde_read", {"path": path, "unit": unit, "pmi": False}, work.LONG)
    out = {}
    try:
        first, spare, lost = {}, [list(r) for r in rows], 0
        for b in other["bodies"]:
            if b.get("def") in first:
                continue
            count = (b.get("summary") or {}).get("faces", 0)
            row = next((r for r in spare if len(r) == count), None)
            if row is not None and not (b.get("summary") or {}).get("solids"):
                spare.remove(row)
                first[b.get("def")] = (b, row)
        groups = {}
        for i, b in enumerate(res["bodies"]):
            groups.setdefault(b.get("def"), []).append(i)
        spent = 0
        for key, at in groups.items():
            if key not in first:
                continue
            b, row = first[key]
            tint = geometry(b["id"], len(row))
            places = sum(1 for o in other["bodies"] if o.get("def") == key)
            mine = [(i, res["bodies"][i]["summary"]["faces"]) for i in at[:max(1, len(at) // places)]]
            spent += sum(n for _i, n in mine)
            if spent > MAX_ROWS:
                return None
            have, back = [], []
            for i, n in mine:
                have += geometry(res["bodies"][i]["id"], n)
                back += [(i, k) for k in range(n)]
            for c, hit in zip(row, stepfacts.matched(tint, have)):
                if hit is None:
                    lost += 1
                    continue
                i, k = back[hit]
                for j in at[at.index(i)::len(mine)]:
                    out.setdefault(j, []).append([k, *c])
        return out if out or not lost else None
    finally:
        work.kcall("shape_free", {"ids": [b["id"] for b in other["bodies"]]}, 30.0)


def paint(ents, painted) -> int:
    """Puts the colours on the faces. A body without a colour of its own takes the one most of its faces have."""
    n = 0
    for i, rows in (painted or {}).items():
        e = ents[i]
        if len(e.rgb or []) != 3 and len(rows) >= 0.5 * len(e.face_ids):
            most = {}
            for r in rows:
                most[tuple(r[1:])] = most.get(tuple(r[1:]), 0) + 1
            top = max(most, key=lambda c: most[c])
            e.rgb = [round(v, 4) for v in top]
            rows = [r for r in rows if tuple(r[1:]) != top]
        paint = {str(e.face_ids[k]): [round(v, 4) for v in c] for k, *c in rows if k < len(e.face_ids)}
        if paint:
            e.paint = paint
            n += len(paint)
    return n


def verdict(d, ents, stored, keep, report) -> None:
    """Names every body that came in damaged, and every product whose solids do not hold the volume the file states."""
    from app.interchange.brep import check

    res = check.compare(d, None, ents, keep)
    bad = {h for row in res["bad"] for h in row["handles"]}
    if stored and not keep and not bad and all((e.summary or {}).get("solids") for e in ents):
        groups = {}
        for e in ents:
            groups.setdefault((e.source or {}).get("def") or e.handle, []).append(e)
        left, open_ = [v for _name, v in stored if v > 0], []
        for rows in groups.values():
            sizes = [check.held(d, e) for e in pieces(rows)]
            if None in sizes:
                return check.said(d, res, report)
            hit = next((v for v in left if near(sizes[0], v) or near(sum(sizes), v)), None)
            if hit is None and len(sizes) == 1:
                close = check.held(d, rows[0], True)
                hit = next((v for v in left if close and near(close, v)), None)
            if hit is None:
                open_.append((sizes, rows[0]))
            else:
                left.remove(hit)
                res["compared"] += 1
        if open_ and len(open_) == len(left) == 1 or len(open_) == len(left) == len(groups):
            for (sizes, e), want in zip(sorted(open_, key=lambda r: -sum(r[0])), sorted(left, reverse=True)):
                res["bad"].append({"why": "volume", "file": want, "made": sum(sizes), "name": e.name, "handles": [e.handle]})
    return check.said(d, res, report)


def near(a, b) -> bool:
    from app.interchange.brep import check

    return abs(a - b) <= check.SHARE * abs(b)


def pieces(rows) -> list:
    """The bodies of the first placement of a part: the kernel numbers them when the part has several."""
    stem = rows[0].name[:-1] if rows[0].name.endswith(" 1") else None
    out = [rows[0]]
    while stem and len(out) < len(rows) and rows[len(out)].name == "%s%d" % (stem, len(out) + 1):
        out.append(rows[len(out)])
    return out
