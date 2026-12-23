---
name: drafting-2d
description: Drafts and inspects 2D drawings in FormCAD with verified tools. Use for lines, circles, polylines, text, dimensions, layers, hatch, blocks, copy and paste between drawings, draw order, duplicate clean-up, areas, PDF pages as objects, checks against an office standard, queries and render checks.
---

# Drafting 2D

Create: `formcad_new_document` with template `metric` or `drawing-mm-a3` (millimetres) or `inch`.

Structured tools with curated schemas: `cmd_line` (`points`, `closed`), `cmd_circle` (`center`, `radius`), `cmd_arc` (three `points`), `cmd_rectang` (`p1`, `p2`), `cmd_pline` (`vertices`), `cmd_polygon`, `cmd_text` (`point`, `text`, `height`), `cmd_mtext`, `cmd_move`, `cmd_copy`, `cmd_rotate`, `cmd_scale`, `cmd_mirror`, `cmd_offset`, `cmd_erase`, `cmd_zoom`, `cmd_setvar`. Each returns the new `result.handle`.

Through `formcad_execute`, with `command` and `args` (all run and checked):

| Wanted | Command and arguments |
| --- | --- |
| Area and perimeter | `area` `handle`; with holes `add` [outline], `subtract` [holes] |
| Everything like this one | `selectsimilar` `handles` returns the matching handles |
| Remove copies, merge overlaps | `overkill` `all` true, or `handles`; report `deleted` and `merged` |
| Front, back, above, under | `drawordertofront`, `drawordertoback` `handles`; `draworderabove`, `draworderunder` `handles`, `reference`; `hatchtoback` |
| Hide the rest, show again | `isolateobjects` or `hideobjects` `handles`; `unisolateobjects`. Not an undo step: show everything again before you finish |
| Copy to another drawing | `copyclip` `handles`, `base`; then in the other `document` `pasteclip` `point`, `pasteblock` `point` or `pasteorig` |
| Many texts | `scaletext` `handles`, `height`; `tcount` `handles`, `mode` prefix, `start`; `txt2mtxt` `handles` |
| A PDF page as objects | `pdfimport` `path`, `page`, `scale` (50 for 1:50) |
| Office standard | `standards` `action` check, `standard` (a file); `action` fix; many drawings: `standardsbatch` `standard`, `files`, `out` a `.html` report |

The clipboard is shared by everyone on this engine, the person included: copy and paste in one go. Check a `pdfimport` by measuring one length that the sheet states.

Everything else is typed: `formcad_command_line` with the whole command, for example `dimlinear 0,0 100,0 50,-10 ` (a trailing space is Enter). Commands: `dimlinear dimaligned dimangular dimradius dimdiameter qdim`, `hatch -hatch`, `layer -layer layer.new layer.set`, `block -block insert -insert`, `xref`, `trim extend fillet chamfer array`, `table`, `leader mleader`.

Inspect: `formcad_inspect` (counts, layers, extents), `formcad_query_entities` (`kind`, `layer`, `window`, `geometry` false for light output), `formcad_find_text`, `formcad_render` (PNG image), and measure tools `cmd_measuregeom`, `cmd_list`; `dist` and `id` have no tool form, so type them with `formcad_command_line`.

Recipe, plate with hole: new `metric` document, `cmd_rectang` p1 [0,0] p2 [100,60], `cmd_circle` center [20,30] radius 5, typed `dimlinear`, `formcad_query_entities` to confirm counts, `formcad_render` to look, `formcad_export` to a granted `.pdf`, `formcad_save_document` to a granted `.fcad`.
