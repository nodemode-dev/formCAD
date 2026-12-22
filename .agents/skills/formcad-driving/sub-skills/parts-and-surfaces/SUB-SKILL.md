---
name: parts-and-surfaces
description: Models parametric parts, surfaces, forms, meshes, plastic features, weldments and mold splits in FormCAD. Use for sketches, features, fillets, parameters, configurations, mass properties and analysis.
---

# Parts and surfaces

3D needs the kernel worker; a kernel message means it is missing (formcad-harness).

For a change to a face or an edge of an existing or imported body, and for several bodies or components, load `sub-skills/direct-modelling/SUB-SKILL.md`. This page is for parts built from sketches and features.

## Verified part recipe

The standard profile lists few of these as `cmd_` tools. Run the others with `formcad_execute`, for example `{"command": "partsketch", "args": {"plane": "XY"}}`.

1. `formcad_new_document` template `part`.
2. `cmd_partsketch` with `plane` XY, XZ or YZ (returns the sketch id; it is entered).
3. Draw into the sketch with `formcad_command_line` or `cmd_rectang`, `cmd_circle`, `cmd_pline`.
4. `cmd_partsketchdone`.
5. `cmd_featextrude` with `sketch` (name, for example Sketch1) and `depth1`; also `cmd_featcut`, `cmd_featrevolve`, `cmd_featrevolvecut`, `cmd_featadd` (`type` for fillet, chamfer, shell, draft, pattern, mirror and others).
6. `cmd_features` lists the tree with each feature state; `cmd_featedit`, `cmd_featsuppress`, `cmd_featrollback`, `cmd_featrebuild` change it.
7. Verify: `cmd_bodymass` (volume, area, centre) or `cmd_massprop` with a `handle`. A 40 by 20 by 10 extrude reports 8000 mm3.

## Features by type

`featadd` takes `type`, `params` and `refs`. A face or edge reference is `{"pid": 7}`, read from `formcad_topology` with the body's `handle` just before; a sketch or feature reference is its id, `"F3"`. An answer can have `ok` true while the feature failed: read `result.state.status`.

| Type | `params` | `refs` |
| --- | --- | --- |
| `fillet` | `radius`; `radius2` for another radius at the other end; `along` for radii along the edge | `edges` |
| `face_fillet` | `radius` | `first`, `second`: groups of faces |
| `full_round` | none | `centre`, the narrow face; `sides` when it cannot tell |
| `pattern_on` | `way` `table` with `table` `[[20,0,0,0],[40,0,0,0]]` (x, y, z, angle, as offsets from the seed); the other ways need a `layout` sketch: `points`, along a curve (`count` or `spacing`), or filling an outline (`grid`, `spacing`, `margin`) | `seed`, the feature to repeat; `layout` |
| `wrap` | `way` raise or cut, `depth` | `sketch`, `face`: the round face |
| `loft` | `closed` true for a ring | `sections`, the sketches in order; `guides` |

Holes: `hole` with `sketch` (points on the face) and `params` `{"kind": "counterbore", "size": "M6", "end": "through"}`. Kinds: simple, counterbore, countersink, tapped, tapered. Put the points in with `partsketch` `plane` XY and `offset` the height of the face, then `point` with `point` [x, y]. An M6 counterbore through a 20 mm plate takes away 1097.8 mm3.

Help inside a sketch: `sketchproject` (`edges`, `faces`) brings model edges in, `sketchintersect` the lines where the model crosses the sketch plane, `sketchconstruction` turns lines into help lines.

Parameters and constraints: `cmd_parameters`, `cmd_sketch`, `cmd_geomconstraint`, `cmd_dimconstraint`, `cmd_sketchstatus`; constrain before extruding and read the status. Variants: `cmd_config`, `cmd_designtable`, `cmd_material`.

Analysis: `draftanalysis zebra curvatureanalysis wallthickness seamcheck deviation analyzeshapes`.

Other families (`formcad-engine commands [name] --compact` prints their parameters): surfaces `srfloft srfsweep srfblend srfmatch srfpatch srftrim srfjoin`; curves `crv crvblend crvinterp`; forms `subdbox subdcylinder subdconvert subdcrease`; meshes `meshrepair meshreduce meshremesh meshtobrep`; plastic `plasticrib plasticboss plasticlip plasticgroove plasticcheck plasticrule`; weldments `weldframe weldmember weldjoint weldendcap weldgusset weldcutlist`; molds `molddraft moldparting moldblock moldsplit moldsettings moldclear`. Weld and mold schemas may list only `inputs`.

After `moldsplit`, `moldfitting` adds geometry to the mold: `kind` channel (`points`, `level`, `diameter`, `side` core or cavity), pin, sprue, runner or gate, with `points` [x, y] on the parting plane. `level` is a distance from that plane, so it is positive on both sides. Pass on its notes, such as a channel too close to the part. Flow and cooling are not calculated. `id` changes one, `id` with `remove` true takes it away.
