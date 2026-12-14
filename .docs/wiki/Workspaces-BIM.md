# BIM

The BIM studio is one workspace with an area per kind of building task, chosen from the tabs at the top of the stage. `docs/MANUAL.md` chapter 25 has the commands and limits.

| Area | What it does | Since |
| --- | --- | --- |
| Coordinate | federate IFC2X3, IFC4 and IFC4X3 models in one view, read the spatial tree, pick and edit attributes and property sets, georeference, check against IDS, keep BCF 2.1 and 3.0 issues, save back to IFC | v0.35.0 |
| Model | author storeys, grids, walls, slabs, roofs, columns, beams, stairs, railings, curtain walls, doors, windows, spaces, masses, graph-defined objects and freeform elements; renovation status, classification, design options; export IFC with a model view and an exchange mapping; skewed, arc and radial grids that elements follow; storeys inserted and elements copied across them; push and pull on element faces; linked IFC elements made editable; 3D inference while placing (snaps, axis guides, parallel and square, tracking, typed lengths, tape guides) | v0.47.0, v0.57.0 |
| Sheets | live plans, sections, elevations, 3D views, schedules and a drawing list drawn from the model; detail by scale, renovation filters, graphic overrides; sheets with an autotext title block; publish one PDF or a DXF or DWG per sheet | v0.37.0 |
| Data | find elements from a sentence, schedules that edit the model, CSV and XLSX export, formula properties, value history, shared attributes, COBie, optional bSDD lookup; Coordinate gains clash checks to BCF, model checks, version compare and watched links | v0.38.0 |
| Review | PDF, DXF and DWG sets, sheet numbers, markups, linked callouts, stamps, shared tool sets, punch lists to CSV, XLSX and BCF, sheet compare with a description in words, voice notes | v0.39.0 |
| Takeoff | calibration, lengths, areas, counts, symbol counting across a set, costs with labour and waste, remembered prices, quantities from the building, CSV and XLSX; live part cost in the status bar | v0.39.0 |
| Steel | catalogue profiles, sloped rafters, bolted end plates and base plates, copy to similar joints and connection rules, slab meshes, bending schedules with formCAD's open shape names or a shape code table you import, laps, cover and congestion, shop drawings, DSTV NC1, IFC steel and rebar, erection sequence, analytical model | v0.45.0 |
| Site | LAS and survey-point clouds (LAZ and E57 with optional readers), surfaces with breaklines, contours, elevation bands, slope arrows, line, arc and spiral alignments with stations and profiles, corridors, pads, ponds and swales with cut and fill, storm and sanitary networks with rule checks, rain runs, least-cost routes, LandXML 1.2 in and out, IFC 4.3 terrain and alignment export; design-speed checks, station equations, offset and widening alignments, superelevation, corridor regions with a subassembly library, cross sections and volumes, drainage design by the rational method and Manning with the hydraulic grade | v0.48.0 |
| Concept | masses, push and pull of tops and side faces into wings and notches, make building, sun by place and time with ground shadows and studies, scenes with styles stepped as a presentation, white model, trees, people and cars, guides, stroke cleanup with suggestions, tileable materials from photos, COLLADA export | v0.42.0 |
| Systems | supply, return, exhaust, water, drainage and sprinkler systems, round and rectangular ducts, pipes, equipment, equal-friction and velocity sizing, systems browser, IFC 4.3 services export linked for clash checks | v0.43.0 |
| Perform | thermal zones from spaces or slabs, gbXML 7.03 export, annual EnergyPlus runs reported in the panel (EnergyPlus installed separately), embodied carbon (A1 to A3) from the bundled ÖKOBAUDAT generic datasets, imported CLF baselines and openEPD declarations, or your own factor table | v0.44.0 |
| Team | host a project on your own network, join with an address and token, live building edits, element reservations that refuse other users | v0.43.0 |

## Where to start

Open an `.ifc` file with File Open, or create a BIM project from Templates. The BIM worker (IfcOpenShell) is a separate GPL program the app runs as its own process; in a checkout, `./formCAD install-bim` makes its venv.

## For agents

`bim_open`, `bim_query`, `bim_set_properties`, `bim_save`, `ids_check`, `bcf_list`, `bcf_add`, `building_add`, `building_query`, `building_export`, `sheets_edit`, `sheets_publish`, `building_find`, `building_data`, `coord_run`, `review_edit`, `takeoff_edit`, `steel_edit`. The `formcad-driving` skill has a `bim` sub-skill.
