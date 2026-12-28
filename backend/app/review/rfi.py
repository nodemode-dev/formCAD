"""Requests for information, and what every paper of the desk (requests, submittals, review rounds, transmittals) has in common.

A paper has a name of its own (uid) that stays the same in every copy of the project, and each field remembers when it was
last changed, so that several people can work on copies and lay them over each other."""

import datetime
import os
import re
import time
import uuid

from app.core import reach
from app.review import kept
from app.review import marks as M
from app.review import store as S

ReviewError = S.ReviewError
KEY = "requests"
FILES = "request_files"
SETUP = "request_setup"
KINDS = ("rfi", "submittal", "round", "transmittal")
WORDS = {"rfi": "request", "submittal": "submittal", "round": "review round", "transmittal": "transmittal"}
RFI_STATUS = ("Draft", "Open", "Answered", "Closed", "Void")
EFFECT = ("None", "Possible", "Yes")
MAX_PAPERS = 5000
MAX_ITEMS = 500
LISTS = ("answers", "links", "files", "steps", "revisions", "log")
LINKS = ("set", "sheet", "mark", "punch", "topic", "element", "paper")
DAY = re.compile(r"\d{4}-\d\d-\d\d\Z")
SHORT = {"title": 200, "discipline": 60, "spec": 60, "from": 120, "to": 120, "location": 200, "supplier": 120, "type": 60, "purpose": 60}
LONG = {"question": 20000, "suggestion": 20000, "message": 20000}
LOOK = {"rfi": "blue", "submittal": "green", "round": "purple", "transmittal": "blue"}


def ms() -> int:
    return int(time.time() * 1000)


def now() -> str:
    """The time on the clock of this computer, with its distance from universal time: a due day and the day of an answer are days of the same calendar."""
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def today() -> str:
    return datetime.date.today().isoformat()


def words(raw: dict, key: str, most: int) -> str:
    v = raw.get(key)
    if v is not None and not isinstance(v, (str, int, float)):
        raise ReviewError("%s is a text." % key)
    return str(v if v is not None else "").strip()[:most]


def day(v, what: str = "due") -> str:
    v = str(v or "").strip()[:10]
    if not v:
        return ""
    try:
        if not DAY.match(v):
            raise ValueError
        datetime.date.fromisoformat(v)
    except ValueError:
        raise ReviewError("%s is a date such as 2027-03-31." % what.capitalize())
    return v


def after(n: int, start: str = "") -> str:
    """The date n working days (Monday to Friday) later."""
    d = datetime.date.fromisoformat(start) if start else datetime.date.today()
    while n > 0:
        d += datetime.timedelta(days=1)
        n -= d.weekday() < 5
    return d.isoformat()


def number(v, what: str) -> float | None:
    if v is None or v == "":
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        f = float("nan")
    if not abs(f) <= 1e12:
        raise ReviewError("%s is a number." % what)
    return round(f, 2)


def setup(R: dict) -> dict:
    s = R.get(SETUP) if isinstance(R.get(SETUP), dict) else {}
    return {"project": "", "number": "", "days": 5, "rfi": "RFI-", "submittal": "SUB-", "round": "RR-", "transmittal": "TR-", "at": {}, **s}


def change_setup(R: dict, raw: dict) -> dict:
    s = setup(R)
    s["at"] = dict(s["at"])
    odd = [k for k in raw if k not in ("project", "number", "days", *KINDS)]
    if odd:
        raise ReviewError("%s is not a setting. The settings are project, number, days, %s." % (odd[0], ", ".join(KINDS)))
    for k, v in raw.items():
        if k == "days":
            n = number(v, "The days for an answer")
            if n is None or not 1 <= n <= 365 or n != int(n):
                raise ReviewError("The days for an answer are 1 to 365.")
            v = int(n)
        else:
            v = str(v or "").strip()[:120 if k in ("project", "number") else 12]
        s[k] = v
        s["at"][k] = max(ms(), int(s["at"].get(k) or 0) + 1)
    R[SETUP] = s
    return s


def papers(R: dict) -> list:
    return R.setdefault(KEY, [])


def find(R: dict, key: str) -> dict:
    want = str(key or "").strip()
    for x in papers(R):
        if want in (x["id"], x["uid"]):
            return x
    for x in papers(R):
        if want and want.casefold() == x["number"].casefold():
            return x
    raise KeyError("There is no request, submittal, round or transmittal %s." % (want or "without a number"))


