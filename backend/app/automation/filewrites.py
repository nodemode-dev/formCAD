import os
import sys
import tempfile

from app.core import config, guard

FILE_TOOLS = frozenset({"formcad_export", "formcad_save_document", "sheets_publish", "building_export", "bim_save"})
FILE_COMMANDS = frozenset({"export", "save", "saveas", "qsave", "plot", "tableexport", "graphexport", "bexport", "bcobie", "bdae", "bgbxml", "blandxml", "bnc1", "bpublish",
                           "camexport", "camnestexport", "flatexport", "pipeexport", "additiveexport", "harnessexport", "inspectionexport", "simreport", "sheetpublish",
                           "sheetpackage", "dataextraction", "wblock"})
READ_TOOLS = frozenset({"formcad_open_document", "bim_open"})
READ_COMMANDS = frozenset({"open", "import", "recover", "drawingrecovery", "info3dm", "graphimport", "insert", "-insert", "xattach", "-xref", "imageattach", "pdfattach", "pdfimport",
                           "asminsert", "asmfind", "asmreload", "asmreplace", "toolboximport", "linetype", "-linetype", "hatch.patterns", "script", "rscript", "compare", "layout.template"})
READ_WHATS = frozenset({"cloud", "surface", "survey_import", "map_import", "shape_import", "import", "compare", "add_set", "relink", "open", "material", "lifecycle", "settings", "view"})
SAVERS = frozenset({"save", "qsave"})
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


def targets(tool: dict, args: dict) -> tuple:
    """The folders a call would write in as far as its arguments say, and whether writing files is all it does."""
    from app.cmd import barred

    name = tool["name"]
    if name in READ_TOOLS or (tool.get("annotations") or {}).get("readOnlyHint"):
        return [], False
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
        return [], False
    else:
        paths = [v for _, v in barred._path_values(rest) if isinstance(v, str)]
        values = rest.get("args") if name == "formcad_execute" else rest
        typed = values.get("inputs") if isinstance(values, dict) else None
        if isinstance(typed, list):
            paths += [str(t) for t in typed if barred.looks_like_path(t)]
        in_place = in_place or (command in SAVERS and not paths)
    folders = []
    for value in paths:
        if value and "\x00" not in value:
            folders.append(_folder_of(value))
    if in_place:
        folders.append(_document_folder(args))
    return [f for f in dict.fromkeys(folders) if f], only


def granted(folder: str) -> bool:
    from app.cmd import barred

    return any(inside(folder, r) for r in barred._granted(None, "agent"))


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
