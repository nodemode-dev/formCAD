<p align="center">
  <img src="assets/app-icon/formCAD-256.png" width="128" height="128" alt="FormCAD icon">
</p>

<h1 align="center">FormCAD</h1>

<p align="center">
  <b>CAD; the CAD studio of the Form family.</b><br>
  2D drafting, parametric parts, NURBS surfaces and automation on an OpenCascade engine,<br>
  on your own computer with no account. Agents drive it over MCP.
</p>

<p align="center">
  <img alt="version 1.4.0" src="https://img.shields.io/badge/version-1.4.0-eef0f4?style=flat-square">
  <img alt="TypeScript" src="https://img.shields.io/badge/TypeScript-Vite-3178c6?style=flat-square&logo=typescript&logoColor=white">
  <img alt="Python" src="https://img.shields.io/badge/Python-FastAPI-3776AB?style=flat-square">
  <img alt="Tauri 2" src="https://img.shields.io/badge/Tauri-2-2f7bf5?style=flat-square">
  <img alt="License: Apache-2.0" src="https://img.shields.io/badge/license-Apache--2.0-3a3a3a?style=flat-square">
  <a href="https://github.com/nodemode-dev/formcompiler/releases?q=formCAD-v&expanded=true"><img alt="Status: Live, with the released versions behind this badge" src="https://img.shields.io/badge/status-Live-2ea043?style=flat-square"></a>
</p>

<p align="center">
  <a href="https://formai.tools/"><b>Download FormCAD on formai.tools</b></a> ·
  <a href="#run-it-from-source">Run it from source</a>
</p>

<br>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/formCAD-part-dark.webp">
    <img src="docs/images/formCAD-part-light.webp" alt="A plate with a hollow boss, bolt holes, a pocket and rounded corners in the 3D view, with its feature tree on the right" width="100%">
  </picture>
  <br>
  <sub>A plate built from sketches, a draft, a shell and holes, with its feature tree beside the 3D view.</sub>
</p>

<p align="center">
  <a href="#features">Features</a> ·
  <a href="#everything-in-the-box">In the box</a> ·
  <a href="#built-for-agents">Agents</a> ·
  <a href="#under-the-hood">Under the hood</a> ·
  <a href="#download">Download</a> ·
  <a href="#run-it-from-source">Run from source</a>
</p>

<br>

<table>
  <tr>
    <td width="25%" valign="top"><h3>Drafting</h3>The full 2D floor: layers, layouts, blocks, sheet sets and plotting to PDF, PNG and SVG, to this computer's printers or to an IPP print server.</td>
    <td width="25%" valign="top"><h3>Parametric parts</h3>A feature tree with rollback on an OpenCascade kernel, and faces you push, pull and draw on with the mouse.</td>
    <td width="25%" valign="top"><h3>NURBS surfaces</h3>Blend and match surfaces to G2, then check the seams with zebra, curvature and deviation analysis.</td>
    <td width="25%" valign="top"><h3>Agent-ready</h3>The same engine from the window, the command line and an MCP server.</td>
  </tr>
</table>

<br>

## Features