def next_number(R: dict, kind: str) -> str:
    head = setup(R)[kind]
    top = 0
    for x in papers(R):
        m = re.search(r"(\d+)\Z", x["number"]) if x["kind"] == kind else None
        if m and x["number"][: m.start()] == head:
            top = max(top, int(m.group(1)))
    return "%s%03d" % (head, top + 1)


def put(x: dict, field: str, value) -> bool:
    if x.get(field) == value:
        return False
    x[field] = value
    x["at"][field] = max(ms(), int(x["at"].get(field) or 0) + 1)
    x["changed"] = now()
    return True


def item(x: dict, where: str, rec: dict) -> dict:
    rows = x.setdefault(where, [])
    if len(rows) >= (MAX_ITEMS if where != "log" else 5000):
        raise ReviewError("%s holds at most %d %s." % (x["number"], MAX_ITEMS, where))
    rec = {"id": uuid.uuid4().hex[:16], "at": ms(), **rec}
    rows.append(rec)
    x["changed"] = now()
    return rec


def touch(rec: dict, **more) -> None:
    rec.update(more)
    rec["at"] = max(ms(), int(rec.get("at") or 0) + 1)


def drop(x: dict, where: str, key: str) -> dict:
    rows = x.get(where) or []
    rec = next((r for r in rows if r["id"] == key), None)
    if rec is None:
        raise KeyError("%s has no such entry." % x["number"])
    x[where] = [r for r in rows if r is not rec]
    x.setdefault("gone", {})[key] = max(ms(), int(rec.get("at") or 0) + 1)
    x["changed"] = now()
    return rec


def told(x: dict, who: str, what: str, text: str = "") -> None:
    item(x, "log", {"who": who, "when": now(), "what": what, "text": text[:2000]})


def index(R: dict) -> None:
    """The names of the attached files in one place: the project keeps these when it is saved."""
    names = dict.fromkeys(f["kept"] for x in papers(R) for f in x.get("files") or [] if f.get("kept"))
    if names or R.get(FILES):
        R[FILES] = [{"kept": n} for n in names]


def link(R: dict, raw: dict) -> dict:
    """What a paper points at. Beside the place in this project it keeps the words by which another copy finds it."""
    kind = str(raw.get("kind") or "")
    if kind not in LINKS:
        raise ReviewError("A paper is linked to one of %s." % ", ".join(LINKS))
    out = {"kind": kind}
    if kind in ("sheet", "set"):
        st = S.get_set(R, str(raw.get("set") or ""))
        out.update(set=st["id"], file=S.file_name(st), name=st["name"])
        if kind == "sheet":
            pg = S.page_of(R, st["id"], int(raw.get("page") or 1))
            out.update(page=pg["n"], label=str(pg.get("number") or pg["label"]))
            if raw.get("box"):
                p, q = S._pts(raw["box"], 2)[:2]
                out["box"] = [min(p[0], q[0]), min(p[1], q[1]), max(p[0], q[0]), max(p[1], q[1])]
    elif kind == "mark":
        m = next((m for m in R["marks"] if str(raw.get("mark") or raw.get("id") or "") in (m["id"], M.name_of(m))), None)
        if m is None:
            raise KeyError("No markup %s." % (raw.get("mark") or raw.get("id")))
        st, pg = S.get_set(R, m["set"]), S.page_of(R, m["set"], m["page"])
        m.setdefault("nm", M.name_of(m))
        out.update(nm=m["nm"], set=st["id"], file=S.file_name(st), name=st["name"], page=pg["n"], label=str(pg.get("number") or pg["label"]), text=str(m.get("subject") or m.get("text") or "")[:120])
    elif kind == "punch":
        p = next((p for p in R["punch"] if p["id"] == raw.get("punch")), None)
        if p is None:
            raise KeyError("No punch item %s." % raw.get("punch"))
        out.update(punch=p["id"], text=p["title"])
    elif kind == "topic":
        out.update(topic=words(raw, "topic", 60), text=words(raw, "text", 200))
    elif kind == "element":
        out.update(model=words(raw, "model", 60), guid=words(raw, "guid", 60), text=words(raw, "text", 200))
        if not out["guid"]:
            raise ReviewError("An element is given by its guid.")
    else:
        y = find(R, str(raw.get("paper") or ""))
        out.update(paper=y["uid"], text="%s %s" % (y["number"], y["title"]))
    return out


