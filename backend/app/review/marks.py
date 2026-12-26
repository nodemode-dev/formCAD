"""Markups of the review: style, measured values, several changes in one step, and what came out of the PDF file itself."""

import hashlib
import json
import math
import os
import re
import uuid

from app.review import store as S

STYLE = ("width", "opacity", "fill", "font_size", "dash", "group", "locked", "ends", "cuts")
MEASURED = ("dimension", "perimeter", "area", "volume", "angle", "count")
DASHES = ("dash", "dot", "dashdot")
HEX = re.compile(r"#[0-9a-fA-F]{6}\Z")
WORD = re.compile(r"[a-z]{2,20}\Z")
END = re.compile(r"[A-Za-z]{2,20}\Z")
FREE = {"locked", "status", "reply"}


def new_nm() -> str:
    return "fc-" + uuid.uuid4().hex


def colour(v, what: str = "colour") -> str:
    v = str(v or "").strip()
    if v and not HEX.match(v) and not WORD.match(v):
        raise S.ReviewError("A %s is a name such as red or a value such as #1a73e8." % what)
    return v.lower()


def _number(raw: dict, key: str, low: float, high: float, what: str) -> float:
    try:
        v = float(raw[key])
    except (TypeError, ValueError):
        v = math.nan
    if not low <= v <= high:
        raise S.ReviewError("%s is a number from %g to %g." % (what, low, high))
    return round(v, 4)


def style(m: dict, raw: dict) -> None:
    """Takes the style fields that are given; an empty value goes back to the usual look."""
    for k in STYLE:
        if k not in raw:
            continue
        v = raw[k]
        if v is None or v == "" or v is False or v == []:
            m.pop(k, None)
            continue
        if k == "width":
            m[k] = _number(raw, k, 0.0, 30.0, "The line width in mm")
        elif k == "opacity":
            m[k] = _number(raw, k, 0.0, 1.0, "The opacity")
        elif k == "font_size":
            m[k] = _number(raw, k, 0.5, 200.0, "The text height in mm")
        elif k == "fill":
            m[k] = colour(v, "fill")
        elif k == "group":
            m[k] = str(v)[:120]
        elif k == "locked":
            m[k] = True
        elif k == "dash":
            if isinstance(v, (list, tuple)):
                try:
                    v = [round(min(1000.0, max(0.0, float(x))), 3) for x in v][:8]
                except (TypeError, ValueError):
                    v = []
                if not any(v):
                    m.pop(k, None)
                    continue
            elif v == "solid":
                m.pop(k, None)
                continue
            elif v not in DASHES:
                raise S.ReviewError("A line is solid, %s, or a list of lengths in mm." % ", ".join(DASHES))
            m[k] = v
        elif k == "ends":
            if not isinstance(v, (list, tuple)) or len(v) != 2 or not all(END.match(str(e)) for e in v):
                raise S.ReviewError("Line ends are two names, such as None and ClosedArrow.")
            m[k] = [str(e) for e in v]
        else:
            n = len(m.get("pts") or [])
            m[k] = sorted({int(c) for c in v if isinstance(c, (int, float)) and 0 < c < n})


def edit_locked(m: dict, raw: dict) -> None:
    if m.get("locked") and raw.get("locked") is not False and set(raw) - FREE:
        raise S.ReviewError("Markup %s is locked. Unlock it first." % m["id"])


