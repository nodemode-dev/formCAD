# HASHOUT_LOG · BIM worker (bim/)

Living record of decisions and removed context for the `formcad-bim` worker, newest first. Read before editing.

## BW16 v0.96.0 the last few elements no longer take all the time (bim_disk.py, bim_direct.py)

**Measured first.** Nine models from three programs, 5 to 49 MB. The first part came in 1 to 4 s and the whole took up to 109 s, because the kernel spent its time on few elements: 26 of 5,837 in one model took 100 s.

**What is read directly now.** Faces with more than 400 corners (by constrained triangulation), round bars along lines and arcs, walls given as a skin with openings in them, bodies in the main context (how IFC2X3 files are often written), a second body (the kernel takes the first as well), a colour given as a factor, and the colour of the body below a cut. Four-sided faces are done together, small ones in plain numbers instead of small arrays.

**Checked** against the kernel, element by element, on 25,171 elements: box, area, volume and colour are equal, but for 458 skins of open or mixed faces where only the volume differs. One of those that was looked at closely is closed here and is not when the kernel has turned some of its faces.

**What stays with the kernel:** a path that is only partly used, a path with a kink, hollow bars, faces that cross themselves with more than 60 corners. Clipping corners off such faces gave six shapes that were not the kernel's.

## BW15 v0.89.0 more bodies without the kernel, in steps, and damaged sources (bim_solids.py, bim_direct.py, bim_methods.py `geometry_part`, bim_build.py, bim_native.py)

**What is read directly now.** Openings, walls with slanted ends, cuts by half spaces, rolled and round sections, arcs in outlines, the colour of a single material. A high-rise of 11,760 elements took 182 s with 0.9.0 and takes 5 to 8 s, with the same class, box, volume and colour for every element. Cuts across an arc differed by 2 in 100,000 and go to the kernel; so does everything unusual.

**In steps.** `geometry_part` gives what is read after about 3 seconds, so the window shows the first part early and can stop. In total it takes a third longer.

**Damaged sources.** A wrong character in the unit line was read without an error, products were lost, and saving wrote that over the original. The worker now reports lines it could not read.

**Release.** All of this needs 0.9.0-3; 0.9.0-2 was built from the code of 0.86.0 (BW14). With an older worker the engine asks for `geometry_part`, gets no such method and reads in one go.

## BW14 v0.86.0 needs a new release (bim_build.py, bim_native.py, bim_coord.py, bim_methods.py)

The source holds four things that release 0.9.0 does not: quantities taken from the engine's solids, the GlobalIds of elements that came from another program's file, IFC2X3 models made editable, and changed materials named in a comparison. The engine says so in plain words when it meets the old worker. Clash checks and comparisons moved to the engine; the worker's own remain for older engines.

## BW13 v0.83.0 plain bodies are read without the kernel (bim_direct.py, bim_methods.py `geometry`)

**Measured first.** A file of 44 MB with 251,000 triangles: opening 1 s, geometry 43 s, transfer and display under 0.5 s. The geometry time went into OpenCASCADE's mesher, which was given triangles that were triangles already.

**What is read.** Triangle and polygon sets, faceted solids and surface models, and extruded rectangles and polygons, also through a type. The same file now takes 4 s and 0.4 GB in place of 1.8 GB; 10,240 extruded boxes 4.4 s in place of 11 s. Everything else goes to the kernel as before: openings, clipping, arcs, sweeps, grid placements, a moved origin, styles with more than one plain colour. `Kernel` is raised for any doubt, so a doubt costs time and no shape.

**Why not IfcOpenShell's CGAL kernels.** Nearly as fast, but not in the Windows archive nor in the browser part, and they keep the faces of a file in any order, so signed volumes were off.

**Checked** on eight files, element by element: the same elements, boxes and areas; volumes differ only where the kernel had turned some faces of a closed skin inwards (two equal railings had two volumes, now one). Colours of classes without a style still come from the kernel, once per class.

**Found on the way.** An unset transparency is NaN in this version, which made every opacity 0.05. The display does not use it.

## BW11 v0.82.0 ready for its first release, and geometry in the frozen worker (formcad_bim.py, ../setup/freeze_bim, NOTICE.md)

**The frozen worker could not mesh anything.** IfcOpenShell 0.9 loads its schema mappings and kernels as plugins from the folder of `libifcopenshell.plugin`. PyInstaller loads that library through a link one folder up, where only a few of the plugins are, so every geometry call ended in "No geometry mapping registered for ifc4", while `--selfcheck` and `hello` were fine. The frozen worker now names the package folder with `ifcopenshell.set_plugin_search_paths`. The selfcheck writes, meshes and clashes two boxes in each schema, so a freeze on any platform fails when this breaks again. It was also run with every link replaced by a copy, the way the macOS folder is flattened.

**Number.** The first release is 0.9.0: it was named in the records and texts and never published, so nobody has a file under it. A rebuild gets 0.9.0-2.

