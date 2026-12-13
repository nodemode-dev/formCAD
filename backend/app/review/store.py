import copy
import csv
import json
import math
import os
from datetime import datetime
from zoneinfo import ZoneInfo

from app.review import pages as P

SCHEMA = 1
HEADER = "REVIEW"
EASTERN = ZoneInfo("America/New_York")
MARKS = ("cloud", "line", "arrow", "rect", "text", "stamp", "callout", "highlight")
STAMPS = ("Approved", "Approved as noted", "Revise and resubmit", "Rejected", "For information", "Reviewed")
PUNCH_STATUS = ("Open", "In progress", "Ready to check", "Closed")
TAKE = ("length", "area", "count")
MAX_SETS = 40
MAX_MARKS = 5000
MAX_PUNCH = 2000
MAX_ITEMS = 5000
MAX_POINTS = 2000


class ReviewError(ValueError):
    pass


def now() -> str:
    return datetime.now(EASTERN).isoformat(timespec="seconds")


def blank() -> dict:
    return {"schema": SCHEMA, "next": 1, "sets": {}, "order": [], "marks": [], "punch": [], "voice": [], "items": [], "assemblies": {}, "currency": "USD"}


def header(d) -> dict:
    raw = d.header.get(HEADER)
    base = blank()
    if isinstance(raw, dict):
        for k, v in copy.deepcopy(raw).items():
            base[k] = v
    if int(base.get("schema", 1)) > SCHEMA:
        raise ReviewError("This review was written with schema %s by a newer FormCAD; this version reads schema %d." % (base["schema"], SCHEMA))
    return base


def save(d, R: dict) -> None:
    d.set_header(HEADER, copy.deepcopy(R))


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


def add_set(R: dict, path: str, name: str = "") -> dict:
    if len(R["sets"]) >= MAX_SETS:
        raise ReviewError("A project holds at most %d sets." % MAX_SETS)
    info = P.describe(path)
    sid = new_id(R, "R")
    rec = {"id": sid, "name": (name or os.path.splitext(os.path.basename(path))[0])[:120], "path": path, "kind": info["kind"], "pages": info["pages"], "added": now()}
    for pg in rec["pages"]:
        if info["kind"] != "pdf":
            pg["scale"] = 1.0 / pg.get("unit", 1.0)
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
        if p["label"].lower() == want or str(p["n"]) == want:
            return p
    for p in s["pages"]:
        if want and want in p["label"].lower():
            return p
    raise KeyError("No sheet %s in %s." % (label, s["name"]))


def calibrate(R: dict, sid: str, n: int, raw: dict) -> dict:
    pg = page_of(R, sid, n)
    if raw.get("scale") is not None:
        s = float(raw["scale"])
        if not 0.001 <= s <= 1e6:
            raise ReviewError("A scale is a number such as 100 for 1:100.")
        pg["scale"] = s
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


def add_mark(R: dict, raw: dict, author: str) -> dict:
    if len(R["marks"]) >= MAX_MARKS:
        raise ReviewError("A project holds at most %d markups." % MAX_MARKS)
    kind = str(raw.get("kind") or "")
    if kind not in MARKS:
        raise ReviewError("A markup is one of %s." % ", ".join(MARKS))
    page_of(R, str(raw.get("set") or ""), int(raw.get("page") or 1))
    m = {"id": new_id(R, "K"), "kind": kind, "set": str(raw["set"]), "page": int(raw.get("page") or 1), "pts": _pts(raw.get("pts"), 1), "text": str(raw.get("text") or "")[:2000],
         "colour": str(raw.get("colour") or "red")[:20], "author": author, "when": now()}
    if kind == "stamp":
        if m["text"] not in STAMPS:
            raise ReviewError("A stamp says one of: %s." % "; ".join(STAMPS))
    if kind == "callout":
        link = raw.get("link") or {}
        page_of(R, str(link.get("set") or m["set"]), int(link.get("page") or 1))
        m["link"] = {"set": str(link.get("set") or m["set"]), "page": int(link.get("page") or 1)}
    R["marks"].append(m)
    return m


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
    photo = str(raw.get("photo") or "")
    if photo and (not os.path.isfile(photo) or not photo.lower().endswith((".jpg", ".jpeg", ".png"))):
        raise ReviewError("A photo is a .jpg or .png file that exists.")
    p = {"id": new_id(R, "P"), "title": title[:200], "status": status, "assignee": str(raw.get("assignee") or "")[:120], "due": str(raw.get("due") or "")[:20], "set": sid, "page": int(raw.get("page") or 1),
         "at": _pts([raw["at"]], 1)[0] if raw.get("at") else None, "photo": photo, "note": str(raw.get("note") or "")[:4000], "author": author, "when": now()}
    R["punch"].append(p)
    return p