def measure(pg: dict, m: dict) -> None:
    from app.review import takeoff

    kind, p = m["kind"], m["pts"]
    if kind == "count":
        m["value"], m["unit"] = len(p), "each"
        return
    x, y, odd = takeoff.scales(pg, p)
    if not x:
        x = y = m.get("scale")
        odd = False
    if kind == "angle":
        x, y = (x, y) if x and not odd else (1.0, 1.0)
        a, v, b = p[:3]
        t = math.degrees(math.atan2((b[1] - v[1]) * y, (b[0] - v[0]) * x) - math.atan2((a[1] - v[1]) * y, (a[0] - v[0]) * x)) % 360.0
        m["value"], m["unit"] = round(min(t, 360.0 - t), 2), "deg"
        return
    if not x:
        raise S.ReviewError("Calibrate the sheet (or the region) before measuring on it.")
    if odd:
        raise S.ReviewError(CROSSES)
    m["scale"] = x
    if y != x:
        m["scale_up"] = y
    else:
        m.pop("scale_up", None)
    if kind in ("dimension", "perimeter"):
        m["value"], m["unit"] = round(length(p, x, y), 1), "mm"
        return
    from app.review import takeoffcalc

    area, odd = takeoffcalc.region(takeoffcalc.flat(p, x, y))
    if "crossed" in odd:
        m["crossed"] = True
    else:
        m.pop("crossed", None)
    if kind == "volume":
        m["value"], m["unit"] = round(area * float(m.get("depth") or 0.0) / 1000.0, 3), "m3"
    else:
        m["value"], m["unit"] = round(area, 3), "m2"


CROSSES = "The points cross into a part of the sheet that has another scale. Measure each part on its own."


def length(p: list, x: float, y: float) -> float:
    return sum(math.hypot((b[0] - a[0]) * x, (b[1] - a[1]) * y) for a, b in zip(p, p[1:]))


def reading(m: dict) -> str:
    v = m.get("value", 0.0)
    return {"mm": "%.0f mm", "m2": "%.2f m\u00b2", "m3": "%.2f m\u00b3", "deg": "%.1f\u00b0", "each": "%d"}[m.get("unit") or "mm"] % v


def depth(m: dict, raw: dict) -> None:
    if raw.get("depth") is not None:
        m["depth"] = _number(raw, "depth", 0.001, 1e7, "The depth in mm")
    if m["kind"] == "volume" and not m.get("depth"):
        raise S.ReviewError("A volume needs a depth in mm.")


def measured_again(R: dict) -> None:
    """After a sheet got another scale: the measured markups on it follow, unless somebody wrote their own text on them."""
    pages = {(sid, p["n"]): p for sid, st in R["sets"].items() for p in st["pages"]}
    for m in R["marks"]:
        pg = pages.get((m["set"], m["page"]))
        if m["kind"] not in MEASURED or m["kind"] == "count" or m.get("value") is None or pg is None or m.get("text") != reading(m):
            continue
        was = (m["value"], m["unit"], m.get("scale"), m.get("scale_up"))
        try:
            measure(pg, m)
        except S.ReviewError:
            continue
        if (m["value"], m["unit"], m.get("scale"), m.get("scale_up")) != was:
            m["text"] = reading(m)


def remove(R: dict, mid: str) -> dict:
    m = next((x for x in R["marks"] if x["id"] == mid), None)
    if m is None:
        raise KeyError("No markup %s." % mid)
    if m.get("locked"):
        raise S.ReviewError("Markup %s is locked. Unlock it first." % mid)
    forget(R, m)
    R["marks"] = [x for x in R["marks"] if x is not m]
    return {"id": mid}


def forget(R: dict, m: dict) -> None:
    """Remembers that a markup of the file is gone, so the next save takes it out of the PDF."""
    if m.get("src") and m["set"] in R["sets"]:
        st = R["sets"][m["set"]]
        st.setdefault("gone", {}).setdefault(str(m["page"]), []).append(m["nm"])
        st.setdefault("gone_was", {})[m["nm"]] = m["src"].get("was") or ""