def same_link(a: dict, b: dict) -> bool:
    return a["kind"] == b["kind"] and all(a.get(k) == b.get(k) for k in ("file", "page", "label", "nm", "punch", "topic", "guid", "paper", "box"))


def set_of(R: dict, k: dict) -> str:
    """The set of this project that a link means."""
    st = R["sets"].get(k.get("set") or "")
    if st is not None and (not k.get("file") or S.file_name(st).casefold() == k["file"].casefold() or st["name"] == k.get("name")):
        return st["id"]
    for sid in R["order"]:
        st = R["sets"].get(sid)
        if st and k.get("file") and S.file_name(st).casefold() == k["file"].casefold():
            return sid
    for sid in R["order"]:
        if sid in R["sets"] and k.get("name") and R["sets"][sid]["name"] == k["name"]:
            return sid
    return ""


def place(R: dict, k: dict) -> dict | None:
    """Where a link leads now: a set may be linked anew, and its sheets may be moved or have new numbers."""
    if k["kind"] == "mark":
        m = next((m for m in R["marks"] if m.get("nm") == k["nm"]), None)
        if m is not None:
            from app.review import notelook as L

            return {"set": m["set"], "page": m["page"], "mark": m["id"], "box": list(L.bounds(m["pts"]))}
    if k["kind"] == "punch":
        p = next((p for p in R["punch"] if p["id"] == k["punch"]), None)
        return {"set": p["set"], "page": p["page"], "punch": p["id"]} if p and p.get("set") else None
    if k["kind"] not in ("sheet", "mark", "set"):
        return None
    sid = set_of(R, k)
    if not sid:
        return None
    if k["kind"] == "set":
        return {"set": sid, "page": 1}
    pages = R["sets"][sid]["pages"]
    label = [p["n"] for p in pages if k.get("label") and k["label"] in (str(p.get("number") or ""), p["label"])]
    n = k["page"] if k["page"] in label or not label and any(p["n"] == k["page"] for p in pages) else label[0] if label else 0
    return {"set": sid, "page": n, **({"box": k["box"]} if k.get("box") else {})} if n else None


def scope(R: dict, x: dict) -> set:
    """The sheets that a paper covers, as (set, page)."""
    out = set()
    for k in x.get("links") or []:
        w = place(R, k)
        if w is None:
            continue
        if k["kind"] == "set":
            out |= {(w["set"], p["n"]) for p in R["sets"][w["set"]]["pages"]}
        else:
            out.add((w["set"], w["page"]))
    return out


