import os
import sys
import tempfile

from app.core import config, guard

FILE_TOOLS = frozenset({"formcad_export", "formcad_save_document", "sheets_publish", "building_export", "bim_save"})
FILE_COMMANDS = frozenset({"export", "save", "saveas", "qsave", "plot", "tableexport", "graphexport", "bexport", "bcobie", "bdae", "bgbxml", "blandxml", "bnc1", "bpublish",
                           "camexport", "camnestexport", "flatexport", "pipeexport", "additiveexport", "harnessexport", "inspectionexport", "simreport", "sheetpublish",
                           "sheetpackage", "etransmit", "dataextraction", "wblock"})
READ_TOOLS = frozenset({"formcad_open_document", "bim_open"})
READ_COMMANDS = frozenset({"open", "import", "recover", "drawingrecovery", "info3dm", "graphimport", "insert", "-insert", "xattach", "-xref", "imageattach", "pdfattach", "pdfimport",
                           "asminsert", "asmfind", "asmreload", "asmreplace", "toolboximport", "linetype", "-linetype", "hatch.patterns", "script", "rscript", "compare", "layout.template"})
READ_WHATS = frozenset({"cloud", "surface", "survey_import", "map_import", "shape_import", "import", "compare", "add_set", "relink", "open", "material", "lifecycle", "settings", "view", "file", "file_again", "price_import", "job_prices", "nc1_import"})
SAVERS = frozenset({"save", "qsave"})
MOST_IN_FOLDER = 5000
DRY = ("dry run",)
DRY_WRITE = "A dry run writes no files."
NOT_GRANTED = ("%s is outside the folders granted to agents, so nothing was written. A person grants a folder in Settings, Agents; then retry.")
UNASKED = ("Writing files in %s was not allowed for this call. Name the file in the call itself (formcad_export, or formcad_execute with its path) so that the person can be asked.")
WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_TRUNC
_hook = {"on": False}


def _full(path) -> str:
    return os.path.realpath(os.path.expanduser(os.fspath(path).strip()))


def inside(path: str, folder: str) -> bool:
    return path == folder or path.startswith(folder.rstrip(os.sep) + os.sep)


def _folder_of(value) -> str:
    full = _full(value)
    return full if os.path.isdir(full) else os.path.dirname(full)


def _typed(lines: list) -> tuple:
    from app.cmd import barred, registry

    paths, names = [], set()
    for line in lines:
        whole = str(line).strip()
        if not whole:
            continue
        first = whole.split()[0].lstrip("'_.").lower()
        spec = registry.resolve(first)
        name = spec.name if spec else ""
        names.add(name or first)
        if name in READ_COMMANDS:
            continue
        for tok in [whole] + whole.split():
            if barred.looks_like_path(tok.strip("\"'")):
                paths.append(tok.strip("\"'"))
                break
    return paths, names


def _command(tool: dict, args: dict) -> str:
    from app.automation import forms
    from app.cmd import registry

    given = str(args.get("command") or "") if tool["name"] == "formcad_execute" else forms.command_of(tool["name"]) or ""
    spec = registry.resolve(given.lstrip("'")) if given else None
    return spec.name if spec else given.lower()


def _document_folder(args: dict) -> str:
    from app.automation import ops

    try:
        path = ops.document(str(args.get("document") or "")).path
    except ops.OpError:
        return ""
    return os.path.dirname(_full(path)) if path else ""


def _asked(tool: dict, args: dict) -> tuple:
    """The files a call names to write, whether it saves the document in place, and whether writing files is all it does."""
    from app.cmd import barred

    name = tool["name"]
    if name in READ_TOOLS or (tool.get("annotations") or {}).get("readOnlyHint"):
        return [], False, False
    command = _command(tool, args)
    rest = {k: v for k, v in args.items() if k != "document"}
    only = name in FILE_TOOLS or command in FILE_COMMANDS
    paths, in_place = [], name == "formcad_save_document" and not args.get("path")
    if name in ("formcad_command_line", "formcad_script"):
        paths, names = _typed(str(args.get("text") or "").splitlines())
        in_place = bool(names & SAVERS) and not paths
    elif name == "formcad_graph_run":
        paths = [args["bake_path"]] if args.get("bake_path") else []
    elif command in READ_COMMANDS or str(args.get("what") or args.get("action") or "") in READ_WHATS:
        return [], False, False
    else:
        paths = [v for _, v in barred._path_values(rest) if isinstance(v, str)]
        values = rest.get("args") if name == "formcad_execute" else rest
        typed = values.get("inputs") if isinstance(values, dict) else None
        if isinstance(typed, list):
            paths += [str(t) for t in typed if barred.looks_like_path(t)]
        in_place = in_place or (command in SAVERS and not paths)
    return [str(p) for p in paths if p and "\x00" not in str(p)], in_place, only