def batch(R: dict, ops: list, author: str) -> dict:
    if not isinstance(ops, list) or not 0 < len(ops) <= 5000:
        raise S.ReviewError("Give 1 to 5000 changes.")
    out = []
    for i, op in enumerate(ops, 1):
        what = str((op or {}).get("op") or "") if isinstance(op, dict) else ""
        raw = {k: v for k, v in op.items() if k not in ("op", "id")} if what else {}
        try:
            if what == "add":
                out.append(S.add_mark(R, raw, author))
            elif what == "edit":
                out.append(S.edit_mark(R, str(op.get("id") or ""), raw, author))
            elif what == "delete":
                out.append(remove(R, str(op.get("id") or "")))
            else:
                raise S.ReviewError("a change is add, edit or delete.")
        except KeyError as err:
            raise S.ReviewError("Change %d: %s Nothing was changed." % (i, err.args[0]))
        except ValueError as err:
            raise S.ReviewError("Change %d: %s Nothing was changed." % (i, err))
    return {"marks": out}


def print_of(m: dict) -> str:
    kept = {k: v for k, v in m.items() if k not in ("src", "id", "set", "page", "look", "pic", "kept", "linked", "image", "file")}
    return hashlib.sha1(json.dumps(kept, sort_keys=True, default=str).encode()).hexdigest()[:16]


def stamp(path: str) -> str:
    try:
        st = os.stat(path)
        return "%x-%x" % (st.st_mtime_ns, st.st_size)
    except OSError:
        return ""


def _taken(R: dict, st: dict, page: int, f: dict) -> dict:
    """A markup read from the file, checked like one that is typed in."""
    m = {"kind": f["kind"] if f.get("kind") in S.MARKS else "note", "set": st["id"], "page": page, "pts": S._pts(f["pts"], S.MARK_NEEDS.get(f["kind"], 1))}
    for k, n in (("text", 2000), ("subject", 120), ("author", 120), ("when", 40), ("changed", 40), ("name", 200), ("nm", 200), ("unit", 8), ("stamped", 40), ("pic", 60)):
        if f.get(k) is not None:
            m[k] = str(f[k])[:n]
    m["colour"] = f.get("colour") if isinstance(f.get("colour"), str) and (HEX.match(f["colour"]) or WORD.match(f["colour"])) else "red"
    m["status"] = f.get("status") if f.get("status") in S.MARK_STATUS else "Open"
    m["replies"] = [{k: str(v)[:4000] for k, v in r.items()} for r in (f.get("replies") or [])[:200]]
    for k in STYLE:
        if f.get(k) is not None:
            try:
                style(m, {k: f[k]})
            except (S.ReviewError, TypeError, ValueError):
                pass
    for k in ("value", "scale", "scale_up", "depth"):
        if isinstance(f.get(k), (int, float)) and math.isfinite(f[k]):
            m[k] = f[k]
    for k in ("look", "thinned"):
        if f.get(k):
            m[k] = True
    if m["kind"] == "link" and str(f.get("url") or "").startswith(("http://", "https://", "mailto:")):
        m["url"] = str(f["url"])[:2000]
    if m["kind"] in MEASURED and m.get("value") is None:
        try:
            measure(S.page_of(R, st["id"], page), m)
        except (S.ReviewError, KeyError, ValueError):
            pass
    m["src"] = {"key": str(f["src"]["key"]), "is": str(f["src"]["is"]), "was": str(f["src"]["was"]), **({"set": f["src"]["set"]} if f["src"].get("set") else {})}
    _based(m, f)
    return m


TALK = ("src", "id", "set", "page", "replies", "status", "changed", "nm", "look", "pic", "kept", "linked", "image", "file", "check", "from")
NONE: frozenset = frozenset()
STEPS = 24


def _log(R: dict, st: dict) -> list:
    return getattr(R, "log", {}).get(st.get("path")) or []


def _keep(R: dict, st: dict, step: tuple) -> None:
    if hasattr(R, "log"):
        rows = R.log.setdefault(st.get("path"), [])
        rows.append(step)
        del rows[:-STEPS]


def as_left(R: dict, st: dict, rows: list | None = None) -> tuple:
    """How this project left the file of a set when it last wrote it in this session: its stamp and the names of its markups. After an undo the review knows less than the file."""
    for how, when, data in reversed(_log(R, st) if rows is None else rows):
        if how == "write":
            return when, frozenset(data) | {""}
    return "", NONE


