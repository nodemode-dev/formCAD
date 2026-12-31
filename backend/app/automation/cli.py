import json
import os
import sys
import tempfile
import threading
import time

EXIT_OK, EXIT_FAILED, EXIT_USAGE = 0, 1, 2
MODEL_OUT = (".step", ".stp", ".iges", ".igs", ".x_t", ".3dm", ".stl", ".obj", ".3mf", ".glb", ".ply")
CONVERT_OUT = (".pdf", ".png", ".svg", ".dxf", ".dwg", ".fcad") + MODEL_OUT
HELP = """usage: formcad-engine <command> [options]

  info FILE [--compact]               print a JSON summary of a drawing
  convert IN OUT [options]            convert by the extension of OUT: pdf, png, svg, dxf, dwg, fcad,
                                      step, iges, x_t, 3dm, stl, obj, 3mf, glb, ply
        --window X1 Y1 X2 Y2          show exactly this rectangle (image outputs)
        --view extents|current        framing for image outputs
        --layout NAME  --dpi N  --paper NAME  --dxf-version R2018  --in-place
  run [FILE...] [steps]               open files and run steps in the order typed
        --sample NAME  --new  --script TEXT  --script-file F  --lisp-file F
        --python-macro F [--grant-files DIR] [--grant-network] [--grant-subprocess]
        --command "id {json}"  --save PATH  --export PATH  --window ...  --view ...  --in-place
  commands [FILTER] [--compact]       print the command catalogue as JSON
  mcp [--connect HOST:PORT|auto] [--tools core|more|all] [--read-only]
                                      MCP server on standard input and output; core is the short list, more adds
                                      every studio's tools, all adds one tool for each command the agents may
                                      call directly; with the profile full that is every one, and
                                      formcad_execute runs the others
  tool NAME ['{json}'] [--dry-run] [--read-only] [--connect HOST:PORT|auto]
                                      call one agent tool or command and print its answer; with --connect in the
                                      FormCAD that is running
  perf [N|FILE] [--no-part] [--json]  time the engine on N objects or a drawing, and on a part of 40 holes
  standards STANDARD FILE|DIR|SET ... [--fix] [--out REPORT] [--json]
                                      check drawings against a standards file or drawing
  sample NAME OUT                     write a sample drawing: bracket or floor
  plugin seal DIR | list              hash a plugin folder into its manifest, or list plugins
  macro list                          list Python macros and their trust state
  graph run FILE.graph [--doc BASE.fcad] [--in name=value ...] [--out json|FILE.json] [--bake OUT.fcad]
        [--seed N] [--timeout SEC] [--strict]
                                      solve a graph without the interface and print its named outputs
  graph io FILE.graph                 print the named inputs and outputs of a graph
  graph optimize FILE.graph --gene NODE ... --fitness NODE[:PORT] [--maximise] [--method evolution|annealing]
        [--population N] [--generations N] [--budget N] [--seed N] [--doc BASE.fcad] [--write OUT.graph]
                                      search slider values for the best number

shared: --settings-dir DIR (empty means a throwaway folder), --version, --help
exit codes: 0 success, 1 a command failed, 2 usage error
graph run: 0 ok, 1 errors on the way to an output (outputs still printed), 2 usage or file error, 3 a node type is missing, 4 timeout, 5 cancelled
"""


class Usage(Exception):
    pass


class Failed(Exception):
    pass


def err(text: str) -> None:
    sys.stderr.write(text + "\n")
    sys.stderr.flush()


def out(obj, compact: bool = False) -> None:
    text = json.dumps(obj, separators=(",", ":") if compact else None, indent=None if compact else 2, default=str)
    try:
        sys.stdout.write(text + "\n")
        sys.stdout.flush()
    except BrokenPipeError:
        try:
            sys.stdout = open(os.devnull, "w")
        except OSError:
            pass


def is_number(text: str) -> bool:
    try:
        float(text)
        return True
    except ValueError:
        return False