<table>
  <tr>
    <td width="50%" valign="top">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="docs/images/formCAD-start-dark.webp">
        <img src="docs/images/formCAD-start-light.webp" alt="The start page with one button for each trade, from a 2D drawing to steel and rebar, and the lessons below" width="100%">
      </picture>
      <br><sub>The start page: one button for each trade.</sub><h3>A start for each trade</h3>Drafting, parts, buildings, PDF review, takeoff, civil, steel: each opens with its own tools and panels.
      <h3>Feature tree with rollback</h3>Open any feature, change its radius or depth, and the rest of the part rebuilds. A failed feature is marked with its reason and never silently changes the model.</td>
    <td width="50%" valign="top">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="docs/images/formCAD-drafting-dark.webp">
        <img src="docs/images/formCAD-drafting-light.webp" alt="A floor plan of three rooms with hatched walls, doors, furniture and dimensions in the drafting view" width="100%">
      </picture>
      <br><sub>A dimensioned floor plan in the drafting view.</sub><h3>Drafting by hand and by command</h3>Tools, typed commands, snaps, layers, blocks, hatches and dimensions, saved as DWG or DXF.
      <h3>Drawing sheets from the model</h3>Place base, projected, section and detail views in first or third angle on a layout. Views update when the part changes.</td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="docs/images/formCAD-graph-dark.webp">
        <img src="docs/images/formCAD-graph-light.webp" alt="The node graph editor with eight wired nodes that build a plate with bolt holes" width="100%">
      </picture>
      <br><sub>A solved node graph: plate, bolt-hole ring, boolean cut, mass and section.</sub><h3>Node graph</h3>Build geometry from wired nodes with data trees, preview it, bake it into the drawing, or run the graph headless from the command line.</td>
    <td width="50%" valign="top">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="docs/images/formCAD-building-dark.webp">
        <img src="docs/images/formCAD-building-light.webp" alt="A small house with a gable roof, windows and a door in the building workspace" width="100%">
      </picture>
      <br><sub>A house drawn with walls, doors, windows and a gable roof.</sub><h3>Buildings</h3>Draw walls, openings, floors and roofs of real types; plans, sections, sheets, schedules and quantities come from the same model.
      <h3>NURBS and analysis</h3>Loft, sweep, blend and match surfaces, then read continuity at the seams with zebra, curvature, draft and deviation.</td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="docs/images/formCAD-guided-dark.webp">
        <img src="docs/images/formCAD-guided-light.webp" alt="The Guided card beside a floor plan while Move runs: what to click next, what to type, which menu it is in, and a Show me where button" width="100%">
      </picture>
      <br><sub>Guided during the Move command.</sub><h3>Guided, for newcomers and for experts</h3>Say what you want to do, or type the name you know from another program. FormCAD names the tool, points at it on the screen and says what each step wants. Off until you turn it on.</td>
    <td width="50%" valign="top">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="docs/images/formCAD-assembly-dark.webp">
        <img src="docs/images/formCAD-assembly-light.webp" alt="A crank, rod and slider on a base plate in the 3D view, with ten parts in the assembly tree and the mates below" width="100%">
      </picture>
      <br><sub>A crank and slider, fully held by its mates.</sub><h3>Assemblies that move</h3>Mate parts face to face, drag them, run a motion study, find clashes and make the bill of materials and the exploded view.</td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="docs/images/formCAD-sheets-dark.webp">
        <img src="docs/images/formCAD-sheets-light.webp" alt="An A1 sheet with four elevations, two sections and a 3D view of a house, and the list of sheets on the right" width="100%">
      </picture>
      <br><sub>Elevations, sections and a 3D view on sheet A-102.</sub><h3>Sheet sets from the building</h3>Plans, sections, elevations, schedules and a drawing list, drawn from the model each time they are shown or published.</td>
    <td width="50%" valign="top">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="docs/images/formCAD-takeoff-dark.webp">
        <img src="docs/images/formCAD-takeoff-light.webp" alt="A PDF floor plan with three coloured floor areas, the outer wall, windows and doors measured, and their totals in a list" width="100%">
      </picture>
      <br><sub>Floors, walls, windows and doors measured on a PDF plan.</sub><h3>Review and takeoff on PDF</h3>Mark up drawings with clouds, callouts and measurements, then measure, count and price a plan down to the bid.</td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="docs/images/formCAD-steel-dark.webp">
        <img src="docs/images/formCAD-steel-light.webp" alt="A two-storey steel frame of columns, main beams and secondary beams with its base plates in the 3D view" width="100%">
      </picture>
      <br><sub>A two-storey steel frame with its connections.</sub><h3>Steel and rebar</h3>Members from the section tables, connections made and checked, bars and bending lists, shop drawings and machine files.</td>
    <td width="50%" valign="top">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="docs/images/formCAD-civil-dark.webp">
        <img src="docs/images/formCAD-civil-light.webp" alt="Ground with contours, an access road on a low bank with its stations, and a level pad for a house" width="100%">
      </picture>
      <br><sub>Ground, an access road and a pad for a house.</sub><h3>Civil</h3>Ground from survey points, roads with curves and side slopes, pads, parcels, drainage and the volumes of earth.</td>
  </tr>
</table>

## Everything in the box