def targets(tool: dict, args: dict) -> tuple:
    """The folders a call would write in as far as its arguments say, and whether writing files is all it does."""
    if tool["name"] == "formcad_steps":
        from app.automation import forms

        found = [targets(t, a) for t, a in forms.inner_calls(args)]
        folders = [f for fs, _only in found for f in fs]
        return list(dict.fromkeys(folders)), bool(found) and all(only for _fs, only in found)
    paths, in_place, only = _asked(tool, args)
    folders = [_folder_of(value) for value in paths]
    if in_place:
        folders.append(_document_folder(args))
    return [f for f in dict.fromkeys(folders) if f], only


def named(tool: dict, args: dict) -> list:
    """The files a call would write, as whole paths."""
    from app.automation import ops

    if tool["name"] == "formcad_steps":
        from app.automation import forms

        return list(dict.fromkeys(p for t, a in forms.inner_calls(args) for p in named(t, a)))
    paths, in_place, _only = _asked(tool, args)
    out = [_full(p) for p in paths]
    if in_place:
        try:
            own = ops.document(str(args.get("document") or "")).path
        except ops.OpError:
            own = ""
        out += [_full(own)] if own else []
    return list(dict.fromkeys(out))


def stamps(files: list) -> dict:
    out = {}
    for path in files:
        try:
            for one in sorted(os.path.join(path, n) for n in os.listdir(path)[:MOST_IN_FOLDER]) if os.path.isdir(path) else [path]:
                if os.path.isfile(one):
                    st = os.stat(one)
                    out[one] = (st.st_mtime_ns, st.st_size, st.st_ino)
        except OSError:
            pass
    return out


def written(files: list, before: dict) -> list:
    """What became of the files a call named: new, or in the place of an older one."""
    rows = []
    for path, now in stamps(files).items():
        old = before.get(path)
        if old == now:
            continue
        row = {"path": path, "bytes": now[1], "replaced": old is not None}
        if old is not None:
            row["bytes_before"] = old[1]
            for kept in (path + ".bak", os.path.splitext(path)[0] + ".bak"):
                if os.path.isfile(kept):
                    row["earlier_version"] = kept
                    break
        rows.append(row)
    return rows


def _folders() -> list:
    from app.cmd import barred

    return barred._granted(None, "agent")


def granted(folder: str) -> bool:
    return any(inside(folder, r) for r in _folders())


def refusal(path) -> str:
    allowed = guard.WRITES.get()
    if allowed is None:
        return ""
    mark = guard.WRITES.set(None)
    try:
        return _judge(path, allowed)
    finally:
        guard.WRITES.reset(mark)


def _judge(path, allowed) -> str:
    try:
        full = _full(path)
    except (TypeError, ValueError):
        return "That is not a file name."
    if allowed is DRY:
        free = [os.path.realpath(os.path.join(tempfile.gettempdir())), os.path.realpath(os.devnull)]
        homes = [os.path.realpath(str(config.data_dir()))] + _folders()
        if any(inside(full, f) for f in free) and not any(inside(full, f) for f in homes) or any(part in ("cache", "Cache") for part in full.split(os.sep)):
            return ""
        return DRY_WRITE
    if any(inside(full, f) for f in allowed) and granted(os.path.dirname(full)):
        return ""
    if granted(full):
        return UNASKED % os.path.dirname(full)
    own = (os.path.realpath(str(config.data_dir())), os.path.realpath(tempfile.gettempdir()), os.path.realpath(os.devnull))
    if any(inside(full, f) for f in own):
        return ""
    return NOT_GRANTED % os.path.dirname(full)


def _watch(event: str, info: tuple) -> None:
    if event != "open" or guard.WRITES.get() is None:
        return
    path, mode, flags = info
    if not isinstance(path, (str, bytes)) or not (isinstance(flags, int) and flags & WRITE_FLAGS or isinstance(mode, str) and set(mode) & set("wax+")):
        return
    why = refusal(os.fsdecode(path))
    if why:
        raise PermissionError(why)


def watch() -> None:
    if not _hook["on"]:
        _hook["on"] = True
        sys.addaudithook(_watch)
