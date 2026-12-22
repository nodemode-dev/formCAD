---
name: site
description: Does site and civil work in a FormCAD BIM project through site_edit, covering ground surfaces, alignments, corridors, pads, cut and fill, storm and sanitary networks, rain and LandXML. Use for terrain, roads, grading, drainage, earthwork volumes or survey points in FormCAD.
---

# Site and civil work

Work in a document made from the template `bim`. The tool is `site_edit` with `what` and `values`. Its lengths are millimetres in the project frame, bearings degrees clockwise from north, slopes horizontal to 1. Volumes come back in m3.

## Verified recipe: a short road

1. `surface` with `points` [[x, y, z], ...] (or `path` to a point file, or `cloud`) and `name`. `result.id` is `T1`; check `points`, `triangles` and the `z` range.
2. `alignment` with `name`, `start` [x, y], `bearing` 90, `elements` `[{"type": "line", "length": 180000}]` and `profile` [[station, level], ...].
3. `profile` with `id` reads stations, grades and ground against design back. Confirm them before going on.
4. `corridor` with `alignment`, `surface` and `assembly` `{"lane": 3500, "lanes": 1, "crossfall": 2.5, "shoulder": 1000, "side_slope": 2}`. `volumes` gives cut, fill and net; `misses` above 0 means slopes that did not reach the ground.
5. `pad` with `type` pad, pond or swale, `outline` and `z`, then `volume` with its `id`.

## Other operations

Grading from a feature line (`grading`, `grading_volume`, `grading_balance`, `grading_paste`), design checks (`design_check` with a speed), `offset`, `corridor_regions`, `sections`, `mass_haul`, networks (`structure`, `pipe`, `catchment`, `network_design`, `check`), `rain` and `route`. `remove` takes `kind` and `id`.

The Site panel can do more: junctions, parcels, parking, inlets, ponds, water supply, map grids, plan and profile sheets. The tool takes those names (for example `junction`, `parcel_subdivide`, `water_solve`) only when its `what` list shows them. When it refuses one with the list of names, tell the person which section of the Site panel does it: Roads, Land, Water, Map or Sheets.

## Files

Point files and clouds (LAS, LAZ, E57, CSV, TXT, XYZ) must lie in a granted folder. To write LandXML run the command `blandxml` with `path` in a granted folder. This version answers `landxml_import` and `landxml_export` of the tool with "not open to agents or macros": for an import, ask the person to use Site exchange in the Site panel.

## Say plainly

- Results are for an engineer to check. Report volumes with the surface they were measured against.
- A storm run is a balance of volumes, not a flood model. Pipe sizes assume full flow.
- Map coordinates shift between datums by fixed parameters, so expect metres between old and new datums.
