---
name: bim
description: Drives the BIM studio of FormCAD through MCP to author a building (storeys, walls, slabs, roofs, openings, spaces, masses), publish its drawing set (plans, sections, elevations, schedules), query and schedule its data, run clash checks, review and take off drawing sets, detail steel and rebar, federate IFC models, edit their elements, check them against IDS and keep BCF issues. Use for IFC, IDS, BCF, georeferencing or building models.
---

# BIM

A BIM project is a document made from the template `bim`. It holds the list of federated IFC files, their unsaved edits, the BCF topics and the last IDS runs; the IFC files stay where they are and are written only by `bim_save`.

## Before anything

1. `formcad_status`: `bim.state` must be `installed`. If it is not, tell the person to use Install BIM worker in the BIM studio; never try to install it yourself.
2. `formcad_new_document` with `template: "bim"`, or open an `.ifc` file with `formcad_open` (it makes a BIM project around it).
3. Every path (IFC, IDS, BCF) must lie in a granted folder.

## Tools

| Tool | Use |
| --- | --- |
| `bim_open` | add an `.ifc`, `.ifczip` or `.ifcxml` file; returns its model id (`M1`, `M2`) |
| `bim_query` | `what: summary` (models, unsaved edits, topics, IDS runs), `tree` (spatial tree of one model), `props` (up to 50 elements by GlobalId), `georef` |
| `bim_set_properties` | `op: pset` (values, `null` removes), `op: attr` (Name, Description, ObjectType, Tag, LongName), `op: delete` (by GlobalId); one undo step each |
| `bim_save` | write a model's edits to its file or a new `.ifc`/`.ifczip` path |
| `ids_check` | check models against an IDS file; `bcf_out` writes the failures as BCF |
| `bcf_list`, `bcf_add` | read and add BCF topics, optionally pointing at elements |

## Authoring the building (Model area)

The project's own building lives beside the federated models as the model `B`. `building_add` adds storeys, grid lines and elements (one record or a batch of up to 2000), finds spaces from walls, makes a mass from a room programme and turns it into a building; `building_query` reads it back with room areas and wall lengths; `building_export` writes IFC. The same commands exist at the command line (`bstorey`, `bwall`, `bslab`, `broof`, `bdoor`, `bspaces`, `bexport` and the rest of the `building` group). Order: storeys, then grid lines, walls per storey, slabs, openings in walls by wall id, spaces from walls, roof, then check (`building_query` with `check`), then export and check the IFC with `ids_check` after `bim_open`.

## Drawing sets (Sheets area)

`sheets_edit` with `make_set` builds plans, a section, elevations, schedules and a drawing list on sheets; `view`, `sheet` and `place` add and arrange more; `titles` fills the title block; `rules` recolours or hides elements by kind, status or material. `sheets_publish` writes one PDF, or one DXF or DWG per sheet, into a granted folder. Views are drawn from the building every time, so publish after the model is right; there is nothing to update. A section looks to the left of its line from `p0` to `p1`. Commands: `bsheetset`, `bview`, `bsheet`, `bpublish`.

## Data and coordination

`building_find` turns a sentence into element ids and says what it understood; check that before acting on the ids. `building_data` reads and edits schedules (an edit changes the model and is recorded in the element's history), adds formula properties, applies the shared attribute list and writes COBie. `coord_run` with `clash` finds clashes between two models (model `B` is the building) and adds a BCF topic per clash; `checks` reports duplicates, missing names and elements off their storey; `compare` lists what changed in a newer file. Report counts and the first few results by name, not only totals.

## Review and takeoff

`review_edit` adds a PDF, DXF or DWG set, finds a sheet by number, places markups and punch items, exports the punch list (CSV, XLSX or BCF) and compares two sheets in words. `takeoff_edit` measures lengths, areas and counts on calibrated sheets, counts a symbol across a set, adds quantities from the building and exports the list. Points are millimetres from the sheet's top-left corner. Calibrate before measuring (`review_edit` with `calibrate`); a quantity of null means the sheet has no scale.

## Steel and rebar

Give columns and beams a catalogue profile by name (`steel_edit` with `profiles` lists them); a rafter is a beam with `z` and `z2`. Add one connection, check it, then `rule` with `like` to copy it to the other matching joints. `mesh` reinforces a slab; `schedule` returns the bending schedule with the cover check, whose total should match the model's bar length. `nc1` writes one file per member and plate; say that the files should be checked on the fabricator's machine before cutting.

Site work goes through `site_edit`, in millimetres. Make the ground first (`cloud` then `surface` with `cloud`, or `surface` with a point file), then alignments with their `profile`, then corridors, pads, networks and analysis. Read `profile` back to confirm stations and grades, and `volume` after each pad. `check` reports network rule failures; a rain run and a route are drawn in the Site model. Exchange with `landxml_export` and `landxml_import`; `ifc_export` with `link` puts the IFC 4.3 terrain and alignments into Coordinate for IDS checks. LAZ and E57 need optional readers the user installs.

Concept work goes through `concept_edit`. Add masses with `building_add` (kind mass), read `faces` before `pushpull`, and give `start` and `end` along a side face to pull a wing rather than the whole face. Confirm the outline after each push, then `make_building` when the massing is agreed; it replaces the mass with walls, slabs and a roof. Set the `sun` with the site's latitude, longitude and UTC offset, and use `study` to report altitudes and shadow outlines rather than describing shadows from memory.

Services go through `systems_edit`: make the `system` first, then `run`s with a flow, then `size` each run and read the result back. Performance goes through `perform_edit`: `list` first to see whether EnergyPlus was found and whether the model has zones (spaces, or slabs on each storey); `gbxml` works without EnergyPlus; `energy` needs a weather file and takes time, so say so before starting. For life cycle, read `materials` first, then `map` each material to a factor from its suggestions or a `factors` search, choosing the source that matches the building's region (ÖKOBAUDAT for Europe, imported CLF baselines for North America), and run `lifecycle`; report the total with the sources it names. Never invent a factor; if none fits, say which material is missing. In a shared project (`team_edit`), `sync` before reporting the model, `reserve` before long edits, and when an edit is refused because someone else reserved the element, say who and stop rather than retrying. Never ask for or repeat a project token the user has not given.

## Order of work

Query the tree, then the props of the elements you mean, then edit by GlobalId, then re-read the props to confirm, then save only when the person asked for the file to change. Quantity sets (`Qto_`) are computed and refused as edits. An element deleted and saved cannot come back by undo.

## Traps

- Model ids are per project; GlobalIds are per file and stable across saves. Use GlobalIds in edits.
- Georeferencing needs IFC4 or later; IFC2X3 answers with a message.
- `ids_check` returns failing elements per specification; report the counts and the reasons, not only pass or fail.
