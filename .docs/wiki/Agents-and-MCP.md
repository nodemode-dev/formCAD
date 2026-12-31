# Agents and MCP

Everything outside the window that drives FormCAD: LISP, scripts, macros, plugins, the command line, the control protocol, the MCP server, the two skill packs and the agent dock. All of them call the engine's registered commands (see [[Engine]]) under a lower trust class than the person at the window.

## Ways in

| Way | What it is |
| --- | --- |
| LISP | a dialect with 255 core functions, for people only, in the console or loaded with `appload` |
| Scripts | command lists run with `script` or `rscript` |
| Macros | recorded command lists and Python macros in an isolated process |
| Plugins | hashed folders that register commands, nodes or both |
| CLI | `formcad-engine info`, `convert`, `run`, `commands`, `perf`, `standards`, `graph run`, and more; no window. `convert` and `run --export` write drawings (PDF, PNG, SVG, DXF, DWG, FCAD) and solids (STEP, IGES, Parasolid text, 3DM, STL, OBJ, 3MF, GLB, PLY); solids need the kernel installed |
| MCP | a server on standard input and output, or HTTP at `POST /mcp` behind the token; `GET /api/automation/status` prints the lines to register it |
| Control protocol | newline JSON on a loopback port, turned on with `FORMCAD_CONTROL_PORT` |

## The trust model of the window

There are two trust classes.

1. **The window.** You, at the keyboard. You can run any command.
2. **Macros and agents.** Anything that arrives by a macro, a plugin's script, the control protocol or MCP.

The lower class is checked in three places: `backend/app/cmd/barred.py` (which commands a macro or an agent may run at all), `backend/app/core/guard.py` (which routes a per-run macro token may reach, and whether it may read or write) and `backend/app/core/window_key.py` (every `/api` route but `/api/health` and `/api/window/key` needs the window key, which only the window holds, so the session key in `session.token` reaches `/mcp` alone and an outside agent always meets the permission question). Rules that matter:

- Commands that change settings, material libraries, tolerances, plugin enabling, converter paths or vault administration are barred for macros and agents.
- Every new command or route that reads or writes a file, starts a process or changes settings is classified when it lands. A route that is not classified is not callable by the lower class.
- A prompt that asks for a file says the word file, so a macro cannot answer a path prompt by accident.
- Computing jobs take lower size caps when the caller is a macro or an agent.

An audit before each release re-reads this surface; an earlier audit found a macro-to-plugin escape that was closed before release.

## Macros

Python macros run in a separate process with a scrubbed environment, a time limit, resource limits, and a guard on files, network, subprocesses and native code. Trust is per file and bound to the hash of its source: change one byte and the macro asks again. The grants (`--grant-files DIR`, `--grant-network`, `--grant-subprocess` on the CLI) are explicit and per run.

The macro process holds no engine address and no key. Its SDK calls go as JSON lines over a pipe to the engine, which checks each path is one of the engine's own routes and forwards it with the run's short-lived key, so the route rules for macros apply unchanged. The system fences the process in as well, and the checks inside the process stay as a second layer:

| System | What the system enforces |
| --- | --- |
| macOS | `sandbox-exec` with a deny-by-default profile: reads of the Python install, the SDK, the macro's own folder and the granted folders; writes to the macro's own folder and the granted folders; no network and no other programs unless granted. |
| Linux | Landlock (where the kernel has it) limits files to the same folders, and from Landlock ABI 4 the network; a seccomp filter refuses new sockets unless the network is granted. Without either, a separate process with the in-process checks only. |
| Windows | A job object: memory, processor time, one process unless programs are granted, killed with FormCAD, and no clipboard, desktop or system settings. The macro starts only after its process has joined the job. Files and the network are checked inside the process only; a restricted token is not used yet. |

A run's result carries `sandbox` with `system`, `files`, `network` and `programs` saying what was in force.

## Granted folders

A macro or agent may read and write files only inside folders it was granted. For a macro the grant is the run's own list. For agents it is the `agentFolders` setting; you grant folders in Preferences, Agents, and an agent cannot change the list. Paths are resolved to their real location before the check, so a link out of a granted folder does not escape it. Output extensions are forced by the engine.

