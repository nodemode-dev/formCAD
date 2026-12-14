# FormCAD user manual

This manual covers every workspace of FormCAD v0.62.0. Each chapter says what the workspace does, how to start, the main commands, and the limits, stated plainly. Command names are the ones you type at the command line of the window (case does not matter); each exists in the engine's command catalogue. `./formCAD` is the dispatcher script at the repository root; on Windows use the `.bat` files.

Where a chapter says "a first version", it means the feature works end to end on the cases it was checked against, and nothing more is promised. Where a number is an estimate, the interface labels it so.

## Contents

1. Conventions and first steps
2. Drafting
3. Blocks and layouts
4. Plotting and interchange
5. Automation: LISP, scripts, macros, plugins, CLI, MCP
6. Parts
7. Sheet metal
8. Surfaces and forms
9. Meshes and plastic parts
10. Assemblies
11. Joints and motion
12. Drawings
13. The graph
14. The vault
15. Render and animation
16. Manufacture and print
17. Simulation
18. Generative design
19. Electronics
20. Routing: harnesses, tubes and schematics
21. Weldments and molds
22. Toolbox
23. Inspection and costing
24. Limits that apply everywhere
25. BIM
26. formCAD in the browser

## 1. Conventions and first steps

A FormCAD project is one `.fcad` file. It holds the drawing database, the part feature trees, assemblies and every record the workspaces add (studies, setups, boards, runs). Undo and redo cover all of it: most workspace settings live in the document header, so a change you undo stays undone after saving and reopening.

**Starting.** Run `./formCAD_oc_install` once, then `./formCAD` to boot the engine and the interface together. Run `./formCAD install-kernel` if you want 3D: the OpenCascade worker is a separate program, and without it only 2D and mesh work run. The simulation mesher is a second separate program (`./formCAD install-mesher`). `./formCAD doctor` checks the toolchain, the installs and the ports.

**The command line.** Press the command key, type a name, and answer the prompts. Most commands also take a JSON argument form when called from a script, a macro or an agent. `commands` through the CLI prints the catalogue.

**Units.** A drawing has units. Workspaces that compute (simulation, costing, manufacturing) store SI or millimetres internally and say which they show. When an imported file's unit differs from the drawing's, you are asked to convert or keep the numbers.

**Honest limits of the whole app.**

- FormCAD is built and released for macOS, Windows and Linux.
- Hardware GPU timings for rendering are not measured.
- Dynamics (joints and motion) is unavailable on an Intel Mac, because the physics library publishes no wheel for it. Everything else works there.
- Programs that FormCAD can talk to but never ships (a DWG converter, a flow solver, an electronics suite) are optional; each chapter that mentions one says it is off until you point FormCAD at your own install.

## 2. Drafting

**What it does.** The full 2D floor: lines, circles, arcs, polylines, rectangles, polygons, ellipses, splines, hatch and gradient with islands, regions, text and multiline text with right-to-left shaping, 69 dimension variables with associative dimensions, multileaders and tables with formulas.

**How to start.** Open a new drawing (`new`, `qnew`) and type `line`. Object snaps, tracking, polar, ortho, isometric drafting and dynamic input are toggled from the status bar (`dsettings`, `isodraft`, `isoplane`).

**Main commands.**

- Draw: `line`, `circle`, `arc`, `rectang`, `pline`, `polygon`, `ellipse`, `xline`, `ray`, `spline`, `helix`, `donut`, `point`, `divide`, `measure`, `mline`, `revcloud`, `wipeout`.
- Modify: `move`, `copy`, `rotate`, `scale`, `mirror`, `stretch`, `align`, `trim`, `extend`, `offset`, `break`, `fillet`, `chamfer`, `blend`, `join`, `lengthen`, `explode`, `pedit`, `splinedit`, `erase`, `oops`.
- Arrays: `arrayrect`, `arraypolar`, `arraypath`, `array`, `arrayedit`.
- Hatch: `hatch`, `gradient`, `hatchedit`.
- Text and tables: `text`, `mtext`, `textedit`, `style`, `table`, `tabledit`, `tableexport`, `datalink`, `datalinkupdate`. A data link reads CSV, delimited text or an Excel `.xlsx` workbook (first sheet, or the sheet you name); a formula cell shows the value the workbook last saved. Old `.xls` workbooks are not read.
- Dimensions: `dimlinear`, `dimaligned`, `dimradius`, `dimdiameter`, `dimangular`, `dimordinate`, `dimbaseline`, `dimcontinue`, `qdim`, `dimstyle`, `dimedit`, `dimregen`.
- Leaders: `leader`, `mleader`, `mleaderedit`, `mleaderstyle`.
- Layers and properties: `layer`, `laycur`, `layiso`, `layuniso`, `layerstate`, `properties`, `chprop`, `matchprop`, `linetype`, `lweight`, `color`.
- Selection and inquiry: `select`, `qselect`, `find`, `list`, `dist`, `id`, `count`, `measuregeom`, `cal`.
- Sketch constraints: `sketch`, `geomconstraint`, `dimconstraint`, `autoconstrain`, `parameters`, `constraintstatus`. Geometric relations are coincident, collinear, concentric, fix, parallel, perpendicular, horizontal, vertical, tangent, smooth, symmetric, equal, midpoint (`gcmidpoint`: a point at the middle of a line or arc) and block (`gcblock`: the objects you pick keep their shape and sizes and move and turn together as one rigid piece, like a sketch block). Splines take part: their control points move, their ends can be coincident with other geometry, and a coincident between a point and a spline keeps the point on the curve. Each object is coloured by its own state (under, fully or over defined), and the status bar chip gives the state and remaining freedoms of the selection, or of the whole sketch when nothing is selected.
- Settings: `setvar`, `getvar`, `units`, `zoom`.

**Limits.** Grips work in five modes; dynamic blocks are covered in the next chapter. The constraint solver is FormCAD's own and refuses a dimension that would over-define a sketch, naming the conflict. A spline's knots and weights stay as they are while it solves, and its fit points are dropped once the solver moves it. A sketch of about 200 constrained objects solves in well under a second; refusing a conflict in a much larger sketch can take about a second. Very large drawings are fine to a point; the performance fixture holds 100,000 lines and `formcad-engine perf` times your own.

## 3. Blocks and layouts

**What it does.** Blocks with attributes and the Block Editor, dynamic blocks, in-place editing of blocks and references, external references with relative paths, nesting and clipping, and paper-space layouts with viewports that carry their own scale and layer overrides.

**How to start.** Make a block from selected objects with `block`, place it with `insert`. For a layout, use `layout`, then `mview` to cut a viewport.

**Fields.** Text, multiline text, attribute definitions and attribute values can hold fields that show a live value: `%{filename}`, `%{path}`, `%{date}` or `%{date:%d %b %Y}`, `%{title}`, `%{author}` and `%{prop:owner}` from the document properties, `%{var:INSUNITS}` for a drawing variable, `%{area:256}` and `%{length:256}` for the area and length or perimeter of the object with that handle, `%{count:Chair}` for the number of inserts of a block and `%{layer:A-WALL}` for the number of objects on a layer. The text keeps the field; what is drawn and plotted is its value, and a field that cannot be worked out shows `####`. Fields are worked out when the text is drawn, so a value that depends on another object refreshes when the view regenerates. DXF export writes the field as written, so it comes back as a field.

**Main commands.**

- Blocks: `block`, `insert`, `base`, `blockreplace`, `burst`, `blockspalette`, `bedit`, `bsave`, `bsaveas`, `bclose`, `refedit`, `refset`, `refclose`, `purge`, `wblock`.
- Attributes: `attdef`, `attedit`, `attdisp`, `attsync`, `battman`, `dataextraction`.
- External references: `xattach`, `xref`, `xbind`, `xopen`, `xclip`.
- Image and PDF underlays: `imageattach` (PNG or JPEG) and `pdfattach` (one page of a PDF) place a file by insertion point, scale and rotation; `imageclip` and `pdfclip` clip to a rectangle or polygon or turn clipping on and off; `imageadjust` and `pdfadjust` set the fade; `IMAGEFRAME` and `PDFFRAME` show the frame (0 hidden, 1 shown and plotted, 2 shown and not plotted). At scale 1 an image is its pixel size at its own resolution (96 dpi when the file names none) and a PDF page is its printed size, both in the drawing's units. They are drawn beneath the drawing's lines, plot to PDF, SVG and PNG, and are kept through DXF as IMAGE and PDFUNDERLAY with their clip, fade and frame.
- Layouts: `layout`, `pagesetup`, `mspace`, `pspace`, `mview`, `vpclip`, `vplayer`, `vpmax`, `vpmin`.
- Annotation scale: `scalelistedit`, `objectscale`, `annoreset`, `annoupdate`.

**Limits.** External references resolve through relative paths first; a missing file is reported and drawn as a placeholder, never silently dropped. An underlay whose file is missing keeps its frame and draws no picture. Underlays take PNG, JPEG and PDF; TIFF, BMP, DWF and DGN are not read, nor interlaced PNG files in plots. Contrast and brightness from another program are not applied and are set back to the defaults when saved (the open notes say so). A PDF page is shown and plotted as a picture made at plot resolution (about 300 dpi), not as lines you can snap to.

## 4. Plotting and interchange

**What it does.** Plot to PDF (with layers and searchable text), PNG and SVG; read and write DXF from release 12 to 2018, read SVG, exchange STEP (AP203, AP214, AP242 with semantic product manufacturing information), IGES and 3DM through the kernel, and mesh formats STL, OBJ, PLY, 3MF and GLB. FormCAD opens DWG files from R13, R14, 2000, 2004, 2007, 2010, 2013 and 2018 and saves DWG in the 2000, 2004, 2007, 2010, 2013 and 2018 formats with its own reader and writer; a converter you install yourself is used only when you turn it on, and for older or damaged files.

**How to start.** `plot` opens the plot flow; `export` and `import` handle other formats; `open` and `saveas` choose the format by extension.

**Main commands.** `plot`, `exportpdf`, `pngout`, `svgout`, `publish`, `preview`, `stylesmanager`, `plotstyle`, `plottermanager`, `export`, `import`, `open`, `saveas`, `info3dm`, `pmidim`, `pmitol`, `pmidatum`. Routes: `GET /api/interchange/formats`, `POST /api/interchange/inspect`, `POST /api/docs/{doc_id}/interchange/export`, `POST /api/docs/{doc_id}/plot`.

**Limits.**