def take(R: dict, sid: str, found: dict, when: str) -> dict:
    """Takes the file over for good: what others did is no step of this project, so no Undo of ours takes it back."""
    out = sync(R, sid, found, when)
    _keep(R, S.get_set(R, sid), ("read", when, found))
    return out


def heal(R: dict) -> None:
    """After an Undo past a save the review is older than the file. Our own steps stay undone; what others did to the file until our last save is taken over again."""
    for sid, st in R["sets"].items():
        rows = _log(R, st)
        last = next((i for i in range(len(rows) - 1, -1, -1) if rows[i][0] == "write"), -1)
        if last < 0 or not st.get("marks_read"):
            continue
        at = next((i for i in range(len(rows) - 1, -1, -1) if rows[i][1] == st.get("stamp")), -1)
        for i in range(at + 1, last + 1):
            how, when, data = rows[i]
            if how == "read":
                sync(R, sid, data, when, as_left(R, st, rows[:i])[1])
                continue
            for m in R["marks"]:
                if m["set"] == sid and m.get("nm") in data:
                    m["src"] = dict(data[m["nm"]])
            st["stamp"] = when


def _body(m: dict) -> str:
    """A markup without what is said about it."""
    return hashlib.sha1(json.dumps({k: v for k, v in m.items() if k not in TALK}, sort_keys=True, default=str).encode()).hexdigest()[:16]


def _based(m: dict, f: dict) -> None:
    """Remembers how a markup is here and in the file while both agree, so that later changes can be told apart."""
    m["src"].update(here=print_of(m), mine=_body(m), theirs=_body(f))


def _talk(m: dict, new: dict) -> None:
    have = {r.get("nm") for r in m.get("replies") or []}
    more = [r for r in new["replies"] if r.get("nm") not in have]
    m["replies"] = sorted((m.get("replies") or []) + more, key=lambda r: r.get("when") or "")
    if any(r.get("status") for r in more):
        m["status"] = [r["status"] for r in m["replies"] if r.get("status")][-1]


def _apart(R: dict, m: dict, new: dict, was: str) -> None:
    """Both sides changed the same markup: ours becomes one of its own, and theirs stays the one in the file."""
    mark = hashlib.sha1(("%s|%s" % (m["nm"], was)).encode()).hexdigest()
    new["id"] = S.new_id(R, "K")
    new["replies"] = [*new["replies"], {"author": new.get("author") or "", "when": new.get("changed") or new.get("when") or "", "text": "This markup was changed here and in the file at the same time. Both versions were kept; this is the one from the file.", "nm": "fc-%s" % mark[24:40]}]
    if m["kind"] == "attachment" and not m.get("file"):
        m["kind"] = "note"
    for k in ("src", "look", "pic"):
        m.pop(k, None)
    m["nm"] = "fc-" + mark[:24]
    R["marks"].append(new)


