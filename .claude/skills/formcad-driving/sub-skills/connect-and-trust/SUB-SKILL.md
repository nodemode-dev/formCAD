---
name: connect-and-trust
description: Registers the FormCAD MCP server, chooses headless or live mode, and explains granted folders, barred commands and result handling. Use when connecting an agent, seeing refusals, or choosing core versus all tools.
---

# Connect and trust

## Register

- Checkout: `claude mcp add formcad -- /path/to/formCAD/backend/venv/bin/python /path/to/formCAD/backend/formcad_engine.py run mcp` (or `./formCAD run mcp`). `run mcp --check` prints one JSON line with the version and the number of tools. The shorter `mcp` and `--mcp` do the same as `run mcp`.
- Installed app: `claude mcp add formcad -- "[install-dir]/formcad-engine" run mcp`.
- `.mcp.json`: `{"mcpServers": {"formcad": {"command": "[install-dir]/formcad-engine", "args": ["run", "mcp"]}}}` with an absolute path; Claude Desktop uses the same block in its config and needs a restart.
- `GET /api/automation/status` on a running engine returns these strings filled in.

Modes: headless (default, in-process drawings, no window); `--connect auto` or `--connect HOST:PORT` bridges to the running app so edits appear in the window (loopback only; reads `engine.port` and `session.token` from the data folder, or `FORMCAD_URL` and `FORMCAD_TOKEN`; an engine started from a checkout is found on port 8290 or `FORMCAD_PORT`); the server lists 16 core tools by default, `formcad_search` finds all others and `formcad_execute` runs them; `--tools more` also lists every studio's tools and the common drafting commands, `--tools all` one tool per command, which is hundreds of schemas. `--read-only` starts a server that can look but change nothing. `formcad-engine tool NAME '{json}'` makes one call from a shell, with `--connect auto` in the running app, and ends with an error code when it fails. `--settings-dir DIR` picks a data folder (empty means throwaway). HTTP `POST /mcp` also exists behind the token guard. The session token reaches `/mcp` and nothing else: every `/api` route but `/api/health` answers only the FormCAD window, which holds its own window key, so drive the app through the tools, never through the REST routes.

## First call

Call `formcad_status` before planning. It returns the app version, `kernel` and `mesher` (each with `state` installed, installing or not installed, a `version`, a `message`, and `how` a person installs a missing one), `granted_folders`, the `settings_file` where a person grants more, and the open documents. Plan from it: without the kernel only 2D drafting, meshes and non-solid graph nodes work; without the mesher no study runs. `bim` says the same for the BIM worker. FormCAD offers the person a newer worker when there is one; the releases that go with 0.96.1 are kernel 8.0.1-4, mesher 6.2.2608-3 and BIM worker 0.9.0-4. An agent cannot install any of them: tell the person which button to press and stop that branch of the plan.

## Tools