def parse(argv: list, spec: dict, ordered: bool = False):
    positionals, opts, seen, order = [], {}, set(), []
    i = 0
    while i < len(argv):
        token = argv[i]
        if token == "--":
            positionals.extend(argv[i + 1 :])
            break
        if token.startswith("--") and len(token) > 2:
            name, eq, inline = token.partition("=")
            if name not in spec:
                raise Usage("Unknown option %s." % name)
            count, repeat = spec[name]
            if name in seen and not repeat:
                raise Usage("The option %s was given twice." % name)
            seen.add(name)
            values = []
            if count:
                if eq:
                    values = [inline] if count == 1 else inline.split(",")
                else:
                    for _ in range(count):
                        i += 1
                        if i >= len(argv):
                            raise Usage("The option %s needs %d value(s)." % (name, count))
                        if argv[i].startswith("-") and not is_number(argv[i]):
                            raise Usage("A value that begins with a dash is written %s=VALUE." % name)
                        values.append(argv[i])
                if len(values) != count:
                    raise Usage("The option %s needs %d value(s)." % (name, count))
            elif eq:
                raise Usage("The option %s takes no value." % name)
            val = values[0] if count == 1 else values if count else True
            if repeat:
                opts.setdefault(name, []).append(val)
            else:
                opts[name] = val
            order.append((name, val))
        elif token.startswith("-") and len(token) > 1 and not is_number(token):
            raise Usage("Unknown option %s." % token)
        else:
            positionals.append(token)
        i += 1
    return (positionals, opts, order) if ordered else (positionals, opts)


def settings_dir(opts: dict) -> None:
    given = opts.get("--settings-dir")
    if given is None:
        return
    if given == "":
        given = tempfile.mkdtemp(prefix="formcad-cli-")
    os.environ["FORMCAD_DATA_DIR"] = given


def headless() -> None:
    from app.doc.service import service
    from app.interchange import hooks

    hooks.install()
    service._started = True
    for name in ("FORMCAD_DESKTOP",):
        os.environ.pop(name, None)


def open_any(path: str):
    from app.doc.service import DocumentFault, service

    if not os.path.isfile(path):
        raise Failed('Cannot find the file "%s".' % path)
    try:
        return service.open(path)
    except DocumentFault as exc:
        raise Failed(exc.message)


def window_of(values) -> list | None:
    if values is None:
        return None
    try:
        box = [float(v) for v in values]
    except ValueError:
        raise Usage("A window is four numbers.")
    return box


def cmd_info(argv: list) -> int:
    pos, opts = parse(argv, {"--compact": (0, False), "--settings-dir": (1, False)})
    settings_dir(opts)
    if len(pos) != 1:
        raise Usage("info takes one drawing file.")
    headless()
    from app.automation import ops

    doc = open_any(pos[0])
    data = ops.summary(doc)
    data["file"] = os.path.realpath(pos[0])
    data["bytes"] = os.path.getsize(pos[0])
    data["header"] = {k: doc.drawing.header.get(k) for k in ("INSUNITS", "LUNITS", "LUPREC", "MEASUREMENT", "ACADVER") if k in doc.drawing.header}
    out(data, bool(opts.get("--compact")))
    return EXIT_OK


def image_request(opts: dict, ext: str, doc, out_path: str) -> dict:
    from app.automation import ops

    layout = opts.get("--layout") or "Model"
    window = window_of(opts.get("--window"))
    view = opts.get("--view") or ""
    if window and view:
        raise Usage("--window and --view cannot be used together.")
    if view and view not in ("extents", "current"):
        raise Usage("--view is extents or current.")
    raw = ops.plot_request(layout, window, view, float(opts["--dpi"]) if opts.get("--dpi") else None, opts.get("--paper") or "")
    if view == "current":
        v = doc.view
        if v and v.get("height"):
            raw["view"] = {"center": list(v.get("center", [0, 0]))[:2], "height": float(v["height"])}
            raw.pop("area", None)
    if ext == ".png" and not opts.get("--dpi") and not opts.get("--paper"):
        raw.update({"width": 304.8, "height": 203.2, "landscape": True, "dpi": 200.0, "margins": [0, 0, 0, 0], "fit": True})
    elif ext == ".pdf" and not opts.get("--paper") and str(layout).lower() == "model":
        box = doc.drawing.extents(doc.current_space)
        if box and (box[2] - box[0]) > (box[3] - box[1]):
            raw["landscape"] = True
    raw["path"] = out_path
    return raw