<table>
  <tr>
    <td width="33%" valign="top"><h4>2D and 3D modelling</h4>Draw and modify · Dimensions · Blocks · Layouts and plotting · Sheet sets · Drawing standards · PDF import · Sketch constraints · Parts · Direct modelling: push and pull, draw on faces, components · Assemblies · Drawing views · Sheet metal · NURBS · Subdivision forms · Meshes</td>
    <td width="33%" valign="top"><h4>Engineering workspaces</h4>Weldments · Molds · Toolbox · Costing · Simulation · Generative design · Electronics · Harness and pipe routing · Manufacture · 3D print slicer · Renders · BIM: author buildings with element types, live drawing sets, data and schedules, clash checks, drawing review, takeoff from PDF to a priced bid, steel and rebar detailing, roads, parcels, grading, drainage and water supply, concept massing, sun and shadows, ducts, pipes and wiring with sizing, gbXML and EnergyPlus runs, federate IFC models, IDS checks, BCF issues</td>
    <td width="33%" valign="top"><h4>Formats</h4>Open and save: DXF, DWG, STEP, IGES, 3DM, STL, OBJ, PLY, 3MF, GLB, glTF, Parasolid text · Open: SVG, Parasolid, SAT, SAB, JT, SolidWorks, SketchUp, Revit, Grasshopper · Site: LandXML, LAS, LAZ, E57, GeoJSON, shapefile, GeoTIFF · BIM: IFC2X3, IFC4, IFC4X3 and IDS (see the note on IFC below), BCF 2.1 and 3.0 · Plots: PDF, PNG, SVG · Native: <code>.fcad</code></td>
  </tr>
</table>

**Opens files of**

- **AutoCAD** (`.dwg`, `.dxf`): drawings with layers, blocks, dimensions, hatches, layouts and 3D solids, and saves them again. Tested with 61 DWG files of the formats 2000 to 2018.
- **SolidWorks** (`.sldprt`, `.sldasm`, `.slddrw`): parts as solids with their configurations, simple parts with an editable feature list, assemblies with every part in its place, the lines of drawing sheets. Tested with 43 files, from the older file form and from versions 2017 to 2019.
- **Revit** (`.rvt`, `.rte`, `.rfa`): a project as a building model with levels, grids, types, parameters, rooms, views, schedules and sheets. Walls, doors, windows, floors, roofs, columns, beams and bars are editable where FormCAD's element matches the stored shape within 3 mm; everything else keeps its shape and data. Families come as meshes. Tested with nine projects of versions 2022 and 2024, not with families or templates.
- **SketchUp** (`.skp`): groups, components, layers, colours, loose lines and texts, as meshes in true size, with their pictures from files older than version 2021. Tested with 12 models of versions 6 to 21.
- **Rhino** (`.3dm`): curves, surfaces, solids, meshes, subdivision objects, blocks, texts and page windows; curves, surfaces, solids and meshes are saved again. Tested with 22 files of versions 5 to 9.
- **Grasshopper** (`.gh`, `.ghx`): the definition as a graph with its wires and values; components without an equal stay as placeholders, scripts are never run. Tested with 29 definitions.
- **Parasolid** (`.x_t`, `.x_b`) and **ACIS** (`.sat`, `.sab`): solids and sheet bodies. Tested with the solids inside the SolidWorks files above and with one SAT file; saving is Parasolid text only.
- **JT** (`.jt`): exact solids where the file has them, else the finest mesh, with part names, placements, units, colours, layers and wireframes; annotations as text. Tested with seven files of versions 8.0, 8.1, 9.5, 10.3 and 10.5; not saved.

Open formats such as STEP, IGES and IFC stand under Formats above. Manual chapter 4 says for each format what is left out.

**IFC in the installed app:** opening and saving IFC, IDS checks and clash checks need the BIM worker, a separate program. **Install BIM worker** in the BIM models panel downloads it once, about 100 MB. Authoring buildings, sheets and schedules works without it.

**Work together.** Several people edit one drawing, part or project at the same time over a server of your own, with presence, holds, undo of your own changes, offline work and history. Manual chapter 27 says how; it has been tested on one computer so far, not between computers.

**New to CAD?** Home has ten courses with 27 short lessons, one course for each trade. FormCAD checks each step, shows the move or does it for you. **Guided**, at the foot of Home and in the Help menu, helps with your own work: with *I am new to CAD* it explains in plain words, with *I know another CAD program* it answers to the names you already use.

## Built for agents

