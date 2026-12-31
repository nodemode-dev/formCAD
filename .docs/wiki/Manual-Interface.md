# The window, menus and shortcuts

How to find and run everything in FormCAD. Part of the [[User-Manual]].

## Three ways to run a command

1. **The menus** (below).
2. **The command line** at the bottom: type a command name (case does not matter), press Enter, answer the prompts. Window, Command Line (Mod+9) shows or hides it; Window, Command History (F2) shows what was typed. Tools, Customize, Edit Command Aliases... sets your own short names.
3. **Search Commands...** (Mod+K or Shift+Mod+P): type part of a name and pick it.

Every command in the menus is the same command the command line, scripts and agents run. Help, Command Reference (F1) explains each one.

## The menus

| Menu | What is in it |
| --- | --- |
| File | New, New from Template..., Open, Open Recent, Close, Close All, Save, Save As, Default Save Format (DXF or DWG, version 2000 to 2018), Import..., Export..., Export to PDF..., Print... (Mod+P), Plot Preview, Batch Publish..., Sheet Books to PDF..., Sheet Set Manager, Page Setup Manager..., Plotter Manager..., Plot Style Manager..., Drawing Utilities (Audit, Recover..., Drawing Recovery Manager...). On Android also Save a Copy to the Device... and Share... |
| Edit | Undo, Redo, Cut, Copy, Copy with Base Point (Shift+Mod+C), Cut with Base Point, Paste, Paste as Block (Shift+Mod+V), Paste to Original Coordinates, Clear (Delete), Select All, Quick Select..., Find..., Interface Language... |
| View | Regen, Regen All, Redraw, Zoom (Realtime, Window, Previous, In, Out, All, Extents, Object), Pan (Realtime, Left, Right, Up, Down), Named Views..., Viewports, Attribute Display, Show Annotative Objects, 3D View, Mouse Navigation, Render, ViewCube, UCS icon, Interface Theme, Interface Size, Accessibility, Use the Desktop's Titlebar (Linux) |
| Insert | Block..., DWG Reference..., Raster Image Reference..., PDF Underlay..., Import PDF..., Data Link..., Layout, Image Reference..., Table... |
| Format | Layers..., Layer Tools, Layer States Manager..., Color..., Linetype..., Lineweight..., Plot Style..., Text Style..., Dimension Style..., Table Style..., Multileader Style..., Multiline Style..., Point Style..., Units..., Drawing Limits, Thickness, Scale List..., Rename... |
| Draw | Line, Polyline, 3D Polyline, Multiline, Construction Line, Ray, Circle, Arc, Ellipse, Rectangle, Polygon, Donut, Spline, Helix, Revision Cloud, Point, Center Mark, Center Line, Break Line, 2D Solid, Wipeout, Region, Boundary..., Hatch..., Gradient..., Table..., Text, Block |
| Modify | Properties, Match Properties, Erase, Copy, Mirror, Offset, Array, Move, Rotate, Scale, Stretch, Lengthen, Trim, Extend, Break, Break at Point, Join, Chamfer, Fillet, Blend, Explode, Delete Duplicate Objects, Flatten Objects, Copy Nested Objects, Change Space, Object, Clip, 3D Operations, Deform, Solid Editing, Annotative Object Scale |
| Annotate | Dimension (every dimension type, leaders, tolerance, inspection, dimension tools) and Drawing (sheets, views, sections, details, balloons, bills of materials, hole and revision tables) |
| Model | Direct (push or pull, draw on faces, move, round, paint, tape measure, components, section box, walk, match a photo), Sketch, Parametric (geometric and dimensional constraints), Part, Solid, Assembly, Curve, Surface, Form, Mesh, Graph |
| Engineer | Simulate, Generate, Manufacture, Produce (weldments, molds, toolbox, inspection, cost), Routing, Electronics |
| Tools | Preferences..., Drafting Settings..., Cycle Isometric Plane (F5), Inquiry (Distance, Radius, Angle, Area, Region/Mass Properties, Volume, List, ID Point, QuickCalc, Set Variable), Quick Select..., Draw Order, Group, Ungroup, Drawing Standards..., Isolate, Block Editor, Open Xref, in-place editing, Customize (Your Own Size Tables... is in it), Extra Tools, Count, Compare Drawings..., Data Extraction..., LISP Console..., Load Application..., Run Script..., Macro Recorder..., 3D Navigation Preferences |
| Window | Tool Sets, Tool Names, Properties Inspector, Layers Palette, QuickCalc, Quick Properties, Reference Manager, File Tab, Status Bar, Command Line, Command History, In-window Menu Bar, Agent Dock, Hide Palettes, Reset Palettes, Reset Panel Layout, Workspace, Home, Layer Manager..., Blocks, Parameters Manager, Jobs, Vault, Team |
| Help | Manual, Command Reference, Search Commands..., Guided (New to CAD, I Know CAD, Off, Show me around), Learn by Doing, Open Sample, Report or Review... (writes a fault or a review as an issue; your browser opens, and you send it there), Check for Updates... (says whether a newer FormCAD is out and how your copy gets it), About FormCAD |

Realtime pan and zoom work in drawings and in 3D: drag with the left button to pan, or up and down to zoom. Esc, Enter or a right click ends it.

