---
name: manufacture
description: Generates toolpaths, cutting plans, nests and 3D-print slices in FormCAD. Use for CAM setups, finding holes and pockets, tools, operations, posts, G-code, turning, probing and slicing.
---

# Manufacture

Commands run through `formcad_execute` as `{"command": id, "args": {...}}` when your tool list has no `cmd_` tool for them.

## Verified recipe: drill a plate

1. Open the part. `camsetup` with `name`; the stock is taken from the model and the work zero is the corner at the top of the stock. It returns `S1`.
2. `camfeatures` with `list` true (and `setup`, S1 by default) shows the holes and pockets found, with diameters, depths and a `guess` such as "M6 clearance (medium)". It reads any solid, imported ones too.
3. `camfeatures` without `list` adds the tools and operations; `features` takes ids such as `["H1"]` for some of them. Read `notes`: a countersink is found but gets no operation, and a tapped hole gets its core hole only.
4. Give every operation its feeds, from the person: `camop` with `op` O1 and `feeds` `{"rpm": 3000, "vf_cut": 300, "vf_plunge": 100}` (revolutions and mm a minute). `vc` and `fz` work in place of `rpm` and `vf_cut`. Without them generation fails and says so.
5. `formcad_cam_start` with `setup`, then `formcad_job_status` until `finished`. Every row of `results` must say ok.
6. `camtime` for the time. `camexport` with `setup`, `post` and `out`, a path in a granted folder that ends in `.nc`, `.ngc`, `.gcode`, `.tap`, `.txt`, `.cnc` or `.gc`. Another ending is refused, also `.mpf` and `.h`: write `.nc`, name it, and let the person rename it.

Posts: `linuxcnc`, `linuxcnc_5axis`, `lathe_linuxcnc`, `millturn_linuxcnc`, `grbl`, `fanuc`, `haas`, `mach3`, `sinumerik`, `conversational` and three `cut_` posts for laser, plasma and waterjet. `sinumerik` and `conversational` write drilling cycles. No post was run on a machine: say so with every program you hand over.

## Other commands

CAM: `camtool`, `cammachine`, `camturnprofile`, `camprobe`, `camprocess`, `camnest`, `camnestexport`. The person reads and writes tool files (CSV, JSON, tool table) in the Tool library of the window; there is no command for it. Marlin for printing. Additive: `slice`, `orientstudy`, `arrangeplate`, `additiveexport`. Tool feeds are typed by the user, no vendor data ships. Fixtures: `fixtures/cam/pocket-part.fcad`, `five-axis.fcad`, `sheet-set/`, `additive/part.fcad`.

Cost, DFM, design check and sustainability are not commands and have no MCP tools: `list_tools.py --filter cost` finds nothing, and that is correct. They are engine routes under `/api/docs/[id]/costing/` (`profile`, `estimate`, `dfm`, `dfm/rules`, `rules`, `check`, `emissions`, `sustainability`, `export`), reachable from the window panels "Cost and DFM" and "Design check" or by an operator calling the engine with the session token. Macros may read them but never write; `export` is barred for macros. Rates, DFM thresholds, user rules (at most 100) and emission factors live in the document header, so edits are undoable and saved. No rate or factor ships unsourced: the profile starts empty or user typed, and every number in an estimate names where it came from. An agent should tell the user to run these in the window and read the result back from the saved report, not assume a tool exists.

Order: setup, tools, operations, generate, read time and any gouge or collision report, then export to a granted path. State machine limits honestly.
