# Files and output

Opening, saving, exchanging and printing drawings. Part of the [[User-Manual]]. The full detail, with every limit, is chapter 4 of `docs/MANUAL.md`.

## The FormCAD file

A project is one .fcad file. It holds the drawing, the part feature trees, assemblies and every record the workspaces add (studies, setups, boards, runs). Undo and redo cover all of it, and most workspace settings live in the file, so an undone change stays undone after saving and reopening. FormCAD autosaves and keeps backups (Preferences, Open and Save, Autosave and backup); File, Drawing Utilities, Drawing Recovery Manager... opens what was saved before a crash.

## New, open and save

- **File, New** (Mod+N) or **New from Template...** starts a drawing.
- **File, Open...** (Mod+O) picks the format by the file's extension. Drawings also open from the Home screen.
- **Drop files on the window** to open them, one or several at once, of any type Open takes. The original is not touched; Save asks where to put the drawing. Drop an assembly together with its parts. A dropped IFC model is kept as a copy in the data folder. Dropping was tried in the browser, not yet in the desktop window.
- **File, Save** (Mod+S) and **Save As...** (Shift+Mod+S). Save As chooses the format by the extension you give.
- **File, Default Save Format** makes DXF or DWG the default, and the DWG or DXF version (2018, 2013, 2010, 2007, 2004 or 2000).
- If an imported file's units differ from the drawing's, FormCAD asks whether to convert or keep the numbers.

## Formats

| Kind | Formats |
| --- | --- |
| Native | .fcad |
| 2D exchange | DXF (release 12 to 2018), DWG (open: release 2 to R12, R13, R14, 2000 to 2018; save: 2000, 2004, 2007, 2010, 2013, 2018), SVG (read) |
| 3D exchange (needs the kernel) | STEP (AP203, AP214, AP242 with product manufacturing information), IGES, 3DM, Parasolid (open: .x_t, .x_b; save: .x_t), ACIS (open: .sat, .sab) |
| Files of other programs (open only) | SolidWorks (.sldprt, .sldasm, .slddrw), SketchUp (.skp), Revit (.rvt, .rfa, .rte), JT (.jt), Grasshopper (.gh, .ghx) |
| Meshes | STL, OBJ, PLY, 3MF, GLB, glTF. STL and OBJ carry no unit, so each import and export warns |
| Pictures and PDF pages | PNG, JPEG, TIFF, BMP and PDF, attached under a drawing; a PDF page can also become drawing objects |
| BIM | IFC2X3, IFC4, IFC4X3, IDS, BCF 2.1 and 3.0 (see [[Workspaces-BIM]]) |
| Output | PDF (with layers and searchable text), PNG, SVG |

**DWG.** FormCAD reads and writes DWG with its own reader and writer, keeping layers, blocks, dimensions, multileaders, tables, solids and the drawing's non-graphical objects. Objects it cannot decode are drawn from their stored picture and go back into the file unchanged when you save in the DWG version it came in. A 2000 file does not keep the draw order; from 2004 on it does. For release 1, password-protected or damaged files, or to save DWG through another program, turn on Use a DWG converter in Preferences, Open and Save, DWG files, and either point FormCAD at a converter you installed, or install the DWG tools when they are offered (GNU LibreDWG, downloaded and checked file by file; it saves DWG 2000 only). What a save leaves out is listed in the save notes. Tables drawn in other programs open as FormCAD tables with their cells, from DXF and DWG; a table with blocks in its cells keeps its picture.

**STEP.** A STEP file with something FormCAD cannot represent opens with a report of what was dropped.

**What comes over from other programs.**