def do_convert(doc, out_path: str, opts: dict) -> dict:
    from app.automation import ops
    from app.interchange import files
    from app.interchange.errors import InterchangeError
    from app.output import plot
    from app.output import request as R

    ext = os.path.splitext(out_path)[1].lower()
    if ext not in CONVERT_OUT:
        raise Usage("The output type %s is not supported. Use one of %s." % (ext or "(none)", ", ".join(CONVERT_OUT)))
    if (opts.get("--window") or opts.get("--view")) and ext not in (".png", ".svg", ".pdf"):
        raise Usage("--window and --view need an image or PDF output.")
    folder = os.path.dirname(os.path.abspath(out_path))
    if not os.path.isdir(folder):
        raise Failed("The folder %s does not exist." % folder)
    try:
        if ext in (".dxf", ".dwg") + MODEL_OUT:
            report = files.write_any(doc.drawing, out_path, opts.get("--dxf-version") or "" if ext in (".dxf", ".dwg") else "", False, doc=doc)
            return {"path": os.path.abspath(out_path), "format": ext[1:], "notes": report.summary()}
        if ext == ".fcad":
            from app.doc.service import service

            saved = service.save(doc, os.path.abspath(out_path))
            return {"path": saved.path, "format": "fcad"}
        raw = image_request(opts, ext, doc, os.path.abspath(out_path))
        res = plot.export_svg(doc, raw) if ext == ".svg" else plot.run(doc, raw, ext[1:])
        return {"path": res.get("path", out_path), "format": ext[1:], "size": res["size"], "pages": res["pages"]}
    except InterchangeError as exc:
        raise Failed(str(exc))
    except R.PlotError as exc:
        raise Failed(str(exc))
    except ops.OpError as exc:
        raise Failed(str(exc))


def cmd_convert(argv: list) -> int:
    spec = {"--window": (4, False), "--view": (1, False), "--layout": (1, False), "--dpi": (1, False), "--paper": (1, False), "--dxf-version": (1, False), "--in-place": (0, False), "--settings-dir": (1, False)}
    pos, opts = parse(argv, spec)
    settings_dir(opts)
    if len(pos) != 2:
        raise Usage("convert takes an input file and an output file.")
    src, dst = pos
    if os.path.exists(dst) and os.path.exists(src) and os.path.samefile(src, dst) and not opts.get("--in-place"):
        raise Usage("The output is the input file; add --in-place to overwrite it.")
    ext = os.path.splitext(dst)[1].lower()
    if ext not in CONVERT_OUT:
        raise Usage("The output type %s is not supported. Use one of %s." % (ext or "(none)", ", ".join(CONVERT_OUT)))
    if opts.get("--window") and opts.get("--view"):
        raise Usage("--window and --view cannot be used together.")
    headless()
    doc = open_any(src)
    result = do_convert(doc, dst, opts)
    lost = list((getattr(doc, "import_notes", None) or {}).get("warnings") or []) + [n for n in [getattr(doc, "notice", "")] if n]
    if lost:
        result["warnings"] = lost
        for line in lost:
            err("warning: %s" % line)
    err("wrote %s" % result["path"])
    out(result, True)
    return EXIT_OK


def cmd_commands(argv: list) -> int:
    pos, opts = parse(argv, {"--compact": (0, False), "--settings-dir": (1, False)})
    settings_dir(opts)
    if len(pos) > 1:
        raise Usage("commands takes at most one filter.")
    from app.automation import ops

    items = ops.catalogue(pos[0] if pos else "")
    from app.automation import forms

    rows = []
    for item in items:
        row = {"id": item["id"], "label": item["label"], "menu": item["menu"], "aliases": item["aliases"], "programmatic": item["programmatic"]}
        if item["programmatic"]:
            from app.cmd import registry

            row["parameters"] = sorted(k for k in forms.schema_for(registry.COMMANDS[item["id"]])["properties"] if k != "document")
        rows.append(row)
    out({"commands": rows}, bool(opts.get("--compact")))
    return EXIT_OK


def serve_local() -> str:
    import uvicorn

    from app.main import app

    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="error", lifespan="off"))
    thread = threading.Thread(target=server.run, name="formcad-local", daemon=True)
    thread.start()
    for _ in range(200):
        if server.started and server.servers:
            break
        time.sleep(0.05)
    else:
        raise Failed("The local engine did not start.")
    port = server.servers[0].sockets[0].getsockname()[1]
    return "http://127.0.0.1:%d" % port