- 3DM: curves are kept exactly. A solid or surface body is written as one polysurface with its faces trimmed and joined, so a closed solid stays closed; surfaces are written in NURBS form, and planes, cylinders, cones, spheres and tori are recognised again when a 3DM file is opened. A body made of several separate parts is written as one polysurface per part. If a body cannot be written joined, its faces are written as separate surfaces with their trim curves and a warning that says why; use STEP for that body. This needs the 3D kernel released with 0.30.0; an older kernel writes trimmed faces as surfaces plus trim curves, with a warning.
- Mesh formats that carry no unit (STL, OBJ) produce a warning on every import and export.
- Sheet sets: there is no sheet set manager. `publish` is the replacement: it plots layouts of the current drawing and, with `sheets` entries that name a `file`, layouts of other drawings (FormCAD, DXF or DWG files) into one PDF, in the order listed, each sheet with its own page setup or paper. Sheet numbering, sheet lists and title-block fields shared across drawings are not managed. An agent may name only files in its granted folders.
- DWG opening is built in for the R13, R14, 2000, 2004, 2007, 2010, 2013 and 2018 formats: layers (colour, off, frozen, locked), blocks and inserts with their attributes, lines, arcs, circles, ellipses, points, text, multiline text, lightweight and 2D and 3D polylines, splines, hatches (solid, pattern and gradient boundaries), solids, traces, 3D faces, rays and construction lines, polyface and mesh polylines, leaders, tolerance frames, and dimensions as real dimensions with their styles and their links to the geometry; linetypes (dash patterns; text and shapes inside a complex linetype are left out) and text styles, on layers and on objects; and the drawing's units, linetype scale and extents. Multilines, images (linked by their file path), wipeouts, layouts with their names, paper space viewports, user coordinate systems and viewport settings are read too, and so are multileaders with their styles, tables with their styles and contents, meshes, visual styles, annotation scales, colour-book colours, groups, draw order, dynamic-block data and the drawing's own anonymous block names; each object keeps its DWG handle, so saving it back as DWG keeps the same handles. Custom objects with no reader come in as the lines, text and fills they draw. PDF, DWF and DGN underlays come in with their file and page. Regions, 3D solids and bodies come in with their solid data and are drawn from it: as edges in plan, filled for regions, and as shaded surfaces in the 3D view; their data is kept when the drawing is saved as DXF or DWG in any version. Moving or rotating them is not supported yet, and curved surfaces stored without an approximation show only their edges. Shapes are drawn from the shape file their text style names, looked for at its stored path and next to the DWG; without the file the shape is kept and the import notes say so. 2018 multi-line attributes keep their tag, text and position. A pre-R13 file, a password-protected file or a damaged one goes to the converter below. R13 and R14 drawings take their units from the English or metric setting, since their header variables are not read, and their layer and block names come in upper case as those versions stored them. A DWG opened in repair mode loses the extra data some R14 drawings keep under their dictionaries, because the repair removes dictionaries it cannot place; formCAD's drawing does not keep that data in any case.
- DWG saving is built in for the 2000, 2004, 2007, 2010, 2013 and 2018 formats (Save As and `export`, version R2000 to R2018, 2018 by default). The writer turns the drawing's DXF form into a complete DWG: tables, blocks, layouts, dictionaries, the header and every entity kind formCAD draws, and multi-line text, dimensions, leaders, multilines, hatches, images and attributes are written as the real objects. Multileaders, tables, meshes, regions and 3D solids (their data in the form each version uses), shapes, underlays, visual styles, annotation scales, colour-book colours, dimension links and dynamic-block data are written too, and each file gets a preview picture drawn from the model. What is still left out is listed in the save notes: the optional centre point of a solid, some table-wide overrides before 2010, and a shape whose shape file is missing gets a guessed shape number. Opening a DWG and saving it as DWG again keeps every object, checked in all seven sample versions. Each written version reads back in formCAD with the same layers, blocks and entities, and an independent DWG reader opened every written test file without an error.
- If you turned DWG on and set a converter, saving uses that converter instead. Either turn DWG on and point FormCAD at a converter you installed (the ODA File Converter reads and writes every DWG version from 2000 to 2018), or install the DWG tools from Preferences when they are offered there (GNU LibreDWG, a separate GPL program FormCAD downloads and checks file by file). With the DWG tools FormCAD opens DWG files of every version and saves DWG in the 2000 format only; objects LibreDWG skips are listed in the import notes, and a drawing LibreDWG cannot convert stops the save with its message, so save it as DXF instead. Without either, opening a DWG the built-in reader does not read, and a save the built-in writer cannot make, is refused with a message (`GET /api/interchange/dwg`).
- A STEP file that carries something FormCAD cannot represent is read with a report of what was dropped.

## 5. Automation: LISP, scripts, macros, plugins, CLI, MCP

**What it does.** Five ways to drive the engine without clicking, plus an agent protocol.

- **LISP**: a dialect with 175 core functions and 14 special forms. Load with `appload`, open the console with `lispconsole`, run with `lisp`. ActiveX object access adds 193 `vla-` functions, 52 `vlax-` functions (properties, methods, variants, safe arrays and the `vlax-curve-` set) and the `vlax-for` form, so routines that start from `vlax-get-acad-object` and `vla-get-ActiveDocument` run unchanged. The objects are the application, the drawing, model and paper space, the layer, linetype, text style, dimension style, block and layout collections, the utility object, attribute references and these entities: line, circle, arc, ellipse, point, lightweight and 3D polyline, spline, ray, xline, text, mtext, attribute definition and block reference (other entities answer the common properties). Not available: other ActiveX programs (`vlax-create-object` says so), reactors (`vlr-`), `vlax-ldata-`, adding to a block definition (use `entmake` with BLOCK and ENDBLK), Save and SaveAs from LISP, and setting `ActiveSpace`. StartUndoMark and EndUndoMark are accepted and do nothing. On ellipses and splines the start and end parameters are the real ones and the parameters in between run with length.
- **Scripts**: lists of commands as text. `script`, `rscript`, `delay`, `resume`.
- **Macros**: record what you do (`macrorecord`, `macrostop`, `macrosave`, `macroplay`, `macrorecorder` panel). Python macros run in a separate process with a scrubbed environment, a time limit, resource limits, and a guard on files, network, subprocesses and native code. The macro talks to FormCAD through a private pipe, not the network, so without the network grant it cannot open any connection, not even to FormCAD on this computer. The system also fences the macro process in: on macOS a sandbox lets it read and write only its own folder and the folders you granted, with no network and no other programs unless granted; on Linux the same with Landlock and a system call filter where the system has them; on Windows a job object limits memory, processor time, other programs and the desktop. The result of a run says which of these were in force. Each macro's trust is bound to the hash of its source; edit it and trust is gone.
- **Plugins**: a folder with `plugin.json` listing a hash per file, found through `formcad.plugins` entry points or the data folder. Nothing is imported at discovery; `pluginenable` stores the manifest hash, and a plugin that changed since is not loaded. `plugins` lists them.
- **The CLI**: `formcad-engine info`, `convert`, `run`, `commands`, `mcp`, `perf`, `sample`, `plugin seal`, `plugin list`, `macro list`, `graph run`, `graph io`, `graph optimize`. Exit codes: 0 success, 1 a command failed, 2 usage error (graph runs add 3 missing node type, 4 timeout, 5 cancelled).
- **MCP**: `./formCAD mcp` serves the engine over standard input and output; an HTTP endpoint `POST /mcp` sits behind the session token. By default it lists the fixed `formcad_*` tools and the `cmd_*` tools for the common drafting commands; every other command runs through `formcad_execute`, and `--tools all` lists one `cmd_*` tool per command. `formcad_status` reports whether the kernel and the mesher are installed and which folders an agent may use; a study or a toolpath run is started with `formcad_sim_start` or `formcad_cam_start` and followed with `formcad_job_status`. `GET /api/automation/status` returns the exact lines to register it with your agent.

**Knowledge spaces.** The Knowledge panel turns folders of your practice's own documents (PDF, Word, text, Markdown, HTML, and the notes in DXF drawings) into knowledge spaces the assistant can search: an agent finds passages with `knowledge_search`, each with its file and page, and reads a found file with `knowledge_read`. The index lives in FormCAD's data folder on this computer and nothing is sent anywhere; Read again picks up added, changed and removed files and skips the rest. Only you add or remove a space, in the panel; an agent can search and read files inside the spaces and nothing else. Scanned PDFs without a text layer are indexed as empty, at most 5,000 files a space are read, and a file over 50 MB is skipped.

**How to start.** Open the Automation panels from the Window menu, or run `./formCAD mcp` and register it with your agent with the line the status route gives.

**The trust model in one paragraph.** The window is the highest trust class: you are there, typing. Macros and MCP agents are lower. Commands and routes that read or write files, start processes or change settings are classified: some are barred outright for macros and agents (settings, material libraries, plugin enabling, vault creation and lifecycle, converter paths), some are allowed only inside folders you granted. A typed prompt that wants a file says the word file. Details are on the wiki page Automation-and-Agents.

**Limits.** The Windows job-object guard for macros is written and not run, and on Windows files and the network are checked only inside the macro process. On Linux without Landlock the macro runs as a separate process with the in-process checks only. Agent callers get lower size caps than the window on every computing job. A macro cannot enable a plugin; an agent cannot either.

## 6. Parts

**What it does.** Parametric solid parts on the OpenCascade kernel: a feature tree with rollback, suppress and rebuild; 24 feature types besides sketches, among them modelled threads, thicken and delete face; references that survive upstream edits; multibody parts; reference geometry; configurations; design tables; materials; mass properties.

**How to start.** `partworkspace` enters the part workspace, `partsketch` starts a sketch on a plane or face, `partsketchdone` finishes it, then a feature command.

**Part from a description.** `partfromspec` takes a sentence such as "300 N at 150 mm in aluminium, safety 2" (newtons, kilonewtons, kilograms-force or pounds-force; millimetres, centimetres, metres or inches; steel, stainless, aluminium, titanium, ABS or nylon) and makes a cantilever bar twice as deep as it is wide, sized so the bending stress stays within the yield strength over the safety factor. It reports the stress, the safety it reached, the tip deflection and the mass by hand, and sets up a static study with the bar fixed at one end and loaded at the other; run the study to confirm it with finite elements. The finite element stress at the fixed end reads somewhat higher than the hand value, because a fully fixed face is stiffer than a real mounting.

**Constraint diagnosis.** `constraintstatus` lists, after the degrees of freedom, what to do about them: constraints that conflict, constraints the others already fix (remove them or make them driven), constraints whose geometry is gone, and each piece of geometry that can still move, with how many ways and what would hold it.

**Tolerancing.** Model notes take datum targets (points, lines, circles, rectangles and areas, numbered A1, A2 and so on) and composite position and profile frames with a tighter lower segment whose datums repeat the upper ones from the first. Both go into AP242 STEP files as semantic PMI and come back when FormCAD reads them. Tolerance stack-up in the Model notes panel adds a chain of dimensions, each with its plus and minus and the way it points, or taken from a dimension note by its id, and reports the nominal and mean gap, the worst case, the root sum square, a Monte Carlo spread with the share outside your limits, and how much each dimension adds to the variation. Route: `POST /api/docs/{doc_id}/pmi/stackup`.

**Main commands.** `featextrude`, `featcut`, `featrevolve`, `featrevolvecut`, `featadd`, `features`, `featedit`, `featdelete`, `featsuppress`, `featunsuppress`, `featrollback`, `featrebuild`, `featforcerebuild`, `combine`, `splitbody`, `movecopybody`, `refgeo`, `config`, `designtable`, `material`, `materiallib`, `bodymass`, `massprop`; primitives `box`, `cylinder`, `sphere`, `cone`, `torus`, `extrude`; edge work `filletedge`, `chamferedge`, `blendedge`; booleans `boolop`, `boolcheck`.

**Limits.** Needs the kernel worker. The materials that ship have cited values; where no cited value exists the table is empty and yours to fill. A failed feature is marked with its reason and later features wait; it never silently changes the model. Each side of a sketch polyline keeps its own identity through edits: move, add or remove vertices in an early sketch and fillets, chamfers and sketches on the other sides stay where they were. A reference to a side or corner you removed fails with its name rather than jumping to a neighbour; when a corner's name changed because you split a side, the reference is found again by shape and the feature shows a warning. Holes have their own router (`/api/holes`); the standard sizes they offer are described under Toolbox, and any size can be typed. Thread cuts a real ISO 60 degree thread into a cylindrical face or adds one onto it, outside a shaft or inside a hole; with no size picked, the size and pitch come from the hole table row that matches the face, or from the tapped hole that made it, and a typed pitch overrides both. Thicken turns faces of the part, or sheet bodies, into solid on one side, the other or both, added to or cut from the body. Delete Face removes faces and heals the gap by extending the neighbours, or fills it with a patch; when the neighbours cannot meet, the feature fails and says so. These three need the 3D kernel released with them; an older kernel says so when they rebuild.

