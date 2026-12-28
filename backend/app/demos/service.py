import time

from app.demos.courses import samples
from app.demos.courses.catalogue import COURSES, course, lesson
from app.demos.courses.kit import Desk, LessonError, now_mark
from app.doc.service import service as docs

FILES = {"file:ground": ("Ground points.csv", samples.ground_csv), "file:script": ("Plate with holes.scr", samples.plate_script)}


class Unknown(Exception):
    pass


def _key(k: str) -> str:
    return str(samples.folder() / FILES[k][0]) if k in FILES else k


def _step(s) -> dict:
    out = {"title": s.title, "text": s.text, "keys": [_key(k) for k in s.keys], "tool": s.tool, "path": [list(p) for p in s.path]}
    return dict(out, writes=True) if s.writes else out


def listing() -> dict:
    return {"courses": [{
        "id": c.id, "title": c.title, "line": c.line, "end": c.end,
        "lessons": [{"id": l.id, "title": l.title, "line": l.line, "template": l.template, "area": l.area, "kernel": l.kernel, "view": l.view, "steps": [_step(s) for s in l.steps]} for l in c.lessons],
    } for c in COURSES]}


def find(cid: str, lid: str):
    got = lesson(cid, lid)
    if got is None:
        raise Unknown("There is no lesson %s in the course %s." % (lid, cid) if course(cid) else "There is no course %s. The courses are %s." % (cid, ", ".join(c.id for c in COURSES)))
    return got


def _kernel() -> bool:
    from app.services import kernel

    return bool(kernel.status().get("available")) or bool(kernel.probe())


def _at(l, step: int) -> int:
    return max(0, min(int(step or 0), len(l.steps)))


def _build(l, doc, step: int) -> None:
    """The document as it stands at the beginning of a step."""
    d = Desk(doc)
    if l.setup is not None:
        l.setup(d)
    for s in l.steps[:step]:
        if s.writes:
            continue
        d.mark = now_mark(s, d)
        d.said = []
        s.do(d)


def _settle(doc) -> None:
    with doc.lock:
        doc.undo.steps.clear()
        doc.undo.redo_stack.clear()
        doc.undo.marks = []


def start(cid: str, lid: str, step: int = 0, beside: float = 0.0) -> dict:
    """A new document for a lesson, built up to a step; one that needs the kernel waits for it.
    beside is how far to the right of the middle the lesson card reaches, as a part of the height of the view."""
    l = find(cid, lid)
    step = _at(l, step)
    for s in l.steps:
        for k in s.keys:
            if k in FILES:
                FILES[k][1]()
    doc = docs.new(l.name, l.template)
    try:
        d = Desk(doc)
        for name, value in l.vars.items():
            d.cmd("setvar", name=name, value=value)
        if l.view:
            d.run("zoom", "C", "%g,%g" % (l.view["x"] + max(0.0, min(beside, 1.0)) * l.view["height"], l.view["y"]), "%g" % l.view["height"])
        waits = l.kernel and (l.setup is not None or step > 0) and not _kernel()
        if not waits:
            _build(l, doc, step)
        _settle(doc)
    except Exception:
        docs.close(doc, True)
        raise
    return {"doc": doc.summary(), "step": step, "waiting": waits, "mark": None if waits else _mark(l, doc, step)}


def prepare(cid: str, lid: str, doc, step: int = 0) -> dict:
    """The part of a lesson that had to wait for the kernel."""
    l = find(cid, lid)
    step = _at(l, step)
    if not _kernel():
        return {"step": step, "waiting": True, "mark": None}
    if not Desk(doc).features() and not Desk(doc).ents():
        _build(l, doc, step)
        _settle(doc)
    return {"step": step, "waiting": False, "mark": _mark(l, doc, step)}


def _mark(l, doc, step: int):
    return now_mark(l.steps[step], Desk(doc)) if step < len(l.steps) else None


def look(cid: str, lid: str, doc, step: int, mark: dict | None = None, made=()) -> dict:
    """Whether the document has what a step asks for; steps that are already there are passed over."""
    l = find(cid, lid)
    first = step = _at(l, step)
    while step < len(l.steps):
        mark = mark or _mark(l, doc, step)
        try:
            done = bool(l.steps[step].done(Desk(doc, made, mark)))
        except (LessonError, KeyError, IndexError, TypeError):
            done = False
        if not done:
            break
        step, mark, made = step + 1, None, ()
    return {"step": step, "passed": step - first, "mark": mark, "over": step >= len(l.steps)}


def do(cid: str, lid: str, doc, step: int, mark: dict | None = None) -> dict:
    """Carry one step out for the person, as one step of undo."""
    l = find(cid, lid)
    if _at(l, step) >= len(l.steps):
        raise LessonError("This lesson is finished.")
    s = l.steps[step]
    if doc.get_runner().run is not None:
        doc.get_runner().cancel()
    before = time.time()
    d = Desk(doc, (), mark or _mark(l, doc, step))
    grouped = doc.undo.group is None and not s.writes
    if grouped:
        with doc.lock:
            doc.undo.begin_group()
            doc.undo.group.label = s.title
    try:
        s.do(d)
    except (IndexError, KeyError, TypeError, ValueError):
        raise LessonError("Something this step needs is not in the drawing any more. Undo the last change, or start the lesson again.")
    finally:
        if grouped:
            with doc.lock:
                doc.undo.end_group()
    d.mark = {"at": before}
    out = look(cid, lid, doc, step, mark)
    out["files"] = d.files("") if s.writes else []
    return out