def substitute(value, handle):
    if isinstance(value, str) and value == "last handle":
        if handle is None:
            raise Failed('"last handle" was used before any step returned a handle.')
        return handle
    if isinstance(value, list):
        return [substitute(v, handle) for v in value]
    if isinstance(value, dict):
        return {k: substitute(v, handle) for k, v in value.items()}
    return value


def last_handle_of(result):
    if isinstance(result, dict):
        if isinstance(result.get("handle"), int):
            return result["handle"]
        if isinstance(result.get("handles"), list) and result["handles"]:
            return result["handles"][-1]
        for v in result.values():
            found = last_handle_of(v)
            if found is not None:
                return found
    return None


def build_sample(doc, name: str) -> None:
    from app.automation import ops

    def go(cmd, **args):
        r = ops.execute(doc, cmd, args)
        if not r["ok"]:
            raise Failed(r["error"])
        return r

    if name == "bracket":
        go("pline", vertices=[[0, 0], [100, 0], [100, 20], [30, 20], [30, 60], [0, 60]], closed=True)
        go("circle", center=[15, 40], radius=6)
        go("circle", center=[65, 10], radius=4)
        go("line", points=[[-10, 30], [110, 30]])
    elif name in ("floor", "floorplan"):
        go("rectang", p1=[0, 0], p2=[8000, 5000])
        go("line", points=[[4000, 0], [4000, 5000]])
        go("line", points=[[4000, 2500], [8000, 2500]])
        go("text", point=[1500, 2500], height=250, text="LIVING")
        go("text", point=[5500, 3600], height=250, text="KITCHEN")
        go("text", point=[5500, 1200], height=250, text="BATH")
    else:
        raise Usage("The sample names are bracket and floor.")


def cmd_sample(argv: list) -> int:
    pos, opts = parse(argv, {"--settings-dir": (1, False)})
    settings_dir(opts)
    if len(pos) != 2:
        raise Usage("sample takes a name and an output file.")
    headless()
    from app.doc.service import service

    doc = service.new("sample", "metric")
    build_sample(doc, pos[0].lower())
    dst = pos[1]
    ext = os.path.splitext(dst)[1].lower()
    if ext in (".dxf", ".dwg", ".fcad", ""):
        saved = service.save(doc, os.path.abspath(dst))
        err("wrote %s" % saved.path)
        out({"path": saved.path})
    else:
        result = do_convert(doc, dst, {})
        err("wrote %s" % result["path"])
        out(result, True)
    return EXIT_OK


def run_python(path: str, doc, opts_list: list, grants: dict) -> dict:
    from app.automation import macros

    try:
        url = serve_local()
        return macros.run(path, url, doc.id if doc else "", None, None, grants)
    except macros.MacroError as exc:
        raise Failed(str(exc))


def run_lisp(doc, path: str) -> dict:
    from app.automation import ops

    full = os.path.abspath(path)
    if not os.path.isfile(full):
        raise Failed('Cannot find the LISP file "%s".' % path)
    from app.cmd import registry

    registry.load_modules()
    for name in ("appload", "load"):
        if name in registry.COMMANDS and registry.COMMANDS[name].execute is not None:
            r = ops.execute(doc, name, {"path": full, "file": full})
            if not r["ok"]:
                raise Failed(r["error"])
            return r
    raise Failed("The LISP engine is not part of this build.")