def sync(R: dict, sid: str, found: dict, when: str, left: frozenset | None = None) -> dict:
    """Takes over what the file says now. When a markup was changed on both sides, both versions are kept."""
    st = S.get_set(R, sid)
    uid = st.setdefault("uid", uuid.uuid4().hex)
    mine = [m for m in R["marks"] if m["set"] == sid]
    by_nm = {m["nm"]: m for m in mine if m.get("nm")}
    count = {"added": 0, "changed": 0, "removed": 0, "conflicts": 0}
    seen, left = set(), as_left(R, st)[1] if left is None else left
    for page, rows in found["pages"].items():
        page = int(page)
        if not any(p["n"] == page for p in st["pages"]):
            continue
        gone = set((st.get("gone") or {}).get(str(page)) or ())
        for f in rows:
            m = by_nm.get(f["nm"])
            if m is None:
                back = f["nm"] in gone and (st.get("gone_was") or {}).get(f["nm"], f["src"]["was"]) != f["src"]["was"]
                if not back and (f["nm"] in gone or f["src"].get("set") == uid and f["nm"] in left):
                    continue
                if len(R["marks"]) >= S.MAX_MARKS:
                    raise S.ReviewError("A project holds at most %d markups, and this file has more." % S.MAX_MARKS)
                try:
                    m = _taken(R, st, page, f)
                except S.ReviewError:
                    continue
                m["id"] = S.new_id(R, "K")
                R["marks"].append(m)
                seen.add(m["id"])
                count["conflicts" if back else "added"] += 1
                if back:
                    st["gone"][str(page)] = [x for x in st["gone"][str(page)] if x != f["nm"]]
                    m["replies"].append({"author": m.get("author") or "", "when": m.get("changed") or m.get("when") or "", "text": "This markup was removed here and changed in the file at the same time. It was kept.", "nm": "fc-%s" % hashlib.sha1((m["nm"] + f["src"]["was"]).encode()).hexdigest()[:16]})
                continue
            seen.add(m["id"])
            src = m.get("src") or {}
            if src.get("was") == f["src"]["was"]:
                src.update(key=f["src"]["key"], theirs=_body(f))
                if src.get("here") == print_of(m):
                    src["mine"] = _body(m)
                continue
            touched = not src or print_of(m) != src.get("here")
            try:
                new = _taken(R, st, page, f)
            except S.ReviewError:
                continue
            if touched and _body(f) != src.get("theirs") and _body(m) != src.get("mine") and _body(m) != _body(new):
                _apart(R, m, new, f["src"]["was"])
                seen.add(new["id"])
                count["conflicts"] += 1
            elif touched and _body(m) != src.get("mine"):
                _talk(m, new)
                m["src"] = {**new["src"], "here": ""}
                count["changed"] += 1
            else:
                keep = {k: m[k] for k in ("id", "image", "file", "link", "kept", "linked", "from", "check") if k in m}
                ours = {"replies": m.get("replies") or [], "status": m.get("status", "Open")}
                m.clear()
                m.update({**new, **keep})
                if touched:
                    m.update(ours)
                    _talk(m, new)
                _based(m, f)
                if touched:
                    m["src"]["here"] = ""
                count["changed"] += 1
    out = []
    for m in R["marks"]:
        if m["set"] == sid and m["id"] not in seen and m.get("src") and m["page"] <= found["to"]:
            if left is not NONE and m["nm"] not in left:
                m.pop("src")
                out.append(m)
                continue
            if print_of(m) == m["src"].get("here"):
                count["removed"] += 1
                continue
            m.pop("src")
            count["conflicts"] += 1
        out.append(m)
    R["marks"] = out
    st["stamp"], st["marks_read"], st["marks_to"] = when, True, found["to"]
    return count


def saved(R: dict, sid: str, found: dict, when: str) -> None:
    """After the markups went into the set's own file: every one of them now stands for the annotation it became."""
    st = S.get_set(R, sid)
    by = {f["nm"]: f for rows in found["pages"].values() for f in rows}
    for m in R["marks"]:
        f = by.get(name_of(m)) if m["set"] == sid else None
        if f is not None:
            m["nm"], m["replies"] = name_of(m), answers(m)
            m["src"] = {**f["src"]}
            _based(m, f)
    st.pop("gone", None)
    st.pop("gone_was", None)
    _keep(R, st, ("write", when, {m["nm"]: dict(m["src"]) for m in R["marks"] if m["set"] == sid and m.get("nm") in by}))
    st["stamp"], st["marks_read"], st["marks_to"] = when, True, found["to"]


def name_of(m: dict) -> str:
    return m.get("nm") or "fc-%s-%s" % (m["id"], str(m.get("when") or "")[:19])