def edit_punch(R: dict, pid: str, raw: dict) -> dict:
    p = next((x for x in R["punch"] if x["id"] == pid), None)
    if p is None:
        raise KeyError("No punch item %s." % pid)
    if raw.get("status") is not None:
        if raw["status"] not in PUNCH_STATUS:
            raise ReviewError("A punch item's status is %s." % ", ".join(PUNCH_STATUS))
        p["status"] = raw["status"]
    for k, n in (("assignee", 120), ("title", 200), ("note", 4000), ("due", 20)):
        if raw.get(k) is not None:
            p[k] = str(raw[k])[:n]
    p["changed"] = now()
    return p


def punch_rows(R: dict) -> list:
    names = {sid: s["name"] for sid, s in R["sets"].items()}
    head = ["Id", "Title", "Status", "Assignee", "Due", "Set", "Sheet", "Photo", "Note", "Author", "Created"]
    rows = [head]
    for p in R["punch"]:
        label = ""
        if p["set"] in R["sets"]:
            label = next((pg["label"] for pg in R["sets"][p["set"]]["pages"] if pg["n"] == p["page"]), "")
        rows.append([p["id"], p["title"], p["status"], p["assignee"], p["due"], names.get(p["set"], ""), label, p["photo"], p["note"], p["author"], p["when"]])
    return rows


def write_rows(path: str, rows: list, sheet: str) -> None:
    if path.lower().endswith(".csv"):
        with open(path, "w", newline="", encoding="utf-8") as fh:
            csv.writer(fh).writerows(rows)
    else:
        from app.doc import xlsxwrite

        xlsxwrite.write(path, [(sheet, rows)])


def punch_topics(R: dict) -> list:
    status = {"Open": "Open", "In progress": "In Progress", "Ready to check": "Resolved", "Closed": "Closed"}
    out = []
    for p in R["punch"]:
        out.append({"guid": "", "title": p["title"], "description": "%s%s" % (p["note"], ("\nPhoto: %s" % p["photo"]) if p["photo"] else ""), "status": status[p["status"]], "type": "Issue",
                    "author": p["author"], "created": p["when"], "assigned": p["assignee"], "comments": [], "viewpoints": [], "labels": ["punch", p["id"]]})
    return out


def voice_dir(doc_id: str) -> str:
    from app.core import config

    d = os.path.join(str(config.data_dir()), "voice", doc_id[:40])
    os.makedirs(d, exist_ok=True)
    return d


def add_voice(R: dict, doc_id: str, raw: dict, data: bytes, author: str) -> dict:
    if not data or len(data) > 20 * 1024 * 1024:
        raise ReviewError("A voice note is 1 byte to 20 MB of recorded audio.")
    mime = str(raw.get("mime") or "audio/webm")
    ext = {"audio/webm": ".webm", "audio/ogg": ".ogg", "audio/wav": ".wav", "audio/mp4": ".m4a"}.get(mime.split(";")[0])
    if not ext:
        raise ReviewError("A voice note is webm, ogg, wav or mp4 audio.")
    page_of(R, str(raw.get("set") or ""), int(raw.get("page") or 1))
    vid = new_id(R, "V")
    path = os.path.join(voice_dir(doc_id), vid + ext)
    with open(path, "wb") as fh:
        fh.write(data)
    v = {"id": vid, "set": str(raw["set"]), "page": int(raw.get("page") or 1), "at": _pts([raw.get("at") or [0, 0]], 1)[0], "file": os.path.basename(path), "mime": mime.split(";")[0],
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
