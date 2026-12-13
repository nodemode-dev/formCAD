# BIM

The BIM studio is one workspace with an area per kind of building task, chosen from the tabs at the top of the stage. `docs/MANUAL.md` chapter 25 has the commands and limits.

| Area | What it does | Since |
| --- | --- | --- |
| Coordinate | federate IFC2X3, IFC4 and IFC4X3 models in one view, read the spatial tree, pick and edit attributes and property sets, georeference, check against IDS, keep BCF 2.1 and 3.0 issues, save back to IFC | v0.35.0 |

## Where to start

Open an `.ifc` file with File Open, or create a BIM project from Templates. The BIM worker (IfcOpenShell) is a separate GPL program the app runs as its own process; in a checkout, `./formCAD install-bim` makes its venv.

## For agents

`bim_open`, `bim_query`, `bim_set_properties`, `bim_save`, `ids_check`, `bcf_list`, `bcf_add`. The `formcad-driving` skill has a `bim` sub-skill.
