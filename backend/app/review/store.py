import copy
import csv
import json
import math
import os
import re
from datetime import datetime

from app.core import reach
from app.core.eastern import EASTERN
from app.review import kept
from app.review import pages as P

SCHEMA = 1
HEADER = "REVIEW"
MARKS = ("cloud", "line", "arrow", "rect", "text", "stamp", "callout", "highlight", "ellipse", "polygon", "polyline", "ink", "dimension", "area", "textbox", "image", "link", "underline", "strikeout", "squiggly", "note", "attachment", "perimeter", "angle", "volume", "count")
MARK_NEEDS = {"dimension": 2, "area": 3, "polygon": 3, "polyline": 2, "ink": 2, "ellipse": 2, "textbox": 2, "image": 2, "link": 2, "underline": 2, "strikeout": 2, "squiggly": 2, "perimeter": 2, "angle": 3, "volume": 3}
MARK_STATUS = ("Open", "Accepted", "Rejected", "Completed", "Cancelled")
STAMPS = ("Approved", "Approved as noted", "Revise and resubmit", "Rejected", "For information", "Reviewed")
PUNCH_STATUS = ("Open", "In progress", "Ready to check", "Closed")
TAKE = ("length", "area", "count")
MAX_SETS = 40
MAX_MARKS = 20000
MAX_PUNCH = 2000
MAX_ITEMS = 5000
MAX_POINTS = 2000


class ReviewError(ValueError):
    pass


def now() -> str:
    return datetime.now(EASTERN).isoformat(timespec="seconds")


def blank() -> dict:
    return {"schema": SCHEMA, "next": 1, "sets": {}, "order": [], "marks": [], "punch": [], "voice": [], "items": [], "assemblies": {}, "currency": "USD"}


class Review(dict):
    """The review of a project. log is what happened to its PDF files in this session; it is never saved and no Undo takes it back."""

    log: dict = {}


def header(d) -> dict:
    raw = d.header.get(HEADER)
    base = Review(blank())
    base["next"] += d.id_base or 0
    if isinstance(raw, dict):
        for k, v in copy.deepcopy(raw).items():
            base[k] = v
    if int(base.get("schema", 1)) > SCHEMA:
        raise ReviewError("This review was written with schema %s by a newer FormCAD; this version reads schema %d." % (base["schema"], SCHEMA))
    base.log = d.__dict__.setdefault("review_log", {})
    if base.log:
        M.heal(base)
    return base


def save(d, R: dict) -> None:
    d.set_header(HEADER, copy.deepcopy(dict(R)))


def new_id(R: dict, prefix: str) -> str:
    n = "%s%d" % (prefix, R["next"])
    R["next"] += 1
    return n


def _pts(v, need: int = 1) -> list:
    if not isinstance(v, list) or len(v) < need or len(v) > MAX_POINTS:
        raise ReviewError("Give %d to %d points [x, y] in sheet millimetres." % (need, MAX_POINTS))
    out = []
    for p in v:
        try:
            x, y = float(p[0]), float(p[1])
        except (TypeError, ValueError, IndexError):
            raise ReviewError("A point is [x, y].")
        if not (math.isfinite(x) and math.isfinite(y)) or abs(x) > 1e6 or abs(y) > 1e6:
            raise ReviewError("A point is out of range.")
        out.append([round(x, 3), round(y, 3)])
    return out


def add_set(R: dict, path: str, name: str = "", info: dict | None = None) -> dict:
    if len(R["sets"]) >= MAX_SETS:
        raise ReviewError("A project holds at most %d sets." % MAX_SETS)
    info = info or P.describe(path)
    sid = new_id(R, "R")
    rec = {"id": sid, "name": (name or os.path.splitext(os.path.basename(path))[0])[:120], "path": path, "file": os.path.basename(path)[:200], "kind": info["kind"], "pages": info["pages"], "added": now()}
    for pg in rec["pages"]:
        if info["kind"] != "pdf":
            pg["scale"] = float(pg.get("ratio") or 1.0)
            pg["calibrated"] = "from the drawing's units"
        elif pg.get("scale_hint"):
            pg["scale"] = float(pg["scale_hint"])
            pg["calibrated"] = "from the title block (1:%d)" % pg["scale_hint"]
    R["sets"][sid] = rec
    R["order"].append(sid)
    return rec


