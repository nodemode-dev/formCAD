---
name: site
description: Does site and civil work in a FormCAD BIM project through site_edit, covering ground surfaces, alignments, corridors, junctions, parcels, parking, pads, cut and fill, storm, sanitary and water networks, survey points, map grids, plan and profile sheets and LandXML. Use for terrain, roads, lots, grading, drainage, earthwork volumes or survey points in FormCAD.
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

Ids come back in `result.id` and are numbered over all kinds (`T1`, `AL2`, `L3`, `CR9`): use the id you were given, never one you guess.

- **Roads.** `alignment_save` with `name`, `corners` `[{"x": 5000, "y": 50000, "radius": 40000}]`, `follow_ground` (a surface) and `every` makes an alignment that can be changed by its `id`. `corridor`, then `junction` with `main`, `side`, `radius`, `blend` and `surface`: both alignments need a profile. Report `steepest_percent`. When an alignment changes, its profile and its plan and profile sheets follow; if the number of sheets changes, notes on them are lost, so tell the person. Make cross section sheets again yourself. `corridor_finish` or `finish` true cuts the roads into the ground.
- **Land.** `parcel_add` with `outline`, `parcel_front` with `id` and `at` (a point on the road side), then `parcel_subdivide` with `id`, `area_m2` and `frontage_m`. The lots must add up to the parcel. `parcel_table` lists areas and bearings; `parking` fills an outline.
- **Water supply.** `water_node` (`kind` reservoir with `head_m`, junction with `z` and `demand_l_s`), `water_link` (`from`, `to`, `diameter`), `water_solve`. Report pressures, `low` and `dry`.
- **Storm water.** `idf`, `catchment` with an `inlet`, `inlets`, `network_design`, `storm`, `pond`. The rainfall comes from the person.
- **Survey.** `survey_import` with `path` and `order` (`pnezd`, `penzd` and so on), `group`, `survey_surface`, `traverse`.
- **Map.** `geo` with `crs` such as `EPSG:32633` and `lat`, `lon`; `geo_list` names the grids.
- **Sheets.** `sheets_along` with `alignment`, `paper` and `scale`, `sheets_across`, `sheets_tables`; publish with `sheets_publish`.

The tool's description has the values of every operation.

## Files

Every path must lie in a granted folder: points and clouds in (LAS, LAZ, E57, CSV, TXT, XYZ, DXF, DWG), `landxml_import` and `landxml_export` (`.xml`), `map_import` and `map_export` (GeoJSON, shapefile, GeoTIFF), `ifc_export`, `table_export`. A path outside is refused: report it.

## Say plainly

- Results are for an engineer to check. Report volumes with the surface they were measured against.
- A storm run is a balance of volumes, not a flood model. Pipe sizes assume full flow.
- Map coordinates shift between datums by fixed parameters, so expect metres between old and new datums.
