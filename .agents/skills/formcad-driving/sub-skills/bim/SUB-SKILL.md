---
name: bim
description: Drives the BIM studio of FormCAD through MCP to author a building (types, walls, slabs, roofs, openings, rooms, masses), publish its drawing set with dimensions and tags, query and schedule its data, run clash checks, review and take off drawing sets, detail steel and rebar, route ducts, pipes and wiring, work out heat loss, federate IFC models, edit their elements, check them against IDS and keep BCF issues. Use for IFC, IDS, BCF, georeferencing, building services or building models.
---

# BIM

A BIM project is a document made from the template `bim`. It holds the list of federated IFC files, their unsaved edits, the BCF topics and the last IDS runs; the IFC files stay where they are and are written only by `bim_save`.

## Before anything

1. IFC work needs the BIM worker; authoring, sheets, data, review, steel, services and site do not. `formcad_status` gives `bim.state`. When it says `not installed`, tell the person to use Install BIM worker in the BIM models panel (about 100 MB, macOS, Windows and Linux); in a checkout it is `./formCAD install-bim`. Never try to install it yourself. BCF and Revit projects work without it. Release 0.9.0-4 opens large models quickly and in parts, and refuses to save over a file with lines it could not read: pass that on and save under a new name. An older one cannot see such lines; FormCAD then keeps the original as `.bak`, and the person should install the newer worker.
2. `formcad_new_document` with `template: "bim"`, or open an `.ifc` file or a Revit project with `formcad_open_document` (it makes a BIM project; for Revit see `sub-skills/interchange-and-electronics/SUB-SKILL.md`).
3. Every path (IFC, IDS, BCF) must lie in a granted folder.

## Tools

| Tool | Use |
| --- | --- |
| `bim_open` | add an `.ifc`, `.ifczip` or `.ifcxml` file; returns its model id (`M1`, `M2`) |
| `bim_query` | `what: summary` (models, unsaved edits, topics, IDS runs), `tree` (spatial tree of one model), `props` (up to 50 elements by GlobalId), `georef` |
| `bim_set_properties` | `op: pset` (values, `null` removes), `op: attr` (Name, Description, ObjectType, Tag, LongName), `op: delete` (by GlobalId); one undo step each |
| `bim_save` | write a model's edits to its file or a new `.ifc`/`.ifczip` path |
| `ids_check` | check models against an IDS file; `bcf_out` writes the failures as BCF |
| `bcf_list`, `bcf_add`, `bcf_edit` | read, add and change BCF topics, optionally pointing at elements |
| `bim_links` | shared coordinates and true north (`survey`), where each linked model sits (`place`), copied levels and grids watched for moves (`monitor`, `monitor_act`) |

**Writing files.** Into a granted folder: the building as IFC with `building_export`, a linked model with `bim_save`, BCF with `bcf_edit` `save`, schedules and COBie with `building_data` (`export`, `cobie`), takeoff and punch lists with `export`, steel lists with `steel_edit`, sheets with `sheets_publish`. A path outside the granted folders is refused: report it and ask the person to grant the folder.

## Authoring the building (Model area)

The project's own building lives beside the federated models as the model `B`. `building_add` adds storeys, grid lines and elements (`element` with one record such as `{"kind": "wall", "start": [0,0], "end": [5000,0]}`, or `elements` with a list of up to 2000), finds spaces from walls, makes a mass from a room programme and turns it into a building; `building_query` reads it back with room areas and wall lengths; `building_export` writes IFC. The same abilities exist at the command line (`bstorey`, `bwall`, `bslab`, `broof`, `bdoor`, `bspaces`, `bexport` and the rest of the `building` group). Order: storeys, then grid lines, walls per storey, slabs, openings in walls by wall id, spaces from walls, roof, then check (`building_query` with `check`), then export and check the IFC with `ids_check` after `bim_open`.

