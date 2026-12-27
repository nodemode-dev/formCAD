# FormCAD wiki

FormCAD is the CAD studio of the Form family, Apache-2.0, on your own computer with no account: 2D drafting, parametric parts, NURBS surfaces, assemblies, drawings, manufacture, simulation, electronics, BIM and automation. One Python engine owns every document and command; a vanilla TypeScript window renders it, a Tauri 2 shell wraps it on the desktop, and the same engine runs headless from the command line or through an MCP server for agents. Solid modelling, meshing and BIM run in separate worker programs that the app downloads on request. 994 commands live in one registry, and the MCP server lists 16 tools by default and 1012 with `--tools all`.

<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/nodemode-dev/formCAD/main/docs/images/formCAD-building-dark.webp"><img src="https://raw.githubusercontent.com/nodemode-dev/formCAD/main/docs/images/formCAD-building-light.webp" alt="A house in the building workspace, as a plan and in 3D"></picture>

**Current version:** v0.96.0 · **Stack:** vanilla TypeScript, Vite and three.js (interface), Python and FastAPI (engine), OpenCascade, Netgen and IfcOpenShell workers, Tauri 2 (desktop shell), Kotlin and Chaquopy (Android shell) · **Platforms:** macOS, Windows, Linux, Android (14 or later, arm64, 2D drafting only), web (a static browser build, see manual chapter 26)

## Status at a glance

| Area | State |
| --- | --- |
| 2D drafting, blocks, layouts, plotting to file, DXF | Stable, in daily use · see [[Workspaces-Drafting-and-Output]] |
| Parts, surfaces, assemblies, drawings (kernel worker) | Working, released on all three desktops · see [[Workers]] |
| Simulation, generative design, CAM, electronics, BIM | Working as first versions; the README says all 43 planned phases have landed, many as first versions |
| Plot to a printer or IPP print server (v0.68.0) | **In testing** · tested on Linux with a PDF printer only; Windows, macOS, ipps:// and physical printers are untested (CHANGELOG known issue) |
| Android (v0.67.0) | **In testing** · built as an experimental formcompiler extra; 2D only, no workers · see [[Android]] |
| Several people in one document | **In testing** · checked with several copies on one Linux computer, not yet between computers · see [[Manual-Teamwork]] and [[Live-Editing]] |
| SolidWorks, SketchUp, Revit, JT, Grasshopper, Parasolid and ACIS files | Working for the kinds listed in manual chapter 4 · see [[Manual-Files-and-Output]] |
| Browser build | Working · engine, kernel and IFC reader in WebAssembly, starts without a network after the first visit; desktop-only features listed in manual chapter 26 |
| Agents and MCP | Stable · 16 tools by default, stdio and HTTP · see [[Agents-and-MCP]] |
| Tests | Five layers (unit, engine, workers, browser, scripts) run in CI · see [[Development-Workflow]] |

## Where to go

- Using FormCAD: the [[User-Manual]], with [[Manual-Interface]] · [[Manual-Files-and-Output]] · [[Manual-Settings]] · [[Manual-Teamwork]] · [[Manual-Agents-and-Assistant]] · [[Manual-Android]]
- New machine or new contributor: [[Getting-Started]]
- How the parts fit together: [[Architecture]]
- Subsystems: [[Engine]] · [[Interface]] · [[Workers]] · [[Desktop-Shell]] · [[Android]] · [[Agents-and-MCP]] · [[Live-Editing]]
- What each workspace does: [[Workspaces]], with [[Workspaces-Drafting-and-Output]] · [[Workspaces-Parts-Surfaces-and-Meshes]] · [[Workspaces-Assemblies-Drawings-and-Vault]] · [[Workspaces-Manufacture-and-Render]] · [[Workspaces-Simulation-and-Generative-Design]] · [[Workspaces-Electronics-and-Routing]] · [[Workspaces-Graph-and-Automation]] · [[Workspaces-BIM]]
- Licences, workers and data provenance: [[Licensing-and-Data-Provenance]]
- Conventions, CI and branches: [[Development-Workflow]]
- Freezes, version sites and the release: [[Releasing]]
- Something broke: [[Troubleshooting]]

The full user manual is `docs/MANUAL.md` in the repository.

## Three facts worth knowing early

1. 3D work runs in a separate program, the kernel worker. Without it you still have 2D, meshes and the graph's non-solid nodes.
2. Macros and agents are trusted less than the window, by design.
3. FormCAD ships formulas and empty tables, not copies of standards. Your data is yours.

## Editing this wiki

The source of truth is the `.docs/wiki/` folder in this repository. Edit pages there on a `docs/*` branch and merge through a pull request. The `wiki` workflow (`.github/workflows/wiki.yml`) publishes the folder to the GitHub wiki on every push to main that touches `.docs/wiki/`, and can be started by hand. Direct edits in the GitHub wiki UI are overwritten by the next publish, so keep every change in the repository. The GitHub wiki must have one page created by hand once before the first publish, or the workflow stops and says so.

Changing a subsystem's contract means updating its page in the same pull request.

Formatting rule for every page: no emoji, no em dash (use the interpunct `·`, a comma, a colon or parentheses), real paths rather than abstract descriptions, versions written `v1.2.3` with dots.