Listed first: status, search, execute, steps, command_line, new_document, open_document, save_document, export, inspect, query_entities, picture, changes, bodies, undo and guide (points at things in the person's window, see `sub-skills/guide-a-person/SUB-SKILL.md`), each with the prefix `formcad_`. Reached through `formcad_execute`: `formcad_redo`, `formcad_script`, `formcad_find_text`, `formcad_render`, `formcad_select`, `formcad_display_list`, `formcad_close_document`, `formcad_list_commands`, the system variables (`formcad_get_variable`, `formcad_set_variable`), the office's own documents (`knowledge_spaces`, `knowledge_search`, `knowledge_read`), graph_run, the job tools (sim_start, cam_start, job_status, job_cancel), every studio's tools (`building_add`, `sheets_edit`, `takeoff_edit`, `review_edit`, `site_edit`, `steel_edit` and more) and every command. The read tools see the model as data: `formcad_bodies`, `formcad_interference`, `formcad_feature_tree`, `formcad_assembly`, `formcad_topology`, `formcad_checks`, `formcad_changes`, and `formcad_read` for any other document view (`list=true` names them; views that name files or folders, such as vault, xrefs, export and save, are refused to agents). `formcad_render_3d` draws the 3D bodies without a window; `formcad_window_state` and `formcad_window_capture` read the window itself and need one connected. A command id with a dot or a dash is written with underscores in its tool name (`layer.new` is `cmd_layer_new`); the old spelling is still accepted when called. A command whose `cmd_` tool is not in the list runs through `formcad_execute` with the command id and `args`, or by its tool name in the standard and full profiles. A cancelled call (`notifications/cancelled`) stops at the next step or worker call, and what it had not finished is taken back. Every tool carries a title and all four hints. Destructive means a change undo cannot take back (saving, exporting, closing, cancelling a job, setting a variable, or running commands that may do any of these); undo and redo are not destructive. Results are text plus structuredContent; `ok` false sets `isError`.

## Permission and profiles

The person chooses in Settings, Agents whether outside agents are asked (the default), allowed or blocked. When asked, a tool that is not read-only waits up to 90 seconds for the person's answer in the window: Decline, Allow once, Allow until FormCAD closes, or Always allow this agent. Batch changes with `formcad_steps` so the person is asked once; the question names files that would be replaced. Read-only tools and dry runs never ask.

Writing a file is a question of its own, once for each folder, also when drawings are allowed. Name the file in the call itself (`formcad_export`, or `formcad_execute` with its `path`); a file the call did not name is refused. Saving a drawing in place needs a granted folder too. To be asked less often, tell the person that the line under Connect Claude Code in Preferences, Agents brings a key (`FORMCAD_AGENT_KEY`), and that they can take every permission back there. Never read, copy or invent such a key, and never edit the list of permissions: it is sealed, and a change by hand voids all of them. An agent without a name and a key can be allowed only once.

A refusal says what happened: blocked (do not retry unless asked), declined (do not retry unless asked), nobody answered or no window open (ask the person to open FormCAD and allow agents, then retry). With no window at all (headless stdio), the "When no window is open" setting allows or refuses changes. Agent tabs inside FormCAD are the person's own and are not asked, but blocked refuses them too.

The tool profile sets what an agent may use: standard (the default), full (also lists every command with `--tools all`), restricted (without tools that take files or folders the agent chooses, or free command input: no execute, steps, command line, script, export, graph run or open, and no path arguments) or readonly (reading, searching, pictures and opening a file; every call that would change a document or write a file is refused, also inside `formcad_execute` and `formcad_steps`). Send `X-FormCAD-MCP-Profile` or `?profile=` to ask for a narrower one; asking for a wider one than the person chose has no effect. Agent tabs always get full. `--tools all` therefore adds only the read-only commands unless the person chose full. Only the person in the window can answer a permission question or change these settings; never try to answer one yourself. A tool outside the profile is an invalid-params error naming the profile. Send `X-FormCAD-Agent` with your name (the stdio bridge sends `clientInfo.name` for you); it is shown in the permission question and in the window's Agent activity tab, which lists every call, its time and any refusal.

LISP is refused to agents on every route. Use `formcad_steps` for several commands in one call and `formcad_script` for typed lines, and rewrite a routine's work as such steps. A person runs LISP routines in the window as before.

Long work is a job: `formcad_sim_start` and `formcad_cam_start` return a job id at once. Poll `formcad_job_status` every few seconds until `finished` is true, then read `result` (a study) or `results` (toolpaths). `formcad_job_cancel` stops one. Never wait inside a single call.

## Trust model

An outside agent is a lower trust class than the window.

- Granted folders: every path argument (open, save, export, graph_path, doc_path, bake_path, any `path`, `file`, `out`) must lie inside a folder in the `agentFolders` list of `automation.json` in the engine data folder. With none, all file access is refused ("outside the folders granted to this agent"). Ask the user to grant the folder in Preferences, Agents; never write that setting yourself and never copy files around the check.
- Barred to agents (use the window): `vaultcreate vaultstate vaultrevise vaultgc vaultlock vaultpin pluginenable aliasedit reinit appload macrosave macroplay materiallib modeltol gdtstyle docprops asmsearch analysisramp matesettings motionsettings graph gerberexport drillexport idfexport boardstep ecadsync ecadpush`. LISP is unavailable. Vault commands refuse `vault`, `author` and `force` arguments.
- A drawing view cannot point at another file (`source.doc`); put the model in the document and use a layout.
- Output extensions are forced and an existing file of another kind is never overwritten. `formcad_export` writes pdf, png, svg, dxf, dwg and the 3D formats (step, iges, x_t, 3dm, stl, obj, 3mf, glb, ply; these need the kernel); saving writes fcad, dxf, dwg, dwt; IFC goes through `building_export`. An older file of the same kind is replaced; `written` says so, and a drawing keeps a `.bak`.
- Job caps (triangles, frames, samples, time) are lower for agents and checked before work starts.

## Recovering

Read `error` and `output`; fix the cause (a missing sketch, a refused path); do not retry blindly. `formcad_undo` rolls a step back. For a failure with no message, `formcad_command_line` shows the prompt text.
