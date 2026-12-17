# Files and output

Opening, saving, exchanging and printing drawings. Part of the [[User-Manual]]. The full detail, with every limit, is chapter 4 of `docs/MANUAL.md`.

## The FormCAD file

A project is one .fcad file. It holds the drawing, the part feature trees, assemblies and every record the workspaces add (studies, setups, boards, runs). Undo and redo cover all of it, and most workspace settings live in the file, so an undone change stays undone after saving and reopening. FormCAD autosaves and keeps backups (Preferences, Open and Save, Autosave and backup); File, Drawing Utilities, Drawing Recovery Manager... opens what was saved before a crash.

## New, open and save

- **File, New** (Mod+N) or **New from Template...** starts a drawing.
- **File, Open...** (Mod+O) picks the format by the file's extension. Drawings also open from the Home screen, where you can drop a .fcad, .dxf or .ifc file to open it.
- **File, Save** (Mod+S) and **Save As...** (Shift+Mod+S). Save As chooses the format by the extension you give.
- **File, Default Save Format** makes DXF or DWG the default, and the DWG or DXF version (2018, 2013, 2010, 2007, 2004 or 2000).
- If an imported file's units differ from the drawing's, FormCAD asks whether to convert or keep the numbers.

## Formats

| Kind | Formats |
| --- | --- |
| Native | .fcad |
| 2D exchange | DXF (release 12 to 2018), DWG (open: release 2 to R12, R13, R14, 2000 to 2018; save: 2000, 2004, 2007, 2010, 2013, 2018), SVG (read) |
| 3D exchange (needs the kernel) | STEP (AP203, AP214, AP242 with product manufacturing information), IGES, 3DM |
| Meshes | STL, OBJ, PLY, 3MF, GLB. STL and OBJ carry no unit, so each import and export warns |
| BIM | IFC2X3, IFC4, IFC4X3, IDS, BCF 2.1 and 3.0 (see [[Workspaces-BIM]]) |
| Output | PDF (with layers and searchable text), PNG, SVG |

**DWG.** FormCAD reads and writes DWG with its own reader and writer, keeping layers, blocks, dimensions, multileaders, tables, solids and the drawing's non-graphical objects. For release 1, password-protected or damaged files, or to save DWG through another program, turn DWG on in Preferences, Open and Save, DWG files, and either point FormCAD at a converter you installed, or install the DWG tools when they are offered (GNU LibreDWG, downloaded and checked file by file; it saves DWG 2000 only). What a save leaves out is listed in the save notes.

**STEP.** A STEP file with something FormCAD cannot represent opens with a report of what was dropped.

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

**File, Batch Publish...** plots layouts of the current drawing, and of other drawings you name (FormCAD, DXF or DWG files), into one PDF in the order listed, each with its own page setup. **Sheet Books to PDF...** opens the same publish dialog. There is no sheet set manager.

## On Android

Drawings open from Files, mail and other apps. Every save to the device goes through **File, Save a Copy to the Device...**, which opens Android's save sheet so you choose the place and name; **File, Share...** sends the saved drawing to another app. DWG files that need the DWG tools, STEP, IGES and 3DM (which need the kernel) are desktop only. See [[Manual-Android]].
