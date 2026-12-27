"""Submittals with stamps, review rounds with reviewers, and transmittals."""

from app.review import rfi as Q
from app.review import store as S

ReviewError = S.ReviewError
STAMPS = ("Approved", "Approved as noted", "Revise and resubmit", "Rejected")
PASSED = STAMPS[:2]
TYPES = ("Shop drawing", "Product data", "Sample", "Certificate", "Calculation", "Test report", "Manual", "Other")
PURPOSES = ("For approval", "For information", "For construction", "For review", "For tender", "As requested", "Record")
LAYS = {"submittal": "Returned", "round": "Reviewed"}


def _steps(x: dict, raw: list) -> None:
    rows = [{"who": r} if isinstance(r, str) else dict(r) for r in raw or []]
    if len(rows) > 50:
        raise ReviewError("At most 50 people review.")
    seen = set()
    for r in rows:
        who = Q.words(r, "who", 120)
        if not who:
            raise ReviewError("Each reviewer needs a name.")
        if who.casefold() in seen:
            raise ReviewError("%s is named twice." % who)
        seen.add(who.casefold())
    for i, r in enumerate(rows):
        Q.item(x, "steps", {"who": Q.words(r, "who", 120), "part": Q.words(r, "part", 60), "order": i, "stamp": "", "note": "", "when": ""})


def ordered(x: dict) -> list:
    return sorted(x.get("steps") or [], key=lambda s: (s.get("order", 0), s["id"]))


def add_submittal(R: dict, d, raw: dict, who: str) -> dict:
    x = Q.blank(R, "submittal", raw, who)
    x.update(spec="", type=TYPES[0], supplier="", needed="", rev=0, steps=[], revisions=[], in_turn=raw.get("in_turn") is not False)
    _steps(x, raw.get("steps") or ([{"who": raw["to"]}] if raw.get("to") else []))
    Q.begin(R, d, x, raw, who)
    if raw.get("send"):
        send(R, x, who)
    return x


def add_round(R: dict, d, raw: dict, who: str) -> dict:
    x = Q.blank(R, "round", raw, who)
    x.update(steps=[], follows="", no=1, in_turn=bool(raw.get("in_turn")), carried=[])
    _steps(x, raw.get("steps"))
    Q.begin(R, d, x, raw, who)
    if raw.get("send"):
        send(R, x, who)
    return x


def add_transmittal(R: dict, d, raw: dict, who: str) -> dict:
    x = Q.blank(R, "transmittal", raw, who)
    x.update(purpose=PURPOSES[0])
    Q.begin(R, d, x, raw, who)
    if raw.get("send"):
        send(R, x, who)
    return x


def set_steps(R: dict, x: dict, raw: list, who: str) -> None:
    """A new list of reviewers. Whoever has given an answer stays on it."""
    if x["kind"] not in LAYS:
        raise ReviewError("%s has no reviewers." % x["number"])
    if x["status"] in ("Closed", "Void", "Returned"):
        raise ReviewError("%s is %s." % (x["number"], x["status"].lower()))
    rows = [{"who": r} if isinstance(r, str) else dict(r) for r in raw or []]
    names = [Q.words(r, "who", 120).casefold() for r in rows]
    if len(set(names)) != len(names) or "" in names:
        raise ReviewError("Each reviewer has a name of their own.")
    for s in ordered(x):
        if s["who"].casefold() not in names:
            if s["when"]:
                raise ReviewError("%s has reviewed %s already." % (s["who"], x["number"]))
            Q.drop(x, "steps", s["id"])
    have = {s["who"].casefold(): s for s in x["steps"]}
    for i, r in enumerate(rows):
        s = have.get(names[i])
        if s is None:
            Q.item(x, "steps", {"who": Q.words(r, "who", 120), "part": Q.words(r, "part", 60), "order": i, "stamp": "", "note": "", "when": ""})
        elif s["order"] != i or r.get("part") is not None and s["part"] != Q.words(r, "part", 60):
            Q.touch(s, order=i, part=Q.words(r, "part", 60) if r.get("part") is not None else s["part"])
    if x["status"] != "Draft":
        Q.told(x, who, "Reviewers changed", ", ".join(s["who"] for s in ordered(x)))
    settle(x)


def send(R: dict, x: dict, who: str) -> None:
    if x["status"] != "Draft":
        raise ReviewError("%s is sent already." % x["number"])
    kind = x["kind"]
    if kind == "transmittal":
        if not x["to"]:
            raise ReviewError("Say who gets %s." % x["number"])
        if not x["links"] and not x["files"]:
            raise ReviewError("Put sheets, papers or files on %s before you send it." % x["number"])
        Q.put(x, "sent", Q.now())
        Q.status(R, x, "Sent", who, "Sent", "To %s, %s" % (x["to"], x["purpose"].lower()))
        return
    if not x["steps"]:
        raise ReviewError("Name at least one reviewer for %s." % x["number"])
    if kind == "round" and not Q.scope(R, x):
        raise ReviewError("Choose the drawing set or the sheets that %s covers." % x["number"])
    if not x["due"]:
        Q.put(x, "due", Q.after(Q.setup(R)["days"]))
    Q.put(x, "sent", Q.now())
    Q.status(R, x, "In review", who, "Sent", "To %s, due %s" % (", ".join(s["who"] for s in ordered(x)), x["due"]))