def get_set(R: dict, sid: str) -> dict:
    s = R["sets"].get(sid)
    if s is None:
        raise KeyError("No set %s." % sid)
    return s


def here(s: dict) -> bool:
    return bool(s.get("path")) and not reach.linked(s["path"], reach.HOST.get()) and os.path.isfile(s["path"])


def file_name(s: dict) -> str:
    return s.get("file") or "%s.%s" % (s["name"], s["kind"])


def file_of(R: dict, sid: str) -> str:
    s = get_set(R, sid)
    why = reach.linked(s.get("path"), reach.HOST.get())
    if why:
        raise ReviewError(why)
    if not here(s):
        raise ReviewError("%s is not on this computer. Choose your own copy of it, or fetch it from the team server if somebody sent it." % file_name(s))
    return s["path"]


def page_of(R: dict, sid: str, n: int) -> dict:
    s = get_set(R, sid)
    for p in s["pages"]:
        if p["n"] == int(n):
            return p
    raise KeyError("Set %s has no page %s." % (s["name"], n))


def find_page(R: dict, sid: str, label: str) -> dict:
    s = get_set(R, sid)
    want = str(label or "").strip().lower()
    for p in s["pages"]:
        if want and want in (p["label"].lower(), str(p.get("number") or "").lower(), str(p["n"])):
            return p
    for p in s["pages"]:
        if want and want in p["label"].lower():
            return p
    raise KeyError("No sheet %s in %s." % (label, s["name"]))


def ratio(given) -> float:
    """The scale number of 100, "100", "1:100" or "1/100"."""
    m = re.fullmatch(r"\s*(?:([\d.]+)\s*[:/]\s*)?([\d.]+)\s*", str(given))
    try:
        s = float(m[2]) / float(m[1] or 1)
    except (TypeError, ValueError, ZeroDivisionError):
        s = 0.0
    if not 0.001 <= s <= 1e6:
        raise ReviewError("A scale is a number such as 100, or 1:100.")
    return s


def calibrate(R: dict, sid: str, n: int, raw: dict) -> dict:
    pg = page_of(R, sid, n)
    if raw.get("scale") is not None:
        s = pg["scale"] = ratio(raw["scale"])
        pg["calibrated"] = "typed (1:%g)" % s
    else:
        a, b = _pts(raw.get("points"), 2)[:2]
        real = float(raw.get("distance") or 0.0)
        d = math.dist(a, b)
        if d < 1.0 or not real > 0:
            raise ReviewError("Pick two points at least 1 mm apart on the sheet and give the real distance between them in mm.")
        pg["scale"] = real / d
        pg["calibrated"] = "two points, %.0f mm" % real
    if raw.get("all_pages"):
        for p in get_set(R, sid)["pages"]:
            p["scale"], p["calibrated"] = pg["scale"], pg["calibrated"] + " (copied)"
    return pg


def _on_sheet(pg: dict, pts: list) -> None:
    """A markup may reach over the edge, but one that lies beside the sheet is never seen."""
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    if max(xs) < 0.0 or max(ys) < 0.0 or min(xs) > pg["w"] or min(ys) > pg["h"]:
        raise ReviewError("The markup lies beside the sheet, which is %.0f by %.0f mm." % (pg["w"], pg["h"]))