def answers(m: dict) -> list:
    return [{**r, "nm": r.get("nm") or "fc-%s-%d" % (m["id"], i)} for i, r in enumerate(m.get("replies") or [])]


CSV = ("Id", "Set", "Sheet", "Page", "Kind", "Subject", "Text", "Status", "Author", "Created", "Changed", "Colour", "Value", "Unit", "Group", "Replies")


def rows(R: dict, items: list) -> list:
    out = [list(CSV)]
    for m in items:
        st = R["sets"].get(m["set"]) or {}
        pg = next((p for p in st.get("pages") or [] if p["n"] == m["page"]), {})
        said = "\n".join("%s %s: %s" % ((r.get("when") or "")[:16].replace("T", " "), r.get("author", ""), r.get("text", "")) for r in m.get("replies") or [])
        cells = [m["id"], st.get("name", ""), pg.get("number") or pg.get("label") or "", m["page"], m["kind"], m.get("subject", ""), m.get("text", ""), m.get("status", "Open"), m.get("author", ""), (m.get("when") or "")[:19].replace("T", " "),
                 (m.get("changed") or "")[:19].replace("T", " "), m.get("colour", ""), m["value"] if m.get("value") is not None else "", m.get("unit") or "", m.get("group") or "", said]
        out.append(cells)
    return out


def plain(rows_: list) -> list:
    """Text that a spreadsheet would run as a formula is written as text."""
    return [["'" + c if isinstance(c, str) and c[:1] in ("=", "+", "-", "@", "\t", "\r") else c for c in r] for r in rows_]


def report_pdf(R: dict, items: list, path: str, title: str, filt: dict, pictures) -> dict:
    """The markup list as a PDF: totals, a table, then each sheet's markups with a picture of the place."""
    import datetime

    from app.review.report import M as EDGE, Report, W as WIDE

    rep = Report(title)
    rep.text(title, 16, bold=True)
    by: dict = {}
    for m in items:
        by[m.get("status", "Open")] = by.get(m.get("status", "Open"), 0) + 1
    rep.text("%d markups \u00b7 %s" % (len(items), ", ".join("%s %d" % kv for kv in sorted(by.items())) or "none"), 10, grey=True)
    if filt:
        rep.text("Filter: " + ", ".join("%s %s" % kv for kv in filt.items()), 9, grey=True)
    rep.text("Printed " + datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), 9, grey=True)
    rep.rule()
    widths = [38, 58, 58, 150, 58, 82, 67]
    rep.row(["Id", "Sheet", "Kind", "Text", "Status", "Author", "Date"], widths, bold=True)
    for r in rows(R, items)[1:]:
        rep.row([r[0], r[2] or r[3], r[4], " \u00b7 ".join(x for x in (r[5], r[6][:300]) if x), r[7], r[8], r[9][:10]], widths)
    shown = 0
    for m in items:
        rep.need(150)
        rep.rule()
        st = R["sets"].get(m["set"]) or {}
        pg = next((p for p in st.get("pages") or [] if p["n"] == m["page"]), {})
        rep.text("%s \u00b7 %s \u00b7 %s, sheet %s" % (m["id"], m["kind"], st.get("name", ""), pg.get("number") or pg.get("label") or m["page"]), 10, bold=True)
        rep.text("%s \u00b7 %s \u00b7 %s" % (m.get("status", "Open"), m.get("author", ""), (m.get("when") or "")[:16].replace("T", " ")), 9, grey=True)
        for x in (m.get("subject"), m.get("text")):
            if x:
                rep.para(x, 9)
        pic = pictures(m)
        if pic and rep.image(pic, WIDE - 2 * EDGE, 130):
            shown += 1
        for r in m.get("replies") or []:
            rep.para("%s %s: %s" % ((r.get("when") or "")[:16].replace("T", " "), r.get("author", ""), r.get("text", "")), 8.5, x=EDGE + 14)
    return {"path": path, "markups": len(items), "pages": rep.save(path), "pictures": shown}