def waiting(x: dict) -> list:
    rows = [s for s in ordered(x) if not s["when"]]
    return rows[:1] if x.get("in_turn") else rows


def verdict(steps: list) -> str:
    given = [STAMPS.index(s["stamp"]) for s in steps if s["stamp"] in STAMPS]
    return STAMPS[max(given)] if given else ""


def settle(x: dict) -> None:
    """The status that follows from what the reviewers said, also after two copies were laid over each other."""
    if x["status"] == "In review" and x["steps"] and all(s["when"] for s in x["steps"]):
        Q.put(x, "verdict", verdict(x["steps"]))
        Q.put(x, "status", LAYS[x["kind"]])


def review(R: dict, d, x: dict, raw: dict, who: str) -> dict:
    """One reviewer gives the stamp (submittal) or says that the review is done (round)."""
    if x["kind"] not in LAYS:
        raise ReviewError("%s is not reviewed." % x["number"])
    if x["status"] != "In review":
        raise ReviewError("%s is %s, so nobody has to review it now." % (x["number"], x["status"].lower()))
    name = Q.words(raw, "reviewer", 120) or who
    s = next((s for s in ordered(x) if Q.is_me(s["who"], name)), None)
    if s is None:
        raise ReviewError("%s is not a reviewer of %s. The reviewers are %s." % (name, x["number"], ", ".join(r["who"] for r in ordered(x))))
    if x.get("in_turn") and s not in waiting(x) and not s["when"]:
        raise ReviewError("It is the turn of %s." % waiting(x)[0]["who"])
    stamp = Q.words(raw, "stamp", 60)
    if stamp and stamp not in STAMPS or not stamp and x["kind"] == "submittal":
        raise ReviewError("A stamp is one of %s." % ", ".join(STAMPS))
    note = Q.words(raw, "note", 20000)
    if stamp in STAMPS[2:] and not note and not raw.get("files"):
        raise ReviewError("Say what has to change.")
    names = [Q.attach(d, x, f if isinstance(f, dict) else {"path": f}, name)["name"] for f in raw.get("files") or []]
    Q.touch(s, stamp=stamp, note=note, when=Q.now(), by=who, **({"files": names} if names else {}))
    Q.told(x, who, "Reviewed", " · ".join(t for t in ("for %s" % s["who"] if not Q.is_me(s["who"], who) else "", stamp, note[:200]) if t))
    if raw.get("on_sheets") and stamp:
        _stamp_sheets(R, x, stamp, s["who"])
    settle(x)
    return s


def _stamp_sheets(R: dict, x: dict, stamp: str, who: str) -> None:
    ink = {"Approved": "green", "Approved as noted": "green"}.get(stamp, "red")
    for sid, n in sorted(Q.scope(R, x))[:200]:
        pg = S.page_of(R, sid, n)
        w = min(80.0, pg["w"] * 0.3)
        down = 8.0 + 1.3 * w / 4.0 * sum(1 for m in R["marks"] if m["set"] == sid and m["page"] == n and m["kind"] == "stamp" and str(m.get("subject") or "").startswith(x["number"] + " "))
        m = S.add_mark(R, {"kind": "stamp", "set": sid, "page": n, "pts": [[pg["w"] - w - 8.0, down], [pg["w"] - 8.0, down + w / 4.0]], "text": stamp, "colour": ink, "subject": "%s R%d · %s · %s" % (x["number"], x["rev"], who, Q.today())}, who)
        Q.item(x, "links", {**Q.link(R, {"kind": "mark", "mark": m["id"]}), "stamp": True})


def resubmit(R: dict, d, x: dict, raw: dict, who: str) -> None:
    """The next revision goes to the same reviewers; the one before stays on record with its stamps."""
    if x["kind"] != "submittal" or x["status"] != "Returned" or x.get("verdict") in PASSED:
        raise ReviewError("Only a submittal that came back to be revised is handed in again.")
    Q.item(x, "revisions", {"rev": x["rev"], "sent": x.get("sent", ""), "verdict": x["verdict"], "steps": [dict(s) for s in ordered(x)], "files": [f["name"] for f in x["files"]], "sheets": [k.get("label") or k.get("name") for k in x["links"] if k["kind"] in ("sheet", "set")]})
    old = ordered(x)
    for s in old:
        Q.drop(x, "steps", s["id"])
    for i, s in enumerate(old):
        Q.item(x, "steps", {"who": s["who"], "part": s["part"], "order": i, "stamp": "", "note": "", "when": ""})
    if raw.get("files") or raw.get("links"):
        for f in list(x["files"]):
            Q.drop(x, "files", f["id"])
        for k in [k for k in x["links"] if k["kind"] in ("sheet", "set", "mark") and raw.get("links")]:
            Q.drop(x, "links", k["id"])
        for f in raw.get("files") or []:
            Q.attach(d, x, f if isinstance(f, dict) else {"path": f}, who)
        for k in raw.get("links") or []:
            Q.item(x, "links", Q.link(R, k))
    Q.put(x, "rev", x["rev"] + 1)
    Q.put(x, "verdict", "")
    Q.put(x, "due", Q.day(raw.get("due")) or Q.after(Q.setup(R)["days"]))
    Q.put(x, "sent", Q.now())
    Q.status(R, x, "In review", who, "Handed in again", ("Revision %d. %s" % (x["rev"], Q.words(raw, "text", 1000))).strip())