def add_mark(R: dict, raw: dict, author: str) -> dict:
    if len(R["marks"]) >= MAX_MARKS:
        raise ReviewError("A project holds at most %d markups." % MAX_MARKS)
    kind = str(raw.get("kind") or "")
    if kind not in MARKS:
        raise ReviewError("A markup is one of %s." % ", ".join(MARKS))
    pg = page_of(R, str(raw.get("set") or ""), int(raw.get("page") or 1))
    need = MARK_NEEDS.get(kind, 1)
    m = {"id": new_id(R, "K"), "kind": kind, "set": str(raw["set"]), "page": int(raw.get("page") or 1), "pts": _pts(raw.get("pts"), need), "text": str(raw.get("text") or "")[:2000],
         "colour": str(raw.get("colour") or "red")[:20], "author": author, "when": now(), "status": "Open", "replies": [], "subject": str(raw.get("subject") or "")[:120], "nm": M.new_nm()}
    _on_sheet(pg, m["pts"])
    M.style(m, raw)
    if kind == "stamp":
        if m["text"] not in STAMPS and not raw.get("custom"):
            raise ReviewError("A stamp says one of: %s, or give custom true for your own wording." % "; ".join(STAMPS))
        m["stamped"] = now()
        said = raw.get("said") if isinstance(raw.get("said"), dict) else {}
        m["text"] = stampwords.filled(m["text"], stampwords.values(R, m["set"], m["page"], author, str(raw.get("project") or "")), said)[:2000]
    if kind == "callout":
        link = raw.get("link") or {}
        page_of(R, str(link.get("set") or m["set"]), int(link.get("page") or 1))
        m["link"] = {"set": str(link.get("set") or m["set"]), "page": int(link.get("page") or 1)}
    if kind == "link":
        url = str(raw.get("url") or "").strip()
        if not url.startswith(("http://", "https://", "mailto:")):
            raise ReviewError("A hyperlink starts with http://, https:// or mailto:.")
        m["url"] = url[:2000]
    if kind == "image":
        img = str(raw.get("image") or "")
        reach.need(img, ReviewError)
        if not os.path.isfile(img) or not img.lower().endswith((".png", ".jpg", ".jpeg")):
            raise ReviewError("An image markup takes a .png or .jpg file that exists.")
        m["image"] = img
    if kind == "attachment":
        f = str(raw.get("file") or "")
        reach.need(f, ReviewError)
        if not os.path.isfile(f):
            raise ReviewError("An attachment takes a file that exists.")
        m["file"], m["name"] = f, os.path.basename(f)[:200]
    if kind in M.MEASURED:
        M.depth(m, raw)
        M.measure(pg, m)
        m["text"] = m["text"] or M.reading(m)
    R["marks"].append(m)
    return m


def edit_mark(R: dict, mid: str, raw: dict, author: str) -> dict:
    m = next((x for x in R["marks"] if x["id"] == mid), None)
    if m is None:
        raise KeyError("No markup %s." % mid)
    M.edit_locked(m, raw)
    if raw.get("status") is not None:
        if raw["status"] not in MARK_STATUS:
            raise ReviewError("A markup's status is %s." % ", ".join(MARK_STATUS))
        m["status"] = raw["status"]
        m.setdefault("replies", []).append({"author": author, "when": now(), "text": "Status set to %s." % raw["status"], "status": raw["status"], "nm": M.new_nm()})
    if raw.get("pts") is not None:
        pts = _pts(raw["pts"], MARK_NEEDS.get(m["kind"], 1))
        _on_sheet(page_of(R, m["set"], m["page"]), pts)
        m["pts"] = pts
    if m["kind"] in M.MEASURED and (raw.get("pts") is not None or raw.get("depth") is not None):
        was = m.get("value") is not None and m.get("text") == M.reading(m)
        M.depth(m, raw)
        M.measure(page_of(R, m["set"], m["page"]), m)
        if was:
            m["text"] = M.reading(m)
    for k, n in (("text", 2000), ("colour", 20), ("subject", 120)):
        if raw.get(k) is not None:
            m[k] = str(raw[k])[:n]
    M.style(m, raw)
    if raw.get("check") is False or raw.get("pts") is not None:
        m.pop("check", None)
    if m.get("look") and m["kind"] not in ("stamp", "note", "attachment") and set(raw) & {"text", "colour", "fill", "width", "font_size"}:
        m.pop("look")
    if raw.get("reply"):
        if len(m.setdefault("replies", [])) >= 200:
            raise ReviewError("A markup holds at most 200 replies.")
        m["replies"].append({"author": author, "when": now(), "text": str(raw["reply"])[:4000], "nm": M.new_nm()})
    m["changed"] = now()
    return m