## 7. Sheet metal

**What it does.** A rule (thickness, inside radius, bend method: K-factor, allowance, deduction or your own table), base, edge and miter flanges, hems (closed, open, teardrop, rolled), jogs, sketched bends, reliefs, conversion of a constant-thickness solid, flat patterns with bend lines and notes, and a flat DXF for cutting or bending.

**How to start.** `smrule` to see or set the rule, then `smbaseflange` from a sketch.

**Main commands.** `smbaseflange`, `smedgeflange`, `smmiterflange`, `smhem`, `smjog`, `smsketchbend`, `smbendrelief`, `smcornerrelief`, `smconvert`, `smrule`, `smtable`, `smcheck`, `smbends`, `flatpattern`, `flatexport`.

**Limits.** Bend tables are yours; no standard table ships. Conversion finds bends in constant-thickness bodies only. Flat-pattern accuracy depends on the bend data you give; FormCAD does not claim it matches a particular press brake.

## 8. Surfaces and forms

**What it does.** NURBS curves (build, interpolate, fit, rebuild, blend to G3, match, offset, extend, project and pull onto surfaces, contours, isocurves), deformation of solids and surfaces (bend, flow along a curve or a surface, cage editing), surfaces (loft, sweep, network, patch, extrude, revolve, blend and match to G2, fillet, chamfer and variable fillet between surfaces, trim, untrim, shrink, split, join), analysis (zebra, curvature, draft, deviation, curvature comb, seam continuity measured to G3), a gumball, and subdivision forms with creases converted to closed solids.

**How to start.** `crv` or `srfloft` for NURBS; `subdbox` for a form; `analysisramp` and `zebra` for analysis.

**Main commands.**

- Curves: `crv`, `crvinterp`, `crvfit`, `crvrebuild`, `crvdegree`, `crvblend`, `crvmatch`, `crvoffset`, `crvextend`, `crvcont`, `crvproject`, `crvpull`, `srfcontour`, `srfisocurve`.
- Deform: `bend`, `flow`, `flowsrf`, `cage`, `cageedit`, `cageoff`.
- Surfaces: `srfloft`, `srfsweep`, `srfnetwork`, `srfpatch`, `srfextrude`, `srfrevolve`, `srfplanar`, `srfedge`, `srfblend`, `srffillet`, `srfchamfer`, `srfvarfillet`, `srfmatch`, `srfextend`, `srfrebuild`, `srfunroll`, `srfoffset`, `srfsplit`, `srftrim`, `srfuntrim`, `srfshrink`, `srfjoin`, `seamcheck`, `nakededges`, `surfreport`, `modeltol`. `srfrebuild` refits a surface with the degree and control points you give and reports how far it moved; a trimmed surface comes back over its full untrimmed extent. `srfunroll` lays a surface flat as outlines at a point you pick: a developable surface (cylinders, cones, ruled sheets) unrolls without stretch, and any other surface is flattened with the least stretching, reported as the largest and average change in length and kept to the surface's area.
- Analysis: `zebra`, `curvatureanalysis`, `draftanalysis`, `deviation`, `curvaturecomb`, `analysisoff`, `analysisramp`.
- Forms: `subdbox`, `subdcylinder`, `subdsphere`, `subdtorus`, `subdextrude`, `subdrevolve`, `subdinsertedge`, `subddivideface`, `subdcrease`, `subdbridge`, `subdfillhole`, `subdsymmetry`, `subddisplay`, `subdconvert`, `subdinfo`.
- Gumball: `gumball`.

Fillet, Chamfer and Variable Fillet between surfaces (`srffillet`, `srfchamfer`, `srfvarfillet`) work on two surfaces that share an edge or cross: select one face on each, give a radius, two distances, or radii at parameters from 0 to 1 along the fillet, and choose Join (trim both surfaces back and join everything), Trim (trim but keep three surfaces) or Surface (the fillet surface alone). The report lists the measured radius range, the tangency to both surfaces, the free edges and the stored tolerances; a joined result with no free edge becomes a closed solid.

To reshape a surface by its control points, select it in the 3D view and choose Show Control Points; drag a point to move it in the plane of the view, or Shift-click several points and drag them together. The surface updates as you drag, each drag is one undo step (`srfpoints` does the same from the command line), and Escape hides the points. Turn on Show Zebra Stripes to watch the reflection stripes follow the surface while you drag. Control points work on single surfaces; a trimmed surface shows a rough edge while its points are shown.

`srfuntrim` removes the trim of a surface face and gives back its whole underlying surface; choose Holes to remove only the inner loops, and keep the trim curves to leave the removed boundaries as curves. `srfshrink` cuts the underlying surface of a trimmed face down to just beyond its trim boundary; the face keeps its shape and area. On a polysurface, select the face first; the result is a new surface. A plane or an extrusion has no natural edge, so untrimming one gives the rectangle that bounds the face.

`seamcheck` and the seam lines of a surface blend or match report a curvature rate gap: the largest difference along the seam in how fast the curvature changes as you cross it, in 1/mm2. A seam is G3 when it is G2 and that gap is within the tolerance shown. Surface blend builds to G2 at most, so its seams normally read G2 with a large rate gap; only the measurement goes to G3. Curve blend builds to G3.

**Curves from surfaces.** Project onto Surface (`crvproject`) projects curves onto surfaces or solids along a direction you give with two points; Project Curves along View does the same along the 3D view direction. Pull onto Surface (`crvpull`) moves each curve point to its closest point on the surface, along the surface normal. Contour (`srfcontour`) cuts surfaces or solids with parallel planes from a base point, set by a spacing or a number of planes. Extract Isocurve (`srfisocurve`) gives the constant U or V curve, or both, through a picked point, or every isocurve at the surface knots, kept inside the trimmed face. Every result is a NURBS curve, and the command line reports the largest distance from the surface at its sample points against the model tolerance, and names any curve or plane that missed the object.

**Deforming solids and surfaces.** Bend, Flow along Curve, Flow along Surface and Cage Edit (Modify > Deform) reshape whole solids and surfaces. Bend (`bend`) takes a spine from a start to an end and either a point the bent spine passes through or an angle with a side; with Limit, only the part along the spine bends and the rest follows rigidly. Flow along Curve (`flow`) carries objects lying along a base curve onto a target curve, keeping lengths or stretching them to the target's length. Flow along Surface (`flowsrf`) carries objects from a base surface, or a plane given by three corners, onto a target surface and keeps their distance from it. Cage (`cage`) wraps one object in a box of control points, 2 to 16 in each direction; Cage Edit (`cageedit`) moves cage points to a position or by a displacement and the object follows, and resetting the cage returns the original shape; Remove Cage (`cageoff`) keeps the shape and drops the cage. Every result is rebuilt as NURBS surfaces with the same faces, edges and trims, so a closed solid stays closed. Each command reports the largest and mean distance from the exact mapping at its sample points against the model tolerance; if a surface reaches the control point limit first, the report says how far off it is and a larger `max_points` refines it. A cage is saved with the file. The cage has no handles in the 3D view yet; its points are moved from the command line.

**Limits.** Conversion of a form to a solid reports continuity and fails with a reason if the cage cannot close. Blends reach their stated continuity only within the model tolerance (`modeltol`); the badge on a seam says what was measured. Surface fillets, and the other surface operations added from 0.29.0, need the 3D kernel released with them; an older kernel says so. A face trimmed across the seam of a periodic surface must be split at the seam before it can be deformed, and a deformation is not checked for self-intersection beyond the bend radius guard.

## 9. Meshes and plastic parts

**What it does.** A mesh workspace (repair, self-intersection marks, reduce, remesh, plane sections, booleans, mesh to solid with flat and cylinder face merging) and plastic part rules (wall thickness, bosses, ribs, snap hooks, lips, grooves) with checks.

**How to start.** `meshfromsolid` makes a mesh; `meshrepair` and `meshreport` follow. For plastic, `plasticrule` then `wallthickness`.

**Main commands.** `meshfromsolid`, `meshweld`, `meshunify`, `meshfill`, `meshnaked`, `meshreport`, `meshrepair`, `meshselfx`, `meshreduce`, `meshremesh`, `meshsection`, `meshboolean`, `meshtobrep`; `plasticrule`, `plasticboss`, `plasticrib`, `snaphook`, `plasticlip`, `plasticgroove`, `plasticcheck`, `wallthickness`.

**Limits.** Every mesh job has size caps checked before it starts, with lower caps for macros and agents; each has progress and Cancel. Mesh to solid on a noisy scan can produce many faces; the report says how many. Every plastic rule value names its source; where none is cited you enter your own.

## 10. Assemblies

**What it does.** Components that reference part files by safe relative paths, mates (18 kinds, among them symmetric, width, path, slot and cam) with degree-of-freedom counts and conflict explanations, patterns, configurations, exploded views, interference checks and a bill of materials.

**How to start.** `asminsert` to place a component, `mate` to constrain it.

**Motion studies with mates.** Drive one or more distance or angle mates over time together, each by keys of time and value, by a speed from a starting value, or from a start to an end. The study solves the mechanism at every step and gives the driven values, the path, speed and acceleration of any point you track on a component, and, if you ask, the moments where parts overlap. It can write a CSV table and leaves the assembly as it was unless you keep the end pose. A mechanism that locks stops the study there and says when. Route: `POST /api/docs/{doc_id}/mates/study`; agents: `formcad_motion_study`.

**Main commands.** `asminsert`, `asmremove`, `asmmove`, `asmflags`, `asmreload`, `asmreplace`, `asmfind`, `asmrebase`, `asmembed`, `asmpattern`, `asmconfig`, `asmbom`, `asmsearch`, `asmrefresh`, `mate`, `mateedit`, `matedelete`, `matesolve`, `matestatus`, `matedrag`, `explodeview`, `interfere`, `interferesweep`, `matesettings`, `asmresolve`, `asmlightweight`. The file contract is in `docs/ASSEMBLY_SCHEMA.md`.

Editing a part in place: the E button on a part's row in the Assembly panel opens the part's file with the rest of the assembly drawn around it as see-through context, placed in the part's own frame. Points, midpoints and centres of the context snap while you sketch and model, so a new feature can line up with a neighbouring part. The bar at the bottom of the view saves the part and goes back to the assembly, which reloads the part (Save and return), or goes back without saving (Return). The context is a copy taken when the part opens: a change made to the assembly meanwhile shows when you open the part in place again, and features do not stay linked to the context.

Flexible sub-assemblies: a sub-assembly moves as one rigid piece until you make it flexible (`asmflags` Flexible, or the X button on its row in the Assembly panel). Its parts then move by its own mates inside this assembly, and you can mate them to parts outside it by picking them (references like `C2/C3`). Each placement of a flexible sub-assembly keeps its own part positions in this assembly; the sub-assembly file is not changed. Make it rigid again to go back to the file's positions.