def attach(d, x: dict, raw: dict, who: str) -> dict:
    if raw.get("path"):
        path = os.path.abspath(os.path.expanduser(str(raw["path"])))
        reach.need(path, ReviewError)
        if not os.path.isfile(path):
            raise ReviewError("The file %s was not found." % os.path.basename(path))
        if os.path.getsize(path) > kept.MOST:
            raise ReviewError("An attached file has at most %d MB. Name a larger one in the text." % (kept.MOST // 1048576))
        name = os.path.basename(path)
        with open(path, "rb") as fh:
            data = fh.read(kept.MOST + 1)
    elif raw.get("data"):
        import base64

        name = os.path.basename(str(raw.get("name") or "picture.png").replace("\\", "/"))
        try:
            data = base64.b64decode(str(raw["data"]), validate=True)
        except ValueError:
            raise ReviewError("The file did not arrive whole.")
    else:
        raise ReviewError("Give the path of the file to attach.")
    if not data or len(data) > kept.MOST:
        raise ReviewError("An attached file has 1 byte to %d MB." % (kept.MOST // 1048576))
    if kept._room(d) < len(data):
        raise ReviewError("The files attached to this project have reached %d MB." % (kept.TOTAL // 1048576))
    return item(x, "files", {"name": name[:200], "size": len(data), "kept": kept.put(d, data, os.path.splitext(name)[1]), "who": who, "when": now()})


def pin(R: dict, x: dict, raw: dict, who: str) -> None:
    """Marks the place on the sheet, so that the sheet and the PDF written from it show the number of the request."""
    box = raw.get("box") or []
    look = {"set": raw.get("set"), "page": raw.get("page") or 1, "subject": x["number"], "text": x["title"], "colour": LOOK[x["kind"]]}
    if len(box) == 2:
        p, q = S._pts(box, 2)[:2]
        m = S.add_mark(R, {**look, "kind": "cloud", "pts": [[min(p[0], q[0]), min(p[1], q[1])], [max(p[0], q[0]), max(p[1], q[1])]]}, who)
    else:
        m = S.add_mark(R, {**look, "kind": "note", "pts": [raw.get("at") or [20.0, 20.0]]}, who)
    item(x, "links", {**link(R, {"kind": "mark", "mark": m["id"]}), "own": True})


def on_sheet(R: dict, x: dict, who: str, status: str = "", reply: str = "") -> None:
    """The markups made for a paper follow it."""
    names = {k["nm"] for k in x.get("links") or [] if k["kind"] == "mark" and k.get("own")}
    for m in R["marks"] if names else []:
        if m.get("nm") in names:
            change = {"subject": x["number"], "text": x["title"]}
            if reply:
                change["reply"] = reply
            if status and m.get("status", "Open") != status:
                change["status"] = status
            if any(m.get(k) != v for k, v in change.items()):
                locked = m.pop("locked", None)
                S.edit_mark(R, m["id"], change, who)
                if locked:
                    m["locked"] = locked


def fields(x: dict, raw: dict) -> list:
    """Takes the fields that are given and names those that changed."""
    done = []
    for k, n in (*SHORT.items(), *LONG.items()):
        if raw.get(k) is not None and k in allowed(x["kind"]):
            v = words(raw, k, n)
            if k == "title" and not v:
                raise ReviewError("A %s needs a title." % WORDS[x["kind"]])
            if k in ("type", "purpose") and v:
                from app.review import submittal

                rows = submittal.TYPES if k == "type" else submittal.PURPOSES
                if v not in rows:
                    raise ReviewError("The %s is one of %s." % (k, ", ".join(rows)))
            if put(x, k, v):
                done.append(k)
    if raw.get("priority") is not None and put(x, "priority", S._priority(raw["priority"])):
        done.append("priority")
    if raw.get("cc") is not None:
        cc = raw["cc"] if isinstance(raw["cc"], list) else re.split(r"[,;]", str(raw["cc"]))
        if put(x, "cc", [str(c).strip()[:120] for c in cc if str(c).strip()][:50]):
            done.append("cc")
    for k in ("due", "needed"):
        if raw.get(k) is not None and k in allowed(x["kind"]) and put(x, k, day(raw[k], k)):
            done.append(k)
    if x["kind"] == "rfi":
        for k, n in (("cost", "amount"), ("time", "days")):
            if raw.get(k) is None:
                continue
            v = raw[k] if isinstance(raw[k], dict) else {"effect": raw[k]}
            new = {"effect": str(v.get("effect") or ("Yes" if v.get(n) not in (None, "") else "None")).capitalize(), n: number(v.get(n), "The %s" % ("cost" if k == "cost" else "days"))}
            if new["effect"] not in EFFECT:
                raise ReviewError("The effect on cost or time is one of %s." % ", ".join(EFFECT))
            if new["effect"] == "None":
                new[n] = None
            if put(x, k, new):
                done.append(k)
    return done


def allowed(kind: str) -> set:
    base = {"title", "priority", "discipline", "from", "to", "cc", "due", "location", "message"}
    return base | {"rfi": {"question", "suggestion", "spec", "cost", "time"}, "submittal": {"spec", "type", "supplier", "needed"}, "round": set(), "transmittal": {"purpose"}}[kind]


MAKES = {"kind", "number", "links", "files", "pin", "steps", "in_turn", "send", "who", "id"}


def known(kind: str, raw: dict, more=()) -> None:
    odd = [k for k in raw if k not in allowed(kind) and k not in MAKES and k not in more]
    if odd:
        raise ReviewError("A %s has no field %s. It has %s." % (WORDS[kind], ", ".join(odd), ", ".join(sorted(allowed(kind)))))


def blank(R: dict, kind: str, raw: dict, who: str) -> dict:
    if len(papers(R)) >= MAX_PAPERS:
        raise ReviewError("A project holds at most %d requests, submittals and rounds." % MAX_PAPERS)
    known(kind, raw)
    no = words(raw, "number", 40)
    if no and any(x["kind"] == kind and x["number"].casefold() == no.casefold() for x in papers(R)):
        raise ReviewError("The number %s is taken." % no)
    x = {"id": S.new_id(R, "Q"), "uid": uuid.uuid4().hex, "kind": kind, "number": no or next_number(R, kind), "title": "", "status": "Draft", "priority": "Normal", "from": who, "to": "", "cc": [], "due": "", "author": who,
         "created": now(), "changed": now(), "links": [], "files": [], "log": [], "at": {}, "gone": {}}
    start = ms()
    x["at"] = {k: start for k in ("number", "title", "status", "priority", "from", "to", "cc", "due")}
    return x


def begin(R: dict, d, x: dict, raw: dict, who: str) -> None:
    fields(x, raw)
    if not x["title"]:
        raise ReviewError("A %s needs a title." % WORDS[x["kind"]])
    for k in raw.get("links") or []:
        item(x, "links", link(R, k))
    for f in raw.get("files") or []:
        attach(d, x, f if isinstance(f, dict) else {"path": f}, who)
    if raw.get("pin"):
        pin(R, x, raw["pin"], who)
    told(x, who, "Made")
    papers(R).append(x)


def add(R: dict, d, raw: dict, who: str) -> dict:
    x = blank(R, "rfi", raw, who)
    x.update(question="", suggestion="", cost={"effect": "None", "amount": None}, time={"effect": "None", "days": None}, answers=[])
    begin(R, d, x, raw, who)
    if raw.get("send"):
        send(R, x, who)
    return x


def status(R: dict, x: dict, new: str, who: str, what: str, text: str = "") -> None:
    put(x, "status", new)
    told(x, who, what, text)


def send(R: dict, x: dict, who: str) -> None:
    if x["status"] != "Draft":
        raise ReviewError("%s is sent already." % x["number"])
    if not x["question"]:
        raise ReviewError("Write the question before you send %s." % x["number"])
    if not x["to"]:
        raise ReviewError("Say who answers %s." % x["number"])
    if not x["due"]:
        put(x, "due", after(setup(R)["days"]))
    put(x, "sent", now())
    status(R, x, "Open", who, "Sent", "To %s, due %s" % (x["to"], x["due"]))


def answer(R: dict, d, x: dict, raw: dict, who: str) -> dict:
    """An answer of the person in charge is the official one; anything else is a remark and leaves the request where it is."""
    text = words(raw, "text", 20000)
    if not text:
        raise ReviewError("Write the answer.")
    if x["status"] not in ("Open", "Answered"):
        raise ReviewError("%s is %s; only a request that was sent can be answered." % (x["number"], x["status"].lower()))
    official = raw.get("official") is not False
    names = [attach(d, x, f if isinstance(f, dict) else {"path": f}, who)["name"] for f in raw.get("files") or []]
    fields(x, {k: raw[k] for k in ("cost", "time") if raw.get(k) is not None})
    a = item(x, "answers", {"who": who, "when": now(), "text": text, "official": official, **({"files": names} if names else {})})
    if official:
        put(x, "answered", now())
        status(R, x, "Answered", who, "Answered", text[:200])
    else:
        told(x, who, "Remark", text[:200])
    on_sheet(R, x, who, reply=("%s: %s" % ("Answer" if official else "Remark", text))[:4000])
    return a


def close(R: dict, x: dict, who: str, text: str = "") -> None:
    if x["status"] != "Answered":
        raise ReviewError("%s has no answer yet. Set it to void if it is no longer needed." % x["number"])
    put(x, "closed", now())
    status(R, x, "Closed", who, "Closed", text)
    on_sheet(R, x, who, "Completed")


def reopen(R: dict, x: dict, who: str, text: str = "") -> None:
    if x["status"] not in ("Answered", "Closed", "Void"):
        raise ReviewError("%s is open." % x["number"])
    if not text:
        raise ReviewError("Say why %s is opened again." % x["number"])
    if x["due"] < today():
        put(x, "due", after(setup(R)["days"]))
    put(x, "closed", "")
    status(R, x, "Open" if x.get("sent") else "Draft", who, "Opened again", text)
    on_sheet(R, x, who, "Open", "Opened again: %s" % text)


def void(R: dict, x: dict, who: str, text: str = "") -> None:
    if x["status"] == "Void":
        raise ReviewError("%s is void already." % x["number"])
    put(x, "closed", now())
    status(R, x, "Void", who, "Set to void", text)
    on_sheet(R, x, who, "Cancelled")


def remove(R: dict, x: dict) -> None:
    if x["status"] != "Draft":
        raise ReviewError("%s was sent, so its number stays in the list. Set it to void instead." % x["number"])
    names = {k["nm"] for k in x["links"] if k["kind"] == "mark" and k.get("own")}
    R["marks"] = [m for m in R["marks"] if m.get("nm") not in names]
    R[KEY] = [y for y in papers(R) if y is not x]


def edit(R: dict, x: dict, raw: dict, who: str) -> list:
    known(x["kind"], raw)
    if x["status"] in ("Closed", "Void"):
        raise ReviewError("%s is %s. Open it again to change it." % (x["number"], x["status"].lower()))
    was = {k: x.get(k) for k in ("to", "due", "question")}
    done = fields(x, raw)
    no = words(raw, "number", 40)
    if no and no != x["number"]:
        if any(y is not x and y["kind"] == x["kind"] and y["number"].casefold() == no.casefold() for y in papers(R)):
            raise ReviewError("The number %s is taken." % no)
        put(x, "number", no)
        done.append("number")
    if done and x["status"] != "Draft":
        said = ["%s from %s to %s" % (k, was[k] or "nothing", x[k] or "nothing") if k in ("to", "due") else k for k in done]
        told(x, who, "Changed", ", ".join(said) + (". It read: %s" % was["question"][:1500] if "question" in done else ""))
    if "title" in done or "number" in done:
        on_sheet(R, x, who)
    return done


def turn(x: dict) -> dict | None:
    """Who has to do something next, and what."""
    if x["kind"] == "rfi":
        return {"Draft": {"who": [x["author"]], "what": "send"}, "Open": {"who": [x["to"]], "what": "answer"}, "Answered": {"who": [x["from"]], "what": "close"}}.get(x["status"])
    from app.review import submittal

    return submittal.turn(x)


def is_me(name: str, me: str) -> bool:
    return bool(me) and name.strip().casefold() == me.strip().casefold()


def view(R: dict, x: dict, me: str = "") -> dict:
    day_ = today()
    who = turn(x)
    out = {k: v for k, v in x.items() if k not in ("at", "gone")}
    out["links"] = [{**k, "place": place(R, k)} for k in x["links"]]
    out["turn"] = who
    out["mine"] = bool(who) and any(is_me(w, me) for w in who["who"])
    out["late"] = bool(who and x["due"] and x["due"] < day_ and x["status"] != "Draft")
    out["days_left"] = (datetime.date.fromisoformat(x["due"]) - datetime.date.fromisoformat(day_)).days if x["due"] else None
    if x["kind"] == "round":
        from app.review import submittal

        out["open"] = submittal.counts(R, x)
    return out


def chosen(R: dict, f: dict | None, me: str = "") -> list:
    f = f or {}
    odd = [k for k in f if k not in ("kind", "status", "who", "late", "open", "mine", "text", "set", "ids")]
    if odd:
        raise ReviewError("The list is filtered by kind, status, who, late, open, mine, text, set or ids, not by %s." % odd[0])
    out = []
    for x in papers(R):
        who = turn(x)
        if f.get("ids") and not {x["id"], x["uid"], x["number"]} & {str(i) for i in f["ids"]}:
            continue
        if f.get("kind") and x["kind"] != f["kind"] or f.get("status") and x["status"] not in (f["status"] if isinstance(f["status"], list) else [f["status"]]):
            continue
        if f.get("open") and who is None or f.get("mine") and not (who and any(is_me(w, me) for w in who["who"])):
            continue
        if f.get("who") and not any(str(f["who"]).casefold() in w.casefold() for w in [x["to"], x["from"], *(who["who"] if who else []), *(s["who"] for s in x.get("steps") or [])]):
            continue
        if f.get("late") and not view(R, x)["late"]:
            continue
        if f.get("set") and not any(s == f["set"] for s, _n in scope(R, x)):
            continue
        if f.get("text"):
            hay = " ".join([x["number"], x["title"], x.get("question", ""), x.get("message", ""), x.get("spec", ""), x.get("discipline", ""), x["to"], x["from"], *(a["text"] for a in x.get("answers") or [])]).casefold()
            if not all(w in hay for w in str(f["text"]).casefold().split()):
                continue
        out.append(x)
    return out


def people(R: dict) -> list:
    """Every name used so far, the most used first."""
    seen: dict = {}
    for x in papers(R):
        for w in [x["to"], x["from"], x["author"], *x["cc"], *(s["who"] for s in x.get("steps") or []), *(a["who"] for a in x.get("answers") or [])]:
            if w:
                seen[w] = seen.get(w, 0) + 1
    return sorted(seen, key=lambda w: (-seen[w], w.casefold()))[:200]


def summary(R: dict, me: str = "") -> dict:
    out = {"all": 0, "open": 0, "late": 0, "mine": 0, "cost": 0.0, "days": 0.0, "kinds": {k: 0 for k in KINDS}}
    for x in papers(R):
        who = turn(x)
        out["all"] += 1
        out["kinds"][x["kind"]] += 1
        out["open"] += who is not None
        out["late"] += bool(who and x["status"] != "Draft" and x["due"] and x["due"] < today())
        out["mine"] += bool(who and any(is_me(w, me) for w in who["who"]))
        if x["kind"] == "rfi" and x["status"] != "Void":
            out["cost"] += x["cost"]["amount"] or 0.0
            out["days"] += x["time"]["days"] or 0.0
    return out


def topics(R: dict, rows: list) -> list:
    """The requests as BCF topics, for programs that know no requests."""
    state = {"Draft": "Open", "Open": "Open", "Answered": "Resolved", "Closed": "Closed", "Void": "Closed"}
    out = []
    for x in rows:
        if x["kind"] != "rfi":
            continue
        where = ["%s of %s" % (k["label"], k["name"]) for k in x["links"] if k["kind"] in ("sheet", "mark")]
        picks = [k["guid"] for k in x["links"] if k["kind"] == "element"]
        text = "\n\n".join(t for t in (x["question"], x["suggestion"] and "Suggested: " + x["suggestion"], where and "Sheets: " + ", ".join(where)) if t)
        out.append({"guid": str(uuid.UUID(x["uid"])), "title": "%s %s" % (x["number"], x["title"]), "description": text, "status": state[x["status"]], "type": "Request", "priority": x["priority"], "author": x["from"], "created": x["created"],
                    "assigned": x["to"], "due": x["due"], "stage": "", "labels": ["RFI", x["number"]] + ([x["discipline"]] if x.get("discipline") else []), "model": "",
                    "comments": [{"guid": str(uuid.uuid5(uuid.NAMESPACE_URL, "rfi/" + a["id"])), "author": a["who"], "date": a["when"], "text": a["text"]} for a in x["answers"]],
                    "viewpoints": [{"guid": str(uuid.uuid5(uuid.NAMESPACE_URL, "rfi/" + x["uid"])), "camera": None, "components": {"selection": [{"ifc": g} for g in picks], "exceptions": [], "default_visibility": True, "hints": None, "coloring": [], "extra": []},
                                    "selection": picks, "lines": [], "clipping": [], "bitmaps": [], "extra": []}] if picks else []})
    return out


def letter(R: dict, x: dict) -> dict:
    """The words of a message to the person whose turn it is."""
    who = turn(x)
    s = setup(R)
    said = {"answer": "please answer %s", "send": "%s is not sent yet", "close": "%s is answered; please close it or ask back", "review": "please review %s", "resubmit": "%s came back; please hand it in again"}
    lines = [(said[who["what"]] % x["number"]).capitalize() + (" by %s." % x["due"] if x["due"] else ".") if who else "%s is %s." % (x["number"], x["status"].lower()), "", x["title"]]
    for label, v in (("Question", x.get("question")), ("Suggested answer", x.get("suggestion")), ("Message", x.get("message"))):
        if v:
            lines += ["", label + ":", v]
    if x.get("answers"):
        lines += ["", "Answer of %s:" % x["answers"][-1]["who"], x["answers"][-1]["text"]]
    sheets = ["%s (%s)" % (k.get("label") or k["name"], k["name"]) for k in x["links"] if k["kind"] in ("sheet", "mark", "set")]
    if sheets:
        lines += ["", "Sheets: " + ", ".join(dict.fromkeys(sheets))]
    if x["files"]:
        lines += ["Files: " + ", ".join(f["name"] for f in x["files"])]
    return {"to": ", ".join(who["who"]) if who else x["to"], "subject": " ".join(t for t in (s["number"], s["project"], x["number"], x["title"]) if t), "text": "\n".join(lines)}
