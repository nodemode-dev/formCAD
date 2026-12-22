---
name: drawings-and-output
description: Produces drawing views, annotation, BOM tables, toolbox parts, inspection reports, sheet sets and PDF output in FormCAD. Use for layouts, views, sections, balloons, title blocks, plotting, numbering the sheets of many drawings, and publishing or packing them.
---

# Drawings and output

Verified recipe: `formcad_open_document` a granted `.fcad` part or assembly (the model stays in the same document; a view cannot reference another file for an agent); `cmd_viewbase` with `direction` front, `scale` 0.5, `position` [100,100] and `layout` Layout1 (layout is required); `cmd_viewprojected` with `parent` V1 and `rel` right; `cmd_viewsection` with `parent`, `kind` full, `line` and `letter`; `cmd_bomtable`; `formcad_export` with `path` ending `.pdf` and `layout` Layout1. Views report `state.status`; changed models mark views stale, refresh with `cmd_viewupdate`.

More: `viewdetail viewaux viewbroken viewcrop viewedit viewdelete viewprojection`, annotation `balloon autoballoon titleblock gdtframe datumsym finishmark centermark viewdim`, tables `table table.setcell tableexport`, `bomexport`, plot `plot pagesetup exportpdf pngout svgout publish`.

## Sheet sets

A `.fcset` file lists layouts of many drawings. Verified order, all through `formcad_execute`:

1. `sheetset` `action` new, `path` (ends `.fcset`), `name`, `props` such as `{"client": "Example"}`.
2. `sheetset` `action` add, `path`, `file` (a saved drawing), `group`. It adds the file's layouts; it does not make new ones.
3. `sheetset` `action` renumber, `path`, `start` such as `A-101`; then `action` check: `problems` must be empty.
4. `sheetlist` `path`, `point` places a table in the open drawing that follows the set.
5. `sheetpublish` `set_path`, `path` (the PDF), `index` true, optional `sheets`; `sheetpackage` `set_path`, `path` (the zip). Read `missing` and `unsaved` before you report success.

Title block texts show the set with `%{sheet:number}`, `%{sheet:title}`, `%{set:name}` and `%{set:client}`.

Toolbox and inspection: `toolboxinsert toolboximport inspection inspectionexport mbdview`; sizes are user entered or imported from the user's own CSV, never shipped. Weld cut tables: `weldcuttable weldcutupdate`.
