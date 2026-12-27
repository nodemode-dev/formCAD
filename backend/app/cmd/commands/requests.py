import os

from app.cmd.context import CommandError
from app.cmd.registry import command, executes

GROUP = "review"


def _who(ctx) -> str:
    from app.routers.bim import _author

    return _author(ctx.doc.id)


def _run(ctx, fn, change=True):
    from app.bim import store as bstore
    from app.core import reach
    from app.review import bcf, kept
    from app.review import pages as P
    from app.review import rfi as Q
    from app.review import store as S

    try:
        with reach.host(ctx.doc):
            if change and not bstore.is_bim(ctx.d):
                bstore.ensure(ctx.d)
            R = S.header(ctx.d)
            out = fn(R)
            if change:
                Q.index(R)
                kept.stow(R, ctx.d)
                S.save(ctx.d, R)
            return out
    except (S.ReviewError, P.PageError, bcf.BcfError, KeyError, ValueError) as err:
        raise CommandError(str(err.args[0]) if isinstance(err, KeyError) and err.args else str(err))


def _given(**v) -> dict:
    return {k: x for k, x in v.items() if x is not None}


def _make(ctx, kind, v):
    from app.review import rfi_desk as D

    return _run(ctx, lambda R: D.make(R, ctx.d, {**v, "kind": kind}, _who(ctx)))


@command("rfi", aliases=("requestinfo",), group=GROUP, label="New Request for Information", description="Write a request for information: a question with a number, the person who answers, a due date, and the sheets, markups and files it is about.", menu="BIM > Review > New Request")
def rfi(ctx):
    title = yield ctx.text("Title of the request")
    if title.kind != "text" or not title.value.strip():
        return
    question = yield ctx.text("Question")
    if question.kind != "text":
        return
    to = yield ctx.text("Who answers")
    v = {"title": title.value, "question": question.value}
    if to.kind == "text" and to.value.strip():
        v.update(to=to.value, send=True)
    x = _make(ctx, "rfi", v)
    ctx.say("%s is %s." % (x["number"], "sent, due %s" % x["due"] if x["status"] == "Open" else "a draft"))


@executes("rfi")
def rfi_exec(ctx, args):
    return _make(ctx, "rfi", _given(title=args.get("title"), question=args.get("question"), suggestion=args.get("suggestion"), to=args.get("to"), cc=args.get("cc"), due=args.get("due"), number=args.get("number"), priority=args.get("priority"), discipline=args.get("discipline"),
                                    spec=args.get("spec"), location=args.get("location"), cost=args.get("cost"), time=args.get("time"), links=args.get("links"), files=args.get("files"), pin=args.get("pin"), send=args.get("send", False)))


@command("submittal", group=GROUP, label="New Submittal", description="Hand in a submittal (shop drawing, product data, sample) to its reviewers, who stamp it: approved, approved as noted, revise and resubmit, rejected.", menu="BIM > Review > New Submittal")
def submittal(ctx):
    title = yield ctx.text("Title of the submittal")
    if title.kind != "text" or not title.value.strip():
        return
    who = yield ctx.text("Reviewers in their order, separated by commas")
    names = [n.strip() for n in who.value.split(",") if n.strip()] if who.kind == "text" else []
    x = _make(ctx, "submittal", {"title": title.value, "steps": names, "send": bool(names)})
    ctx.say("%s is %s." % (x["number"], "with %s, due %s" % (", ".join(x["turn"]["who"]), x["due"]) if names else "a draft"))


@executes("submittal")
def submittal_exec(ctx, args):
    return _make(ctx, "submittal", _given(title=args.get("title"), type=args.get("type"), spec=args.get("spec"), supplier=args.get("supplier"), steps=args.get("reviewers"), in_turn=args.get("in_turn"), due=args.get("due"), needed=args.get("needed"), number=args.get("number"),
                                          priority=args.get("priority"), message=args.get("message"), cc=args.get("cc"), links=args.get("links"), files=args.get("files"), send=args.get("send", False)))


@command("reviewround", group=GROUP, label="New Review Round", description="Ask several people to review drawing sets or sheets by a date, and see who is done and which markups are open.", menu="BIM > Review > New Review Round")
def reviewround(ctx):
    title = yield ctx.text("Title of the round")
    if title.kind != "text" or not title.value.strip():
        return
    who = yield ctx.text("Reviewers, separated by commas")
    names = [n.strip() for n in who.value.split(",") if n.strip()] if who.kind == "text" else []
    if not names:
        raise CommandError("A review round needs at least one reviewer.")
    x = reviewround_exec(ctx, {"title": title.value, "reviewers": names, "send": True})
    ctx.say("%s is with %s, due %s." % (x["number"], ", ".join(names), x["due"]))