**Left out of the frozen folder:** `ifctester/webapp` (32 MB, a web page with its own Pyodide and wheels) and `libwgpu_native` (10 MB, no library links it and nothing else names it). `--copy-metadata` for every locked package brings the licence files in, and the version of shapely that `hello` reported as unknown. 316 MB became 275 MB.

## BW12 v0.82.0 overlaps the triangle tree does not see (bim_overlap.py, bim_coord.py)

**What was missed.** IfcOpenShell compares triangles, so two bodies whose faces lie in one plane are not found: cubes of 1 m shifted by 500 mm along one axis, the same body twice, a post flush in a wall. `intersection` and `collision` missed them, `clearance` missed deep overlaps instead. Walls and slabs are aligned boxes.

**What is done.** The tree still runs. After it, every pair whose boxes share more than the tolerance in all three directions, and which the tree did not report, is checked by `bim_overlap`. Two convex bodies: the depth along every face direction and every cross product of edges, so the answer is exact, and touching gives zero. Others (a wall with openings, an L slab): the levels where faces lie cut the shared box into cells; the middle of each cell is tested by counting how often a line enters and leaves each body, and the stretch inside both has to be longer than the tolerance in three directions. Cells thinner than the tolerance are left out, so touching is never a clash. The directions come from the body, not the world, so a turned building works the same. The points are off the exact middle because a line through the diagonal of a square face counts twice.

**Limits.** At most 24 levels per direction; a body that is not closed or has more than 4,000 triangles is left to the tree. Elements joined by IfcRelConnectsPathElements are not reported by this second check: joined walls share their corner on purpose.

**Checked.** 1,500 random pairs of boxes, L slabs, T shapes and walls with openings, some turned, some 7,000 km from the origin, against the volume that Manifold gives for their intersection: all 1,500 right (283 overlap). 10,240 touching elements: no clash, 0.5 s for this check of about 26 s in all.

## BW10 v0.79.0 moved copies, map units, more service classes (bim_methods.py, bim_exchange.py, bim_site.py)

`moved` opens a copy of a model with every root placement multiplied by a matrix, for clash checks and import of a model that is linked somewhere else. `georef_read` tells the map unit in metres; without one the project unit counts, as the standard says. `georef_write` with `metres` writes a metre map unit and the matching scale. `services_ifc` takes fittings, fixtures and electrical classes, a type per system and property sets.

## BW9 v0.79.0 types, axes, zones, grids, and more that comes back (bim_types.py, bim_build.py, bim_native.py)

`build_ifc` takes `types`, `zones` and `grids`. A type becomes an IfcWallType and so on, with its layer set, the common property set and `FormCAD_Type` for sizes that IFC has no field for; its elements share the layer set. The relation is written directly, because `api.type.assign_type` would map representations and add layer usages. Walls carry an Axis representation (an arc for a curved wall), doors and windows a placement at their corner and their overall size, so another reader finds them. All of it is optional: an older engine sends none of it and an older worker ignores it.

`native` returns types, grid axes, ceilings, flat roofs, slab openings, and `rest`, the elements it cannot read as parameters, which the engine keeps as editable meshes. The top of a slab extruded upwards is its start plus its depth; before, it came back one thickness too low.

Points and sizes of bars were multiplied to metres in a file in millimetres, so a cage came out a thousandth of its size. The file is in millimetres and they are written as they are. Checked with the validator of ifcopenshell: no messages.
## BW9 v0.80.0 site export with curves, roads and place (bim_site.py)

`site_ifc` writes vertical curves as PARABOLICARC segments between the constant grades, corridors and junctions as IfcPavement inside one IfcRoad, and the place on the map as IfcMapConversion with IfcProjectedCRS (a grid in feet gets a conversion based map unit). The new parameters are optional, and profile points stay pairs, so an older engine or worker still works with the other; an older worker leaves the new parts out, which the answer shows by having no `georef`.

## BW8 v0.54.0 reinforcement and fasteners (bim_build.py)

Geometry type `bars` writes one IfcSweptDiskSolid per bar. In IFC4 and later the directrix is an IfcIndexedPolyCurve with a line between bends and an arc at each bend, its radius capped so the tangent never takes more than 45 percent of a leg; IFC2X3, straight bars and bars of more than 50 points (spirals) keep a plain polyline. IfcReinforcingBar gets NominalDiameter, CrossSectionArea, BarLength and PredefinedType (SteelGrade and BarRole in IFC2X3). Records with a `fastener` field become IfcMechanicalFastener with NominalDiameter, NominalLength and BOLT or ANCHORBOLT.

## BW7 v0.47.0 native elements (bim_native.py, method `native`)

Reads an open model as formCAD element parameters, never as meshes: storeys with elevations, walls from the Axis representation or the extents of their body profile, slabs and spaces from an extruded closed profile, columns and beams from rectangle, circle or I profiles, doors and windows through IfcRelFillsElement and IfcRelVoidsElement to their wall. Booleans are unwrapped to their first operand, so a clipped wall reads as its full extrusion. Lengths go through `calculate_unit_scale` to millimetres. Everything else is counted per class under `skipped`; the engine's `authoring.adopt` decides storeys and ids. Design notes in `backend/HASHOUT_LOG.md` v0.47.0.

