---
name: extend-engine
description: Adds features to the FormCAD engine in the places the architecture allows. Use when adding a command, programmatic form, router, agent tool operation, file format, document store, kernel method, graph node, command plugin, node plugin or file-writing feature, or when changing how shared documents work.
---

# Extend the engine

Load `sub-skills/laws-and-logs/SUB-SKILL.md` first. Everything below follows law 6: the engine owns geometry and commands, and features land as registered modules.

## A command

1. Put it in a new module under `backend/app/cmd/commands/` (or an existing module for that area). `registry.load_modules()` imports every module in that package, so no list needs editing.
2. Register with `@command(name, aliases, group, label, description, menu, transparent, undoable, repeatable)` from `app.cmd.registry`. The generator body is the typed flow (it yields prompts), so a person can type it.
3. Register the programmatic form with `@executes(name)`: a function `(ctx, args)` that takes a dict and returns a result dict, with no prompts or dialogs. This one function is what the MCP server, the CLI `run --command` step, macros and the Python client call; the MCP tool `cmd_[name]` appears automatically.
4. Pick the `group` with care: it decides the trust class. Macros may only use groups listed in `MACRO_GROUPS` in `backend/app/cmd/barred.py`; names in `MACRO_BARRED` and `AGENT_BARRED` are refused to Python macros and outside agents. Anything that writes outside the document, edits settings, touches the vault lifecycle or runs code belongs on those lists.
5. List your command's arguments by reading them as plain keys in `args` inside the function; the MCP schema is derived from the function's code, and 17 common commands have curated schemas in `backend/app/automation/forms.py` `CURATED`. If you want a precise schema for an agent, add a curated entry there with one Edit.
6. When a command finds out late that it must not go on, raise `CommandUndone` (`backend/app/cmd/context.py`): the runner rolls back what it already changed. `CommandError` leaves it.
7. Verify: `--selfcheck`, then `formcad-engine commands [FILTER]` to see it in the catalogue, then `formcad-engine run --new --command "name {json}"`.

## A file path argument

Any command or route that reads or writes a file must (a) pass the output name through `core/outputs.checked(path, allowed, default)` which forces the extension, refuses overwriting a different kind of file and requires an existing folder, and (b) call `barred.args_refusal` or `barred.path_refusal` so macros and outside agents are held to their granted folders. Key names `path`, `paths`, `file`, `files`, `filename`, `folder`, `dir`, `out` and anything ending `_path` or `_file` are checked automatically for agent calls. Size caps come in pairs: a window value and a lower agent and macro value, enforced before any work.

## A router

Write `backend/app/routers/[name].py` with an `APIRouter`, then add one line to `ROUTERS` in `backend/app/main.py` as `("app.routers.[name]", "/api/...")` only after the module imports cleanly, and run `--selfcheck` at once (it imports every router and prints the count). Document routes live under `/api/docs/{id}`. Routes are token guarded; a macro token can reach only `/api/docs` and `/api/commands`, and `_macro_route_ok` in `core/guard.py` lists the path segments macros are denied.

## Document state

Per-document data is a table (add the name to `TABLE_NAMES` in `backend/app/doc/tables.py`) or a header value set with `doc.set_header`. Both keep undo, redo, save and reopen working; every edit runs inside `doc.transaction` so a failing batch rolls back. Container format and autosave live in `backend/app/doc/container.py`.

Three rules keep it quick and shareable:

- An undo record holds only the fields that changed. Read it through the methods of `Before` in `backend/app/doc/undo.py`, and join steps with `Before.absorb`.
- A header store that numbers its own records starts at the drawing's `id_base`, as `backend/app/part/store.py` does. Without that two people in a shared drawing get one number. A setting that belongs to a person and not to the drawing goes into `PERSONAL` in `backend/app/team/shared.py`.
- Look objects up by handle. `h in list` inside a loop over the drawing turns 100,000 objects from a second into minutes.

## Shared documents

`backend/app/team/ops.py` `build` turns a commit into operations and `apply` is the only code that changes a document from them, on the host and on every copy. A rule that looks at more than one object belongs in `apply`. The wiki page `.docs/wiki/Live-Editing.md` has the map; read it before you touch `backend/app/team/` or add a kind of state.

## An agent tool with many operations

The BIM, site, services and team tools take `what` and `values` (`backend/app/automation/views/`). The server checks `what` against the `enum` in the tool's schema before the handler runs, so a new operation goes into the enum, the handler and the description in one change. Calls then pass through `views/local.py`, whose `AGENT_DENIED` refuses any route with a path part such as `export`, `import`, `open` or `save`: an operation an agent should have needs a route without those words, or a row in `AGENT_FILES` beside it. A route in `AGENT_FILES` is a POST whose body names its file in `path`; that path is checked against the granted folders before the call. Adding one is a deliberate decision about trust: say so in the commit. Try the new operation over MCP, not only over HTTP.

## A file format

Readers live in `backend/app/interchange/`; `files.py` holds the extension lists, `foreign.py` the files of other programs, `whatis.py` the refusals. When a format starts to open, take its row out of `whatis.py` and add it to the window's list in `frontend/src/ui/file-dialogs.ts`. A reader treats the file as hostile: bounded counts, no code run, a report of what was left out.

## A kernel method

Add it to a `kernel/kernel_*.py` module and register it in `kernel/formcad_kernel.py`; call it from the engine through `app.services.kernel`. Units are millimetres. Test it by piping JSON lines into the worker (see `sub-skills/kernel-and-mesher/SUB-SKILL.md`). The engine never imports OCP.

## Graph nodes and plugins

- Built-in nodes live in `backend/app/graph/nodes/` and register through `app.graph.registry.register`. Node ids, guids and port names are permanent: add ports, never remove or retype them. A node is a function of its inputs and `ctx.seed`; use `random.Random(ctx.seed)`, never the clock.
- A third-party node plugin follows `docs/NODE_SDK.md`: `register(api)` calls `api.node(...)` and `api.port(...)`; ship it as a plugin folder with `plugin.json` or an entry point in the group `formcad.nodes`; seal it with `formcad-engine plugin seal [folder]`, list with `plugin list`, check with `graph io` and `graph run`. `docs/examples/node_plugin/` is a working copy-me folder.
- A command plugin uses the same loader (entry point group `formcad.plugins` or `[data]/plugins/[id]/plugin.json` with a sha256 per file); nothing imports until a person enables it, and a changed file blocks loading until re-reviewed. Plugins run inside the engine process, so say so in any user-facing text.
- The graph file format is `docs/GRAPH_FORMAT.md`; the assembly record format is `docs/ASSEMBLY_SCHEMA.md`. Contracts other tools rely on change only by adding fields.

## Finish

Run the verification tiers, log the decision in `backend/HASHOUT_LOG.md` (and the frontend log if you touched it), add the `NOTICE.md` row for any dependency, and list what you did not verify.