def cmd_run(argv: list) -> int:
    spec = {"--sample": (1, True), "--new": (0, True), "--script": (1, True), "--script-file": (1, True), "--lisp-file": (1, True), "--python-macro": (1, True), "--command": (1, True), "--save": (1, False), "--export": (1, False), "--window": (4, False), "--view": (1, False), "--in-place": (0, False), "--grant-files": (1, True), "--grant-network": (0, False), "--grant-subprocess": (0, False), "--settings-dir": (1, False), "--layout": (1, False), "--dxf-version": (1, False)}
    pos, opts, order = parse(argv, spec, True)
    settings_dir(opts)
    if opts.get("--window") and opts.get("--view"):
        raise Usage("--window and --view cannot be used together.")
    if (opts.get("--window") or opts.get("--view")) and not opts.get("--export"):
        raise Usage("--window and --view need --export.")
    if opts.get("--in-place") and not opts.get("--save"):
        pass
    for p in pos:
        if opts.get("--save") and os.path.exists(p) and os.path.exists(opts["--save"]) and os.path.samefile(p, opts["--save"]) and not opts.get("--in-place"):
            raise Usage("--save names an input file; add --in-place to overwrite it.")
    headless()
    from app.automation import ops
    from app.doc.service import service

    doc = None
    handle = None
    failed = False
    for p in pos:
        doc = open_any(p)
    grants = {"network": bool(opts.get("--grant-network")), "subprocess": bool(opts.get("--grant-subprocess")), "native": False, "files": [os.path.realpath(d) for d in opts.get("--grant-files", [])]}
    for name, value in order:
        try:
            if name == "--sample":
                doc = service.new("sample", "metric")
                build_sample(doc, value.lower())
            elif name == "--new":
                doc = service.new("", "metric")
            elif name in ("--script", "--script-file", "--lisp-file", "--python-macro", "--command"):
                if doc is None:
                    doc = service.active() or service.new("", "")
                if name == "--script":
                    r = ops.run_script_text(doc, value.replace("\\n", "\n"))
                elif name == "--script-file":
                    if not os.path.isfile(value):
                        raise Failed('Cannot find the script file "%s".' % value)
                    from app.core import textfile

                    with open(value, "rb") as fh:
                        r = ops.run_script_text(doc, textfile.decode(fh.read()))
                elif name == "--lisp-file":
                    r = run_lisp(doc, value)
                elif name == "--python-macro":
                    res = run_python(value, doc, [], grants)
                    if res["stdout"]:
                        sys.stdout.write(res["stdout"])
                    if res["stderr"]:
                        err(res["stderr"].rstrip("\n"))
                    if not res["ok"]:
                        raise Failed("The macro %s ended with exit status %s%s." % (os.path.basename(value), res["exit"], " (timed out)" if res["timedOut"] else ""))
                    r = {"ok": True}
                else:
                    cid, brace, rest = value.partition("{")
                    cid = cid.strip()
                    if not cid:
                        raise Usage('A command step is "id {json}".')
                    try:
                        args = json.loads("{" + rest) if brace else {}
                    except ValueError:
                        raise Usage("The parameters of %s are not valid JSON." % cid)
                    r = ops.execute(doc, cid, substitute(args, handle))
                    if r["ok"]:
                        sys.stdout.write(json.dumps(r.get("result", {}), separators=(",", ":")) + "\n") if r.get("result") is not None else None
                        found = last_handle_of(r.get("result"))
                        if found is not None:
                            handle = found
                if not r.get("ok", True):
                    raise Failed(r.get("error") or "The step failed.")
                if name in ("--script", "--script-file") and r.get("active"):
                    last = ops.press(doc, "enter")
                    if last.get("active"):
                        ops.press(doc, "escape")
                        raise Failed("The script ended in the middle of %s, which still asks: %s" % (str(r.get("command") or "a command").upper(), last.get("prompt", "")))
                    if last.get("error"):
                        raise Failed(last["error"])
        except Failed as exc:
            err("step %s failed: %s" % (name, exc))
            failed = True
            break
    if doc is None:
        raise Usage("run needs a drawing: give a file, --sample or --new.")
    if not failed and opts.get("--save"):
        try:
            result = do_convert(doc, opts["--save"], {})
            err("wrote %s" % result["path"])
        except (Failed, Usage) as exc:
            err(str(exc))
            failed = True
    if not failed and opts.get("--export"):
        try:
            result = do_convert(doc, opts["--export"], opts)
            err("wrote %s" % result["path"])
        except (Failed, Usage) as exc:
            err(str(exc))
            failed = True
    return EXIT_FAILED if failed else EXIT_OK


def cmd_mcp(argv: list) -> int:
    pos, opts = parse(argv, {"--connect": (1, False), "--lazy": (0, False), "--launch": (0, False), "--tools": (1, False), "--read-only": (0, False), "--settings-dir": (1, False)})
    settings_dir(opts)
    if pos:
        raise Usage("mcp takes no positional arguments.")
    if opts.get("--launch"):
        raise Usage("--launch is not supported; start FormCAD, then connect.")
    tools = opts.get("--tools", "core")
    if tools not in ("all", "more", "core"):
        raise Usage("--tools is core, more or all.")
    from app.automation import stdio

    profile = "readonly" if opts.get("--read-only") else ""
    if "--connect" in opts:
        return stdio.serve_bridge(address(opts["--connect"]), profile, tools)
    headless()
    return stdio.serve_headless(tools, profile or None)