| File | You get | Left out |
| --- | --- | --- |
| SolidWorks | finished solids of each configuration; simple parts (extrusions, cuts, revolves, holes, chamfers, rows of copies) with an editable feature list; assemblies with every part in place; the lines of drawing sheets | the feature list of other parts, dimensions of sketches, mates, live views |
| SketchUp, versions 6 to 21 | groups, components, layers, colours, loose lines and texts, as meshes; pictures from files older than version 2021 | pictures of later files, dimensions, section planes, scenes |
| Revit, checked with 2022 and 2024 | a BIM project: elements with their data, editable where the shape matches, levels, grids, rooms, views, schedules, sheets | families as parametric objects, links, perspective views, renderings, legends, detail views; the import report names them |
| JT, versions 8 to 10 | exact solids where the file has them, else the finest mesh; names, placements, units, colours, layers, wireframes; annotations as text | picture textures, colours of single faces |
| Grasshopper | the graph with its wires, sliders and notes | results of components FormCAD does not have, which stay as placeholders; scripts are kept as text and never run |
| Parasolid, ACIS | real solids and sheets | bodies that could not be rebuilt; the report names them |

A file FormCAD cannot read is refused with a line that says what it is and how to bring it over.

**Colours and pictures of faces.** GLB keeps material and picture; OBJ with its MTL file keeps colour, metal, roughness, opacity and picture (keep the files in one folder); 3MF keeps colour, opacity and PNG or JPEG pictures; STEP and IGES keep the colours of bodies and faces; STL has none. A building goes into DXF and DWG as the floor plans of its storeys.

**Open with.** FormCAD stands under Open with for the files it reads and is the default only for .fcad.

## Import and export

File, Import... and File, Export... handle the other formats. File, Export to PDF... writes a PDF directly. In the Part workspace, the sheet metal flat pattern has its own export.

## Plotting and printing

1. **File, Print...** (Mod+P) opens the Plot dialog.
2. Choose the **Printer/plotter**: a PDF, PNG or SVG device, one of your own devices from Plotter Manager..., or any printer this computer can print to, listed as **Printer: <name>** with standard paper sizes.
3. Choose the paper, the area, the scale and the plot style (File, Plot Style Manager...). **Plot Preview** shows the result.
4. For a printer, set **Copies** (1 to 999). OK sends the plot to the printer instead of asking for a file.

**Print servers.** **Add Print Server...** in the Plot dialog takes an IPP address (ipp://, ipps://, http:// or https://), or on Windows a shared printer as \\server\printer. FormCAD keeps it with your settings.

Printing from Windows and macOS, to an ipps:// server and to a physical printer is untested in v0.68.0; CUPS and IPP were tested on Linux with a PDF printer. If a printer misbehaves, export to PDF and print that.

**Page setups.** File, Page Setup Manager... keeps named setups per layout.

## Publishing many sheets

**File, Batch Publish...** plots layouts of the current drawing, and of other drawings you name (FormCAD, DXF or DWG files), into one PDF in the order listed, each with its own page setup. **Sheet Books to PDF...** opens the same publish dialog.

**Sheet sets.** File, Sheet Set Manager collects the layouts of many drawings in one `.fcset` file.

1. **New...**, then **Add drawing...** for each drawing. The layouts must exist already; the panel does not make new ones.
2. Give each sheet a group, a number and a title, or press **Renumber**.
3. **Place sheet list** puts a table of the sheets in a drawing. A title block text such as `%{sheet:number}` or `%{set:name}` shows the set's values.
4. **Check files** names what is missing.
5. **Publish set...** writes one PDF with an index page, bookmarks and sheet numbers. **Package...** makes a zip with every file the sheets need.

## Checking against your office standard

Tools, **Drawing Standards...**: link a standards file, or a drawing whose layers and styles are right, and press **Check**. **Fix**, **Fix all** and **Ignore** act on the list, and Undo takes a fix back. **Check many drawings...** goes through a folder and writes a report; it fixes only FormCAD files that are not open.

## On Android

Drawings open from Files, mail and other apps. Every save to the device goes through **File, Save a Copy to the Device...**, which opens Android's save sheet so you choose the place and name; **File, Share...** sends the saved drawing to another app. DWG files that need the DWG tools, STEP, IGES and 3DM (which need the kernel) are desktop only. See [[Manual-Android]].