Lightweight components: when you open an assembly, each part is drawn from the display copy the assembly keeps instead of being loaded from its file, so a large assembly opens in a moment; such rows carry the badge "lightweight" in the Assembly panel. The solid loads by itself as soon as a command needs it (a mate on a face, an interference check, an export, a drawing view). Load it yourself with the load button on the row, Resolve all or `asmresolve`, and go back with `asmlightweight`. A part whose file changed after its copy was stored opens in full and its status says so. `asmsearch` with `lightweight` false turns lightweight opening off.

**Limits.** Interference checks grow with the number of pairs and are capped; a large assembly is checked in sweeps. Only the top level of a flexible sub-assembly joins the solve (its own sub-assemblies stay rigid), pattern copies of it stay rigid, and it must use the same units as the assembly that holds it. Lightweight opening needs the display copies, so an assembly saved with them turned off (`asmsearch` embed cache) opens in full; resolving every component of a large assembly takes as long as opening it in full did. A component file outside the granted or document folders is refused.

## 11. Joints and motion

**What it does.** Joints (rigid, revolute, slider, cylindrical, pin-slot, planar, ball) with limits and drives, as-built joints, joint links, motion studies on a timeline with plots, contact sets that stop motion, and dynamics with gravity and contacts through MuJoCo in a job you can cancel.

**How to start.** `joint`, then `motionstudy`.

**Main commands.** `joint`, `jointedit`, `jointdelete`, `jointdrive`, `jointlink`, `jointlinkdelete`, `motionstudy`, `contactset`, `dynamics`, `motionsettings`. Routes: `GET /api/docs/{doc_id}/motion`, `POST /api/docs/{doc_id}/motion/dynamics/run`.

**Limits.** Dynamics is unavailable on Intel Macs. Results are only as good as the masses and contact settings you give; FormCAD checks the cases it ships with against analytic results and says no more.

## 12. Drawings

**What it does.** Drawing views from 3D in first or third angle: base, projected, auxiliary, section, detail, broken and cropped views that update with the model; dimensions that follow the model; tolerance frames, datums, balloons, bills of materials, hole tables, revision tables, title blocks, center marks and section hatching.

**How to start.** On a layout, `viewbase`, then `viewprojected`.

**Main commands.** `viewbase`, `viewprojected`, `viewaux`, `viewsection`, `viewdetail`, `viewbroken`, `viewcrop`, `viewupdate`, `viewedit`, `viewdelete`, `viewprojection`, `viewdim`, `modelitems`, `gdtframe`, `gdtedit`, `datumsym`, `balloon`, `autoballoon`, `bomtable`, `bomupdate`, `bomexport`, `holetable`, `holetableupdate`, `revtable`, `revadd`, `revedit`, `revremove`, `titleblock`, `docprops`, `centermarks`, `sectionhatch`, `finishmark`.

A hole table lists the holes seen end-on in one view: a tag per hole (one letter per size, numbered), its X and Y from the lower-left corner of the view's part (or from a view point you name) and its size, "⌀6.00 THRU", "⌀6.00 x 8.00 DEEP", a counterbore after it, or the thread ("M6x1 THRU") for a tapped hole of a Hole feature. The tags are placed beside the holes. When the part changes, the table and its tags follow with the view. A revision table lists the drawing's revisions; Add Revision takes the next letter (A to Z without I and O), today's date unless you give one, and updates every revision table and the REV field of the title blocks. A dimension placed on view geometry, by `viewdim` or by snapping to a view's corners and edges, stays on that geometry when the part changes.

**Limits.** Views come from hidden line removal, not a rendering of the model; very dense models take a while and show a progress bar. Standards frames are drawn from geometry rules you can inspect; no standard's text is reproduced. A hole table finds cylindrical holes only: a countersink cone or a hole seen at an angle is not listed, and a hole in an assembly view or in a view of another file shows its diameter rather than its thread.

## 13. The graph

**What it does.** A node editor for building geometry from wired nodes, with data trees and matching, about 185 nodes, preview in the 3D view, bake into the drawing in one undoable step, loops, an optimizer, `.graph` files, node plugins, and headless runs.

**How to start.** `graph` opens the editor. From a terminal: `formcad-engine graph run FILE.graph --out json`.

**Main commands.** `graph`, `graphrun`, `graphimport`, `graphexport`, `graphbake`, and the CLI `graph run`, `graph io`, `graph optimize`. Formats: `docs/GRAPH_FORMAT.md`; writing nodes: `docs/NODE_SDK.md`.

**Limits.** Runs have a time budget and node-count caps; the optimizer runs in a cancellable job and takes a budget. A graph that uses a node type you lack opens with placeholders rather than failing.

## 14. The vault

**What it does.** A local, content-addressed store for your files: versions, branches, tags, diffs, merges that list every conflict with both values, check-in and check-out with locks, lifecycle states and revisions, where-used, comments pinned to the model, verify and garbage collection.

**How to start.** `vaultcreate`, then `vaultcheckin` on a document.

**Main commands.** `vaultcreate`, `vaultcheckin`, `vaultcheckout`, `vaultundo`, `vaultlog`, `vaultbranch`, `vaulttag`, `vaultdiff`, `vaultmerge`, `vaultlock`, `vaultstate`, `vaultrevise`, `vaultwhereused`, `vaultcomment`, `vaultpin`, `vaultverify`, `vaultgc`. Routes under `/api/vault`.

**Limits.** The vault is local; it is not a server and does not sync between machines. Macros and agents cannot create a vault, change lifecycle state, revise or collect garbage.

## 15. Render and animation

**What it does.** Path-traced rendering in the 3D view, appearances and environments that name their sources, decals, turntables, final images up to 4K in the window, a hidden window or a headless browser, storyboards from exploded steps, drives and camera moves, five technical illustration styles, and MP4 video export.

**How to start.** Switch the 3D view to render mode, set quality, press render. Storyboards are made from the Animation panel.

**Main commands.** Rendering and storyboards are driven from the interface and these routes: `GET /api/render/library`, `POST /api/docs/{doc_id}/renderjobs`, `GET /api/render/jobs/{job_id}`, `GET /api/docs/{doc_id}/storyboards`, `POST /api/docs/{doc_id}/storyboards/from-explode`.

**Limits.** Render speed depends on your graphics hardware; no GPU timings are claimed. Environment images are downloaded on request and carry their licences. Video export uses a muxing library under MPL-2.0 used unedited.

## 16. Manufacture and print

**What it does.** Setups with stock and work coordinates, a tool library of your own, feeds and speeds, 2D and 3D milling, 3+2 and simultaneous 5-axis with stock removal simulation and collision checks, turning, probing, laser, plasma, waterjet and router cutting with nesting, NC output for LinuxCNC and grbl, and FormCAD's own slicer with supports, orientation study, plate arrangement and a layer preview.

**How to start.** `camsetup`, `camtool`, `camop`, then `camgenerate`. For printing, `arrangeplate`, `slice`.

**Main commands.** `camsetup`, `camtool`, `camop`, `camdelete`, `camgenerate`, `camtime`, `camexport`, `camprocess`, `camnest`, `camnestexport`, `camturnprofile`, `camprobe`, `cammachine`, `slice`, `orientstudy`, `arrangeplate`, `additiveexport`.

Hole and edge work: Helical bore mills holes larger than the cutter with a helix and a full circle at the bottom; Thread milling cuts internal or external threads, right or left hand, climb or conventional, one pitch per turn with tangent lead arcs; Chamfer edges runs a chamfer cutter deep enough for the width you give with its tip clear of the wall; Engrave follows text and outlines on their centre line in one or several passes. Posts ship for LinuxCNC (mill, lathe, mill-turn, 5-axis, plasma, waterjet), grbl (mill and laser), and Fanuc-style, Haas-style, Mach3 and Mach4, and Sinumerik-style controllers, and a Heidenhain-style conversational post (BEGIN PGM, TOOL CALL, L and FMAX blocks, CC and C arcs, numbered blocks from 0). A post template can number its lines with another prefix or none, start from any number, write a plus sign on coordinates, and use the arc centre (`{cx}`, `{cy}`, `{cz}`) as well as its offsets.

**Limits.** The Fanuc-style, Haas-style, Mach3 and Sinumerik-style posts are written from public descriptions of those dialects, not tested on those controllers; Sinumerik-style and conversational drilling is written out as moves, not cycles, and the conversational post has no cutter compensation or work offset selection. Write your own template for another controller. G-code is a program for a machine that can hurt you: simulate it, and check the output on your own machine before cutting. Cycle times are estimates. Metal printing gets orientation, block supports and warnings, not a build simulation. The slicer outputs Marlin G-code.

## 17. Simulation

**What it does.** Studies on parts and assemblies: materials that cite their sources, loads, fixtures, contacts and mesh controls, meshed by a separate Netgen-based mesher program, then linear static, modal, frequency response, thermal, transient thermal, thermal stress and linear buckling on second-order elements, and first versions of nonlinear statics, contact, events, fatigue and laminates. Results as contour plots, deformed shapes, animation, probes, sections and reports. Flow: laminar duct flow on FormCAD's own solver, electronics cooling and injection fill estimates, with an optional link to a flow solver you install yourself.

**How to start.** `simmaterial`, `simload`, `simfixture`, then `simstudy`, `simrun`. The mesher is a separate download, like the kernel: when the Studies panel says the mesher is not installed, press Install mesher there. The app fetches it from formai-binaries, checks every file against the record it ships and installs it; nothing is installed if a file differs.

**Main commands.** `simmaterial`, `simload`, `simfixture`, `simcontact`, `simcontrol`, `simstudy`, `simrun`, `simreport`, `simprobe`, `toporun`, `topoapply`, `toposhape`. Routes: `POST /api/docs/{doc_id}/sim/studies/{sid}/mesh`, `.../run`, `GET /api/flow`.

**Frequency response and transient thermal.** A frequency response study drives the part with its loads at every frequency in a range. It works by modal superposition with a damping ratio (2 percent by default, 20 modes) and gives the response curve at the point that moves most, the frequency and amplitude of the peak, and how much larger the peak is than the static deflection. A transient thermal study steps the temperature through time from a starting temperature under the thermal loads and fixtures (backward Euler, any number of steps). It gives the minimum, maximum and mean temperature at each step and the temperature field at the end, and needs the material's density and specific heat.

**Limits.** Memory is checked before a solve and the job is refused with a message if it would not fit. The nonlinear, contact, event, fatigue and laminate solvers are first versions, each checked against one published or analytic case. Injection fill, pack and warp are estimates. Without the mesher installed, meshing is unavailable. Flow with the optional solver is off until you set its path.

## 18. Generative design

**What it does.** From a study with preserved and obstacle regions, loads, a safety factor target and manufacturing methods (3D printing, milling, cutting, casting), it runs several searches and gives outcomes with mass and safety factor, which you can apply as mesh or solid bodies.

**How to start.** Make a study of type generative (`simstudy`), then `genrun`; apply a chosen outcome with `genapply`.

**Main commands.** `genrun`, `genapply`. Routes: `GET /api/docs/{doc_id}/gen/limits`, `POST /api/docs/{doc_id}/gen/studies/{sid}/run`, `GET /api/docs/{doc_id}/gen/studies/{sid}/outcomes`.

**Limits.** It works on a voxel grid with a size cap (read `gen/limits`); the shapes are smoothed, not exact. A stress check keeps the outcome under your limit on the grid; it is not a certification. Manufacturing filters are simple (an overhang angle, a draw direction, a tool reach) and do not replace your own review.