def mark_filter(R: dict, f: dict) -> list:
    out = []
    for m in R["marks"]:
        if f.get("set") and m["set"] != f["set"]:
            continue
        if f.get("page") and m["page"] != int(f["page"]):
            continue
        if f.get("kind") and m["kind"] != f["kind"]:
            continue
        if f.get("status") and m.get("status", "Open") != f["status"]:
            continue
        if f.get("author") and f["author"].lower() not in (m.get("author") or "").lower():
            continue
        if f.get("text") and str(f["text"]).lower() not in (m.get("text", "") + " " + m.get("subject", "") + " " + " ".join(r["text"] for r in m.get("replies") or [])).lower():
            continue
        out.append(m)
    return out


def add_punch(R: dict, raw: dict, author: str) -> dict:
    if len(R["punch"]) >= MAX_PUNCH:
        raise ReviewError("A project holds at most %d punch items." % MAX_PUNCH)
    title = str(raw.get("title") or "").strip()
    if not title:
        raise ReviewError("A punch item needs a title.")
    status = str(raw.get("status") or "Open")
    if status not in PUNCH_STATUS:
        raise ReviewError("A punch item's status is %s." % ", ".join(PUNCH_STATUS))
    sid = str(raw.get("set") or "")
    if sid:
        page_of(R, sid, int(raw.get("page") or 1))
    photos = _photos([raw.get("photo")] + list(raw.get("photos") or []))
    p = {"id": new_id(R, "P"), "title": title[:200], "status": status, "assignee": str(raw.get("assignee") or "")[:120], "due": str(raw.get("due") or "")[:20], "set": sid, "page": int(raw.get("page") or 1),
         "at": _pts([raw["at"]], 1)[0] if raw.get("at") else None, "photo": photos[0] if photos else "", "photos": photos, "note": str(raw.get("note") or "")[:4000], "author": author, "when": now(),
         "priority": _priority(raw.get("priority")), "trade": str(raw.get("trade") or "")[:60], "model": _model_pin(raw.get("model")), "history": [{"status": status, "who": author, "when": now()}]}
    R["punch"].append(p)
    return p


PRIORITY = ("Low", "Normal", "High", "Critical")


def _priority(v) -> str:
    v = str(v or "Normal")
    if v not in PRIORITY:
        raise ReviewError("A priority is %s." % ", ".join(PRIORITY))
    return v


def _photos(rows: list, had=()) -> list:
    out = []
    for ph in rows:
        ph = str(ph or "").strip()
        if not ph:
            continue
        if ph not in had:
            reach.need(ph, ReviewError)
        if not os.path.isfile(ph) or not ph.lower().endswith((".jpg", ".jpeg", ".png")):
            raise ReviewError("A photo is a .jpg or .png file that exists: %s" % os.path.basename(ph))
        if ph not in out:
            out.append(ph)
    if len(out) > 20:
        raise ReviewError("A punch item holds at most 20 photos.")
    return out


def _model_pin(v):
    if not v:
        return None
    pt = v.get("point")
    if not isinstance(pt, (list, tuple)) or len(pt) != 3:
        raise ReviewError("A model location needs a point [x, y, z].")
    return {"model": str(v.get("model") or "")[:20], "guid": str(v.get("guid") or "")[:40], "point": [float(c) for c in pt]}