def address(given: str) -> str:
    if not given:
        raise Usage("--connect needs HOST:PORT or auto; it never falls back to a headless drawing.")
    if given != "auto":
        import urllib.parse

        host = (urllib.parse.urlsplit(given if "://" in given else "//" + given).hostname or "").lower()
        if host not in ("127.0.0.1", "localhost", "::1"):
            raise Usage("--connect accepts only 127.0.0.1, localhost or ::1; the session token is never sent to another computer.")
    return given


def whole_paths(value, key: str = ""):
    """File names as this shell means them, for an engine that runs in another folder."""
    from app.cmd import barred

    if isinstance(value, dict):
        return {k: whole_paths(v, str(k).lower()) for k, v in value.items()}
    if isinstance(value, list):
        return [whole_paths(v, key) for v in value]
    if isinstance(value, str) and value and (key in barred.PATH_NAMES or key.endswith(("_path", "_file"))) and "://" not in value and not value.startswith("$"):
        return os.path.abspath(os.path.expanduser(value))
    return value


def cmd_tool(argv: list) -> int:
    pos, opts = parse(argv, {"--connect": (1, False), "--dry-run": (0, False), "--read-only": (0, False), "--compact": (0, False), "--settings-dir": (1, False)})
    settings_dir(opts)
    if not 1 <= len(pos) <= 2:
        raise Usage("tool takes a tool or command name and its arguments as JSON.")
    try:
        args = json.loads(pos[1]) if len(pos) == 2 else {}
    except ValueError:
        raise Usage("The arguments are not valid JSON.")
    if not isinstance(args, dict):
        raise Usage("The arguments are a JSON object.")
    from app.automation import stdio

    name, args = pos[0], whole_paths(args)
    profile = "readonly" if opts.get("--read-only") else ""
    if opts.get("--dry-run") or not name.startswith("formcad_"):
        if name in ("formcad_steps", "formcad_execute"):
            args["dry_run"] = True
        else:
            inner = {k: v for k, v in args.items() if k != "document"}
            args = {"command": name, "args": inner, **({"document": args["document"]} if "document" in args else {}), **({"dry_run": True} if opts.get("--dry-run") else {})}
            name = "formcad_execute"
    ask = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}})
    if "--connect" in opts:
        try:
            url, token = stdio.discover_engine(address(opts["--connect"]))
        except RuntimeError as exc:
            raise Failed(str(exc))
        body, ok = stdio.forward(url, token, ask, "2025-06-18", "formcad-engine tool", profile)
        if not ok or not body:
            raise Failed("FormCAD is not accepting connections at %s." % url if body == "refused" else body or "FormCAD gave no answer.")
        reply = json.loads(body)
    else:
        headless()
        from app.automation import agents
        from app.automation.mcp import Server

        agents.HEADLESS["on"] = True
        server = Server("core", profile or None, "formcad-engine tool")
        server.legacy = True
        reply = json.loads(server.handle_text(ask))
    if "error" in reply:
        raise Failed(reply["error"].get("message", "The call failed."))
    result = reply["result"]
    out(result.get("structuredContent") or {}, bool(opts.get("--compact")))
    if result.get("isError"):
        err("formcad-engine tool: %s" % ((result.get("structuredContent") or {}).get("error") or "The call failed."))
        return EXIT_FAILED
    return EXIT_OK