@executes("reviewround")
def reviewround_exec(ctx, args):
    v = _given(title=args.get("title"), steps=args.get("reviewers"), in_turn=args.get("in_turn"), due=args.get("due"), number=args.get("number"), message=args.get("message"), cc=args.get("cc"), links=args.get("links"), send=args.get("send", False))
    if "links" not in v:
        v["links"] = _run(ctx, lambda R: [{"kind": "set", "set": s} for s in R["order"]], False)
    return _make(ctx, "round", v)


@command("transmittal", group=GROUP, label="New Transmittal", description="Hand over sheets, papers and files with a numbered cover sheet.", menu="BIM > Review > New Transmittal")
def transmittal(ctx):
    title = yield ctx.text("Title of the transmittal")
    to = yield ctx.text("Who gets it")
    if title.kind != "text" or to.kind != "text":
        return
    x = transmittal_exec(ctx, {"title": title.value, "to": to.value, "send": True})
    ctx.say("%s is recorded for %s." % (x["number"], x["to"]))


@executes("transmittal")
def transmittal_exec(ctx, args):
    v = _given(title=args.get("title"), to=args.get("to"), cc=args.get("cc"), purpose=args.get("purpose"), message=args.get("message"), number=args.get("number"), links=args.get("links"), files=args.get("files"), send=args.get("send", False))
    if "links" not in v and "files" not in v:
        v["links"] = _run(ctx, lambda R: [{"kind": "set", "set": s} for s in R["order"]], False)
    return _make(ctx, "transmittal", v)


@command("requeststep", aliases=("rfianswer",), group=GROUP, label="Next Step of a Request", description="Do the next step of a request, submittal or round: send, answer, remark, review, resubmit, next, close, reopen, void, comment, attach, link, pin.", menu="BIM > Review > Next Step")
def requeststep(ctx):
    no = yield ctx.text("Number of the paper, such as RFI-001")
    if no.kind != "text":
        return
    what = yield ctx.keyword("Step", ["Send", "Answer", "Remark", "Review", "Resubmit", "Next", "Close", "reOpen", "Void", "cOmment"], default="Answer")
    step = str(what.value).lower() if what.kind == "keyword" else "answer"
    v = {"id": no.value.strip(), "step": step}
    if step == "review":
        who = yield ctx.text("Reviewer")
        stamp = yield ctx.text("Stamp: Approved, Approved as noted, Revise and resubmit, Rejected")
        note = yield ctx.text("Note")
        v.update({k: p.value for k, p in (("reviewer", who), ("stamp", stamp), ("note", note)) if p.kind == "text"})
    elif step in ("answer", "remark", "reopen", "void", "comment"):
        text = yield ctx.text("Text")
        v["text"] = text.value if text.kind == "text" else ""
    x = requeststep_exec(ctx, v)
    ctx.say("%s is %s." % (x["number"], x["status"].lower()))


@executes("requeststep")
def requeststep_exec(ctx, args):
    from app.review import rfi_desk as D

    v = _given(text=args.get("text"), reviewer=args.get("reviewer"), stamp=args.get("stamp"), note=args.get("note"), on_sheets=args.get("on_sheets"), files=args.get("files"), path=args.get("path"), cost=args.get("cost"), time=args.get("time"), due=args.get("due"), anyway=args.get("anyway"),
               kind=args.get("kind"), set=args.get("set"), page=args.get("page"), box=args.get("box"), at=args.get("at"), mark=args.get("mark"), paper=args.get("paper"), punch=args.get("punch"), guid=args.get("guid"), model=args.get("model"), link=args.get("link"), file=args.get("file"), official=args.get("official"))
    return _run(ctx, lambda R: D.act(R, ctx.d, str(args.get("id") or ""), str(args.get("step") or "").lower(), v, _who(ctx)))


@command("requestedit", group=GROUP, label="Change a Request", description="Change the words, the person, the date or the reviewers of a request, submittal, round or transmittal.", menu="BIM > Review > Change a Request")
def requestedit(ctx):
    no = yield ctx.text("Number of the paper, such as RFI-001")
    what = yield ctx.keyword("Change", ["Title", "tO", "Due", "Question", "Priority"], default="Due")
    text = yield ctx.text("New value")
    if no.kind != "text" or text.kind != "text":
        return
    x = requestedit_exec(ctx, {"id": no.value.strip(), str(what.value).lower() if what.kind == "keyword" else "due": text.value})
    ctx.say("%s was changed." % x["number"])