**Types and changes.** `building_types` `starters` loads common types; `add` takes `kind`, `name` and `layers` `[{"material": "concrete", "thickness": 100, "function": "structure"}]` (functions structure, substrate, insulation, membrane, finish; `k` for conductivity); `assign` takes `elements` and `type`. After that change the type, not each wall: `edit` with `id` and the values. `reset` drops values an element holds of its own. `building_edit` changes what is there: `element` (fields), `move` (`elements`, `dx`, `dy`; walls that meet stay joined), `attach` (walls to a roof), `roof_edges`, `stair_opening`, `room_at` (`storey`, `at`, `name`: a room that follows its walls), `ceilings`, `zone`. `building_add` `copy_to_storeys` with `elements`, or `from` (a storey, all of it), and `storeys` copies with doors, windows, openings, bars and connections; it returns `{made, storeys, already}`, and what stood there already is not made twice. Read `building_query` after a move: room areas must have followed.

## Drawing sets (Sheets area)

`sheets_edit` with `make_set` builds plans, a section, elevations, schedules and a drawing list on sheets; `view`, `sheet` and `place` add and arrange more; `titles` fills the title block; `rules` recolours or hides elements by kind, status or material. `sheets_publish` writes one PDF, or one DXF or DWG per sheet, into a granted folder. Views are drawn from the building every time, so publish after the model is right; there is nothing to update. A section looks to the left of its line from `p0` to `p1`. Commands: `bsheetset`, `bview`, `bsheet`, `bpublish`.

Notes follow the model. `note` with `view`, `type` `row` and `p0`, `p1` dimensions every wall face the line crosses. For one dimension, `snap` two points (`view`, `p`, `tol`) and pass the returned `ref`s as `refs` of a `dim` note. `tag_all` takes `view`, `kind` and `what` (mark, type, name, keynote, fire, size, area). `template` and `keynotes` keep settings and texts for all views.

## Data and coordination

