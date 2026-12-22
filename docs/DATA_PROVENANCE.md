# Data provenance register

Every data file or table that ships with FormCAD, with where its values come from. Attached to each release next to the SBOM files. A data file not listed here does not ship.

| Data | Location | Source and terms |
| --- | --- | --- |
| Thread and hole sizes | `backend/app/data/hole-sizes.json` | the file's own `sources` block (public standard texts read for the values); user file overrides |
| Materials | `backend/app/data/materials.json` | the file's own `note` and per-row sources; values read from cited sources only |
| Simulation materials | `backend/app/data/sim-materials.json` | the file's own `sources` block (public handbooks, unit converted) |
| Sheet metal bend tables | `backend/app/data/sheetmetal/bend_tables.json` | the file's own source fields; user tables override |
| Plastic materials and rules | `backend/app/data/plastic/` | the files' own source fields |
| Fonts | `backend/app/data/fonts/` | licences in `NOTICE.md` |
| Demo documents | `backend/app/data/demos/` (`drafting.fcad`, `part.fcad`, `graph.fcad`) and their card pictures in `frontend/public/demos/` | made with FormCAD for this repository: the floor plan was drawn through the engine's own commands on the sheet fixture's A3 layout and title block; the part and the graph are the fixtures `fixtures/part-core.fcad` and `fixtures/graph/plate-holes.fcad` saved again with their display meshes. Every name, room and number in them is invented; Apache-2.0 with the rest of the repository |
| Render appearances and environments | `backend/app/data/render/appearances.json`, `environments.json`, `env/*.hdr` | sources and licences in the `NOTICE.md` rows for render appearances and environments (three CC0 HDRIs; reflectance values from a permissively licensed PBR reference) |
| CAM post templates | `backend/app/data/cam/posts/*.json` | dialect templates written for FormCAD from the public G-code documentation of the controllers (LinuxCNC and grbl) and, for the Sinumerik-style and conversational posts, from the makers' public programming guides (cycle names, parameters and block forms only); no vendor tables or text copied. None was run on a machine |
| Clearance holes, counterbores, countersinks, screws and washers | `backend/app/data/standard-sizes.json` | typed by hand from the page images of published Indian Standards on law.resource.org, numbers only: IS 1821:1987 (identical to ISO 273), IS 3406 Part 1:1986 (countersinks), IS 3406 Part 2:1986 (counterbores), IS 2269:2006 (identical to ISO 4762, M1.6 to M12), IS 1364 Part 2:2002 (identical to ISO 4017), IS 2016:1967 (washers); retrieved 2026-12-22; the file's `sources` block has the address and how each was read |
| Hex nuts and larger socket head cap screws | `backend/app/data/fastener-sizes.json` | the file's own `sources` block: IS 1364 Part 3:2025 (identical to ISO 4032) and IS 2269:2006 (identical to ISO 4762, M14 and up); written by `setup/hole_tables.py` |
| Square and rectangular tubes, angles | `backend/app/data/section-sizes.json` | typed from IS 18573:2024 (tubes, 89 rows) and SP 6 (1):1964 Table III (angles, 24 rows), numbers only, retrieved 2026-12-22; a row is kept only when the area printed beside it agrees with the area worked out from its sizes |
| Other toolbox sizes | none ships | generators for pins, bearings, beams, channels, round tubes and flat bars take user sizes; the library and the CSV importer read the user's own tables; proportion defaults (head 1.5 d, hex across flats 1.6 d, nut 0.8 d, washer 2 d and 0.15 d, a 10 x 26 x 8 bearing) are FormCAD decisions for a generic shape, not a standard |
| Other structural sections for weldments, pipe | none ships | user sizes only (inline weld profiles, toolbox section generators); tubes and angles have the row above |
| Hot rolled section sizes of the BIM Steel area | `backend/app/building/steel.py` | nominal dimensions of IPE, HE, UPN, angle and hollow sections; the user adds more in `profiles.json`. No source is recorded beside the values |
| Loss coefficients of pipe and duct fittings | `backend/app/systems/losses.py` | 3-K constants for pipe fittings and textbook coefficients for bends, tees and entries, read from two open pages (neutrium.net on the 3-K method; Purdue University lecture notes on pipe flow losses); each fitting takes a value of the user's own |
| Drainage discharge units, conduit fill limits, short circuit factors, usual device loads | `backend/app/systems/`, `backend/app/electrical/` | typed from knowledge of EN 12056-2 and common practice, not read from an open copy, and to be checked against the standards; the panels say the user can change them. No table of cable currents ships |
| Furniture, fittings and entourage | `backend/app/building/`, `backend/app/concept/` | shapes made by FormCAD from sizes; no outside models |
| Embodied carbon datasets | `backend/app/data/lca/oekobaudat.json` | 481 generic ÖKOBAUDAT datasets; source, release and terms in the `NOTICE.md` row |
| Emission factors for costing | none ships | the user's own table or CSV; the UK government conversion factors (OGL v3.0, attribution required) may be imported by the user; ICE is not embeddable |
| Cost rates and prices | `backend/app/costing/profile.py` (`DEFAULTS`) | example placeholders, labelled as such in every estimate and report until the user enters a value; structure cited to MTRC (MC2), NIST Design-for-Cost, MDPI Sustainability 13(1) 319 (CC BY 3.0) |
| DFM thresholds | `backend/app/costing/dfm.py` (`RULES`) | each row carries its source, read date and single source flag; vendor design guides (Hubs, Protolabs), not standards |
| Mold shrinkage | none ships | a user value with a stated convention |
| Map grids and ellipsoids | `backend/app/site/geodesy.py` | parameters as published by the national mapping agencies and in the EPSG dataset; formulas from IOGP Guidance Note 7-2; compared with an independent projection library within 2 mm |
| Street inlet constants | `backend/app/site/drainage.py` | FHWA HEC-22, a United States government publication |
| Check values of the building tests | `backend/tests/building/` | the resistances of a fin plate follow the EN 1993-1-8 formulas, written out in the test; flows, voltage drop, heat and volumes are worked out in the test. Test sheets are plotted by FormCAD |
| Check values of the civil tests | `backend/tests/site/` | the two-loop water network of Alperovits and Shamir (1977), the curb opening example of FHWA HEC-22, the Transverse Mercator example of IOGP Guidance Note 7-2; the rest is geometry worked out in the test |
