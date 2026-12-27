from app.cmd.commands.filecmds import pack_doc
from app.cmd.context import CommandError
from app.cmd.registry import command, executes
from app.demos import service as lessons
from app.demos.courses.catalogue import COURSES
from app.demos.courses.kit import LessonError
from app.doc.document import CommandFailed
from app.doc.service import DocumentFault, service


def rows() -> list:
    return [{"course": c.id, "title": c.title, "lessons": [{"lesson": l.id, "title": l.title, "steps": [s.title for s in l.steps]} for l in c.lessons]} for c in COURSES]


@command("lesson", aliases=("learn",), group="file", label="Lesson", description="List the courses, open a lesson as a new document at any step, or check how far a document has come in it.", menu="Help > Learn by Doing", undoable=False, repeatable=False)
def lesson(ctx):
    for c in COURSES:
        ctx.say("%s: %s" % (c.id, ", ".join(l.id for l in c.lessons)))
    c = yield ctx.text("Course")
    if c.kind != "text" or not str(c.value).strip():
        return
    n = yield ctx.text("Lesson")
    if n.kind == "text":
        lesson_exec(ctx, {"action": "open", "course": str(c.value).strip().lower(), "lesson": str(n.value).strip().lower()})


@executes("lesson")
def lesson_exec(ctx, args):
    action = str(args.get("action") or ("open" if args.get("lesson") else "list")).lower()
    if action == "list":
        return {"courses": rows()}
    if action not in ("open", "look"):
        raise CommandError("The action is list, open or look.")
    cid, lid, step = str(args.get("course") or ""), str(args.get("lesson") or ""), args.get("step") or 0
    try:
        wanted = lessons.find(cid, lid)
        if action == "look":
            got = lessons.look(cid, lid, ctx.doc, int(step))
            rest = wanted.steps[got["step"]:]
            return {"step": got["step"], "of": len(wanted.steps), "finished": got["over"], "next": {"title": rest[0].title, "text": rest[0].text, "values": list(rest[0].keys)} if rest else None}
        made = lessons.start(cid, lid, int(step))
    except (lessons.Unknown, LessonError, DocumentFault, CommandFailed, ValueError) as err:
        raise CommandError(str(getattr(err, "message", "") or err))
    ctx.say("Opened %s." % wanted.title)
    return dict(pack_doc(service.get(made["doc"]["id"])), step=made["step"], waiting=made["waiting"])
