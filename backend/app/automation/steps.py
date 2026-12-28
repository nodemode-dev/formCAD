"""Several calls in one: they run in order, become one undo step, and leave nothing behind when one of them fails."""

import re

from app.automation import calls, forms, honest, ops

MOST = 200
LINK = re.compile(r"\$(\d+|last)((?:\.[A-Za-z0-9_]+)*)\Z")
NOT_HERE = frozenset({"formcad_steps", "formcad_undo", "formcad_redo", "formcad_new_document", "formcad_open_document", "formcad_close_document", "formcad_cancel", "formcad_job_cancel", "team_edit"})


def linked(value, done: list):
    """'$1.handle' stands for that value in the answer of step 1, and '$last.handle' for the step before."""
    if isinstance(value, list):
        return [linked(v, done) for v in value]
    if isinstance(value, dict):
        return {k: linked(v, done) for k, v in value.items()}
    hit = LINK.match(value) if isinstance(value, str) else None
    if not hit:
        return value
    n = len(done) if hit.group(1) == "last" else int(hit.group(1))
    if not 1 <= n <= len(done):
        raise ops.OpError("%s names a step that has not run yet." % value)
    keys = [k for k in hit.group(2).split(".") if k]
    for root in (done[n - 1].get("result"), done[n - 1]):
        found, ok = root, root is not None
        for k in keys:
            if isinstance(found, dict) and k in found:
                found = found[k]
            elif isinstance(found, list) and k.isdigit() and int(k) < len(found):
                found = found[int(k)]
            else:
                ok = False
                break
        if ok:
            return found
    have = done[n - 1].get("result")
    raise ops.OpError("Step %d gave no %s. It gave %s." % (n, ".".join(keys), ", ".join(have) if isinstance(have, dict) else "no named values"))


def _merge(doc, first: int, label: str) -> None:
    from app.doc.undo import Before, Step

    with doc.lock:
        undo = doc.undo
        new = undo.steps[first:]
        if undo.control != "all" or len(new) < 2:
            return
        whole = Step(label, Before(), new[0].state_before, new[-1].state_after)
        for s in new:
            whole.before.absorb(s.before)
            whole.shared += s.shared
        undo.steps[first:] = [whole]
        undo.marks = [m for m in undo.marks if m <= first]


def runs_script(name: str, args: dict) -> bool:
    """Whether a call starts a script, by its own tool, as a command or typed, also as the answer to SCRIPT."""
    from app.cmd import registry

    if name == "formcad_script":
        return True
    if name == "formcad_command_line":
        word = ops.document(str(args.get("document") or "")).get_runner().command_name() or str(args.get("text") or "").lstrip().partition(" ")[0]
    else:
        word = str(args.get("command") or "") if name == "formcad_execute" else forms.command_of(name)
    spec = registry.resolve(word.lstrip("'"))
    return spec is not None and spec.name in ("script", "rscript")


def stop_script(doc) -> None:
    from app.cmd import script

    with doc.lock:
        runner = doc.get_runner()
        script.stop(runner, quiet=True)
        runner.cancel_run(quiet=True)


def _back(doc, first: int) -> int:
    with doc.lock:
        n = len(doc.undo.steps) - first
        if n > 0:
            doc.do_undo(n)
            del doc.undo.redo_stack[-n:]
        return max(n, 0)


def brief(n: int, name: str, out: dict) -> dict:
    said = out.get("structuredContent") or {}
    row = {"step": n, "command": name, "ok": not out.get("isError")}
    for key in ("result", "output", "warnings", "body", "error"):
        if said.get(key):
            row[key] = said[key]
    if "result" not in row and "ok" not in said:
        row["result"] = {k: v for k, v in said.items() if k != "drawing_text"}
    return row


def run(server, args: dict) -> dict:
    from app.automation.mcp import _result

    doc = ops.document(str(args.get("document") or ""))
    items = args["steps"]
    keep = args.get("on_error") == "keep"
    label = re.sub(r"[^\w .,()-]", " ", str(args.get("label") or "")).strip()[:60] or "%d STEPS" % len(items)
    done: list = []
    with doc.lock:
        if doc.get_runner().run is not None:
            raise ops.OpError("A command is waiting for input; finish or cancel it first.")
        doc.undo.end_group()
        first = len(doc.undo.steps)
    failed = None
    try:
        for n, item in enumerate(items, 1):
            calls.check()
            name = str(item.get("command") or "")
            try:
                inner = dict(linked(item.get("args") or {}, done), document=doc.id)
                tool, name, inner = server.meant(name, inner)
                if tool["name"] in NOT_HERE:
                    raise ops.OpError("%s cannot be a step; call it by itself." % name)
                bad = forms.validate(inner, tool["inputSchema"])
                if bad:
                    raise ops.OpError(bad)
                out = server.run_tool(tool, tool["name"], inner)
            except ops.OpError as err:
                out = _result({"ok": False, "error": str(err)}, True)
            row = brief(n, name, out)
            done.append(row)
            if doc.get_runner().run is not None:
                doc.get_runner().cancel()
                row.update(ok=False, error=row.get("error") or "The command still waited for input, so it was ended. Give all its answers in the step.")
            if not row["ok"]:
                failed = row
                break
    except BaseException:
        _back(doc, first)
        raise
    if failed and not keep:
        gone = _back(doc, first)
        text = "Step %d (%s) failed: %s" % (failed["step"], failed["command"], failed.get("error", ""))
        return _result({"ok": False, "error": text + (" Everything the steps before it changed was taken back." if gone else " Nothing was changed."), "steps": done, "rev": doc.rev, **honest.units(doc)}, True)
    _merge(doc, first, label)
    made = {"ok": failed is None, "steps": done, "rev": doc.rev, "undo": "One formcad_undo takes all of it back." if len(doc.undo.steps) > first else "The steps changed nothing that can be undone.", **honest.units(doc)}
    if failed:
        made["error"] = "Step %d (%s) failed: %s The steps before it were kept, as asked." % (failed["step"], failed["command"], failed.get("error", ""))
    return _result(made, failed is not None)