## 19. Electronics

**What it does.** Schematic capture with symbols generated from pin counts and names, hierarchical sheets, buses and electrical rule checks; boards with layers, footprints from FormCAD's own land pattern generator, tracks, vias, copper pours with thermal reliefs, design rule checks with fabricator profiles that name their sources, and a two-layer autorouter. Outputs: Gerber X2, Excellon drill, IDF, a 3D board for assemblies, and an outline kept in step with an enclosure part.

**How to start.** `POST /api/docs/{doc_id}/ecad/init` creates the electronics records; the Electronics workspace drives it. Checks: `ecaderc`, `pcbdrc`. Outputs: `gerberexport`, `drillexport`, `idfexport`, `boardstep`, `ecadsync`, `ecadpush`.

**Limits.** The autorouter handles two layers and gives up on what it cannot route, listing the unrouted nets. Design rule profiles are examples with named sources; check your fabricator's own numbers. Exchange with an open electronics suite is on request and needs your own install for anything beyond writing files. Macros are refused on every export.

## 20. Routing: harnesses, tubes and schematics

**What it does.** Harnesses routed through clips with bend radius checks and flattened to a formboard drawing with wire lists and from-to tables; tube and pipe runs with bend tables for benders, generated fittings and cut lists; electrical schematics numbered and matched to harness wires.

**How to start.** `pipespec` then `piperoute`; `harness`; `schemdevice` and `schemwire`.

**Main commands.** `harness`, `harnessexport`, `pipespec`, `piperoute`, `pipecutlist`, `pipebender`, `pipefitting`, `pipeexport`, `schemdevice`, `schemwire`, `schemnumber`, `schemdraw`, `schemwirelist`, `schemexport`.

**Limits.** Tube specs and bend tables are examples you edit; they are not any maker's data. Springback is a number you give.

## 21. Weldments and molds

**What it does.** Weldments: frames of structural members along sketch lines, joints with miters or butts, gussets, end caps, and a cut list with lengths and angles, placed as a drawing table. Molds: draft and undercut analysis, a parting line, a mold block, cavity and core with shrink.

**How to start.** `weldframe`, `weldmember`; `moldsettings`, `moldsplit`.

**Main commands.** `weldframe`, `weldmember`, `weldjoint`, `weldgusset`, `weldendcap`, `weldcutlist`, `weldcuttable`, `weldcutupdate`; `moldsettings`, `molddraft`, `moldparting`, `moldblock`, `moldsplit`, `moldclear`.

**Limits.** Profiles are generated from the dimensions you enter; no standard profile table ships. Mold work is geometry only: no flow, cooling layout or ejector design, and a part with deep undercuts is reported, not solved.

## 22. Toolbox

**What it does.** Twelve generators of common hardware (screws, nuts, washers and similar) from the sizes you give, saved as part files and inserted with mates; a library file and a CSV importer for your own size lists.

**How to start.** `toolboxinsert` or `toolboximport`.

**Main commands.** `toolboxinsert`, `toolboximport`. Routes: `GET /api/toolbox/kinds`, `POST /api/toolbox/part`, `GET /api/toolbox/library`.

**Limits.** Hex nuts (ISO 4032, M1.6 to M64) and socket head cap screws (ISO 4762, M14 to M64 only) can take a Standard size; each row names the published standard it was read from and how well it could be read. Everything else is entered by you or imported from your own CSV (2 MB and 5000 row caps; the path is checked against granted folders). A generated screw is a shape from those numbers, not a certified part.

**Hole sizes.** The hole feature offers coarse thread sizes M1 to M64 with their pitch and tap drill, and clearance holes from M42 to M64, each with its source and its reading status (two sources agree, read twice, read once). A value that could not be read is empty and must be typed. Counterbore and countersink sizes do not ship: no free published source for them was found. The tables are written by `setup/hole_tables.py` from the readings it lists; `python3 setup/hole_tables.py --check` says whether the shipped files match it. Your own `hole-sizes.json` in the data folder adds or replaces rows.

## 23. Inspection and costing

**What it does.** Inspection: collect dimensions and tolerances into a numbered table, balloons, an inspection form and a report, import of measured values; model-based definition views that group product manufacturing information. Costing: a profile of your rates and prices, per-part cost estimates by process and batch, design-for-manufacture findings against thresholds you can edit, design checks, and an emissions estimate from factors you import.

**How to start.** `inspection`, `inspectionexport`, `mbdview`. Costing is in the Costing panel; routes `GET /api/docs/{doc_id}/costing/estimate`, `.../costing/dfm`, `.../costing/sustainability`.

**Limits.** No cost rates, material prices or emission factors ship; the profile is empty and yours to fill, and every number shown traces to a value you entered. DFM thresholds are starting examples with a source and a flag when only one source backs them. Macros may read costing but never write it.

## 24. Limits that apply everywhere

- Every file path is validated; outputs get their extension forced. Every route needs the session token, and every `/api` route but `/api/health` also needs the window key, which only the FormCAD window holds; outside agents reach the engine through `/mcp`.
- Every job that computes has caps checked before it starts, and Cancel where it runs long.
- Where data would need a standards table, FormCAD ships a formula or an empty table you fill, never a copy of a table.
- Numbers from first-version solvers and estimates are labelled in the interface. Treat them as guidance; verify what matters by your own means.

## 25. BIM

The BIM studio gathers the building work in one place, one area per kind of task, picked from the tabs at the top of the stage. This version has the Coordinate, Model, Sheets, Data, Review, Takeoff, Steel, Site, Concept, Systems and Perform areas, and teamwork.

### 25.1 Coordinate

**What it does.** Federate IFC models (IFC2X3, IFC4 and IFC4X3; `.ifc`, `.ifczip`, `.ifcxml`) in one 3D view, read their spatial tree, pick an element in the view or the tree, read and edit its attributes and property sets, delete elements, write georeferencing (IFC4 and later), and save a model back to `.ifc` or `.ifczip`. Check the models against an IDS file and write the failures as BCF. Keep BCF topics with the project: add one at the current view with the picked element and a picture of the view, give it a priority, assignee, due date, labels, links and related topics, set its status, comment on it, add more views, go back to its view, and open or save BCF 2.1 and 3.0 files. FormCAD reads and writes BCF itself: viewpoints keep their cameras (perspective or orthogonal), selection, visibility with exceptions, colouring, clipping planes, lines, bitmaps and snapshots, documents and unknown extra parts of a file are carried through untouched, and a file can be opened in one version and saved in the other. The BCF server section connects the project to a BCF API 2.1 or 3.0 server you name: list its projects, connect with an access token it gave you, push your topics, comments, views and snapshots, and pull other people's. A topic changed both here and on the server since the last sync is reported and kept as yours.

**How to start.** Open an `.ifc` file with File Open, or create a BIM project from the Templates page, then Add IFC model. The first use asks for the BIM worker: Install BIM worker in the BIM models panel downloads it (in a repository checkout, `./formCAD install-bim`). Panels: BIM models, Model tree, IFC properties, Issues and checks.

**Edits and undo.** Each edit is one undo step and stays unsaved until you save the model; the models panel shows how many are waiting. Undo works across saves for property and attribute edits; an element you deleted and saved stays deleted.

**Coordination.** The Coordination panel runs a clash check between two models, or one model against itself, the building included: hard clashes, elements closer than a clearance, or elements touching. Each clash is listed, coloured red in the view, and becomes a BCF topic of type Clash whose viewpoint looks at the clash with both elements selected; click a clash to go to it. Model checks report duplicate GlobalIds, elements without a name, elements not on a storey, duplicates (same class, name, place and shape) and elements placed outside their storey's height. Compare versions reads a newer file of a federated model and colours added elements green and changed ones amber, with the count of deleted ones. Linked IFC files are watched: when one changes on disk, the view reloads it within about ten seconds, unless the project has unsaved edits to it.

**Clash sets.** Save a clash check as a set: its models, rule (hard, clearance or touching), tolerance and clearance, the classes on each side, pairs of classes to ignore (beams meeting columns, slabs on beams), and how to group results (by class pair, by element in either model, or by storey). Run one set or every set again after changes. Each clash keeps its identity (the two elements and the kind of clash) between runs. Its status (new, active, reviewed, approved, resolved), assignee, note and BCF topic carry over. Clashes that are gone are marked resolved along with their topic, and ones that come back are active again. Click a clash in the set's list to go to it. Systems, steel and site models take part through their IFC export linked into Coordinate.

**Agents.** `bim_open`, `bim_query`, `bim_set_properties`, `bim_save`, `ids_check`, `bcf_list`, `bcf_add`, `coord_run`; `formcad_status` reports the worker.

**Limits.** The BIM worker is a separate GPL program (IfcOpenShell with its geometry and BCF libraries) that FormCAD runs as its own process; it is never part of the app. A project federates up to 32 models of up to 250,000 products each. Coordinates are shown relative to the first model's lowest corner so large georeferenced numbers keep their precision. Saving rewrites the whole IFC file; FormCAD does not merge changes made to the same file elsewhere in the meantime.

### 25.2 Model

**What it does.** Author the project's own building: storeys with elevations and heights, grid lines, walls (straight or arced, layered, external or internal, joined at their ends), slabs, roofs (flat, single slope, hipped), columns and beams (rectangle, circle, I, channel, angle and tee profiles, solid or hollow), stairs (straight, quarter turn and half turn with a landing, or spiral round a centre column), railings, curtain walls with mullion grids, doors and windows that cut their host wall, spaces found from enclosing walls or drawn, masses from a room programme turned into storeys, walls, slabs and a roof, parametric objects from the library (each one a node graph you can open and change), freeform elements from any mesh, solid or subdivision body, renovation status (new, existing, demolish, temporary) and classification codes (Uniclass, OmniClass) on any element, and design options shown one at a time. The building appears in the Coordinate view beside federated models and exports as IFC2X3, IFC4 or IFC4X3 with a chosen model view and an exchange mapping of classes, predefined types and property names, made and kept in the Exchange mappings section.

**How to start.** Pick the Model tab in the BIM studio. The stage bar holds the storey filter, the colouring (material or renovation status) and the drawing tools; click in the view on the active storey, Enter or Finish to close an outline. While you draw, the point snaps to wall ends and corners, midpoints, columns, grid crossings and the edges of what is already on the storey; from the last point it locks to the x axis (red guide) or the y axis (green) within a few degrees, or runs parallel or square to the edge you last passed over (accent guide), and it tracks across from a point you rest on for a moment. The label at the cursor gives the length, the angle and what it snapped to. The arrow keys lock the x axis (left and right) or the y axis (up and down) until pressed again; type a length and press Enter to place the next point that far along the cursor's direction; Where nothing on the storey is close, it snaps to a corner of the 3D element under the cursor, such as the end of a roof ridge. Tab accepts the suggested point (closing a wall run or an outline, or the fourth corner of a rectangle). The Tape tool draws a guide line between two clicks that the other tools snap to for the rest of the session; Shift+G clears the guides. The Building model panel holds storeys, grid lines, the other element kinds, massing, design options, element type visibility and the IFC export.

**Main commands.** `bstorey`, `bgrid`, `bwall`, `bslab`, `broof`, `bcolumn`, `bbeam`, `bstair`, `brailing`, `bcurtain`, `bdoor`, `bwindow`, `bspace`, `bspaces`, `bmass`, `bmassbuild`, `boption`, `bobject`, `bstatus`, `bclassify`, `bexport`. Agents: `building_add`, `building_query`, `building_export`.

