---
name: interchange-and-electronics
description: Opens and converts files in FormCAD (DWG, DXF, STEP, IGES, 3DM, Parasolid, SAT, SolidWorks, SketchUp, Revit, JT, Grasshopper, 3MF, GLB, STL) and PMI, and drives electronics, harness and pipe design. Use for open, import, export, what a conversion left out, unit warnings, boards, schematics and routing.
---

# Interchange and electronics

`formcad_open_document` with `path` opens a file as a new document; the command `import` (`path`, `unit`, `options`) brings it into the open one. The command `export` (`path`, `unit`, `version`, `options`) writes by extension: STEP, IGES, 3DM, Parasolid text (`.x_t`), 3MF, GLB, PLY, STL, OBJ, DXF, DWG.

Always read `notes` in the answer: `notes`, `warnings`, `dropped`, `counts` and `converted` say what came over. Then check with `formcad_bodies` and `mass` true (`valid`, `closed`, `volume`), and tell the person what was left out.

| File | You get |
| --- | --- |
| `.sldprt`, `.sldasm`, `.slddrw` | finished solids and placed parts, no features or mates; the lines of drawing sheets |
| `.rvt`, `.rte` | a `bim` project: elements with category, type, level and parameters, storeys, grids, rooms, views, schedules, sheets. Checked with projects of versions 2022 and 2024 |
| `.rfa`, and a Revit project brought in with `import` | meshes on a layer per category |
| `.skp` | meshes, not editable solids; pictures from files older than version 2021 |
| `.jt` | exact solids, or the finest mesh when the file has no solids; a file of several solids is an assembly. Annotations are text in `notes.extra.jt` |
| `.gh`, `.ghx` | a graph; unknown components are placeholders, scripts are text and never run. List its values with `graphparams` |
| `.x_t`, `.x_b`, `.sat`, `.sab` | solids and sheets |

**A Revit project.** `notes.counts` gives `editable elements` and `elements kept as shapes`, `notes.dropped` what stayed behind, and `notes.notes` one line for each category. Report all three. `building_query` `summary` then lists the elements: walls, doors, slabs and the like can be edited; an element of kind `freeform` keeps its stored shape and its data. `sheets_edit` `list` shows the views and sheets that came over. Save it as `.fcad`; nothing goes back into a Revit file. A large project takes half a minute and 1 GB of memory.

**Colours and pictures.** `export` to `.obj` writes an `.mtl` file and the pictures beside it and names them in `notes`: keep them together. GLB holds material and picture, 3MF colour and PNG or JPEG pictures, STEP colours only, STL none.

A file that does not open is refused with a line that says what to save it as: pass that line on. Fallbacks such as a mesh for a solid are for the person to choose. An imported solid can be changed with `sub-skills/direct-modelling/SUB-SKILL.md`. Read the unit mismatch warning. PMI: `pmidim pmidatum pmitol pmiedit pmidelete`. Paths must be granted. Fixtures in `fixtures/interchange/`.

Electronics (document template `ecad`): `schemdraw schemdevice schemwire schemnumber schemwirelist`, the board lives in the pcb routes, and `ecadsync` is window only. Outputs `gerberexport drillexport idfexport boardstep` are barred to agents. Harness `harness harnessexport`; pipes `pipespec piperoute pipefitting pipebender pipecutlist pipeexport`. Fixtures: `ecad/board.fcad`, `route/harness.fcad`.