def edit_punch(R: dict, pid: str, raw: dict) -> dict:
    p = next((x for x in R["punch"] if x["id"] == pid), None)
    if p is None:
        raise KeyError("No punch item %s." % pid)
    if raw.get("status") is not None:
        if raw["status"] not in PUNCH_STATUS:
            raise ReviewError("A punch item's status is %s." % ", ".join(PUNCH_STATUS))
        if raw["status"] != p["status"]:
            p.setdefault("history", []).append({"status": raw["status"], "who": str(raw.get("_who") or ""), "when": now()})
        p["status"] = raw["status"]
    for k, n in (("assignee", 120), ("title", 200), ("note", 4000), ("due", 20), ("trade", 60)):
        if raw.get(k) is not None:
            p[k] = str(raw[k])[:n]
    if raw.get("priority") is not None:
        p["priority"] = _priority(raw["priority"])
    if raw.get("photos") is not None:
        p["photos"] = _photos(raw["photos"], p.get("photos") or [p.get("photo")])
        p["photo"] = p["photos"][0] if p["photos"] else ""
    if "model" in raw:
        p["model"] = _model_pin(raw["model"])
    if raw.get("set") is not None:
        if raw["set"]:
            page_of(R, str(raw["set"]), int(raw.get("page") or p.get("page") or 1))
        p["set"], p["page"] = str(raw["set"]), int(raw.get("page") or p.get("page") or 1)
    if raw.get("at") is not None:
        p["at"] = _pts([raw["at"]], 1)[0] if raw["at"] else None
    p["changed"] = now()
    return p


def punch_filter(R: dict, f: dict | None) -> list:
    f = f or {}
    out = []
    for p in R["punch"]:
        if f.get("status") and p["status"] not in (f["status"] if isinstance(f["status"], list) else [f["status"]]):
            continue
        if f.get("priority") and p.get("priority", "Normal") not in (f["priority"] if isinstance(f["priority"], list) else [f["priority"]]):
            continue
        if f.get("assignee") and f["assignee"].lower() not in (p.get("assignee") or "").lower():
            continue
        if f.get("trade") and f["trade"].lower() != (p.get("trade") or "").lower():
            continue
        if f.get("set") and p.get("set") != f["set"]:
            continue
        if f.get("due_before") and (not p.get("due") or p["due"] > str(f["due_before"])):
            continue
        if f.get("text") and str(f["text"]).lower() not in (p["title"] + " " + p.get("note", "")).lower():
            continue
        out.append(p)
    return out


def save_view(R: dict, name: str, f: dict) -> dict:
    name = str(name or "").strip()[:60]
    if not name:
        raise ReviewError("A saved view needs a name.")
    keep = {k: f[k] for k in ("status", "priority", "assignee", "trade", "set", "due_before", "text") if f.get(k)}
    views = R.setdefault("punch_views", {})
    if name not in views and len(views) >= 50:
        raise ReviewError("A project keeps at most 50 saved punch views.")
    views[name] = keep
    return {"name": name, "filter": keep}


def sheet_label(R: dict, p: dict) -> str:
    if p.get("set") in R["sets"]:
        return next((pg["label"] for pg in R["sets"][p["set"]]["pages"] if pg["n"] == p["page"]), "")
    return ""


def punch_rows(R: dict, items: list | None = None) -> list:
    names = {sid: s["name"] for sid, s in R["sets"].items()}
    head = ["Id", "Title", "Status", "Priority", "Assignee", "Trade", "Due", "Set", "Sheet", "Model element", "Photos", "Note", "Author", "Created"]
    rows = [head]
    for p in R["punch"] if items is None else items:
        m = p.get("model") or {}
        rows.append([p["id"], p["title"], p["status"], p.get("priority", "Normal"), p["assignee"], p.get("trade", ""), p["due"], names.get(p["set"], ""), sheet_label(R, p), m.get("guid", ""),
                     "; ".join(p.get("photos") or ([p["photo"]] if p.get("photo") else [])), p["note"], p["author"], p["when"]])
    return rows


def write_rows(path: str, rows: list, sheet: str) -> None:
    if path.lower().endswith(".csv"):
        with open(path, "w", newline="", encoding="utf-8") as fh:
            csv.writer(fh).writerows(rows)
    else:
        from app.doc import xlsxwrite

        xlsxwrite.write(path, [(sheet, rows)])