**Shape and grid tools.** Besides x and y grid lines there are skewed lines (two points), arcs (centre, radius and angles) and radial lines (centre and angle); columns can be placed where any two of them meet. Bind a column, object, wall, beam, curtain wall or stair to one or two grid lines and it follows when the grid moves: a column at a crossing stays at the crossing, and a wall on a line keeps its position along and across the line. Insert a storey above or below another and the storeys over it move up. Copy picked elements to other storeys; doors and windows come with their wall, and an element reaching a higher storey reaches the same number of storeys above its copy. Push and pull a picked element's face: a wall's top, ends or sides (a side changes the thickness on that side only), a slab's, roof's or space's top, bottom or any outline edge, a column's top, a beam's ends. In the BIM models panel, Make editable in the building model turns a linked IFC file's storeys, walls, slabs, columns, beams, doors, windows and spaces into building elements you can edit, each keeping its IFC GlobalId in an Identity property set; what cannot be read as a parametric element stays in the linked model and is counted.

**Presenting the building.** The slider under Storeys pulls the storeys apart by a distance, so each floor can be seen on its own while the model stays as it is. Fly-through records views of the 3D view as you move it, with the seconds between them; Play moves smoothly through them, and Record video writes an MP4 (or WebM where MP4 is not available) at 24, 30 or 60 frames a second. AI visualizer sends a picture of the 3D view and your description to an image service you name (its address, model and request format, either a multipart image edit or JSON with the picture) and shows the picture it returns; the key is kept in this computer's secret store, never in the project, and nothing is sent until you press Render. FormCAD works fully without a provider.

**Limits.** A hipped roof on an L, T or U outline gets its valleys from the convex parts the outline is cut into at its inside corners; on an outline with sloping inside corners the valleys follow those parts, which can differ from a roof framed by hand. Wall joins extend each wall end to the centre of the wall it meets. In fine plan detail, layer lines meet on the mitre at a corner and stop at the face of the wall a T joins. Doors and windows sit in straight walls. A freeform element keeps up to 200,000 triangles. A mesh that is not a closed solid (holes, open edges, overlapping pieces) is wrapped when you add it: the element keeps your mesh and also a closed solid shrunk onto it, which sections, plan cuts, quantities and booleans use. The wrap is accurate to about one sixtieth of the element's largest size (set a smaller cell with `wrap_cell` for more detail), closes gaps up to about three cells wide, keeps a wider opening open (a cup stays a cup with a thin wall) and takes a few seconds for a large mesh; turn it off with `wrap: false`. Spaces are hidden in the view until you tick them under Show element types.

### 25.3 Sheets

**What it does.** Turn the building into a drawing set. Views: floor plans cut per storey at a chosen height, with walls, columns and slabs cut and hatched, what lies below drawn thin, beams and roofs above dashed, door swings, window glazing, door and window tags, room stamps with name, number and area, grid lines with their bubbles, overall and grid dimensions, and the markers of every section and elevation; sections along a line you give, looking to the left of it to a chosen depth, with the cut solid filled and level lines named; elevations from north, south, east or west; 3D views from any direction; door, window and space schedules; and a drawing list. Each view takes a scale, a detail level (coarse fills walls solid, medium hatches them by material, fine adds wall layer lines; by scale picks one from the scale) and a renovation filter (everything with demolished elements dashed, the existing state, or the proposed state). Graphic overrides recolour or hide elements by kind, status, external flag or material. Sheets hold views on ISO or ANSI paper with a border and a title block whose fields fill themselves from the project and the sheet: project, client, project number, drawn and checked by, issue, status, scale, date in Eastern time, sheet number and sheet count. Make sheet set builds plans of every storey, a section through the middle, south and east elevations, the schedules and the drawing list, and packs them onto as few sheets as fit. Publish writes one PDF with every sheet, or one DXF or DWG file per sheet.

**How to start.** Pick the Sheets tab in the BIM studio. The stage shows the chosen sheet; the Sheets panel holds the sheet set, the list of sheets (click one to show it), the views with Place, Take off and Remove, a form to add a view to the shown sheet, the title block fields, the overrides and Publish.

**Live views.** Views are not stored drawings: every preview and every publish draws them from the model as it is. Move a wall in the Model area and the plans, sections and elevations show it the next time they are drawn; there is nothing to refresh.

**Main commands.** `bsheetset`, `bview`, `bsheet`, `bpublish`. Agents: `sheets_edit`, `sheets_publish`.

**Limits.** Hidden lines are removed element by element: an element hides what lies behind its outline, but a single element does not hide its own far edges where it folds back on itself, such as the inside of a U-shaped stair. Dimensions are overall and grid-to-grid chains; place other dimensions in a drawing exported to DXF. Section and elevation markers sit at fixed distances outside the plan. DWG publishing needs the DWG converter set in the interchange settings. A view on a sheet keeps the position Make sheet set gave it; a view you place yourself goes to the first free space.

### 25.4 Data

**What it does.** Work with the building's information. Find elements from a plain sentence (doors wider than 900 on level 0, external walls, rooms over 40 m2, demolished walls) and see them lit in the view. Schedules of doors, windows, spaces, walls or all elements whose editable columns change the model: type a new door width and the door in the view changes. Export any schedule to CSV or XLSX. Give an element computed properties from a formula over its own numbers (width, height, thickness, length, area, volume, any numeric property). Every value changed through a schedule, a property edit or the attribute manager is recorded in the element's history with its old and new value, where it came from and when, in US Eastern time. Shared attributes are a list of property definitions kept for every project, applied to the matching elements of the open one. Handover: export a COBie workbook (contact, facility, floors, spaces, zones, types, components, systems, attributes). An optional lookup searches the buildingSMART Data Dictionary for classes, narrowed to the picked element's IFC class.

**How to start.** Pick the Data tab. The Building data panel holds Find, Schedules, Expressions and history, Shared attributes and Handover; the Coordination panel holds clash checks, model checks, version compare and linked files.

**Main commands.** `bfind`, `bcobie`. Agents: `building_find`, `building_data`, `coord_run`.

**Schedule designer.** Make your own schedules of any building element kind, steel members, reinforcement, all elements, ducts and pipes, equipment, site structures, pipes and grading pads, or punch items. A schedule picks its fields (any property, measured lengths, areas and volumes, property-set values as Pset.Name, and expressions), adds calculated fields from formulas (with comparisons and `x if test else y`), filters rows (equal, not equal, less, more, contains, empty), sorts, and groups with subtotals. Each field can be summed, counted, averaged or given its minimum or maximum, with a set number of decimals. Saved schedules appear in the Schedules list beside the built-in ones. Building values can be typed into them, which edits the model with history; measured values cannot. They export to XLSX or CSV, and Place on a sheet puts them on a sheet that follows the model.

**Online lookups.** bSDD lookups are off until you tick them in the Handover section, and only the person at the window can turn them on. When on, the search text and the IFC class are sent to buildingSMART's public service; nothing else leaves the computer.

**Limits.** Find understands element kinds, statuses, external and internal walls, a storey by name or number, names, and size comparisons (wider, narrower, taller, thicker, larger, smaller, over, under); it says what it understood. Schedules edit the project's own building, not federated IFC models. COBie is written from the building; zones and systems are left empty because the building has none yet. Clash checks need the BIM worker; the building is exported to a temporary IFC file for each run.

### 25.5 Review

**What it does.** Review drawing sets: PDF files of any number of pages, and DXF or DWG drawings shown as one sheet. Move between sheets from the list or by typing a sheet number. Mark up with clouds, boxes, lines, arrows, highlights, text, callouts that link to another sheet (click one to go there) and stamps that carry the reviewer's name and the date and time in US Eastern time. Markup tool sets (a name, a kind, a colour and a text) are kept for every project in your FormCAD data folder, so a team can copy the file to share them. Keep a punch list: title, status (open, in progress, ready to check, closed), assignee, due date, photo, note and a pin on the sheet; export it as CSV, XLSX or BCF, and read that BCF back in the Coordinate area. Compare two sheets: what only the first has is red, only the second blue, both grey, with a description in words of where linework and text changed. Record a voice note and pin it on a sheet; it is recorded and played on this computer.

**How to start.** Pick the Review tab, Add a set in the Review panel, pick a sheet, pick a tool and click on the sheet. Esc cancels a tool, Enter finishes one that takes many points.

**Agents.** `review_edit`.

**Plan sets.** Index a set to read each sheet's number from the PDF's page labels (or the sheet number in its title block) and its title from the PDF's bookmarks; search finds text across every set; binders group sets into one plan set. Save the markups into a copy of the PDF as standard PDF annotations (rectangles for clouds and highlights, lines for arrows, text for notes and stamps), with the author on each, so any PDF reader shows them.

**Markups in depth.** Beyond the kinds above there are ellipses, polygons, polylines, freehand ink (drag on the sheet), text boxes, hyperlinks (click one to open it), images placed from a PNG or JPEG file, dimensions and areas. Dimensions and areas measure at the sheet's scale, or at a scale region's when they lie inside one, and refuse until the sheet is calibrated. Each markup has a status (open, accepted, rejected, completed, cancelled) and a thread of replies; the Markup list shows the current set's markups with their author and status, filters by status, and replying or changing a status records who and when. Completed, cancelled and rejected markups are drawn faded. The annotated PDF carries every kind as its standard PDF annotation (circle, polygon, polyline, ink, line with arrow ends, free text, link, square) with the author and subject, and replies and status changes as reply notes, so a PDF reader shows the thread.

**Tool sets.** Save the current markup tools as a named set, use any saved set, or export a set to a file and import one (imported tools are added to yours). Point FormCAD at a shared folder, such as a network drive your team uses, and sets saved there appear in everyone's list.

**Punch lists in depth.** Items have a priority (low, normal, high, critical), a trade, up to 20 photos, a pin on a sheet or a place in the model with the element, and a history of status changes with who and when. Filter by status, priority or text and save a filter as a view. Export the shown items as a PDF report (a summary table, then a page per item with its facts, note, history and photos), XLSX, CSV or BCF 2.1 or 3.0; Send to Issues turns them into BCF topics in the Coordinate area, with a viewpoint at the model place and the element selected, and sending again updates those topics instead of adding more.

**Limits.** A PDF whose text is drawn as lines, such as one published from FormCAD's own sheets, has no text to number or search; it is numbered 1, 2, 3. Markups stay in the project as well as in any annotated copy. The change description compares ink and text, not meaning. The PDF report embeds JPEG photos and PNG photos without transparency; others are listed by file name. Image markups appear in the annotated PDF as a box with the file name, not the picture.

### 25.6 Takeoff

**What it does.** Measure quantities on a drawing set. Calibrate a sheet with two points and their real distance, by typing the scale, or let FormCAD read a 1:n scale from the sheet's text (DXF and DWG are calibrated from their units); copy the calibration to every sheet of the set. Take off lengths, areas and counts; count one symbol across the whole set by drawing a box around one of them. Each item takes a unit cost, a labour cost per unit and a waste percentage, and the total updates as you go; prices you type are remembered for that item name in your price list for later jobs. Quantities from the building model (walls and slabs by area, beams and railings by length, doors, windows and objects by count) join the list. Export the list as CSV or XLSX. In the Part, Assembly and Manufacture studios the status bar shows a live cost of the open design from the Cost panel's rates, marked with a star while the rates are the examples.

**How to start.** Pick the Takeoff tab with a set added in the Review panel, calibrate in the Scale section, then pick Length, Area, Count or Count a symbol in the set.

