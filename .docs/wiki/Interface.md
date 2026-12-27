# Interface

The interface is the vanilla TypeScript and Vite program in `frontend/`. It owns no geometry and no document state that the engine does not also have: it asks the engine, draws what comes back, and sends commands. The 2D drawing is painted on a WebGL2 canvas of its own, the 3D view uses three.js, and every workspace adds its panels, menus and tools through a registration module. The same build runs in the desktop shell, in a browser against the dev engine, in the Android WebView and, with a separate Vite config, as a fully static browser app.

## Layout

| Path | What lives there |
| --- | --- |
| `frontend/src/main.ts` | boot: imports every `register` module, then starts the app |
| `frontend/src/app.ts` | the composition root: the shell markup (title bar, tabs, rail, stage, dock, command line, status) and the host elements other modules mount into |
| `frontend/src/ui/shell-part1.ts`, `frontend/src/ui/shell-part2.ts`, `frontend/src/ui/shell-part3.ts` | shell sections registered on the composition root |
| `frontend/src/ui/commands.ts`, `frontend/src/ui/menu-spec.ts`, `frontend/src/ui/command-line.ts` | the interface's command table, the menus and the command line |
| `frontend/src/ui/dock.ts`, `frontend/src/ui/dock-sets.ts` | `registerDockPanel`, the panel dock; which panels each workspace shows, and the groups of More Panels |
| `frontend/src/ui/tool-bar.ts`, `frontend/src/ui/tool-sets.ts` | the row of named tools and its groups per workspace |
| `frontend/src/ui/workspace-follow.ts` | the workspace that follows the document, and the lock |
| `frontend/src/ui/guide/` | the courses' card and pointer; the lessons themselves are in `backend/app/demos/courses/`; in `guided/` the card of Guided, which agents reach through `frontend/src/agent-window.ts` |
| `frontend/src/touch/` | gestures, the button bar and the layout for phones and tablets |
| `frontend/src/ui/typed/` | windows that typed commands ask for, and dialogs of LISP routines |
| `frontend/src/p16/plan-view.ts` | the flat plan of a storey beside the 3D view |
| `frontend/src/direct/` | direct modelling: the drag tools, the Outliner, photo matching and Walk |
| `frontend/src/live/` | the Team panel, the strip and other people's pointers |
| `frontend/src/sheetset/` | the panels for sheet sets and drawing standards, and PDF import |
| `frontend/src/io/api.ts`, `frontend/src/io/events.ts`, `frontend/src/io/window-key.ts` | HTTP client, the `/api/events` WebSocket, the window key |
| `frontend/src/io/android.ts` | Save a Copy to the Device and Share, present only in the Android shell |
| `frontend/src/canvas/` | the WebGL2 drafting canvas: renderer, batching, tessellation, picking, overlays |
| `frontend/src/view3d/` | the three.js 3D view: viewport, layers for bodies, curves, surfaces and analysis, mouse presets (`nav.ts`) and the 3D mouse (`puck.ts`) |
| `frontend/src/part/`, `frontend/src/sheet/`, `frontend/src/draw/`, `frontend/src/graph/`, `frontend/src/p10/` to `frontend/src/p16/`, `frontend/src/an1/`, `frontend/src/u8/` | workspace modules, each with a `register.ts` |
| `frontend/src/dock/` | the family's shared agent dock module (version 2.3.1), kept byte for byte; `frontend/src/dock/CONTRACT.md` states what an engine must provide |
| `frontend/src/agent-dock.ts` | FormCAD's adapter for the shared dock (tabs, OpenCode and Ollama, the Grok Build label) |
| `frontend/src/ui/i18n/` | `keys.ts`, `langs.ts`, per-language tables under `frontend/src/ui/i18n/tables/`, and in `messages/` the lists of every engine prompt, refusal and report, matched by `match.ts` |
| `frontend/src/ui/platform.ts` | reads `window.__FORM_PLATFORM__` from the Android shell and sets the desktop, tablet or phone layout |
| `frontend/src/styles/tokens.css` | colour, spacing and z-index tokens |
| `frontend/src/ui/icons.ts` | inline `currentColor` SVG icons |
| `frontend/src/web/` | the WebAssembly engine worker, the host and the service worker (`sw.js`) for the static browser build |
| `frontend/vite.config.ts`, `frontend/vite.web.config.ts` | dev server on 5290 (preview 5291), and the static build on 5292 |
| `frontend/tests/unit/` | vitest unit tests |
| `frontend/HASHOUT_LOG.md` | the interface's decision log |

## How it works

`main.ts` imports each workspace's `register.ts` for its side effects; each one adds commands, menu entries, tools and dock panels. `app.ts` mounts the shell once and hands out host elements; panels render once and patch in place on engine events.

In development Vite serves on 127.0.0.1:5290 with `strictPort` and `host: false`, and proxies `/api` (including WebSockets) to the engine on 8290 (`FORMCAD_BACKEND_PORT` changes it). The dev server reads `session.token` from the engine's data folder and stamps it on proxied requests and into the page, so the window can call the engine. In the desktop app the shell injects the key and token instead (see [[Desktop-Shell]]).

`langs.ts` lists 30 language codes: English, the source, plus 29 translated tables (Arabic is right to left; `es-MX` and `fr-CA` fall back to their parent). Strings are looked up by key; `python3 setup/i18n.py check` fails any table that is missing a row. The engine speaks English; the interface shows its messages translated where a table has them. After changing a message in the engine run `python3 setup/messages.py build` and commit the lists. A text without a translation is shown in English.

## The contract

1. Render once, then patch in place. Reserve space before content arrives. No DOM flash, flicker or re-render; check UI changes under 4x CPU and network throttling.
2. Colours, spacing and z-index come from tokens only. Icons are inline `currentColor` SVG from `frontend/src/ui/icons.ts`. No icon libraries.
3. The interface never computes geometry that the engine owns. New behaviour is a registered engine command plus a panel or tool that calls it.
4. A new workspace module adds a `register.ts` and one import line in `frontend/src/main.ts`; dock panels go through `registerDockPanel`, and a panel that belongs to a workspace is listed in `DOCK_SETS`. A panel never reveals itself or switches the workspace when a document opens; `workspace-follow.ts` does that and respects the lock.
5. Do not edit `frontend/src/dock/`: it is the shared module, hash-checked by `./formCAD agents check`. App-specific behaviour goes in `frontend/src/agent-dock.ts`.
6. A new string that a panel shows needs a key and a row in every table at once.
7. Log decisions in `frontend/HASHOUT_LOG.md` in the same change.

## Gotchas

- About 1,000 strings that panels pass to `t()` are not keys yet (Studies, BIM, sheet metal, machining, vault, graph and others) and stay English, as the interface log records for v0.67.0.
- Vite's port is strict: if 5290 is taken the dev server stops instead of moving. `./formCAD doctor` reports busy ports.
- `npm run build` runs `tsc --noEmit` first, so a type error fails the build (CI runs both).

## Related

[[Architecture]] · [[Engine]] · [[Desktop-Shell]] · [[Android]] · [[Agents-and-MCP]]