def scope_marks(R: dict, x: dict) -> list:
    pages = Q.scope(R, x)
    return [m for m in R["marks"] if (m["set"], m["page"]) in pages and m["kind"] not in ("link", "stamp")]


def counts(R: dict, x: dict) -> dict:
    """What is open in a round: its markups that nobody has settled, by person and by sheet."""
    rows = scope_marks(R, x)
    left = [m for m in rows if m.get("status", "Open") == "Open"]
    by, sheet = {}, {}
    for m in left:
        who = m.get("author") or "?"
        by[who] = by.get(who, 0) + 1
        sheet[(m["set"], m["page"])] = sheet.get((m["set"], m["page"]), 0) + 1
    return {"marks": len(rows), "left": len(left), "people": by, "sheets": [{"set": s, "page": n, "label": S.sheet_label(R, {"set": s, "page": n}), "left": c} for (s, n), c in sorted(sheet.items())]}


def close(R: dict, x: dict, raw: dict, who: str) -> None:
    text = Q.words(raw, "text", 2000)
    if x["kind"] == "submittal":
        if x["status"] != "Returned":
            raise ReviewError("%s is still %s." % (x["number"], x["status"].lower()))
        if x.get("verdict") not in PASSED and not raw.get("anyway"):
            raise ReviewError("%s came back with \"%s\". Hand it in again, or close it anyway." % (x["number"], x["verdict"]))
    else:
        missing = [s["who"] for s in ordered(x) if not s["when"]]
        left = counts(R, x)["left"]
        if (missing or left) and not raw.get("anyway"):
            raise ReviewError("%s is not finished: %s. Close it anyway, or start the next round." % (x["number"], " and ".join(t for t in ("%s have not reviewed" % ", ".join(missing) if missing else "", "%d markups are open" % left if left else "") if t)))
    Q.put(x, "closed", Q.now())
    Q.status(R, x, "Closed", who, "Closed", text)


def next_round(R: dict, d, x: dict, raw: dict, who: str) -> dict:
    """The next round over the same sheets with the same people. The markups that are open go along."""
    if x["kind"] != "round" or x["status"] == "Draft":
        raise ReviewError("The next round follows a review round that was sent.")
    if any(y.get("follows") == x["uid"] and y["status"] != "Void" for y in Q.papers(R)):
        raise ReviewError("%s has a next round already." % x["number"])
    left = [m for m in scope_marks(R, x) if m.get("status", "Open") == "Open"]
    links = [{"kind": k["kind"], "set": Q.set_of(R, k), "page": (Q.place(R, k) or {}).get("page")} for k in x["links"] if k["kind"] in ("sheet", "set") and Q.place(R, k)]
    title = Q.words(raw, "title", 200) or x["title"]
    y = add_round(R, d, {"title": title, "to": x["to"], "cc": x["cc"], "due": raw.get("due") or "", "in_turn": x["in_turn"], "links": raw.get("links") or links, "steps": raw.get("steps") or [{"who": s["who"], "part": s["part"]} for s in ordered(x)]}, who)
    for k, v in (("follows", x["uid"]), ("no", x["no"] + 1), ("carried", [Q.M.name_of(m) for m in left][:2000])):
        Q.put(y, k, v)
    if x["status"] != "Closed":
        close(R, x, {"anyway": True, "text": "%d open markups went to %s" % (len(left), y["number"])}, who)
    send(R, y, who)
    return y


def reopen(R: dict, x: dict, who: str, text: str) -> None:
    if x["kind"] == "transmittal" or x["status"] not in ("Closed", "Void"):
        raise ReviewError("%s cannot be opened again." % x["number"])
    if not text:
        raise ReviewError("Say why %s is opened again." % x["number"])
    Q.put(x, "closed", "")
    Q.status(R, x, "In review" if x.get("sent") else "Draft", who, "Opened again", text)
    settle(x)


def turn(x: dict) -> dict | None:
    st = x["status"]
    if st == "Draft":
        return {"who": [x["author"]], "what": "send"}
    if st == "In review":
        return {"who": [s["who"] for s in waiting(x)], "what": "review"}
    if st == "Returned":
        return {"who": [x["from"]], "what": "close" if x.get("verdict") in PASSED else "resubmit"}
    if st == "Reviewed":
        return {"who": [x["from"]], "what": "close"}
    return None