def cmd_perf(argv: list) -> int:
    pos, opts = parse(argv, {"--settings-dir": (1, False), "--json": (0, False), "--no-part": (0, False)})
    settings_dir(opts)
    if len(pos) > 1:
        raise Usage("perf takes a count or a file.")
    headless()
    from app.automation import perf
    from app.doc.entities import Line
    from app.doc.service import service

    sheet = perf.Sheet()
    if pos and not pos[0].isdigit():
        label = os.path.basename(pos[0])
        doc = sheet.time("open %s" % label, lambda: open_any(pos[0]))
    else:
        n = max(1, min(int(pos[0]) if pos else 100000, 20000000))
        doc = service.new("perf", "")
        label = "%d synthetic lines" % n

        def fill():
            for k in range(n):
                doc.drawing.add_entity(Line(start=[k % 1000, k // 1000, 0.0], end=[k % 1000 + 0.5, k // 1000 + 0.5, 0.0]), "model")

        sheet.time("build", fill)
    try:
        perf.drawing(sheet, doc)
        if "--no-part" not in opts:
            perf.part(sheet)
    except perf.PerfError as exc:
        raise Failed(str(exc))
    if "--json" in opts:
        out({"subject": label, "rows": sheet.rows})
    else:
        sys.stdout.write("%s\n%s" % (label, perf.text_of(sheet)))
    return EXIT_FAILED if sheet.failed else EXIT_OK


def cmd_standards(argv: list) -> int:
    pos, opts = parse(argv, {"--settings-dir": (1, False), "--fix": (0, False), "--out": (1, False), "--json": (0, False)})
    settings_dir(opts)
    if len(pos) < 2:
        raise Usage("standards takes a standards file and at least one drawing, folder or sheet set.")
    headless()
    from app.standards import batch, check

    try:
        res = batch.run(check.load(pos[0]), pos[1:], "--fix" in opts, opts.get("--out") or "")
    except check.StandardsError as exc:
        raise Failed(str(exc))
    if "--json" in opts:
        out(res)
    else:
        sys.stdout.write(batch.text_of(res))
    return EXIT_FAILED if res["failed"] or res["problems"] > res["fixed"] else EXIT_OK


def cmd_plugin(argv: list) -> int:
    from app.automation import plugins

    if not argv or argv[0] not in ("seal", "list"):
        raise Usage("plugin takes seal DIR or list.")
    if argv[0] == "list":
        parse(argv[1:], {"--settings-dir": (1, False)})
        out({"plugins": [{k: v for k, v in i.items() if k in ("id", "name", "version", "state", "tier", "problems", "commands")} for i in plugins.discover()]})
        return EXIT_OK
    if len(argv) != 2:
        raise Usage("plugin seal takes one folder.")
    try:
        data = plugins.seal(argv[1])
    except plugins.PluginError as exc:
        raise Failed(str(exc))
    out({"id": data.get("id"), "files": data["files"]})
    return EXIT_OK


def cmd_macro(argv: list) -> int:
    if argv and argv[0] == "--host":
        return host_macro(argv[1:])
    if argv and argv[0] == "list":
        from app.automation import macros

        out({"macros": macros.listing()})
        return EXIT_OK
    raise Usage("macro takes list.")


def cmd_graph(argv: list) -> int:
    if not argv or argv[0] not in ("run", "io", "optimize"):
        raise Usage("graph takes run FILE, io FILE or optimize FILE.")
    sub = argv[0]
    spec = {"--settings-dir": (1, False), "--doc": (1, False), "--in": (1, True), "--out": (1, False), "--bake": (1, False), "--seed": (1, False), "--timeout": (1, False), "--strict": (0, False)}
    if sub == "optimize":
        spec.update({"--gene": (1, True), "--fitness": (1, False), "--maximise": (0, False), "--method": (1, False), "--population": (1, False), "--generations": (1, False), "--budget": (1, False), "--write": (1, False)})
    pos, opts = parse(argv[1:], spec)
    settings_dir(opts)
    if len(pos) != 1:
        raise Usage("graph %s takes one .graph file." % sub)
    headless()
    from app.core import outputs
    from app.graph import optimize, plugins as graph_plugins, runner, store

    try:
        number = lambda name, cast: cast(opts[name]) if name in opts else None
        try:
            seed, timeout = number("--seed", int), number("--timeout", float)
        except ValueError:
            raise Usage("--seed is a whole number and --timeout is seconds.")
        graph_plugins.load_trusted()
        defn = runner.read_graph_file(pos[0])
        g = runner.load_graph(defn)
        if sub == "io":
            out(runner.describe(g))
            return EXIT_OK
        doc_path = opts.get("--doc", "")
        if sub == "optimize":
            return graph_optimize(g, defn, opts, doc_path, seed, optimize, runner, store, outputs)
        target = ""
        if opts.get("--out", "json") != "json":
            try:
                target = outputs.checked(opts["--out"], (".json",), ".json")
            except outputs.OutputRefused as exc:
                raise Usage(str(exc))
        inputs = runner.inputs_from_text(g, runner.split_in(opts.get("--in", [])))
        result = runner.run_files(pos[0], inputs, doc_path, opts.get("--bake", ""), seed, timeout or runner.DEFAULT_TIMEOUT, None, bool(opts.get("--strict")))
    except runner.RunError as exc:
        if exc.code == "errors" and exc.extra.get("result"):
            out(exc.extra["result"])
            err("formcad-engine graph: %s" % exc.message)
            return EXIT_FAILED
        err("formcad-engine graph: %s" % exc.message)
        for item in exc.extra.get("missing", []):
            err("  missing node type %s (library %s)" % (item["type"], item["library"]))
        if exc.exit_code == runner.EXIT_USAGE:
            raise Usage(exc.message)
        return exc.exit_code
    if target:
        with open(target, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(result, indent=2, sort_keys=True) + "\n")
        err("wrote %s" % target)
    else:
        out(result)
    return EXIT_OK if result["ok"] else EXIT_FAILED


def graph_optimize(g, defn, opts, doc_path, seed, optimize, runner, store, outputs) -> int:
    genes = [runner.resolve_node(g, ref) for ref in opts.get("--gene", [])]
    ref = opts.get("--fitness")
    if not genes or not ref:
        raise Usage("graph optimize needs --gene NODE (one or more) and --fitness NODE[:PORT].")
    node_ref, _, port = ref.partition(":")
    try:
        spec = {"genes": genes, "fitness_node": runner.resolve_node(g, node_ref), "fitness_port": port, "direction": "maximise" if opts.get("--maximise") else "minimise", "method": opts.get("--method", "evolution"), "seed": seed or 0}
        for key, flag in (("population", "--population"), ("generations", "--generations"), ("budget", "--budget")):
            if flag in opts:
                spec[key] = int(opts[flag])
    except ValueError:
        raise Usage("--population, --generations and --budget are whole numbers.")
    target = ""
    if opts.get("--write"):
        try:
            target = outputs.checked(opts["--write"], (store.EXT,), store.EXT)
        except outputs.OutputRefused as exc:
            raise Usage(str(exc))
    doc = runner.open_private(doc_path) if doc_path else None
    try:
        result = optimize.run_blocking(defn, spec, doc.drawing if doc is not None else None)
    except optimize.OptimizeError as exc:
        raise Failed(str(exc))
    if target and result["best"]:
        store.write_file(target, optimize.with_genome(defn, result["best"]))
        err("wrote %s" % target)
    out(result)
    return EXIT_OK


def host_macro(argv: list) -> int:
    import runpy

    base = getattr(sys, "_MEIPASS", None)
    sdk = os.path.join(base, "app", "data", "sdk") if base else os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "sdk")
    sys.argv = [os.path.join(sdk, "_host.py")] + argv
    sys.path.insert(0, sdk)
    ns = runpy.run_path(os.path.join(sdk, "_host.py"), run_name="formcad_host")
    return int(ns["main"]() or 0)


COMMANDS = {"info": cmd_info, "convert": cmd_convert, "run": cmd_run, "commands": cmd_commands, "mcp": cmd_mcp, "tool": cmd_tool, "perf": cmd_perf, "standards": cmd_standards,"sample": cmd_sample, "plugin": cmd_plugin, "macro": cmd_macro, "graph": cmd_graph}


def main(argv: list) -> int:
    if not argv or argv[0] in ("--help", "-h", "help"):
        sys.stdout.write(HELP)
        return EXIT_OK if argv else EXIT_USAGE
    if argv[0] in ("--version", "version"):
        from app import __version__

        sys.stdout.write("FormCAD %s\n" % __version__)
        return EXIT_OK
    handler = COMMANDS.get(argv[0])
    if handler is None:
        err("Unknown command %s. Run formcad-engine --help." % argv[0])
        return EXIT_USAGE
    try:
        if argv[0] != "mcp":
            os.environ.setdefault("FORMCAD_HEADLESS", "1")
        return handler(argv[1:])
    except Usage as exc:
        err("formcad-engine %s: %s" % (argv[0], exc))
        return EXIT_USAGE
    except Failed as exc:
        err("formcad-engine %s: %s" % (argv[0], exc))
        return EXIT_FAILED
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        err("formcad-engine %s: %s: %s" % (argv[0], type(exc).__name__, exc))
        return EXIT_FAILED
