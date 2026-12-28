# Parts, surfaces and meshes

<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/nodemode-dev/formCAD/main/docs/images/formCAD-part-dark.webp"><img src="https://raw.githubusercontent.com/nodemode-dev/formCAD/main/docs/images/formCAD-part-light.webp" alt="A plate with its feature tree in the part workspace"></picture>

**Parts.** A feature tree with rollback on the kernel: `partsketch`, `featextrude`, `featrevolve`, `featcut`, configurations (`config`), design tables (`designtable`), materials (`material`), mass (`bodymass`). A part can hold several bodies. Face fillets, full rounds, fillets that change along the edge, lofts with guides or closed into a ring, layout patterns and wraps are feature types too (Model, Part, or `featadd`).

**Drawing and materials.** Make Drawing (`partdrawing`) turns a part into a finished sheet with views, sizes, hole notes and title block. 79 everyday materials say where their values come from.

**Direct modelling.** Drag faces, edges and bodies in the 3D view, also on imported solids; every action is a feature you can edit later. Push or Pull (`pushpull`), draw on a face or the ground (`facedraw`), round an edge (`roundedge`), sweep along edges (`sweepalong`), move or copy by a corner. Paint (`paintface`) puts a colour, a material or a picture on a face or a whole body. Model, Direct holds the tools.

**Groups and components.** The Outliner lists bodies, groups (`bodygroup`) and components (`component`). Place copies, edit one in place and every copy follows; Make Unique (`compunique`) cuts the tie. It also holds scenes, sun and shadows, section boxes and Walk.

**Sheet metal.** A rule (`smrule`), flanges (`smbaseflange`, `smedgeflange`), hems (`smhem`), flat patterns (`flatpattern`, `flatexport`). Bend tables are yours.

**Surfaces and forms.** NURBS curves and surfaces (`crv`, `srfloft`, `srfblend`), analysis (`zebra`, `curvatureanalysis`), subdivision forms (`subdbox`, `subdconvert`).

**Meshes and plastic.** Repair, reduce, remesh and mesh to solid (`meshrepair`, `meshreduce`, `meshremesh`, `meshtobrep`); plastic features and wall checks (`plasticrule`, `wallthickness`).

**Weldments and molds.** Frames and cut lists (`weldframe`, `weldcutlist`); draft, parting and cavity split (`molddraft`, `moldparting`, `moldsplit`); cooling channels, ejector pins, sprue, runner and gate (`moldfitting`).

**Toolbox.** Hardware generators, with standard sizes for screws, nuts, washers, square and rectangular tubes and angles, or from sizes you enter (`toolboxinsert`, `toolboximport`).

**Limits.** 3D needs the kernel worker. Cones, balls and free surfaces cannot be dragged; use the features. Beams, channels, tees, round tubes and sheet gauges ship without a size table; import your own (Tools, Customize, Your Own Size Tables). Bend tables are yours. Mold flow and cooling are not calculated. See manual chapters 6 to 9, 21 and 22.