Inside a granted folder an agent can write exports and saved models: IFC (`building_export`, `bim_save`), BCF files, schedules, takeoff, punch and steel lists, and LandXML. It can also read a rebar shape table there. Anywhere else these are refused.

## Permission of outside agents

Two things are asked, and kept, apart (`backend/app/automation/agents.py`, `filewrites.py`):

| Level | Asked when | Covers |
| --- | --- | --- |
| Change drawings | a tool that is not read-only runs | drawings, never files |
| Write files | a call names a file to write | one granted folder and the folders in it |

The answers are Decline, Allow once, Allow until FormCAD closes, and Always allow this agent. A lasting permission belongs to the agent's name, and to its key when it has one; one for the session also belongs to the same connection. Without a name and a key an agent can be allowed only once. Always allow every outside agent (`choice` allowed) covers drawings; its counterpart for files is a box of its own. With no window open, the setting When no window is open decides. Agent tabs of the dock are yours and are not asked.

- An agent's name travels as `X-FormCAD-Agent`, its key as `X-FormCAD-Agent-Key` (from `FORMCAD_AGENT_KEY` in the agent's own configuration; the line in Preferences brings a new one each time), its connection as `X-FormCAD-Agent-Connection` (the stdio bridge) or `Mcp-Session-Id` (HTTP).
- Lasting permissions stand in `automation.json` under a seal. When the file was changed outside FormCAD, none of them counts and FormCAD asks again.
- What the arguments do not show is caught later: every file a call opens for writing is compared with the folders that call was allowed.
- Routes for the window: `DELETE /api/automation/agents/grants` (all) or `/grants/{id}` (one), and `PUT /api/automation/agents/folders`.

## Plugins

A plugin folder has `plugin.json` with a hash for every file. Nothing is imported at discovery. `pluginenable` stores the manifest hash; load needs the hashes to match and no code file unlisted. Seal a folder with `formcad-engine plugin seal DIR`.

## Agents over MCP

The server has two transports: standard input and output (`./formCAD run mcp` in a checkout, `formcad-engine run mcp` in an installed app; `run mcp --check` prints the version and the number of tools as one JSON line, and the shorter `mcp` still works), and HTTP at `POST /mcp` on a running engine behind the session token. Register it with the line from `GET /api/automation/status`. The server lists 16 tools by default. `formcad_search` finds every other tool (BIM, building, services, site, steel, takeoff, review, BCF, team, knowledge) and every command by plain words, with its parameters and their units, and `formcad_execute` runs it. `formcad_steps` runs several as one undo step, and `dry_run` lists what a call would change without changing it. `--tools more` lists all tools and the common drafting commands, and `--tools all` one `cmd_*` tool per command, 1012 in all (counts from `agents/manifest.json`), when Tools offered to agents is set to Full in Preferences, Agents; with Standard it adds only the commands that read. `--read-only` starts a server that can look but change nothing. Each tool carries read-only, destructive and idempotent hints. `formcad_status` is the first call: it says whether the kernel, the mesher and the BIM worker are installed and which folders are granted. Results are text plus structured content. Agents get the lower trust class, always. The tools are defined in `backend/app/automation/mcp.py` and, for the areas of the BIM studio and shared drawings, in `backend/app/automation/views/`.

**Many operations in one tool.** The BIM, site, services and team tools take `what`, the operation, and `values`, its arguments; an unknown `what` is answered with the list of names. This keeps the tool list short. `site_edit` takes every operation of the Site panel.

**Showing a person the way.** `formcad_guide` lets an agent teach instead of do. `what` is `find` (which tool fits these `words`, with its menu, keys and typed name), `show` (puts a ring round a `command` or a `part` of the window and opens the panel it is in), `say` (writes a `text` in the Guided card), `round` (starts Show me around) or `clear`. It needs an open window, changes no drawing and presses nothing. The code is in `backend/app/automation/views/window.py` and `frontend/src/ui/guide/guided/`; the skill `skills/formcad-driving/sub-skills/guide-a-person` says how to lead someone well.

