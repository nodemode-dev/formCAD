"""Requests, submittals, rounds and transmittals on paper and in tables."""

import datetime
import os
import zipfile

from app.output.pdfwrite import num
from app.review import rfi as Q
from app.review import store as S
from app.review import submittal as SUB
from app.review.report import M, W, Report

TITLES = {"rfi": "Requests for information", "submittal": "Submittals", "round": "Review rounds", "transmittal": "Transmittals"}
DOES = {"send": "to send", "answer": "to answer", "close": "to close", "review": "to review", "resubmit": "to hand in again"}
PICTURES = (".png", ".jpg", ".jpeg")


def day(v) -> str:
    return str(v or "")[:10]


def effect(v: dict | None, key: str, unit: str) -> str:
    if not v or v["effect"] == "None":
        return ""
    return v["effect"] if v.get(key) is None else ("%g %s" % (v[key], unit)).strip()


def next_up(x: dict) -> str:
    t = Q.turn(x)
    return "%s %s" % (", ".join(t["who"]), DOES[t["what"]]) if t else ""


def where(x: dict) -> str:
    return ", ".join(dict.fromkeys(str(k.get("label") or k.get("name")) for k in x["links"] if k["kind"] in ("sheet", "mark", "set")))


def says(x: dict) -> str:
    return x["status"] + (" · " + x["verdict"] if x.get("verdict") else "")


def tables(R: dict, rows: list) -> list:
    """The sheets of a workbook: one register per kind, what is open now, and the whole log."""
    cur = str(R.get("currency") or "")
    of = {k: [x for x in rows if x["kind"] == k] for k in Q.KINDS}
    out = []
    if of["rfi"]:
        out.append(("RFIs", [["Number", "Title", "Status", "Priority", "Discipline", "Spec section", "From", "To", "Copy to", "Sent", "Due", "Answered", "Closed", "Late", "Next", "Question", "Suggested answer", "Official answer", "Answered by", "Cost effect", "Cost" + (" (%s)" % cur if cur else ""), "Time effect", "Days", "Sheets", "Files"]] + [_rfi_row(R, x) for x in of["rfi"]]))
    if of["submittal"]:
        out.append(("Submittals", [["Number", "Revision", "Title", "Type", "Spec section", "Supplier", "Status", "Result", "From", "Sent", "Due", "Needed on site", "Closed", "Next", "Reviewer", "Part", "Stamp", "Reviewed", "Note", "Files"]]
                    + [[x["number"], rev, x["title"], x["type"], x["spec"], x["supplier"], x["status"], verdict, x["from"], day(sent), x["due"], x["needed"], day(x.get("closed")), next_up(x), s["who"], s["part"], s["stamp"], day(s["when"]), s["note"], ", ".join(files)]
                       for x in of["submittal"] for rev, verdict, sent, steps, files in _revisions(x) for s in steps]))
    if of["round"]:
        out.append(("Review rounds", [["Number", "Round", "Title", "Status", "Sent", "Due", "Closed", "Next", "Reviewer", "Part", "Done", "Stamp", "Note", "Open markups of the reviewer", "Open markups in all", "Sheets"]]
                    + [[x["number"], x["no"], x["title"], x["status"], day(x.get("sent")), x["due"], day(x.get("closed")), next_up(x), s["who"], s["part"], day(s["when"]), s["stamp"], s["note"], c["people"].get(s["who"], 0), c["left"], where(x)]
                       for x in of["round"] for c in [SUB.counts(R, x)] for s in SUB.ordered(x)]))
    if of["transmittal"]:
        out.append(("Transmittals", [["Number", "Title", "Status", "To", "Copy to", "Purpose", "Sent", "Items"]] + [[x["number"], x["title"], x["status"], x["to"], ", ".join(x["cc"]), x["purpose"], day(x.get("sent")), "; ".join(i[1] for i in items(R, x))] for x in of["transmittal"]]))
    left = [x for x in rows if Q.turn(x)]
    left.sort(key=lambda x: (not x["due"], x["due"], x["number"]))
    out.append(("Open now", [["Number", "Title", "Status", "Due", "Late", "Who is next"]] + [[x["number"], x["title"], says(x), x["due"], "Yes" if Q.view(R, x)["late"] else "", next_up(x)] for x in left]))
    out.append(("Log", [["When", "Number", "Who", "What", "Text"]] + sorted([[g["when"][:19].replace("T", " "), x["number"], g["who"], g["what"], g["text"]] for x in rows for g in x["log"]], key=lambda r: r[0])))
    return out


