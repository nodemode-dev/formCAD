---
name: interchange-and-electronics
description: Opens and converts files in FormCAD (DWG, DXF, STEP, IGES, 3DM, Parasolid, SAT, SolidWorks, SketchUp, Revit, Grasshopper, 3MF, GLB, STL) and PMI, and drives electronics, harness and pipe design. Use for open, import, export, what a conversion left out, unit warnings, boards, schematics and routing.
---

# Interchange and electronics

`formcad_open_document` with `path` opens a file as a new document; the command `import` (`path`, `unit`, `options`) brings it into the open one. The command `export` (`path`, `unit`, `version`, `options`) writes by extension: STEP, IGES, 3DM, Parasolid text (`.x_t`), 3MF, GLB, PLY, STL, OBJ, DXF, DWG.

Always read `notes` in the answer: `notes`, `warnings`, `dropped`, `counts` and `converted` say what came over. Then check with `formcad_bodies` and `mass` true (`valid`, `closed`, `volume`), and tell the person what was left out.

| File | You get |
| --- | --- |
| `.sldprt`, `.sldasm`, `.slddrw` | finished solids and placed parts, no features or mates; the lines of drawing sheets |
| `.skp`, `.rvt`, `.rfa`, `.rte` | meshes, not editable walls or solids; Revit was checked with versions 2022 and 2024 |
| `.gh`, `.ghx` | a graph; unknown components are placeholders, scripts are text and never run. List its values with `graphparams` |
| `.x_t`, `.x_b`, `.sat`, `.sab` | solids and sheets |

A file that does not open is refused with a line that says what to save it as: pass that line on. Fallbacks such as a mesh for a solid are for the person to choose. An imported solid can be changed with `sub-skills/direct-modelling/SUB-SKILL.md`. Read the unit mismatch warning. PMI: `pmidim pmidatum pmitol pmiedit pmidelete`. Paths must be granted. Fixtures in `fixtures/interchange/`.

Electronics (document template `ecad`): `schemdraw schemdevice schemwire schemnumber schemwirelist`, the board lives in the pcb routes, and `ecadsync` is window only. Outputs `gerberexport drillexport idfexport boardstep` are barred to agents. Harness `harness harnessexport`; pipes `pipespec piperoute pipefitting pipebender pipecutlist pipeexport`. Fixtures: `ecad/board.fcad`, `route/harness.fcad`.