The workspace chapters ([[Workspaces]]) explain the Model and Engineer menus in depth.

## Keyboard shortcuts

Mod is Cmd on a Mac and Ctrl on Windows and Linux.

| Keys | Command |
| --- | --- |
| Mod+N, Mod+O, Mod+S, Shift+Mod+S, Mod+W | New Drawing..., Open..., Save, Save As..., Close |
| Mod+P | Print... |
| Mod+Z, Shift+Mod+Z or Mod+Y | Undo, Redo |
| Mod+X, Mod+C, Mod+V, Mod+A | Cut, Copy, Paste, Select All |
| Shift+Mod+C, Shift+Mod+V | Copy with Base Point, Paste as Block |
| Delete | Clear (erase the selection) |
| Mod+K or Shift+Mod+P | Search Commands... |
| Mod+, | Preferences... |
| Mod+1, Mod+3, Mod+8, Mod+9 | Properties Inspector, Tool Sets, QuickCalc, Command Line |
| Mod+=, Mod+-, Mod+0 | Interface Size: larger, smaller, actual size |
| Ctrl+J (Cmd+J on a Mac) | Agent Dock |
| F1 | Command Reference |
| F2 | Command History |
| F3 | Object Snap |
| F5 | Cycle Isometric Plane |
| F7 | Grid |
| F8 | Ortho Mode |
| F9 | Snap Mode |
| F10 | Polar Tracking |
| F11 | Object Snap Tracking |
| F12 | Dynamic Input |

The F keys also have buttons in the status bar. Tools, Drafting Settings... sets their details.

With the 3D view focused:

| Keys | What it does |
| --- | --- |
| Arrow keys, Shift with an arrow key | orbit, pan |
| + and - | zoom |
| 1 to 7 | front, back, left, right, top, bottom and isometric view |
| Home | fit the model |
| Esc | clear the selection or leave the tool |

View, Mouse Navigation (or Preferences, 3D Navigation) offers six ways to orbit, pan and zoom with the mouse, turns the wheel direction round and says whether the wheel zooms towards the cursor. A 3D mouse is connected in Preferences, 3D Navigation; it has not been tested with real hardware.

## Tools

The tools of a workspace stand above the drawing in named groups. Click a group's name for everything in it. Window, Tool Names changes to icons down the side.

The workspace follows the document in front. A workspace you choose by hand is remembered for that document, and the lock beside the workspace name keeps one for all.

## Panels

The dock at the side shows the panels that fit the workspace. **More Panels** at its foot lists all others by group: tick one to keep it in this workspace. Drag a panel by its grip to move it. Each workspace keeps its own arrangement. Window, Hide Palettes hides them all; Reset Palettes and Reset Panel Layout put them back. The most used ones:

- **Properties Inspector** (Mod+1): the selected objects' properties, editable; Quick Select from its header.
- **Layers Palette** and **Layer Manager...**: layers with on, freeze, lock, colour and linetype.
- **Tool Sets** (Mod+3): the current workspace's tools as buttons.
- **Jobs**: long computations (studies, toolpaths, renders) with progress and Cancel.
- **Outliner**: bodies, groups, components, scenes, sun and section boxes of a 3D model.
- **Team**: several people in one document (see [[Manual-Teamwork]]).
- **Knowledge**: folders of your own documents the Assistant can search (see [[Manual-Agents-and-Assistant]]).
- Each workspace adds its own panels (feature tree, mates, studies, CAM setups, boards, the BIM model and more).

## Finding things

Ctrl+K or the magnifier searches commands, typed command names, every setting and the manual. Other words work too: dark mode, delete, lost backup. A grey row says why it is not possible now.

## Guided

<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/nodemode-dev/formCAD/main/docs/images/formCAD-guided-dark.webp"><img src="https://raw.githubusercontent.com/nodemode-dev/formCAD/main/docs/images/formCAD-guided-light.webp" alt="The Guided card while the Move command runs"></picture>

A card beside the drawing that helps while you work. In a narrow window it lies over the drawing and starts folded to its title line. It is off until you turn it on in Preferences, Guided, in Help, Guided, or with the Guided button of the start page.

| Choice | What the card shows |
| --- | --- |
| New to CAD | what the tool under the pointer does, in plain words, and what the running command wants next |
| I know CAD | a smaller card: the name to type and its short forms, the place in the menus, the keys |

Type what you want to do in your own words, in any language FormCAD speaks, such as round corner, and pick a row: a frame marks the button, or the menu that holds it. Small slips of typing are forgiven. **Use it** starts the tool. **Show me around** leads through the parts of the window. The card itself changes no drawing. An agent you run can use the same card to show you something; the card then says so.

## Touch

One finger moves the drawing or turns the model, two fingers zoom. While a command asks for a point, drag: the point sits above your fingertip and is set when you lift it. Done ends a step, Cancel stops it. Tried with a simulated phone and tablet, not on real devices.

## Home

Window, Home (or the Home button beside the file tabs) shows recent files, ten courses with short lessons under Learn by doing, the sample drawings and the three demos: a dimensioned floor plan, a parametric plate and a node graph. **Team** there opens the Team panel, so you can join a project without a document.