`building_find` turns a sentence into element ids and says what it understood; check that before acting on the ids. `building_data` reads and edits schedules (an edit changes the model and is recorded in the element's history), adds formula properties, applies the shared attribute list and writes COBie. `coord_run` with `clash` finds clashes between two models (model `B` is the building) and adds a BCF topic per clash; `checks` reports duplicates, missing names and elements off their storey; `compare` lists what changed in a newer file. Report counts and the first few results by name, not only totals.

## Review and takeoff

`review_edit` adds a PDF, DXF or DWG set, finds a sheet by number, places markups and punch items, exports the punch list (CSV, XLSX or BCF) and compares two sheets in words. `takeoff_edit` measures lengths, areas and counts on calibrated sheets, counts a symbol across a set, adds quantities from the building and exports the list. Points are millimetres from the sheet's top-left corner. Calibrate before measuring (`review_edit` with `calibrate`); a quantity of null means the sheet has no scale. `search` returns `unread`, the scanned sheets not read yet: run `index` on their set and search again before you say that a word is not there. A line whose source is `scan` can be misread: show it to the person.

Order for a bid: `review_edit` `add_set`, `index` (reads sheet numbers, also from lettering drawn as lines and from clear print on scans, which takes some seconds a sheet; about one word in four of serif or typewriter print can be wrong, and stroke lettering and handwriting on a scan are mostly not read), `calibrate`, `verify_scale` against a known length, then `takeoff_edit` `item`s, then `bid` with `overhead`, `profit` and `tax`. For symbols call `find` first and look at `sure`; pass the ones to keep as `finds` to `count`. Before `price_import` call it with `look` true: it lists the currencies in the file and, under `asked`, signs that could be several currencies. Ask the person what those mean and which rates to use, then give `signs`, `to`, `rates` and `source`; never make up a rate. Only the person in the window can let FormCAD get rates from the web. For a new issue of the drawings add it as its own set, `revision_pairs` with `a_set` and `b_set`, `revision` for each pair, report the changes in quantity and cost, and `revision_carry` only when the person agrees: it takes the earlier issue out of the total.

## Steel and rebar

Give columns and beams a catalogue profile by name (`steel_edit` with `profiles` lists them); a rafter is a beam with `z` and `z2`. Add one connection, check it, then `rule` with `like` to copy it to the other matching joints. `mesh` reinforces a slab; `schedule` returns the bending schedule with the cover check, whose total should match the model's bar length. `nc1` writes one file per member and plate; say that the files should be checked on the fabricator's machine before cutting.

`connection` with `type` (endplate, baseplate, fin, bent, moment, clip, cap, splice, gusset), `members` and `forces` `{"V": 80}` in kN; `strength` then lists each check with demand, resistance, `utilisation` and what it leaves out: report those omissions. Partial factors other than the recommended ones come from the person (`factor_save`, `factors`). `lists` gives members, pieces, bolts and welds with totals; `part_sheets` draws every piece; `assembly` builds a steel stair, ladder or handrail under one mark, and `assembly_remove` takes it away. `schedule` adds up exactly the bars that are drawn.

Bars: `rebar_place` with `host`, `cover` and the bar sizes fills a host and returns the ids of the sets; placing again replaces them. `mesh` and `rebar_place` take `trim` for extra bars round openings. `rebar_cut_openings` cuts bars where an opening came later: run it, then `schedule`, after a host or an opening changed. `rebar_change` (`set`, `spacing`, `diameter`) and `rebar_drag` (`set`, `grip` move, first, last, head or tail, `by` [dx, dy, dz]) change one set; the drag stops at the cover. `rebar_drawing` with `host`, a beam or column, puts elevation, sections and bar list on a sheet. `rebar_design` places what the concrete member design asks for and needs a solved analysis (`structure_edit`) first; report the checks that fail, more bars do not cure them. `shape_codes` with `table` `bs-8666` gives BS 8666 codes; 99 means that the shape needs a dimensioned sketch, and the codes should be checked against the person's copy of the standard.

Site work has its own sub-skill: `sub-skills/site/SUB-SKILL.md`.

Concept work goes through `concept_edit`. Add masses with `building_add` (kind mass), read `faces` before `pushpull`, and give `start` and `end` along a side face to pull a wing rather than the whole face. Confirm the outline after each push, then `make_building` when the massing is agreed; it replaces the mass with walls, slabs and a roof. Bodies drawn with the direct tools become a building with the command `bbodies` (`handles`, optional `storeys`); they need upright flat sides, the same outline at top and bottom and no holes. Set the `sun` with the site's latitude, longitude and UTC offset, and use `study` to report altitudes and shadow outlines rather than describing shadows from memory.

## Services

1. `systems_edit` `system` with `name` and `type`, then `equipment`: a source (`fan`, `boiler`, `pump`) and terminals with a `flow` (m3/s for air, l/s for water), each with `system` and `at`.
2. `systems_network` `route` with `system`, `kind`, a size (`d`, `w` and `h`, or `dn`), and `from` and `to` as equipment ids: it goes round structure and joins the ends. `run` in `systems_edit` draws a given path instead.
3. `size` with `system` and `rate` (Pa/m) sizes every run from the summed flow. `show` with `system` gives velocity, loss per section, the `critical` terminal, what to balance, and `problems`: read them all.
4. `clashes`, then `holes` with a `clearance` to cut openings. `fall` lays drains.

Wiring: `electrical_edit` `panel`, `circuit` (with `panel`), `device` (`kind`, `at`, `circuit`), `lay` (conduit for a circuit), `size`, then `show`. When the answer has `current_checked` false, say that only voltage drop and short circuit were checked: the current table must come from the person's own standard.

Heat: `perform_envelope` `construction` for a kind of surface, `system` and `zones` for heating, `heat` with `outside` for the loss of each room. It needs spaces.

## Energy and carbon

Performance goes through `perform_edit`: `list` first to see whether EnergyPlus was found and whether the model has zones (spaces, or slabs on each storey); `gbxml` works without EnergyPlus; `energy` needs a weather file and takes time, so say so before starting. For life cycle, read `materials` first, then `map` each material to a factor from its suggestions or a `factors` search, choosing the source that matches the building's region (ÖKOBAUDAT for Europe, imported CLF baselines for North America), and run `lifecycle`; report the total with the sources it names. Never invent a factor; if none fits, say which material is missing. Heating and cooling other than ideal air have not been tested in EnergyPlus yet: say so with the results.

In a shared project load `sub-skills/teamwork/SUB-SKILL.md`.

## Order of work

Query the tree, then the props of the elements you mean, then edit by GlobalId, then re-read the props to confirm. The file changes only when it is saved: save when the person asked for that, or tell them the edits wait in the BIM models panel. Quantity sets (`Qto_`) are computed and refused as edits. An element deleted and saved cannot come back by undo.

## Traps

- Model ids are per project; GlobalIds are per file and stable across saves. Use GlobalIds in edits.
- Georeferencing needs IFC4 or later; IFC2X3 answers with a message.
- `ids_check` returns failing elements per specification; report the counts and the reasons, not only pass or fail.