**Agents.** `takeoff_edit`.

**Scales, shapes and recipes.** A region of a sheet can carry its own scale (a 1:20 detail on a 1:100 plan), and a check measurement reports the error against a known length. Areas take cut-outs, a depth turns an area into a volume, and a slope percentage turns a plan measurement into its true length or area on a pitched surface. Symbol counting can match a symbol in any of the four rotations, mirrored, and at sizes from half to double. An item's formulas turn one measurement into its materials and labour (for a slab: `q*1.05` m3 of concrete, `p` m of edge formwork, `ceil(a/11.5)` mesh sheets), using q the quantity, a the area, p the perimeter and d the depth. The bid summary groups the job by assembly and adds overhead, profit and tax. Prices typed once are remembered for items of the same name in later jobs.

**Limits.** Accuracy follows the click: at a typical window size one pixel is about 0.3 mm of an A3 sheet. Symbol counting works on the page as it looks at 100 dpi. Plan-set indexing, scale regions, formulas and the bid summary are driven through `review_edit` and `takeoff_edit` in this release; their panel controls follow.

### 25.7 Steel

**What it does.** Steel members and reinforcement in the building. Columns and beams take a profile from the catalogue (IPE, HEA and HEB I-sections, UPN channels, equal angles, square and circular hollow sections, and any profile you add to `profiles.json` in your FormCAD data folder); a beam can slope from one height to another, as a portal rafter does. Bolted end plates join a column and a beam and drill the column's flange; base plates sit under columns; Copy to similar joints puts the picked connection on every other column and beam that meet the same way, and a connection rule can limit that to profiles starting with given letters. Reinforcement: a mesh of bars in two directions fills a slab at a spacing, diameter and cover, clipped to the slab outline; any bar set can be given point by point. The bending schedule lists every bar mark with its shape code (00 straight, 11 one bend, 21 U, 51 closed link, 99 other), number, length, total and mass, splits bars longer than 12 m with laps of 40 diameters, checks cover against the host slab's faces and marks congested sets; it exports to CSV or XLSX and can be placed on a sheet. Shop drawings show a member's side and flange with its holes and dimension chains. NC1 export writes one DSTV NC1 file per catalogue member and per plate. Number erection order and move the slider to see the frame go up step by step. The analytical model (nodes, members and supports, with beam ends snapped to the column axes) exports as JSON for the structural work.

**How to start.** Pick the Steel tab. The Steel and rebar panel holds Members, Connections, Cuts and copes, Reinforcement, Fabrication and erection, and Structural analysis; picking a column, beam, wall or slab in the view fills its id.

**Main commands.** `bconnect`, `brebarmesh`, `bnc1`; columns and beams through `bcolumn` and `bbeam` with a profile name. Agents: `steel_edit`, `structure_edit`.

**Connections and detailing.** The connection library holds end plates, fin plates that drill the beam's web (with slotted holes if you give a slot length), clip angles on both sides of the web, extended end plates with column stiffeners for moment joints, base plates with anchor bolts and an optional grout hole, cap plates, bolted splices of two columns or two beams with flange and web plates, and bracing gussets that join a sloping I-section brace to a column. A beam can be carried by a column or by another beam, by its flange or its web. Each connection is made of real parts: plates (a gusset takes the outline its bolts need), angles, bolt groups with a length worked out from the grip, and welds with their size, sides and length. Members are cut back to the connection, so a fin plate leaves its gap and an end plate its thickness. Cuts and copes holds copes, flange notches, angled ends and weld bevels on any member. Connect every joint places a connection on every joint in one run by rule: base plates under the lowest columns, splices where columns stack, cap plates on the top ones, gussets for braces, and your choice for beam to column and beam to beam; a secondary beam is coped where it meets a primary beam's flanges, and a beam entering a column between its flanges has its flanges notched. Check connections lists edge distances (at least 1.2 hole diameters), pitch (2.2), gauge (2.4), the largest spacing (14 plate thicknesses or 200 mm), holes clear of the root and the flange edge, and whether plates and angles fit between a column's flanges, failures first. Parts of the picked connection lists its plates with mass, angles, bolts and welds. Connection strength takes design forces (shear, axial force, moment) on the picked connection and checks bolt shear on the most loaded bolt (with the eccentricity of a fin plate or clip angles), bolt bearing, bolt tension and combined shear and tension, plate shear on the gross and net section, fillet welds and the concrete under a base plate, from EN 1993-1-8 resistances with partial factors 1.0 and 1.25; it is a check of the connection parts, not of the members, and does not replace an engineer's design.

**Reinforcement by host.** Place bars in the host fills a concrete beam with bottom and top bars hooked at the ends and closed links with 135-degree hooks; a rectangular column with bars on each face, cranked at the top to lap with the bars above, and links; a round column with bars and a spiral; a wall with two faces of vertical and horizontal bars and U-bars at its ends; and a slab as a footing with bars bent up at the edges and an optional top mat. Cover is set per face (top, bottom, sides and ends). Bars longer than a stock bar are split with laps by the project's rules (50 diameters, 40 for anchorage, 135-degree hooks of 10 diameters and 12 m stock by default). Number bar marks gives identical bars the same mark across the project; the bending schedule lists them by mark. Check laps and cover reports laps and hooks shorter than the rules and bars closer to any face of a beam, column, wall or slab than its cover. Hooks, cranks, hooked links and spirals are shape classes of their own. A section through reinforced members draws the cut bars and tags each set with its count, size and mark.

**Fabrication files.** NC1 export writes one DSTV file per member and per plate and angle: the header with saw angles for angled ends, holes with slots, outer contours for copes and notches with weld bevels, inner contours, markings where plates are welded on, and the piece mark. Draw NC1 of the picked piece, or open any NC1 file, to see each face drawn with its contours and holes before it goes to the machine. Plates as DXF writes each plate's outline, holes, slots and mark for a profile cutter. Assembly drawing of the picked member places a sheet with the member, the plates welded to it, weld symbols, and its parts and bolt list; Steel arrangement of this storey places a plan of the members with their marks and every connection's type. IFC export writes reinforcement as bars swept along their real bends, with diameter, length and role, and bolts as fasteners with their size and length.

**Structural analysis.** Columns and beams with a profile become a three-dimensional frame. Beams that meet at a column are joined at it, and a member is split wherever another ends on it. Column bases are fixed or pinned, and beam ends rigid or pinned, for all of them or member by member. Materials come from each member (steel, concrete, timber or aluminium, with their stiffness, density and strength), and section properties from the profile. Load cases carry self-weight, loads along members, loads at joints, and floor loads on slabs. A floor load goes to the beams under the slab by tributary area: each part of the floor goes to its nearest beam, which in a rectangular bay is the 45-degree rule. Combinations add cases with factors; Standard combinations makes 1.35 dead plus 1.5 imposed, 1.35 dead plus 1.5 wind plus 1.05 imposed when there is wind, and dead plus imposed for service. Solve reports, for each case and combination, the vertical load and the reactions that balance it, the largest joint movement, and for each member the largest axial force and bending moment, the sag as span over deflection, and the largest elastic stress over the material strength. Force, shear, torsion and moment along a member are given at 21 points. The deflected shape shows in the 3D view as the Analysis results model, coloured from green to red by that stress ratio. A frame that can move without resistance is reported as a mechanism instead of being solved.

**Steel design checks.** After a solve, the second table of Structural analysis checks every steel member of the chosen case or combination to EN 1993-1-1: the section class, tension, compression, bending about each axis (plastic for class 1 and 2, elastic for class 3), shear with the moment reduced when shear is high, flexural buckling about each axis, lateral torsional buckling of I sections and channels, and the Annex B interaction of compression and bending. Each row gives the governing check and its ratio; a row over 1.0 is marked. The yield strength comes from the member's grade (S235 to S460, lower above 40 mm thickness), and section properties of rolled sections include the root radii. By default the buckling lengths are the analysed member lengths and C1 is 1.0; set ky, kz, klt (0 for a beam held against lateral torsional buckling, such as one under a slab fixed to it) and C1 member by member through `structure_edit` design_settings.

**Analysis limits.** Linear elastic, first order, small deflections; no second-order effects in the analysis. The steel checks use partial factors of 1.0 (set your National Annex values by reading the ratios against them), equivalent moment factors from the end moments (0.95 where a span load dominates), and treat hollow sections as hot finished; class 4 sections are checked with elastic properties and flagged, without local buckling; concrete, timber and aluminium members are not code checked. Floor loads reach beams as uniform loads with the same total as their tributary area. Walls and slabs are loads, not structure.

**Limits.** NC1 files follow FormCAD's reading of the DSTV format and were checked against FormCAD's own reader, not a cutting machine, so check the first files against your machine before cutting steel; tolerance, camber, bending and powder-marking blocks are read but not written. Connection checks cover the geometry of bolts and plates, not the strength of bolts, welds or plates. Rebar shape codes use formCAD's own open names by default: S straight, L one right angle, U two right angles on the same side, Z two right angles on opposite sides, LINK a closed rectangle, X anything else. National standards such as BS 8666 or the US bend types are not open, so formCAD ships none of them but reads any you hold: fill in `docs/examples/shape-codes-template.csv` (one code per shape class) from your own copy of the standard, then Import shape codes in the Reinforcement section and pick it as the project's Shape codes. A shape your file leaves out is scheduled with its `other` code, or with the formCAD name if there is none. Imported tables are kept in the `rebar/` folder of your formCAD data folder and serve every project. A table that has no code for a hooked bar, a hooked link or a crank schedules it under the shape it is built on, and anything else as other. Congestion is the steel area over the slab's section, high above 2 percent.

### 25.8 Site

**What it does.** The ground and the civil work around the building. Point clouds come from LAS files and from CSV, TXT, XYZ or PTS survey points; LAZ and E57 open when the optional `laspy` with `lazrs`, or `pye57`, is installed next to the engine, and FormCAD does not ship either. Large clouds are thinned on a grid for the view and for the surface, keeping the lowest point per cell for the ground. A surface is a triangulated network from a cloud, a point file or listed points, with breaklines that the triangles follow and a longest-edge limit for ragged outlines; the view shows it in elevation bands with contours at any interval and, when asked, slope arrows. Alignments are lines, arcs and spirals (clothoids) from a start point, bearing and station, with a vertical profile of stations and levels; the Alignments section lists the stations where elements meet, the grades, and the ground against the design along the line. A corridor sweeps a road assembly (lanes, crossfall, shoulders) along an alignment and daylights its edges to the ground at a side slope. Grading pads, ponds and swales give cut and fill against the surface, measured exactly on the triangles. Storm and sanitary networks hold structures, whose rims come from the ground, and pipes, checked for least slope, least cover, inverts above rims and outlets higher than inlets. A rain run fills hollows on a grid, draws where water flows and where it ponds and how much; a route finds the cheapest way across the ground under a steepest slope. LandXML 1.2 imports and exports surfaces and alignments with their profiles; IFC 4.3 export writes the terrain and the alignments (horizontal, vertical and stationing) and can link the file into Coordinate so IDS checks run on it.

**How to start.** Pick the Site tab. The Site panel holds Ground, Alignments, Grading, Storm and sanitary, Roads and drainage, Terrain and grading, Rain and routes, and Site exchange. Everything is in millimetres in the project frame; the site shows in the 3D view as the Site model next to the building and the IFC models.

**Main commands.** `bsurface`, `blandxml`. Agents: `site_edit`.

