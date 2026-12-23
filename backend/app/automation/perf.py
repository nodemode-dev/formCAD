import math
import os
import tempfile
import time

COPY_LIMIT = 40000
HOLES = 40
SIDE = 300.0
DEPTH = 20.0
RADIUS = 6.0
WAIT = 90.0


class PerfError(Exception):
    pass


class Sheet:
    def __init__(self):
        self.rows: list = []
        self.failed = False

    def time(self, name, fn, goal=None):
        t0 = time.perf_counter()
        got = fn()
        self.add(name, time.perf_counter() - t0, goal)
        return got

    def add(self, name, secs, goal=None):
        self.rows.append({"name": name, "seconds": round(secs, 4), "goal": goal})

    def fact(self, name, value):
        self.rows.append({"name": name, "value": value})


def typed(doc, *lines) -> None:
    runner = doc.get_runner()
    for line in lines:
        state = runner.submit(line)
        if state.get("error"):
            raise PerfError(state["error"])


def command(doc, name, **args) -> dict:
    state = doc.get_runner().run_command(name, args)
    if state.get("error"):
        raise PerfError(state["error"])
    return state.get("result") or {}


def edits(sheet, doc) -> None:
    from app.cmd import registry

    d = doc.drawing
    handles = [e.handle for e in d.entities()]
    if not handles:
        return
    registry.resolve("MOVE")
    few = handles[:COPY_LIMIT]
    large = len(handles) >= COPY_LIMIT

    def edit(name, chosen, lines, goal=None, undo_goal=None):
        before = doc.state_id
        doc.selection = list(chosen)
        sheet.time(name, lambda: typed(doc, *lines), goal if large else None)
        if doc.state_id == before:
            raise PerfError("%s changed nothing." % name)
        sheet.time("  undo", lambda: doc.do_undo(1), undo_goal if large else None)
        if doc.state_id != before:
            raise PerfError("Undoing %s did not restore the drawing." % name)

    n = len(handles)
    edit("move %d objects" % n, handles, ("MOVE", "0,0", "10,0"), 2.0, 2.0)
    sheet.time("  redo", lambda: doc.do_redo(1), 2.0 if large else None)
    doc.do_undo(1)
    edit("rotate %d objects" % n, handles, ("ROTATE", "0,0", "15"))
    edit("scale %d objects" % n, handles, ("SCALE", "0,0", "2"))
    edit("mirror %d objects" % n, handles, ("MIRROR", "0,0", "0,10", "Yes"))
    edit("copy %d objects" % len(few), few, ("COPY", "0,0", "5,5", ""), 2.0)
    edit("erase %d objects" % len(few), few, ("ERASE",))

    def relayer():
        from app.doc import layerops

        with doc.lock, doc.transaction("LAYER"):
            layerops.create_layer(d, "PERF")
            layerops.move_objects(d, handles, "PERF")

    sheet.time("change the layer of %d objects" % n, relayer)
    sheet.time("  undo", lambda: doc.do_undo(1))
    sheet.time("draw one line in the drawing", lambda: typed(doc, "LINE", "0,0", "1,1", ""))
    sheet.time("  undo", lambda: doc.do_undo(1))


def drawing(sheet, doc) -> None:
    from app import display
    from app.doc import container

    big = len(doc.drawing.ents) >= COPY_LIMIT
    with doc.lock:
        sheet.time("first snapshot", lambda: doc.snapshot_json())
        sheet.time("first display list", lambda: display.build(doc, None, "model"))
        sheet.time("display list again", lambda: display.build(doc, None, "model"))
        sheet.time("extents", lambda: doc.drawing.extents("model"))
    edits(sheet, doc)
    with tempfile.TemporaryDirectory(prefix="formcad-perf-") as folder:
        path = os.path.join(folder, "perf.fcad")
        sheet.time("save", lambda: container.save(path, doc.drawing, doc.name, doc.created, False, doc.kind))
        sheet.time("open", lambda: container.load(path), 2.0 if big else None)


def part(sheet) -> None:
    from app.doc.service import service
    from app.part import store, tree
    from app.services import kernel
    from app.solid import work
    from app.sysvars import registry as sv

    limit = time.monotonic() + WAIT
    while kernel.probe(force=True) is None:
        if kernel.resolve() is None or time.monotonic() > limit:
            sheet.fact("part of %d holes" % HOLES, "left out: no 3D kernel is installed")
            return
        time.sleep(1.0)
    doc = service.new("perf part", "")
    try:
        d = doc.drawing
        sv.set_var(doc, "INSUNITS", 4)

        def sketch(*lines):
            typed(doc, "PARTSKETCH", "XY", *lines, "PARTSKETCHDONE")
            return store.tree(d)["order"][-1]

        def volume():
            body = next(e for e in d.ents.values() if e.kind == "solidbody")
            return work.mass_properties(d, body)["volume"]

        def label(fid):
            return store.get(d, fid)["label"]

        base = command(doc, "featextrude", sketch=label(sketch("RECTANG", "0,0", "%g,%g" % (SIDE, SIDE))), depth1=DEPTH)["id"]
        took = []
        for i in range(HOLES):
            t0 = time.perf_counter()
            made = sketch("CIRCLE", "%g,%g" % (20 + (i % 8) * 36, 20 + (i // 8) * 55), "%g" % RADIUS)
            command(doc, "featcut", sketch=label(made), depth1=DEPTH)
            took.append(time.perf_counter() - t0)
        sheet.add("part: first five holes, each", sum(took[:5]) / 5)
        sheet.add("part: hole %d" % HOLES, took[-1], 0.1)
        holes = HOLES * math.pi * RADIUS**2
        off = abs(volume() / ((SIDE * SIDE - holes) * DEPTH) - 1.0)

        def deeper():
            with doc.lock, doc.transaction("EDIT"):
                tree.edit_feature(doc, base, None, {"depth1": DEPTH - 5.0}, None, None)

        sheet.time("part: rebuild all from the first feature", deeper, 1.5)
        off = max(off, abs(volume() / ((SIDE * SIDE - holes) * (DEPTH - 5.0)) - 1.0))
        sheet.fact("part: largest volume error", "%.1e" % off)
        if off > 1e-9:
            sheet.failed = True
    finally:
        service.close(doc, True)


def text_of(sheet) -> str:
    out = []
    for r in sheet.rows:
        if "value" in r:
            out.append("%-44s %11s" % (r["name"], r["value"]))
        else:
            goal = "" if r["goal"] is None else "   goal %g s%s" % (r["goal"], "" if r["seconds"] <= r["goal"] else ", missed")
            out.append("%-44s %9.3f s%s" % (r["name"], r["seconds"], goal))
    return "\n".join(out) + "\n"
