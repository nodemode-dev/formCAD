# Architecture

## The pieces

FormCAD is one engine with several faces. The engine owns state; every face (the window, the command line, MCP, the control protocol, macros) sends it commands and draws or reports what comes back.

| Piece | Where | Job | Page |
| --- | --- | --- | --- |
| Interface | `frontend/` | vanilla TypeScript, Vite and three.js; renders engine state and dispatches commands | [[Interface]] |
| Engine | `backend/` | Python and FastAPI; owns every document, command and geometry record | [[Engine]] |
| Kernel worker | `kernel/` | a separate OpenCascade program; talks JSON lines on stdio | [[Workers]] |
| Mesher | `mesher/` | a separate Netgen program for simulation meshes | [[Workers]] |
| BIM worker | `bim/` | a separate IfcOpenShell program for IFC, IDS and BCF | [[Workers]] |
| DWG tools | `dwg/` | build and notices for the GPL LibreDWG converters, run as separate processes | [[Workers]] |
| Desktop shell | `src-tauri/` | Tauri 2 window, splash, title bar; starts the frozen engine from its `engine` resource folder | [[Desktop-Shell]] |
| Android shell | `android/` | Kotlin WebView app; the engine runs in process under Chaquopy | [[Android]] |
| MCP server and skills | `backend/app/automation/`, `skills/`, `agents/manifest.json` | MCP over stdio and HTTP, two skill packs, the agent dock | [[Agents-and-MCP]] |
| Team server | `backend/app/team/`, `frontend/src/live/` | hosts shared documents, from the window or as its own process; every copy keeps a full engine | [[Live-Editing]] |
| Browser build | `frontend/src/web/`, `backend/app/web/`, `setup/build_web.py` | the engine, the kernel and the IFC reader in WebAssembly, kept for use without a network by a service worker | [[Workers]] |
| Setup scripts | `setup/`, `formCAD`, `formCAD.bat` | install, boot, freeze, desktop, doctor, test, agents | [[Getting-Started]] |

## Top-level folders

| Folder | What lives there |
| --- | --- |
| `frontend/` | the interface; `frontend/src/app.ts` is the composition root |
| `backend/` | the engine; `backend/formcad_engine.py` is the entry for the server, the CLI and the freeze |
| `kernel/`, `mesher/`, `bim/` | worker programs, each with its own requirements, lock and HASHOUT log |
| `dwg/` | LibreDWG archive notices, source offer and log (built by `setup/build_dwg`) |
| `src-tauri/` | desktop shell (Rust) |
| `android/` | Android shell (Gradle, Kotlin) |
| `setup/` | every install, boot, freeze, build and check script, with `.bat` twins |
| `skills/`, `.claude/skills/`, `.agents/skills/` | the agent skill packs and their mirrors |
| `agents/` | `agents/manifest.json`, written by `./formCAD agents sync` |
| `apps/` | registry data copied to formportal (`apps/form-app.json`, `apps/products-row.json`) and formcompiler (`apps/formCAD.json`) |
| `docs/` | the manual, format contracts (`docs/GRAPH_FORMAT.md`, `docs/ASSEMBLY_SCHEMA.md`, `docs/NODE_SDK.md`), `docs/TESTING.md`, `docs/RELEASE.md` |
| `demo/`, `demos/` | three no-install browser demos over recorded engine sessions |
| `fixtures/` | sample documents used by tests and demos |
| `e2e/` | Playwright browser tests |
| `release/` | the dry run, SBOM generator, signing scripts and the formai-binaries mirror |
| `assets/` | repository art (the README icon) |

## The rules of the split

- The interface never owns geometry. It asks the engine and draws what it gets back.
- The engine never imports the B-rep libraries. Solid work is a request to the kernel worker, one JSON object per line.
- Routers are mounted in one place, the `ROUTERS` list in `backend/app/main.py`.
- Commands are registered modules under `backend/app/cmd/commands/`. A command registered once appears in the menus, the command catalogue, the CLI and the MCP tool list.
- Records for each workspace (parts, studies, setups, boards) live in the document, so undo, redo, save and reopen need no special cases.

## Why separate programs

The OpenCascade kernel and the mesher are under the LGPL. Running them as separate programs the user can replace keeps the app itself Apache-2.0. The BIM worker and the DWG tools are GPL programs, so they too live outside the engine and are downloaded only when the user asks. See [[Licensing-and-Data-Provenance]].

## The engine's folders (selection)

`backend/app/doc` the drawing database and the .fcad container · `backend/app/cmd` the command pipeline · `backend/app/part` the feature tree · `backend/app/assembly` and `backend/app/mates` assemblies · `backend/app/sheetmetal` · `backend/app/graph` · `backend/app/vault` · `backend/app/render` · `backend/app/cam` and `backend/app/cam3d` · `backend/app/sim`, `backend/app/simnl`, `backend/app/topo`, `backend/app/flow` · `backend/app/gen` · `backend/app/ecad`, `backend/app/pcb`, `backend/app/schem` · `backend/app/bim` and `backend/app/building` · `backend/app/structure` · `backend/app/review`, `backend/app/site`, `backend/app/concept`, `backend/app/systems`, `backend/app/electrical`, `backend/app/perform` the other areas of the BIM studio · `backend/app/interchange` file formats · `backend/app/sheetset` and `backend/app/standards` · `backend/app/team` shared documents · `backend/app/automation` the CLI, MCP, control protocol, macros and plugins. [[Engine]] has the full map.

## Data flow of one command

1. The interface (or a script, macro or agent) sends a command name and its arguments to the engine on 127.0.0.1. Every `/api` route needs the window key that only the window holds; MCP clients use the session token, which reaches `/mcp` alone (`backend/app/core/window_key.py`, `backend/app/core/guard.py`).
2. The guard decides whether this caller may run it: macros and agents are a lower trust class and some commands are barred for them (`backend/app/cmd/barred.py`).
3. The runner (`backend/app/cmd/runner.py`) applies the registered command (`backend/app/cmd/registry.py`) to the document inside one undo step. Solid work goes to the kernel worker as JSON lines.
4. The engine publishes an event on its `/api/events` WebSocket (`backend/app/routers/events.py`).
5. The interface (`frontend/src/io/events.ts`) receives it and patches only the nodes that changed.
6. In a shared document the change also goes to the team server as a short list of operations, before it is final, so a change to something another person holds is refused with nothing done (`backend/app/team/live.py`).

On the desktop the shell starts the frozen engine on a free port and gives the window its keys; on Android the shell starts the same engine in process; in the browser build the engine runs in a WebAssembly worker (`frontend/src/web/engine-worker.ts`).
