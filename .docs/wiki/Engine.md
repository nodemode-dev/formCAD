# Engine

The engine is the Python and FastAPI program in `backend/`. It owns every open document, every command and every geometry record; nothing else in FormCAD keeps an editable copy. The window, the command line interface, the MCP server, the control protocol, macros and plugins all call the same registered commands, so a command written once is reachable from every face. The engine never imports the B-rep, mesher or IFC libraries: that work is a request to a worker program (see [[Workers]]).

## Layout

| Path | What lives there |
| --- | --- |
| `backend/formcad_engine.py` | entry point: the server, `--selfcheck`, and the CLI when the first argument is a word (`info`, `convert`, `commands`, `graph run`, `mcp` and more) |
| `backend/app/main.py` | `ROUTERS`, the only list of mounted routers; `create_app` adds the window key guard, CORS and the origin guard, and serves the built interface |
| `backend/app/__init__.py` | the engine's version (a version site) |
| `backend/app/core/config.py` | data folder (`FORMCAD_DATA_DIR`, `FORMCAD_PORTABLE`), projects folder, `is_desktop`, `is_android`, allowed origins |
| `backend/app/core/guard.py`, `backend/app/core/window_key.py` | session token, per-run macro tokens, the window key every `/api` route needs |
| `backend/app/core/eastern.py` | US Eastern time stamps |
| `backend/app/doc/` | the drawing database: `document.py`, `model.py`, `undo.py`, `container.py` (the .fcad zip container), `autosave.py`, `recover.py` |
| `backend/app/interchange/` | every file format: `files.py` lists what opens and saves, `whatis.py` names what does not and says what to do instead; DWG in `dwgcodec/`, and readers for files of other programs in `solidworks/`, `sketchup/`, `revit/` (which also makes the building model: `bim.py`, `native.py`, `views.py`), `jt/`, `xt/`, `ghdef/` and `acisin.py` |
| `backend/app/sizes/` | the user's own size tables: read, checked, kept in `size-tables.json`, exported |
| `backend/app/sheetset/`, `backend/app/standards/` | sheet sets (`.fcset`) and checks against a standard drawing |
| `backend/app/part/`, `backend/app/routers/direct.py` | the feature tree with several bodies, groups and components (`components.py`), and the routes behind dragging faces and edges; `looks` in `/direct` and `/render/bodies` are the materials and pictures of faces, and `GET /api/docs/{id}/render/pictures/{name}` serves a picture |
| `backend/app/team/` | several people in one document (see [[Live-Editing]]) |
| `backend/app/web/` | what the browser build changes: the kernel and the IFC reader in the page, autosave, the limits |
| `backend/app/cmd/registry.py` | the `command` decorator and `COMMANDS`; `load_modules` imports every module in `backend/app/cmd/commands/` |
| `backend/app/cmd/runner.py` | prompts, selection words, object snaps, history; runs one command inside one undo step |
| `backend/app/cmd/barred.py` | commands barred for macros (`MACRO_BARRED`) and agents (`AGENT_BARRED`) |
| `backend/app/routers/` | one module per HTTP area, mounted from `ROUTERS` |
| `backend/app/services/` | the worker services (`kernel.py`, `mesher.py`, `bim.py`, `dwgtools.py`), the one download (`fetch.py`), secrets, model providers and the dock's programs |
| `backend/app/automation/` | the CLI (`cli.py`), MCP (`mcp.py`, `stdio.py`), the control protocol (`control.py`), macros and their sandbox (`macros.py`, `sandbox.py`), plugins |
| `backend/app/data/` | shipped data: the worker licence records (`kernel-licence.json`, `mesher-licence.json`, `bim-licence.json`, `dwg-licence.json`, `energyplus-licence.json`), materials, hole and fastener tables, fonts |
| `backend/formcad_android.py` | the Android entry: starts the unchanged engine under Chaquopy |
| `backend/requirements.txt`, `backend/requirements.lock` | named packages and the hashed lock CI installs from |
| `backend/requirements_desktop.txt`, `backend/requirements_android.txt` | the desktop freeze extras and the Android package set |
| `backend/tests/` | the engine and worker test layers, grouped by area |
| `backend/HASHOUT_LOG.md` | the engine's decision log, newest first |

The workspace areas (`backend/app/part`, `backend/app/assembly`, `backend/app/sheetmetal`, `backend/app/structure`, `backend/app/bim`, `backend/app/cam` and the rest) each hold their records and solvers; [[Workspaces]] says what each does.

