# Parts, surfaces and meshes

**Parts.** A feature tree with rollback on the kernel: `partsketch`, `featextrude`, `featrevolve`, `featcut`, configurations (`config`), design tables (`designtable`), materials (`material`), mass (`bodymass`). A part can hold several bodies.

**Direct modelling.** Drag faces, edges and bodies in the 3D view, also on imported solids; every action is a feature you can edit later. Push or Pull (`pushpull`), draw on a face or the ground (`facedraw`), round an edge (`roundedge`), sweep along edges (`sweepalong`), move or copy by a corner. Model, Direct holds the tools.

**Groups and components.** The Outliner lists bodies, groups (`bodygroup`) and components (`component`). Place copies, edit one in place and every copy follows; Make Unique (`compunique`) cuts the tie. It also holds scenes, sun and shadows, section boxes and Walk.

**Sheet metal.** A rule (`smrule`), flanges (`smbaseflange`, `smedgeflange`), hems (`smhem`), flat patterns (`flatpattern`, `flatexport`). Bend tables are yours.

**Surfaces and forms.** NURBS curves and surfaces (`crv`, `srfloft`, `srfblend`), analysis (`zebra`, `curvatureanalysis`), subdivision forms (`subdbox`, `subdconvert`).

**Meshes and plastic.** Repair, reduce, remesh and mesh to solid (`meshrepair`, `meshreduce`, `meshremesh`, `meshtobrep`); plastic features and wall checks (`plasticrule`, `wallthickness`).

**Weldments and molds.** Frames and cut lists (`weldframe`, `weldcutlist`); draft, parting and cavity split (`molddraft`, `moldparting`, `moldsplit`).

**Toolbox.** Hardware generators from sizes you enter (`toolboxinsert`, `toolboximport`).

**Limits.** 3D needs the kernel worker. Cones, balls and free surfaces cannot be dragged; use the features. No standards tables ship: sizes, profiles and bend data are yours or formula-derived. See manual chapters 6 to 9, 21 and 22.
