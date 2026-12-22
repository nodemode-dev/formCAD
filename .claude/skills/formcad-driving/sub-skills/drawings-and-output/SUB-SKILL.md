---
name: drawings-and-output
description: Produces drawing views, annotation, BOM tables, toolbox parts, inspection reports, sheet sets and PDF output in FormCAD. Use for layouts, views, sections, balloons, title blocks, plotting, numbering the sheets of many drawings, and publishing or packing them.
---

# Drawings and output

Verified recipe: `formcad_open_document` a granted `.fcad` part or assembly (the model stays in the same document; a view cannot reference another file for an agent); `cmd_viewbase` with `direction` front, `scale` 0.5, `position` [100,100] and `layout` Layout1 (layout is required); `cmd_viewprojected` with `parent` V1 and `rel` right; `cmd_viewsection` with `parent`, `kind` full, `line` and `letter`; `cmd_bomtable`; `formcad_export` with `path` ending `.pdf` and `layout` Layout1. Views report `state.status`; changed models mark views stale, refresh with `cmd_viewupdate`.

## Annotating a view

`viewbase` returns a `handle` (a number) and a `name` (V1). These commands take the handle as `view`; the name fails. All of them follow the model.

- `drawdetail` `view`: center marks, hole callouts and the driving dimensions of the sketches, in one step. `callouts` false or `dimensions` false leaves a part out. A sketch without dimensions gives none.
- `holecallouts` `view`: one text per kind of hole, such as "3x ⌀6.60 THRU, CBORE ⌀11.00 x 6.80 DEEP".
- `viewordinate` and `viewbaseline` `view`, `what` holes, corners or all, `axis` x, y or both: sets from one corner. A second call replaces the first set of that kind.
- `holetable` `view`, `point`: tags, positions and sizes. A hole seen at an angle is not listed.
- `viewcutout` `view`, `polygon`, `depth`: a broken-out section. The points are model lengths from the middle of the view, not paper positions, and the depth counts from the front of the model. `clear` true removes it.
- `weldsymbol` `tip` (on the joint), `point` (start of the reference line), `arrow_side` and `other_side` such as `{"type": "fillet", "size": "5", "length": "50", "pitch": "100"}`. Types: fillet, square, v, bevel, u, j, plug, spot, seam. `handle` changes one that is there.
- `bomtable` `point`, `columns`, with `config` and `prop:NAME` beside the usual ones; `bomupdate` after the assembly changes. `autoballoon` names parts it cannot see in the view: pass those on.

A view of a large model is drawn quickly first and exactly when something is attached to it, which takes some seconds.

More: `viewdetail viewaux viewbroken viewcrop viewedit viewdelete viewprojection`, annotation `balloon autoballoon titleblock gdtframe datumsym finishmark centermark viewdim`, tables `table table.setcell tableexport`, `bomexport`, plot `plot pagesetup exportpdf pngout svgout publish`.

## Sheet sets

A `.fcset` file lists layouts of many drawings. Verified order, all through `formcad_execute`:

1. `sheetset` `action` new, `path` (ends `.fcset`), `name`, `props` such as `{"client": "Example"}`.
2. `sheetset` `action` add, `path`, `file` (a saved drawing), `group`. It adds the file's layouts; it does not make new ones.
3. `sheetset` `action` renumber, `path`, `start` such as `A-101`; then `action` check: `problems` must be empty.
4. `sheetlist` `path`, `point` places a table in the open drawing that follows the set.
5. `sheetpublish` `set_path`, `path` (the PDF), `index` true, optional `sheets`; `sheetpackage` `set_path`, `path` (the zip). Read `missing` and `unsaved` before you report success.

Title block texts show the set with `%{sheet:number}`, `%{sheet:title}`, `%{set:name}` and `%{set:client}`.

Toolbox and inspection: `toolboxinsert toolboximport inspection inspectionexport mbdview`. Sizes ship for hex nuts, hexagon head and socket head cap screws, washers, square and rectangular tubes and angles, each with its source; pins, bearings, beams, channels, round tubes and flat bars take sizes from the person or their own CSV. Weld cut tables: `weldcuttable weldcutupdate`.