## BW6 v0.43.0 services export

- `services_ifc` writes a separate IFC4X3_ADD2 file in metres: duct and pipe segments, air handlers, fans, pumps, boilers, chillers, air terminals and tanks as meshes from the backend, contained in the IfcSite and assigned to one IfcDistributionSystem per system. Classes are checked against a fixed list. Linked into the federation, the file takes part in clash checks like any other model.

## BW5 v0.41.0 site export

- `site_ifc` writes a separate IFC4X3_ADD2 file in metres: terrain as IfcGeographicElement TERRAIN with a triangulated face set, contained in the IfcSite, and each alignment through `ifcopenshell.api.alignment.create`, which makes the horizontal layout, the vertical layout when there is a profile, and the geometric representation. Horizontal segments are LINE, CIRCULARARC and CLOTHOID with signed radii (positive turns left, zero is straight); the backend gives each segment its start point and direction so the worker does no geometry of its own. Vertical segments are CONSTANTGRADIENT between profile points. The start station is a stationing referent at distance 0.
- `site_read` reads alignments back (segments and start station) for checks; it skips child alignments.
- Kept apart from `build_ifc` because that writes IFC4 in millimetres for the building, and alignments need IFC 4.3.

## BW4 v0.40.0 steel classes

- `build_ifc` accepts IfcReinforcingBar, IfcMechanicalFastener and IfcElementAssembly besides IfcPlate, so connections (plate and bolts as one mesh) and rebar sets export with their own classes.

## BW3 v0.38.0 clash, checks and compare

- `bim_coord.clash` builds a triangle tree (`geom.tree(backend="opencascade.trianglebvh")`) and feeds it shapes from one iterator per model, as ifcclash does. The default tree takes `add_file`/`add_iterator` but its brep backend answers clash calls with "does not support"; the triangle backend supports intersection, clearance and collision. Spaces, openings, spatial elements and virtual elements are left out. Pairs are reported once (unordered when a model is checked against itself), with the middle of the two closest points in millimetres.
- `bim_coord.diff` wraps ifcdiff with attributes, properties, container, type and geometry relationships and returns GlobalId lists.
- `bim_coord.checks`: duplicate GlobalIds, missing names, elements with no container that are not parts or openings fillers, duplicates by class, name, placement and representation, and elements placed below their storey or at or above the next one. Placement heights use the file's length unit scaled to millimetres.

## BW2 v0.36.0 build_ifc and typed placement

- `bim_build.build_ifc` writes a whole IFC file from the engine's building record. The representation helpers of IfcOpenShell (`add_wall_representation`, `add_slab_representation`, `add_profile_representation`, `add_mesh_representation`) take lengths in metres and convert to the file's unit, while `edit_object_placement` with `is_si=False` takes the file's unit; the first export passed millimetres to both and came out a thousand times too large. `SI = 0.001` marks every helper call; profile entities made directly stay in millimetres.
- The model view is written into the file header's description (`ViewDefinition [ReferenceView_V1.2]` and the like); in 0.9 the header is `file.header`, not `file.wrapped_data.header`.
- `add_proxy` takes `ifc_class` from the allowed list, so a library object can be placed into an opened model as an `IfcFurniture` or another typed element; a storey is named by step id or GlobalId.

## BW1 v0.35.0 the worker exists

- A fourth program beside the engine, the kernel and the mesher. IfcOpenShell's wheel bundles GPL geometry plugins and bcf-client is GPL-3.0, so the worker is a GPL program run as a separate process and published from formai-binaries as `bim-gpl-<release>-<triple>`; the engine never imports it.
- Geometry comes from IfcOpenShell's iterator with the OpenCascade geometry library and world coordinates. It returns metres; the worker writes millimetres as float64 so the engine can subtract the project origin before it narrows to float32 for the interface (large georeferenced coordinates lose precision otherwise).
- `add_proxy` gives `add_mesh_representation` metres (it scales to the file's unit itself); scaling millimetres to the file unit first made a 100 mm body come back as 100 m.
- IFC2X3 needs an owner history on every rooted entity. The worker creates one person, organisation and application for the file and points IfcOpenShell's owner settings at them whenever it opens or creates an IFC2X3 file.
- `BcfXml.add_comment` does nothing in bcf-client 0.9; comments are written into `topic.comments` (BCF 3.0) or `markup.comment` (2.1) directly.
- `ifcopenshell.file.write` derives the inner file name of an `.ifczip` from the path's suffix, so the temporary file keeps the real suffix (`name.part.ifczip`) and the format is given as `.ifc`.
- An element is addressed by step id or by GlobalId (22 characters); the engine journals edits by GlobalId so a reopened file still finds them.