994 commands live in one registry; the window, the CLI and the MCP server all call the same ones. The MCP server offers 16 tools by default and 1012 with `--tools all`, once Preferences, Agents, Tools offered to agents is set to Full: the short list keeps an agent's context small, `formcad_search` finds every other command and tool by plain words, and `formcad_execute` runs it. With `formcad_guide` an agent shows a person the way: it finds the tool, puts a ring around it on the screen and writes the next step beside it, while the person does the work. `formcad_status` tells an agent whether the 3D kernel, the mesher and the BIM worker are installed and which folders it may use. An agent from outside asks you in the window before it changes a drawing (once, until FormCAD closes, or always) and asks apart before it writes a file.

```sh
./formCAD run mcp                              # MCP server on stdio for Claude Code, Codex, Cursor, Antigravity and Grok
./formCAD run mcp --check                      # its name, version and number of tools as one line of JSON
"[install folder]/formcad-engine" run mcp      # the same server from an installed app
./formCAD agents install [--dry-run]           # register that server with all five programs for this user
./formCAD agents sync | check                  # mirror skills/ into .claude/skills and .agents/skills, check the kit
python backend/formcad_engine.py commands      # print the command catalogue as JSON
python backend/formcad_engine.py info FILE     # JSON summary of a drawing, headless
python backend/formcad_engine.py graph run FILE.graph   # solve a node graph without the interface
python backend/formcad_engine.py standards STANDARD FOLDER   # check drawings against your office standard
python backend/formcad_engine.py perf          # time the everyday work on 100,000 lines
```

Agent rules are in [`AGENTS.md`](AGENTS.md); two skill packs live in [`skills/`](skills): `formcad-harness` and `formcad-driving`. A checkout already names the server for Claude Code ([`.mcp.json`](.mcp.json)), Cursor ([`.cursor/mcp.json`](.cursor/mcp.json)) and Codex ([`.codex/config.toml`](.codex/config.toml)); open the folder in any of them after `./formCAD install`.

**The agent dock** (the robot and terminal buttons at the top right, or Window, Agent Dock, or Ctrl+J; Cmd+J on a Mac) runs the real programs inside the window: a terminal, Claude Code, Codex, Cursor, Antigravity and Grok, each tab already connected to this window's engine over MCP with a token made for that tab and ended when the tab closes. A program that is not installed shows its install line and an Install button, which runs the maker's own installer in a new tab with the command shown and opens the program when it is done. The dock sits at the bottom or at the right, and stays beside the home screen when that is open.

## Under the hood

- **Interface:** vanilla TypeScript, Vite and three.js for the 3D view, with a WebGL2 drafting canvas.
- **Engine:** Python and FastAPI own every document, command and piece of geometry; the interface only renders and dispatches.
- **Kernel:** a separate OpenCascade 8 worker speaks JSON lines on stdio, so the app itself stays Apache-2.0.
- **Desktop:** a Tauri 2 shell around the engine as a sidecar; the same UI runs in a browser.
- **Scripting:** a LISP dialect, macros, Python macros in an isolated process and hashed plugins.
- **Clean room:** the drafting floor comes from a functional study, never from another product's code.

## What FormCAD sends over the network

FormCAD collects nothing about you and has no account and no telemetry. It makes a request outside your computer only in these cases, each one started or turned on by you:

- **Check for Updates** in the Help menu reads one small file of the newest [release](https://github.com/nodemode-dev/formCAD/releases) on GitHub, which holds its version number. The desktop app does the same at each start only when you say yes to its question, or turn on Look for a new version at start in Preferences, General. **Update** then downloads the new version from `dl.formai.studio`; it is installed only when its signature fits and you press Restart and update.
- **Install kernel**, **Install mesher**, **Install BIM worker** and the install of EnergyPlus download one archive each from the [formai-binaries](https://github.com/nodemode-dev/formai-binaries) releases on GitHub and check every file against the record the app ships. DWG needs no download: FormCAD reads and writes it itself.
- **Download** on a render environment fetches that one HDR file from Poly Haven (`dl.polyhaven.org`) and checks it against the catalogue the app ships. Three environments ship with the app and need no download.
- **The agent dock** shows the line that installs Claude Code, Codex, Cursor, Antigravity or Grok when one is missing. FormCAD runs that line only when you press Install, in a tab that shows it; that program's own installer then contacts its maker. A program you start in a tab then talks to its own service as it always does.
- **Get the rates of the day** in the currency window of the takeoff pulls one small file of the European Central Bank (`www.ecb.europa.eu`) after you agree in a window that says so. Nothing of your work is sent. You can type the rates instead.
- **Services you turn on yourself:** the Assistant's language model, the AI visualizer, a BCF server, the buildingSMART dictionary lookup and an IPP print server. Each is off until you name it or tick it.
- **A team server you join** receives the documents you share on it. It runs on a computer of yours; there is no hosted one.

**Report or Review** and **Send a review** send nothing: they open a new issue on GitHub in your browser with the text you saw, and you send it there or not. Nothing else is sent. The engine listens on 127.0.0.1 only. The one exception is a team server: it opens its own port on the address you give when you press Start hosting.

<!-- formbench:start -->
## FormBench

<p>
  <a href="https://formai.tools/benchmarks/formcad/">
    <picture>
      <source media="(prefers-color-scheme: dark)" srcset="https://formai.tools/benchmarks/formcad/score-dark.svg">
      <img src="https://formai.tools/benchmarks/formcad/score.svg" alt="FormCAD's current FormBench scores: Parity and Beyond" width="720">
    </picture>
  </a>
</p>

How FormCAD compares with what it replaces and with its open rivals, check by check: [formai.tools/benchmarks/formcad](https://formai.tools/benchmarks/formcad/). The picture always shows the newest scores.
<!-- formbench:end -->

## Download

| Platform | Download | Release |
|---|---|---|
| macOS | [Download FormCAD for macOS](https://formai.tools/get/formcad/macos) | [FormCAD releases on FormCompiler](https://github.com/nodemode-dev/formcompiler/releases?q=formCAD-v&expanded=true) |
| Windows | [Download FormCAD for Windows](https://formai.tools/get/formcad/windows) | [FormCAD releases on FormCompiler](https://github.com/nodemode-dev/formcompiler/releases?q=formCAD-v&expanded=true) |
| Linux | [Download FormCAD for Linux](https://formai.tools/get/formcad/linux) | [FormCAD releases on FormCompiler](https://github.com/nodemode-dev/formcompiler/releases?q=formCAD-v&expanded=true) |

**Portable (Windows and Linux):** put an empty file named `portable.txt` beside the FormCAD program or AppImage, or start it with `--portable`, and settings, sessions, autosaves and downloaded programs stay in the folder `FormCADData` beside it. The folder must be one you may write to.

**Another data folder:** start FormCAD with `--user-data-dir=FOLDER` and settings, sessions, autosaves and downloaded programs stay in that folder, on a drive you carry for example. Documents stay where you save them.

All FormCAD builds are compiled and released from [FormCompiler](https://github.com/nodemode-dev/formcompiler); this repo holds the source.

## Android

FormCAD runs on Android 14 and newer (64-bit Arm): tablets, Samsung DeX, Chromebooks and phones, with the desktop layout on a wide window with a mouse, touch-sized controls on a tablet and one column on a phone. The engine runs on the device under Chaquopy and the window is the same one the desktop shows. On Android FormCAD is a 2D drafting app: drafting, editing, annotation, blocks, layouts, DXF and plotting work. The modeling kernel, the mesher, the BIM worker and EnergyPlus stay on the desktop and say so, and features whose Python packages have no Android build say "Not available on Android". Claude Code, Codex, OpenCode and Grok Build can be started through Termux. The installer is the `android-arm64.apk` file of a [FormCAD release](https://github.com/nodemode-dev/formcompiler/releases?q=formCAD-v&expanded=true); to build it yourself, run `setup/build_android <version>`. Details in [android/README.md](android/README.md).

## Run it from source

Prefer it in your browser, or want to contribute? Run the web UI straight from this repo.

**Requires:** Node 22.12+ and Python 3.12+; Rust only for the desktop shell.

```sh
git clone git@github.com:nodemode-dev/formCAD.git
cd formCAD
./formCAD_oc_install     # engine venv and interface packages
./formCAD install-kernel # the OpenCascade worker, needed for 3D
./formCAD                # web UI at http://localhost:5290
```

`./formCAD desktop dev` opens the desktop window instead. On Windows use `formCAD_oc_install.bat` and `formCAD.bat`.

| Service | URL | Notes |
|---|---|---|
| Frontend | http://127.0.0.1:5290 | Vite dev server, strict port |
| Preview | http://127.0.0.1:5291 | `vite preview` of the built interface |
| Backend | http://127.0.0.1:8290 | FastAPI engine, loopback only, per-start token and Origin check |

Set `FORMCAD_DATA_DIR`, `FORMCAD_PORT` or `FORMCAD_KERNEL` in the shell to move the data folder, the engine port or the kernel worker.

**The whole app in a browser tab:** `python3 setup/build_web.py`, then `npx vite build -c vite.web.config.ts` in `frontend/`, gives `frontend/dist-web/`, a static folder that any web host can serve. The engine and the OpenCascade kernel run inside the tab in WebAssembly, so opened files stay on the user's computer and nothing needs installing. IFC files open there too, drawings are saved in the browser as you work, and after the first visit it starts without a network. Manual chapter 26 lists what stays desktop-only.

**Tests:** `./formCAD test` runs them all; `./formCAD test engine` (or `unit`, `workers`, `browser`, `scripts`) runs one layer. [`docs/TESTING.md`](docs/TESTING.md) says what each layer covers and what a test must do to be accepted.

**Demos:** open any of the three in a browser, with no install and no network. Each is the real window over a recording of the engine, so you can look, pan, zoom, pick and browse the panels, and anything that would change the document says the desktop app does it. [`demo/index.html`](demo/README.md) opens a dimensioned floor plan on an A3 sheet. [`demos/part/index.html`](demos/part/README.md) opens a parametric plate with its feature tree in the 3D view. [`demos/graph/index.html`](demos/graph/README.md) opens a node graph that drives a plate with a ring of bolt holes. The same three documents open from the home screen of the app.

**Status:** built and released for macOS, Windows and Linux. All 43 planned phases have landed, many as first versions.

**Contributing:** branch from `main`, keep changes to source here, and leave packaging and releases to formcompiler. See [`BRANCHING.md`](BRANCHING.md) and [`AGENTS.md`](AGENTS.md).

## Repository

`frontend/` the interface · `backend/` the engine · `kernel/` the OpenCascade worker · `mesher/` the Netgen mesher · `bim/` the IfcOpenShell BIM worker · `src-tauri/` the desktop shell · `setup/` install and boot scripts · `fixtures/` sample documents · `skills/` agent skill packs · `docs/` the manual and format contracts

Docs: [`.docs/wiki`](.docs/wiki) · Manual: [`docs/MANUAL.md`](docs/MANUAL.md) · Agents: [`CLAUDE.md`](CLAUDE.md), [`AGENTS.md`](AGENTS.md) · Contributing: [`CONTRIBUTING.md`](CONTRIBUTING.md), [`BRANCHING.md`](BRANCHING.md) · Conduct: [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md) · Security: [`SECURITY.md`](SECURITY.md)

<br>

---

## Maintainers

| Maintainer | Role |
|---|---|
| [@nodemode-ai](https://github.com/nodemode-ai) | Owner |
| [@gbarnai](https://github.com/gbarnai) | Co-owner |

Code owners are set in [`.github/CODEOWNERS`](.github/CODEOWNERS).

## License

FormCAD is licensed under the Apache License 2.0 ([`LICENSE`](LICENSE), SPDX `Apache-2.0`). Copyright 2026 NodeAgentc, Inc. Third-party notices: [`NOTICE.md`](NOTICE.md) (the ledger) and [`THIRD-PARTY-NOTICES.txt`](THIRD-PARTY-NOTICES.txt) (the full licence texts, shipped with the app).

<sub>The pictures are taken from the running app by `setup/make_pictures.py`: the demo documents, two lessons, sample files from `fixtures/`, and a house, a steel frame, a road and a marked plan made by the script. More of them are in [`docs/images`](docs/images).</sub>

<sub>AutoCAD, DWG, DXF, Revit, SOLIDWORKS, ACIS, SAT, SketchUp, Rhinoceros, Grasshopper, Parasolid and JT are trademarks or registered trademarks of their owners in the United States and/or other countries: Autodesk (AutoCAD, DWG, DXF, Revit), Dassault Systemes SolidWorks (SOLIDWORKS), Spatial (ACIS, SAT), Trimble (SketchUp), Robert McNeel & Associates (Rhinoceros, Grasshopper), Siemens (Parasolid, JT). FormCAD is not affiliated with or endorsed by any of them; the names describe file formats and compatibility only.</sub>