def punch_topics(R: dict, items: list | None = None) -> list:
    import uuid

    status = {"Open": "Open", "In progress": "In Progress", "Ready to check": "Resolved", "Closed": "Closed"}
    out = []
    for p in R["punch"] if items is None else items:
        where = []
        if p.get("set") in R["sets"]:
            where.append("Sheet %s of %s" % (sheet_label(R, p) or p["page"], R["sets"][p["set"]]["name"]) + (" at %.0f, %.0f mm" % tuple(p["at"][:2]) if p.get("at") else ""))
        photos = p.get("photos") or ([p["photo"]] if p.get("photo") else [])
        desc = "\n".join(x for x in [p["note"]] + where + ["Photo: %s" % os.path.basename(f) for f in photos] if x)
        vps = []
        m = p.get("model")
        if m:
            pt = m["point"]
            vps.append({"guid": str(uuid.uuid5(uuid.NAMESPACE_URL, "punch/" + p["id"] + "/vp")), "camera": {"kind": "perspective", "position": [pt[0] - 6000.0, pt[1] - 6000.0, pt[2] + 4000.0],
                        "direction": [0.6, 0.6, -0.4], "up": [0.0, 0.0, 1.0], "fov": 60.0},
                        "components": {"selection": [{"ifc": m["guid"], "system": "FormCAD"}] if m.get("guid") else [], "exceptions": [], "default_visibility": None, "hints": None, "coloring": [], "extra": []},
                        "selection": [m["guid"]] if m.get("guid") else [], "lines": [], "clipping": [], "bitmaps": [], "extra": []})
        out.append({"guid": str(uuid.uuid5(uuid.NAMESPACE_URL, "punch/" + p["id"] + "/" + p["when"])), "title": p["title"], "description": desc, "status": status[p["status"]], "type": "Issue",
                    "priority": p.get("priority", "Normal"), "author": p["author"], "created": p["when"], "assigned": p["assignee"], "due": p.get("due", ""), "stage": p.get("trade", ""),
                    "comments": [{"guid": str(uuid.uuid5(uuid.NAMESPACE_URL, "punch/%s/h%d" % (p["id"], i))), "author": h.get("who") or p["author"], "date": h["when"], "text": "Status: " + h["status"]}
                                 for i, h in enumerate(p.get("history") or [])], "viewpoints": vps, "labels": ["punch", p["id"]] + ([p["trade"]] if p.get("trade") else []), "model": (m or {}).get("model", "")})
    return out


def add_voice(R: dict, d, raw: dict, data: bytes, author: str) -> dict:
    if not data or len(data) > 20 * 1024 * 1024:
        raise ReviewError("A voice note is 1 byte to 20 MB of recorded audio.")
    mime = str(raw.get("mime") or "audio/webm")
    ext = {"audio/webm": ".webm", "audio/ogg": ".ogg", "audio/wav": ".wav", "audio/mp4": ".m4a"}.get(mime.split(";")[0])
    if not ext:
        raise ReviewError("A voice note is webm, ogg, wav or mp4 audio.")
    page_of(R, str(raw.get("set") or ""), int(raw.get("page") or 1))
    vid = new_id(R, "V")
    v = {"id": vid, "set": str(raw["set"]), "page": int(raw.get("page") or 1), "at": _pts([raw.get("at") or [0, 0]], 1)[0], "file": vid + ext, "kept": kept.put(d, data, ext), "mime": mime.split(";")[0],
         "seconds": float(raw.get("seconds") or 0.0), "author": author, "when": now()}
    R["voice"].append(v)
    return v


def prices_path() -> str:
    from app.core import config

    return os.path.join(str(config.data_dir()), "prices.json")


def prices() -> dict:
    try:
        with open(prices_path(), encoding="utf-8") as fh:
            raw = json.load(fh)
        return raw if isinstance(raw, dict) else {}
    except (OSError, ValueError):
        return {}


def remember_price(name: str, unit_cost: float, labour: float, waste: float) -> None:
    p = prices()
    p[str(name)[:120]] = {"unit_cost": unit_cost, "labour": labour, "waste": waste, "when": now()}
    tmp = prices_path() + ".part"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(dict(list(p.items())[-2000:]), fh, indent=1)
    os.replace(tmp, prices_path())


from app.review import marks as M, stampwords  # noqa: E402