def _rfi_row(R: dict, x: dict) -> list:
    a = next((a for a in reversed(x["answers"]) if a["official"]), {})
    cost, time = x["cost"], x["time"]
    return [x["number"], x["title"], x["status"], x["priority"], x.get("discipline", ""), x.get("spec", ""), x["from"], x["to"], ", ".join(x["cc"]), day(x.get("sent")), x["due"], day(x.get("answered")), day(x.get("closed")), "Yes" if Q.view(R, x)["late"] else "", next_up(x), x["question"], x["suggestion"],
            a.get("text", ""), a.get("who", ""), cost["effect"], cost["amount"], time["effect"], time["days"], where(x), ", ".join(f["name"] for f in x["files"])]


def _revisions(x: dict) -> list:
    old = [(r["rev"], r["verdict"], r["sent"], r["steps"], r["files"]) for r in sorted(x["revisions"], key=lambda r: r["rev"])]
    return old + [(x["rev"], x.get("verdict", ""), x.get("sent", ""), SUB.ordered(x), [f["name"] for f in x["files"]])]


def items(R: dict, x: dict) -> list:
    """What a transmittal hands over: kind, name and state."""
    out = []
    for k in x["links"]:
        if k["kind"] == "set":
            sid = Q.set_of(R, k)
            n = len(R["sets"][sid]["pages"]) if sid else 0
            out.append(["Drawing set", k["name"], "%d sheets" % n if n else ""])
        elif k["kind"] == "sheet":
            out.append(["Sheet", "%s, %s" % (k["label"], k["name"]), ""])
        elif k["kind"] == "paper":
            y = next((y for y in Q.papers(R) if y["uid"] == k["paper"]), None)
            out.append([Q.WORDS[y["kind"]].capitalize() if y else "Paper", "%s %s" % (y["number"], y["title"]) if y else k["text"], says(y) if y else ""])
        else:
            out.append([k["kind"].capitalize(), k.get("text", ""), ""])
    return out + [["File", f["name"], "%d kB" % (-(-f["size"] // 1024))] for f in x["files"]]


def pdf(R: dict, rows: list, path: str, title: str, pictures) -> dict:
    """A register when there are several papers, and each paper with its words, stamps, pictures and history."""
    s = Q.setup(R)
    job = " ".join(t for t in (s["number"], s["project"]) if t)
    one = rows[0] if len(rows) == 1 else None
    head = title or ("%s %s" % (one["number"], one["title"]) if one else TITLES[rows[0]["kind"]] if rows and len({x["kind"] for x in rows}) == 1 else "Requests and reviews")
    rep = Report(" · ".join(t for t in (job, head) if t))
    shown = 0
    if one is None:
        rep.para(head, 16, bold=True)
        left = [x for x in rows if Q.turn(x)]
        rep.text("%d in all, %d open, %d late" % (len(rows), len(left), sum(Q.view(R, x)["late"] for x in rows)), 10, grey=True)
        rep.text("Printed " + datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), 9, grey=True)
        rep.rule()
        widths = [54, 160, 90, 62, 100, 45]
        rep.row(["Number", "Title", "Status", "Due", "Next", "Sheet"], widths, bold=True)
        for x in rows:
            rep.row([x["number"], x["title"], says(x), x["due"] + (" late" if Q.view(R, x)["late"] else ""), next_up(x), where(x)], widths)
    for x in rows:
        if one is None:
            rep.page()
        shown += _paper(rep, R, x, pictures)
    return {"path": path, "items": len(rows), "pages": rep.save(path), "pictures": shown}


def _facts(rep, rows: list) -> None:
    for k, v in rows:
        if v:
            rep.row([k, v], [110, W - 2 * M - 110], 10)


def _part(rep, label: str, text: str) -> None:
    if text:
        rep.rule()
        rep.need(40)
        rep.text(label, 10, bold=True)
        rep.para(text)


def _paper(rep, R: dict, x: dict, pictures) -> int:
    s = Q.setup(R)
    kind = x["kind"]
    rep.text({"rfi": "Request for information", "submittal": "Submittal", "round": "Review round", "transmittal": "Transmittal"}[kind], 10, grey=True)
    rep.para("%s%s  %s" % (x["number"], " revision %d" % x["rev"] if kind == "submittal" else "", x["title"]), 15, bold=True)
    _facts(rep, [("Project", " ".join(t for t in (s["number"], s["project"]) if t)), ("Status", says(x)), ("Next", next_up(x)), ("From", x["from"]), ("To", x["to"]), ("Copy to", ", ".join(x["cc"])), ("Sent", day(x.get("sent"))), ("Due", x["due"] + (" (late)" if Q.view(R, x)["late"] else "")),
                 ("Needed on site", x.get("needed")), ("Closed", day(x.get("closed"))), ("Priority", x["priority"]), ("Purpose", x.get("purpose")), ("Type", x.get("type")), ("Supplier", x.get("supplier")), ("Discipline", x.get("discipline")), ("Spec section", x.get("spec")), ("Location", x.get("location")),
                 ("Effect on cost", effect(x.get("cost"), "amount", str(R.get("currency") or ""))), ("Effect on time", effect(x.get("time"), "days", "days")),
                 ("Sheets", ", ".join(dict.fromkeys("%s (%s)" % (k.get("label") or "all sheets", k["name"]) for k in x["links"] if k["kind"] in ("sheet", "mark", "set")))) if kind != "transmittal" else ("", ""), ("Linked", ", ".join(k.get("text", "") for k in x["links"] if k["kind"] in ("paper", "punch", "topic", "element"))) if kind != "transmittal" else ("", "")])
    _part(rep, "Question", x.get("question", ""))
    _part(rep, "Suggested answer", x.get("suggestion", ""))
    _part(rep, "Message", x.get("message", ""))
    for a in x.get("answers") or []:
        _part(rep, "%s · %s · %s" % ("Answer" if a["official"] else "Remark", a["who"], a["when"][:16].replace("T", " ")), a["text"])
    if kind == "transmittal":
        rep.rule()
        rep.row(["Item", "Name", "State"], [90, 310, 110], 9.5, bold=True)
        for r in items(R, x):
            rep.row(r, [90, 310, 110], 9.5)
        rep.y -= 24
        rep.need(30)
        rep.text("Received by: ______________________________     Date: ____________________", 10)
    for r in sorted(x.get("revisions") or [], key=lambda r: r["rev"]):
        _reviewers(rep, "Revision %d: %s" % (r["rev"], r["verdict"]), r["steps"])
    if x.get("steps"):
        _reviewers(rep, "Revision %d" % x["rev"] if kind == "submittal" else "Reviewers", SUB.ordered(x))
    if kind == "round":
        c = SUB.counts(R, x)
        rep.rule()
        rep.text("%d of %d markups are open" % (c["left"], c["marks"]), 10, bold=True)
        pages = Q.scope(R, x)
        carried = set(x.get("carried") or ())
        for m in (m for m in SUB.scope_marks(R, x) if (m["set"], m["page"]) in pages and m.get("status", "Open") == "Open"):
            rep.row([S.sheet_label(R, m), " · ".join(t for t in (m.get("subject"), m.get("text", "")[:300]) if t) or m["kind"], m.get("author", ""), "from the round before" if m.get("nm") in carried else ""], [60, 280, 90, 80])
    shown = 0
    for name, pic, box in pictures(x):
        rep.need(180)
        rep.rule()
        rep.text(name, 9, grey=True)
        top = rep.y
        if rep.image(pic, W - 2 * M, 300):
            shown += 1
            if box and rep.y < top:
                _frame(rep, pic, box)
        else:
            rep.text("Not shown: %s" % rep.why, 9, grey=True)
    rest = [f["name"] for f in x["files"] if not f["name"].lower().endswith(PICTURES)]
    if rest and kind != "transmittal":
        _part(rep, "Files", "\n".join(rest))
    rep.rule()
    rep.text("History", 10, bold=True)
    for g in x["log"]:
        rep.row([g["when"][:16].replace("T", " "), g["who"], g["what"], g["text"]], [90, 100, 90, 230], 8.5)
    return shown


def _reviewers(rep, label: str, steps: list) -> None:
    rep.rule()
    rep.need(40)
    rep.text(label, 10, bold=True)
    widths = [120, 80, 110, 60, 140]
    rep.row(["Reviewer", "Part", "Stamp", "Date", "Note"], widths, bold=True)
    for s in steps:
        rep.row([s["who"], s["part"], s["stamp"] or ("Done" if s["when"] else "Waiting"), day(s["when"]), s["note"]], widths)


def _frame(rep, pic: str, box: tuple) -> None:
    """A frame round the marked place, over the cut-out of the sheet that was put down last. The box is in parts of the picture."""
    from app.review import pictures

    n = pictures.load(pic)
    w, h = pictures.size(n)
    k = min((W - 2 * M) / w, 300 / h)
    dw, dh, low = w * k, h * k, rep.y + 4
    rep.ops.append("q 0.85 0.1 0.1 RG 1.5 w %s %s %s %s re S Q" % (num(M + box[0] * dw), num(low + (1 - box[3]) * dh), num((box[2] - box[0]) * dw), num((box[3] - box[1]) * dh)))


def bundle(R: dict, x: dict, path: str, cover: str, files: list) -> dict:
    """A transmittal as one archive: the cover sheet, the drawing sets and the attached files."""
    tmp = "%s.%s.part" % (path, os.urandom(4).hex())
    taken: set = set()
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            for name, src in [("%s.pdf" % x["number"], cover), *files]:
                stem, ext = os.path.splitext(os.path.basename(name.replace("\\", "/")) or "file")
                n, k = stem + ext, 2
                while n.casefold() in taken:
                    n, k = "%s (%d)%s" % (stem, k, ext), k + 1
                taken.add(n.casefold())
                if isinstance(src, bytes):
                    z.writestr(n, src)
                else:
                    z.write(src, n)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return {"path": path, "items": len(taken)}