## How it works

At start, `lifespan` in `backend/app/main.py` resolves the data folder, starts logging, writes the session token, binds the event hub and the terminal service to the loop and probes the kernel worker in the background. On shutdown it closes terminals, stops the kernel and releases the data folder lock.

A command is a function decorated with `command(name, aliases, group, ...)` in a module under `backend/app/cmd/commands/`. Registration puts it in `COMMANDS`; the menus, the command catalogue (`python backend/formcad_engine.py commands`), the CLI and the MCP tool list all read that table. The runner resolves prompts (points, keywords, selection sets), runs the command against the document and records one undo step. Records for each workspace live in the document, so undo, redo, save and reopen need no special cases. After a change the engine publishes an event on the `/api/events` WebSocket and the interface patches what changed. A command can raise `CommandUndone` (`backend/app/cmd/context.py`) after it has changed things; the runner then rolls all of it back.

An undo step keeps only the fields of an object that changed (`backend/app/doc/undo.py`, `Before`), so code that reads an old state goes through its methods and joins steps with `Before.absorb`. While a drawing is shared, a step holds operations instead of old values.

A document saves as a .fcad zip: `manifest.json` and `document.json`, plus reserved folders for parts, assemblies, graphs and cache (`backend/app/doc/container.py`, with size caps on the file, each part and the entry count). Solid shapes are kept as BREP text in the container and reloaded into the kernel worker after a restart.

`./formCAD backend` runs `uvicorn app.main:app --reload` on `FORMCAD_HOST` and `FORMCAD_PORT` (default 127.0.0.1:8290). The desktop app runs the frozen engine instead (see [[Desktop-Shell]]).

## The contract

1. Routers are mounted only through `ROUTERS` in `backend/app/main.py`. A router module that is missing is skipped; any other import error stops the engine, so a broken router is found at once.
2. Every new route requires the session token or the window key; only `/api/health` and `/api/window/key` are open. Paths are validated and output extensions forced.
3. Every new command or route that reads or writes files, starts a process or changes settings is classified for macros and agents in the same change (`backend/app/cmd/barred.py`, `backend/app/core/guard.py`). An unclassified route is not callable by the lower trust class.
4. Geometry work that needs OpenCascade, Netgen or IfcOpenShell goes to a worker over JSON lines. Never import OCP, build123d, netgen or ifcopenshell in the engine.
5. Every computing job checks its size caps before it starts, and takes lower caps when the caller is a macro or an agent.
6. Subprocesses take argument lists, a timeout and bounded output.
7. A new dependency gets a `NOTICE.md` row first, then goes into `backend/requirements.txt`, the lock and, if it must be frozen, the freeze script, in one change.
8. A store in a document header that hands out its own numbers starts at the drawing's `id_base`, or two people in a shared drawing can get the same number.
9. Decisions go to `backend/HASHOUT_LOG.md` in the same change; the code carries near-zero comments.

## Speed

`backend/venv/bin/python backend/formcad_engine.py perf` times opening, displaying, editing, undoing and saving 100,000 lines (or a drawing you name), then builds a part of 40 holes and checks its volume. A row with a goal says when it was missed; `--no-part` leaves the part out and `--json` prints the rows. Run it before and after a change to `backend/app/doc/`, `backend/app/display/` or the runner. Look things up by handle in a dictionary, never with `in` on a list that grows with the drawing.

## Gotchas

- On Android some packages (scipy, pyclipper, manifold3d and others) are stand-ins: imports succeed and the first call raises `NotOnAndroid`, answered with 501 and "Not available on Android" (`backend/formcad_android.py`). A module that imports one of them at the top still loads there.
- The engine holds a lock on its data folder. A lock left by a crashed engine once stopped the next start (#44, fixed in v0.63.1): the engine now checks that the holder really answers before it gives way.
- `FORMCAD_API_DOCS=1` turns on `/docs` and `/openapi.json`; they are off by default.
- `backend/app/core/eastern.py` gives US Eastern stamps, but only the BIM sheets, building data and review store use it today; the .fcad manifest still stamps `created` and `modified` in UTC (`backend/app/doc/container.py`). CHANGELOG dates are US Eastern from v0.35.0 on and UTC before.

## Related

[[Architecture]] · [[Interface]] · [[Workers]] · [[Live-Editing]] · [[Agents-and-MCP]] · [[Workspaces]]
