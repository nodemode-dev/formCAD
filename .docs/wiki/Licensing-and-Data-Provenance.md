# Licensing and data provenance

## The app

FormCAD is Apache-2.0. Copyright 2026 NodeAgentc, Inc. See `LICENSE` and `NOTICE.md`.

## Three tiers

1. **Permissive, in process.** Apache, MIT, BSD and similar libraries may run inside the engine or the interface. Heavy numerical work that is permissive (numpy, scipy, a finite element library under a BSD licence) runs in the engine inside a cancellable job.
2. **LGPL, in a separate program.** The OpenCascade kernel and the Netgen mesher are LGPL. They run as their own programs (`kernel/`, `mesher/`), speak to the engine over a pipe, are never linked into the engine and are downloaded as separately replaceable, unpatched binaries with their notices and a source offer.
3. **GPL tools, optional and user-installed.** Programs under the GPL (a flow solver, a finite element solver, an electronics suite, a simulator) are never bundled and never required. They are off by default, found at a path the user sets, and spoken to only over a process boundary with an argument list, a timeout and bounded output. The converter for DWG files follows the same pattern. Two GPL programs are offered as downloads instead of a path: the BIM worker (`bim/`, IfcOpenShell with CGAL-based plugins and bcf-client) and the LibreDWG tools (`dwg/`). Each ships as its own archive from the formai-binaries releases with its licence texts and a written source offer, is downloaded only when the person presses Install, is checked against its record in `backend/app/data/`, and is never linked, imported or placed in the app bundle.

**The browser build** serves OpenCascade and IfcOpenShell as their own WebAssembly files, fetched unchanged with their SHA-256 checked and loaded at run time, so they can be replaced. Only the LGPL parts of IfcOpenShell are used: its CGAL kernels and `bcf-client` are GPL and are not in that build.

GPL and AGPL code never enters a distributed build. Code from the sibling GPL projects is never copied; FormCAD meets their data contracts only.

## Clean room

FormCAD is written from functional specifications. Nobody opens, fetches, quotes or copies another CAD product's code, and no commercial product is named in code, identifiers, comments or the interface, except file-format names. Readers for closed formats were worked out from sample files and published specifications, not from another program's code.

## Tables from standards

Many standards tables (bend tables, beam and channel profiles, cost rates, emission factors) are copyrighted compilations or carry terms that do not allow redistribution. FormCAD therefore:

- ships a **formula** where one exists (a bend deduction from K-factor, a land pattern from a rule),
- ships an **empty, user-editable table** where the data is a table, or
- ships a value only with a **cited source for each value** whose terms allow it (the simulation materials name their handbook and page; plastic rules name theirs).

Numbers do ship for threads, clearance holes, counterbores, countersinks, screws, nuts, washers, square and rectangular tubes and angles. They were typed by hand from published Indian Standards, in FormCAD's own layout, without the standard's text; each table names its source (`backend/app/data/hole-sizes.json`, `fastener-sizes.json`, `standard-sizes.json`, `section-sizes.json`). Tap drills follow the public preview of ISO 2306. Other sizes you enter or import with your own size tables. The cost profile starts empty. Rule values carry a source and a flag when only one source supports them. If a value has no source, it is blank, and the interface says so.

## Notices

Every dependency, binary, font and asset gets a `NOTICE.md` row before it lands, with its licence and where it lives. The numpy and scipy wheels carry some LGPL and runtime-exception libraries as separate, unmodified shared files; the notice rows say which.
