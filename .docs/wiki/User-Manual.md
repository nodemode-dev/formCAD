# FormCAD user manual

This manual is for the person using FormCAD. It explains the window, the menus, the shortcuts, files and output, settings, the Assistant and agents, and FormCAD on Android, with labels exactly as the app shows them. Each workspace (drafting, parts, assemblies, BIM and the rest) has its own chapter page, listed below. The full reference, with every command name and every limit, is `docs/MANUAL.md` in the repository; these pages follow it and point to it.

## What FormCAD is

FormCAD is a CAD studio on your own computer: 2D drafting, parametric parts, NURBS surfaces and subdivision forms, assemblies and motion, drawing sheets, manufacture and 3D printing, simulation, generative design, electronics, routing, BIM, a node graph and automation. A project is one .fcad file that holds everything; undo and redo cover all of it. There is no account, and nothing is sent anywhere unless you ask for it: an Install or Download button, an online service you turned on, or a team server you joined.

## The window at a glance

| Part | What it does |
| --- | --- |
| Title bar | menus (in the macOS menu bar on a Mac), the document's name, and Preferences |
| File tabs | one tab per open document; the Home button and New beside them |
| Tools | the tools of the current workspace in named groups above the drawing; click a group's name for all of them. Window, Tool Names changes to icons down the side |
| Drawing area | the 2D canvas or the 3D view, with the ViewCube and UCS icon |
| Panels | the dock at the side shows the panels that fit the workspace; More Panels at its foot lists the others |
| Command line | type any command name and answer its prompts |
| Status bar | drawing aids (snap, grid, ortho, polar, object snap, tracking, dynamic input), install buttons for the kernel and workers |
| Agent dock | terminals, agent programs and the Assistant (Window, Agent Dock) |

## Workspaces

Window, Workspace switches between **Drafting**, **Part**, **Assembly**, **Surface**, **Form**, **Drawing**, **Graph**, **Manufacture**, **Simulate**, **Render**, **Electronics** and **BIM**. A workspace changes the tools and panels; every command stays available from the menus and the command line. The workspace follows the document in front: a part opens in Part, an assembly in Assembly, a building in BIM. The lock beside the workspace name keeps one workspace for every document.

## The manual's pages

**Using the window and files**

- [[Manual-Interface]] · the menus, the command line, the command search, the status bar aids, panels and every shortcut
- [[Manual-Files-and-Output]] · new, open, save, formats, DWG and DXF, import and export, plotting, printers and print servers, publishing
- [[Manual-Settings]] · every section of Preferences
- [[Manual-Teamwork]] · several people in one document, history, and the vault on a server
- [[Manual-Agents-and-Assistant]] · the Assistant, the agent dock, connecting agents, macros and the trust rules
- [[Manual-Android]] · FormCAD on Android tablets, phones, Chromebooks and Samsung DeX

**Workspace chapters**

- [[Workspaces]] · the overview
- [[Workspaces-Drafting-and-Output]] · drafting, blocks, layouts, plotting, interchange
- [[Workspaces-Parts-Surfaces-and-Meshes]] · parts, sheet metal, surfaces and forms, meshes and plastic, weldments and molds, toolbox
- [[Workspaces-Assemblies-Drawings-and-Vault]] · assemblies, joints and motion, drawings, inspection, the vault
- [[Workspaces-Manufacture-and-Render]] · manufacture and print, render and animation, costing
- [[Workspaces-Simulation-and-Generative-Design]] · simulation, flow, topology and generative design
- [[Workspaces-Electronics-and-Routing]] · schematics, boards, harnesses, tubes
- [[Workspaces-Graph-and-Automation]] · the graph, LISP, scripts, macros, plugins
- [[Workspaces-BIM]] · the BIM studio

## Desktop and browser differences

| | macOS | Windows | Linux | Browser build |
| --- | --- | --- | --- | --- |
| Menus | in the system menu bar only | in FormCAD's own title bar | in FormCAD's own title bar, or under the desktop's title bar (View, Use the Desktop's Titlebar) | in the window |
| 3D kernel, mesher, BIM worker | install on first use | install on first use | install on first use | the kernel and the IFC reader run in the tab; the mesher is desktop only (manual chapter 26). For the BIM worker on the desktop see manual chapter 25.1 first |
| Printing to a printer | untested in v0.68.0 | untested in v0.68.0 | tested with CUPS and IPP | not available |
| Joints and motion | not on an Intel Mac | yes | yes | see chapter 26 |

## Common tasks

New here? Home has ten courses under Learn by doing, one for each trade, with 27 short lessons. Each opens a real document, goes on when you have done the step, shows the move or does it for you, and continues where you left it. For your own drawings turn on **Guided** in Help: a small card explains each tool, says what comes next and points at what you look for. It has a shorter form for people who know CAD from another program (see [[Manual-Interface]]).

1. **First drawing.** File, New (Mod+N). Type `line`, click two points, press Enter. Type `circle`, then `dimdiameter` to dimension it. File, Save (Mod+S) writes a .fcad file.
2. **First part.** Install the kernel (the status bar's Install kernel button). Make a new part from Home, choose Start Sketch and a plane, draw a rectangle, finish the sketch, then Extrude. The feature tree shows it; open any feature to change it. Or draw on the ground in the 3D view and pull the area up with Push or Pull.
3. **A drawing sheet from the part.** Annotate, Drawing, New Sheet, then Base View and projected views; dimension and add a title block.
4. **Send a PDF.** File, Export to PDF..., or File, Print... (Mod+P) and choose a PDF device.
5. **Open a DWG from someone else.** File, Open... (Mod+O) and pick the .dwg; see [[Manual-Files-and-Output]] for what is kept.
6. **Let an agent help.** Window, Agent Dock, then the Claude Code tab; or turn on the Assistant in Preferences, Assistant.