@executes("requestedit")
def requestedit_exec(ctx, args):
    from app.review import rfi_desk as D

    v = _given(title=args.get("title"), question=args.get("question"), suggestion=args.get("suggestion"), to=args.get("to"), cc=args.get("cc"), due=args.get("due"), needed=args.get("needed"), number=args.get("number"), priority=args.get("priority"), discipline=args.get("discipline"), spec=args.get("spec"),
               location=args.get("location"), cost=args.get("cost"), time=args.get("time"), message=args.get("message"), type=args.get("type"), supplier=args.get("supplier"), purpose=args.get("purpose"), steps=args.get("reviewers"))
    return _run(ctx, lambda R: D.alter(R, ctx.d, str(args.get("id") or ""), v, _who(ctx)))


@command("requestlist", aliases=("rfilist",), group=GROUP, label="List Requests", description="List requests, submittals, rounds and transmittals: what is open, what is late and who is next.", menu="BIM > Review > List Requests", undoable=False)
def requestlist(ctx):
    k = yield ctx.keyword("Show", ["Open", "Late", "All"], default="Open")
    word = str(k.value).lower() if k.kind == "keyword" else "open"
    out = requestlist_exec(ctx, {} if word == "all" else {word: True})
    for x in out["items"]:
        ctx.say("%s  %s  %s%s%s" % (x["number"], x["title"], x["status"], ", due " + x["due"] if x["due"] else "", ", next: " + ", ".join(x["turn"]["who"]) if x["turn"] else ""))
    ctx.say("%d papers." % len(out["items"]))


@executes("requestlist")
def requestlist_exec(ctx, args):
    from app.review import rfi as Q

    f = _given(kind=args.get("kind"), status=args.get("status"), who=args.get("who"), late=args.get("late"), open=args.get("open"), mine=args.get("mine"), text=args.get("text"), set=args.get("set"), ids=args.get("ids"))
    return _run(ctx, lambda R: {"items": [Q.view(R, x, _who(ctx)) for x in Q.chosen(R, f, _who(ctx))], "summary": Q.summary(R, _who(ctx)), "people": Q.people(R)}, False)


@command("requestexport", aliases=("rfiexport",), group=GROUP, label="Export Requests", description="Write requests, submittals and rounds as a PDF, XLSX, CSV or BCF file, or one transmittal as a ZIP with everything it hands over.", menu="BIM > Review > Export Requests", undoable=False)
def requestexport(ctx):
    p = yield ctx.text("File to write, ending in .pdf, .xlsx, .csv, .bcf or .zip")
    if p.kind != "text":
        return
    out = requestexport_exec(ctx, {"path": p.value.strip()})
    ctx.say("Wrote %s." % out["path"])


@executes("requestexport")
def requestexport_exec(ctx, args):
    from app.core.outputs import OutputRefused, checked
    from app.review import rfi_desk as D

    v = _given(filter=args.get("filter"), title=args.get("title"), version=args.get("version"))
    try:
        path = checked(str(args.get("path") or ""), D.TYPES, ".pdf")
    except OutputRefused as err:
        raise CommandError(str(err))
    try:
        return _run(ctx, lambda R: D.export(*D.picked(R, ctx.d, v, _who(ctx)), v, path), False)
    except OSError as err:
        raise CommandError("The file could not be written: %s" % (err.strerror or err))


@command("reviewshare", group=GROUP, label="Shared Review File", description="Lay this project's requests, rounds, markups and sheets over one file in a shared folder, so that several people work together without a server.", menu="BIM > Review > Shared File", undoable=False)
def reviewshare(ctx):
    from app.review import rfi_share as SH
    from app.review import store as S

    known = SH.path_of(S.header(ctx.d))
    p = yield ctx.text("Shared file, ending in .fcreview", default=known or None)
    out = reviewshare_exec(ctx, {"path": p.value.strip() if p.kind == "text" else ""})
    ctx.say("%d new, %d changed, %d sent. The file is %s." % (len(out["new"]), len(out["changed"]), out["sent"], os.path.basename(out["path"])))


@executes("reviewshare")
def reviewshare_exec(ctx, args):
    from app.review import rfi_desk as D
    from app.review import rfi_share as SH

    window = ctx.doc.id

    def go(R):
        path = D.shared_path(R, {"path": str(args.get("path") or "")})
        with SH.alone(path):
            job = D.share_ready(R, path)
            out = D.share_join(R, ctx.d, job, _who(ctx), window)
            D.share_done(job, window)
            return out

    try:
        with ctx.doc.transaction("REVIEWSHARE", False):
            return _run(ctx, go)
    except D.Same as same:
        return same.args[0]