**In a shared drawing** (see [[Live-Editing]]) an agent's edits are sent to everyone under the name of the person who runs it. `team_edit` takes status, join, drawings, open, share, history, version, compare, restore, reserve, release and leave. Changes arrive by themselves; there is no sync operation. A change to something another person is editing is refused with their name.

## Connecting agent programs

| Program | How it connects |
| --- | --- |
| Claude Code | `.mcp.json` in a checkout names the stdio server; `./formCAD agents install` registers it for the user with `claude mcp add --scope user` |
| Codex | `.codex/config.toml` in a checkout; `agents install` writes the user's Codex config |
| Cursor | `.cursor/mcp.json` in a checkout; `agents install` writes the user's Cursor config |
| Antigravity | `agents install` writes the user's Antigravity MCP file |
| Grok Build | `agents install` writes `[mcp_servers.formcad]` in `~/.grok/config.toml` (or `$GROK_HOME/config.toml`) |
| OpenCode | not a target of `agents install`; a dock tab gets its own `opencode.json` with the MCP entry |

`./formCAD agents install` (`formCAD.bat agents install` on Windows, through `setup/agents.bat`) registers the server with Claude Code, Codex, Cursor, Antigravity and Grok Build for the current user; name one or more of `claude`, `codex`, `cursor`, `antigravity` and `grok` to register only those, and `--dry-run` says what it would change. A second run changes nothing, every other entry in each program's settings is kept, and a server named `formcad` that FormCAD did not write is left alone. `./formCAD agents sync` copies `skills/` into `.claude/skills` and `.agents/skills` and writes `agents/manifest.json`; `./formCAD agents check` checks all of it, including the dock module's hashes. The logic is in `setup/agents.py`.

## Skills

Two skill packs live in `skills/` and are mirrored into `.claude/skills/` and `.agents/skills/`: `skills/formcad-driving` (using FormCAD: drafting, parts, assemblies, BIM, simulation, the dock, guiding a person and more, as sub-skills) and `skills/formcad-harness` (changing FormCAD: install and boot, extending the engine, kernel and mesher, freeze and ship, laws and logs, verify). Never edit the mirrors; edit `skills/` and run `agents sync`.

## The agent dock

The robot and terminal buttons at the top right (`agent-dock-claude`, `agent-dock-shell`), or Window, Agent Dock (Ctrl+J, Cmd+J on a Mac), open a panel at the bottom or the right of the window with a terminal and tabs that run Claude Code, Codex, Cursor, Antigravity, Grok Build, OpenCode and Ollama (`backend/app/services/agent_programs.py`). A program that is not installed shows its install line and an Install button, which runs the maker's installer in a new tab with the command shown. Each program tab reaches this window's engine at `POST /mcp` with a token made for that tab: it is good only for `/mcp`, it is passed in the program's environment (Antigravity, Grok Build and OpenCode read it from a config file in their own folder under the data folder, mode 0600), never on its command line, and it stops working when the tab closes. A plain terminal gets no token. Tabs start in the projects folder. The Ollama tab gets no MCP token: it runs `ollama run` with the model chosen for Ollama in Preferences, Assistant, or `ollama list` when none is chosen. The panel is the shared agent dock module 2.3.1 of the form family, `frontend/src/dock/`, kept byte for byte; FormCAD's adapter is `frontend/src/agent-dock.ts`. On Android the dock's terminals are not available; agents run through Termux instead (see [[Android]]).

## The Assistant panel

Since v0.67.0 an Assistant panel changes the drawing with FormCAD's own commands through a language model the person chooses (OpenCode, OpenCode Go, Anthropic, OpenAI, xAI, Google, OpenRouter, Ollama, LM Studio or a custom OpenAI-compatible provider). It is off until turned on in Preferences, Assistant, and keys stay in the system's secret store (`backend/app/services/providers.py`, `backend/app/routers/assistant.py`).

## Gotchas

- `agents install` runs the real `claude mcp add`; never run it in an automated job without stand-ins.
- formcompiler's family spec build reads `agents/manifest.json`. At v0.68.0 it reported that the manifest does not follow the family schema (the manifest's `app` is `formcad` while the registry name is `formCAD`), so FormCAD's agent counts were left out of the family index. The fix belongs in a code change, not in this wiki.