**Roads and drainage.** Check an alignment against a design speed: arcs against the minimum radius v²/(g(e + f)) for the given superelevation and side friction, spirals against the length v³/(R·C) for a rate of change of lateral acceleration C (0.3 m/s³ by default), and grades against a maximum. Station equations relabel stations after a break (shown as km+metres). Offset alignments follow the centreline at a distance, with an optional widening over a station range. A corridor can have several regions, each with its own assembly built from lanes, shoulders, curbs, sidewalks, ditches and a daylight to the ground at a cut and a fill slope; lanes take the superelevation, full on arcs and run in along spirals (or over 30 m at each arc end when there are none). Each corridor keeps its cross sections with ground lines and cut and fill areas, and its volumes by average end areas. Give structures a catchment (area in hectares and runoff coefficient) and Design the drainage network: flows add up downstream by the rational method Q = C·i·A, each pipe takes the smallest standard size whose full-flow capacity by Manning (n 0.013 by default) carries its flow at no less than the minimum slope, slopes are raised where the velocity would be under 0.6 m/s, inverts keep the minimum cover and meet crown to crown at structures, and the hydraulic grade line is worked back from the outfall with a warning where it rises above a rim.

**Terrain and grading.** Breaklines are kept exactly as triangle edges: where they cross they meet at a shared point, survey points that fall on a breakline take its level, and the report says if any stretch could not be kept. Soft breaklines only add points along the line. An outer boundary trims the surface to an outline and hide boundaries cut holes in it (a building footprint, a pond); levels read from the surface, the contours and the volumes all follow the stored triangles, so a breakline ridge or a hole shows everywhere. Edit a surface by adding points, deleting, raising, lowering or setting the level of the points inside an outline, adding a breakline, setting the boundaries, or swapping the shared edge of two triangles. A grading starts from a feature line (x, y, z per point, open or closed) and runs a slope out from each point to daylight on the surface, at the cut slope where the ground is above the line and at the fill slope where it is below; corners are mitred so every side face keeps its slope. It gives cut and fill against the existing ground, and Balance cut and fill raises or lowers the whole feature line until they match (or reach a net target); a building pad can be balanced the same way by its level. Make finished ground pastes the grading into a new surface: the existing ground outside the daylight line, the graded faces inside. The mass haul for a corridor adds the cut (times a shrink factor, 0.9 by default) less the fill from station to station and reports the final balance and the peak and trough of the curve. Survey points keep a name and a code. LandXML now also carries surface breaklines (standard and soft) and boundaries (outer and void), CgPoints, the grading feature lines as plan features, and storm and sanitary pipe networks with structures, rims, sumps, pipe inverts and diameters, both ways.

**Limits.** Spirals are clothoids. Pipe design assumes full-flow conditions for capacity and friction slope and has no time of concentration (give the intensity for the design storm yourself); pressure networks are not designed. Cross-section volumes compare the design section with the ground only between the section's own ends. The rain run is a fill-and-flow on the grid, not a hydraulic model: it has no rainfall rate, infiltration or pipe flow. Network checks are rule checks of geometry. A cloud is thinned to about 300,000 points for the view and 200,000 for a surface. Grading daylights each feature-line point along its own direction, so sharp inside corners can fold and a slope that runs off the surface or does not meet it within the reach (100 m by default) is reported; grading volumes are counted on a grid fine enough for about 160,000 cells over the graded area.

### 25.9 Concept

**What it does.** Early design before the building exists. Masses are drawn from an outline, a height and a number of storeys. Push and pull moves a mass's top or one of its side faces; giving a stretch along a side face pulls only that part out into a wing (a box becomes an L) or pushes it in as a notch, and the mass stays one closed outline. Make building turns a mass into storeys, external walls, slabs and a roof in the Model area. The sun is placed by latitude, longitude, date, time and UTC offset, with true north set against the project; shadows of masses, walls, slabs and roofs are cast on the ground as outlines in the view, and a sun study lists altitude and azimuth at chosen times. Scenes keep a camera and a style (shaded, white model or materials) and are stepped through as a presentation. Trees, people and cars made by FormCAD give scale. Guides measure the distance between two points and stay in the view. A rough stroke is cleaned into a line, arc, circle or polyline, with next steps offered (make a mass from a closed outline, repeat a line at the same spacing, close a line into a square). A photo becomes a tileable texture with its average colour. COLLADA export writes the building, the site and the concept items in metres.

**How to start.** Pick the Concept tab. The Concept panel holds Masses, Sun and shadows, Scenes and style, Entourage, guides and sketch, and Materials and export.

**Main commands.** `bpushpull`, `bmassbuild`, `bdae`. Agents: `concept_edit`.

**Limits.** Push and pull works on masses (extruded outlines), not on the faces of any solid; a push that would split the mass or leave a hole is refused. Shadows are outlines on the ground plane at level 0 computed from the sun, not shadow maps in the viewport or the path tracer, and they fall on the ground only, not on other elements. Walking with gravity, inference snapping, groups, exploded views and fly-throughs are not part of this version. Sketch cleanup works on strokes given as points; drawing strokes in the view comes later.

### 25.10 Systems

**What it does.** Building services drawn on the building. Systems have a name and a type (supply, return or exhaust air, heating, chilled or domestic water, drainage, sprinkler) and a colour from their type. Ducts (round or rectangular) and pipes follow a path of points; equipment (air handlers, fans, pumps, boilers, chillers, terminals, tanks) is placed as a box. A run is sized from its flow: round ducts by equal friction (Darcy-Weisbach with the Colebrook friction factor for galvanised steel, rounded up to the standard diameter), rectangular ducts by the equivalent diameter at a chosen aspect ratio, and pipes as the smallest standard bore under a velocity and pressure-drop limit. The systems browser lists each system's runs, sizes, total length and friction loss. IFC 4.3 export writes duct and pipe segments and equipment grouped into distribution systems and links the file into Coordinate, where clash checks run against the building.

**How to start.** Pick the Systems tab. Add a system, then runs and equipment in the Systems panel.

**Main commands.** Agents: `systems_edit`.

**Limits.** Fittings are drawn as rounded joints and add no pressure loss; flows are entered per run, not summed through a network; no automatic routing.

### 25.11 Perform

**What it does.** Building performance from the model. Spaces become thermal zones (or, without spaces, the slabs of each storey with the storey height); their outlines give the walls, floors and roofs, with windows and doors from the walls they sit in. gbXML 7.03 export writes the campus, storeys, spaces, surfaces, openings and constructions, and validates against the published 7.03 schema. With EnergyPlus installed (9.6 or newer, from its publisher, separately), an annual run writes the same model as an EnergyPlus input with ideal loads, office occupancy, lighting and equipment, runs it with a weather file and reports site energy, energy per floor area, heating, cooling and end uses back into the panel. Life cycle figures give embodied carbon (GWP-total, modules A1 to A3, kg CO2e) from the model's quantities per material (wall, slab and roof volumes and areas, frame volumes). Each material takes a factor from the library: FormCAD ships 481 generic datasets of ÖKOBAUDAT (release OBD_2024_III, European, EN 15804+A2), and you can import the Carbon Leadership Forum's North American Material Baselines spreadsheet (download it from the CLF site, then Import CLF baselines) and openEPD declarations, for example exported from EC3. The panel suggests factors for each material and searches the library; your own CSV table wins over the library for the materials it lists. Results name every source used.

**How to start.** Pick the Perform tab. Set the latitude, longitude and postcode, then export gbXML or run a year. FormCAD looks for EnergyPlus on the path, in its usual install folders, or at the path in `FORMCAD_ENERGYPLUS`, and lists the weather files that come with it.

**Main commands.** `bgbxml`. Agents: `perform_edit`.

**Limits.** Constructions are one default set (insulated concrete walls and roof, double glazing); interior walls and floors are adiabatic; HVAC is ideal loads, not a designed system. FormCAD does not ship EnergyPlus. Life cycle covers A1 to A3 only; ÖKOBAUDAT values are German and European averages and CLF values North American, so pick the source that matches where the building is. The EC3 live lookup is not built: EC3's API needs a professional account, so its declarations come in as openEPD files. Values per kg need a density; ÖKOBAUDAT datasets carry one where published.

### 25.12 Teamwork

**What it does.** Several people work on one BIM project from their own computers on your own network. One FormCAD hosts the project (Team panel, Start hosting) and shows an address and a token once; the others join with the address, the token and their name. Hosting on a network address serves the project over https with a certificate the host makes for itself, and shows its fingerprint: a person joining from another computer types that fingerprint too, FormCAD checks that the server it reached has that certificate before it sends the token, and it keeps the certificate with the shared project so every later connection is checked the same way. A wrong fingerprint stops the join. Building edits go to the host as they are made and arrive in the others' windows within seconds. Reserving elements keeps them yours: an edit by someone else to a reserved element is refused and their copy stays as it was, until you release it. Each person's new elements get their own numbers, so two people adding walls at once do not collide. Review is shared the same way, as a live review session: drawing sets, markups with their status and replies, punch items and BCF topics go to everyone who has joined, each reviewer's new markups and punch items are numbered in their own range, and joining a session that already has a review takes that review. A set whose file sits at a different place on your computer is pointed at your copy with Relink (`review_edit`), and keeps every markup.

**How to start.** In the Coordinate tab, the Team panel. To share beyond this computer, host on this computer's network address, on a network you trust.

**Main commands.** Agents: `team_edit`.

**Limits.** Changes to the building model and the review are shared; site, concept, systems and sheets stay with each copy, and so do voice notes, takeoff and snapshot pictures (their files stay on the computer that made them). Between computers the connection is https with the host's own certificate and a shared token (plain http is accepted only for a server on the same computer); there is no account system and no hosted service. The standalone team server (`python -m app.team.server`) does the same on a network address and prints the fingerprint; `--plain` turns that off. If two people change the same unreserved element, the later change wins.

## 26. formCAD in the browser

**What it does.** The same app runs in a browser tab with nothing to install and no server. The engine and the OpenCascade kernel run inside the tab in WebAssembly, so files you open are read from your disk into the tab and saved back to your disk; they are never uploaded. Documents and settings you keep in the app are stored in the browser's private storage for that site.

**How to start.** Open the site that hosts the web build. The first start downloads the engine (about 50 MB, plus 24 MB for the kernel); later starts are quicker where the browser keeps those files in its cache. Working without a network after that is not yet promised. Open and Save As use your browser's file dialogs; where a browser cannot write to a chosen file, Save As downloads the file instead.

**Building it.** `python3 setup/build_web.py` assembles `frontend/web-public/` (Pyodide, the engine's packages, the engine's source and the kernel), then `npx vite build -c vite.web.config.ts` in `frontend/` writes `frontend/dist-web/`, a static folder for any web host. `setup/build_web_wheels` rebuilds the two engine packages that have no browser build of their own.

**Limits.** Desktop-only for now: the agent dock and the local MCP server (a browser cannot start command-line tools), hosting a team server (joining one works on the same computer; a server on another computer uses its own certificate, which a browser does not accept), EnergyPlus runs, the IFC and BIM worker, the mesher, the DWG tools and photoreal render jobs. The browser kernel is OpenCascade 7.9.3 where the desktop has 8.0.1; geometry is the same for everything formCAD does today, but a file written by one may differ in small numeric ways from the other. Autosave and crash recovery do not run in the browser; save often. A tab has less memory than the desktop engine, so very large models are better on the desktop.
