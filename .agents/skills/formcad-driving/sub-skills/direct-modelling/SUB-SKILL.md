---
name: direct-modelling
description: Models in FormCAD by pushing and pulling faces, drawing on faces, rounding edges, painting faces with colours, materials or pictures, and working with several bodies, groups and components, also on imported solids. Use when asked to pull a face, move a hole, edit an imported STEP or SolidWorks solid, make copies that follow each other, or cut a section through bodies.
---

# Direct modelling

Every action is one feature in the tree, so it can be edited later with `featedit` or taken back with `formcad_undo`. All ids below run through `formcad_execute` as `{"command": id, "args": {...}}`. 3D needs the kernel worker. Lengths are drawing units.

## Verified recipe: plate with a hole and a rounded corner

1. `formcad_new_document` with template `part`.
2. `facedraw` with `plane` `XY` (or XZ, YZ, or `{"origin": [0,0,0], "normal": [0,0,1], "x": [1,0,0]}`), `shapes` `[{"type": "poly", "points": [[0,0,0],[40,0,0],[40,20,0],[0,20,0]]}]` and `pull` 10. `result.handle` is the body.
3. `formcad_topology` with that `handle`: each face has a `pid`, a `centre` and, when flat, a `normal`. Pick the face by its normal and centre, never by its place in the list.
4. `pushpull` with `body`, `face` (the pid of the top) and `distance` 5. The body is now 15 high, volume 12000.
5. Read the topology again, because a feature can renumber faces. `facedraw` with `body`, `face` (the top) and `shapes` `[{"type": "circle", "c": [20,10,15], "r": 4}]` and `pull` -15 cuts a hole through. A negative pull goes into the body. Volume 11246.0.
6. `formcad_topology` with `what` `edges` and `curve` `line`; `roundedge` with `body`, `edge` (pid of an upright edge) and `size` 3; `kind` `chamfer` cuts a chamfer instead.
7. Verify with `formcad_bodies` and `mass` true, and look with `formcad_render_3d`.

## Which command

| Wanted | Command and arguments |
| --- | --- |
| Move a flat face straight | `pushpull` `body`, `face`, `distance` |
| Change the radius of a hole or shaft | `pushpull` `body`, `face`, `radius` |
| Move a face while its neighbours stretch | `offsetface` `body`, `face`, `distance` |
| Move a hole, boss or pocket | `moveface` `body`, `face`, `translate` [x, y, z] |
| Remove a face and close the gap | `deleteface` `body`, `face` |
| Draw without pulling, or split a face | `facedraw` without `pull`; a `line` with `a` and `b` across a face splits it |
| Pull an area drawn earlier | `facepull` `sketch` (the `id` that `facedraw` returned), `at` (a point inside the area), `distance` |
| Carry a profile along edges | `sweepalong` `body`, `edge`, `shape` round or square, `size` |
| Copies in a row or a circle | `patternrect` `handles`, `count`, `spacing`; `patterncirc` `handles`, `count`, `center`, `axis` |
| Mirror, join, subtract, intersect | `mirrorbody` `handles`, `plane`; `solidunion`, `solidsubtract`, `solidintersect` |
| Turn upright bodies into a building (template `bim`) | `bbodies` `handles`, optional `storeys`; else one storey every 3 m |
| Area and centre of a cut | `sectionanalysis` `plane` XY, XZ or YZ, `offset` |

`shapes` take `line` (`a`, `b`), `arc` (`a`, `m`, `b`), `circle` (`c`, `r`) and `poly` (`points`). Points are in world coordinates and must lie on the face or plane.

## Colour, material and picture of a face

`paintface` with `body` and `faces` (pids) takes one of these; `handles` with `whole` true does the whole body.

- `colour` `#cc3300`, or `none` to take every look off.
- `material`, a name of the render library such as `Gold, polished`. An unknown name is refused.
- `path`, a PNG, JPEG or WebP file in a granted folder, with `size` (a width, or [width, height], in document units), `turn` in degrees and `offset` [x, y] from the lower left corner of the face.
- `pick` true returns the `look` of a face; pass it as `look` to put it on another.

Looks go out and come in with GLB, OBJ and 3MF (`sub-skills/interchange-and-electronics/SUB-SKILL.md`). An assembly does not show them on its parts.

## Components

`component` with `handles` and `name` returns `definition` and `instance`. `compplace` with `component` (the definition), `at` and `degrees` places a copy. Edit one with `compedit` (`instance`), model, then `compclose`; every copy follows. `compunique` cuts one copy loose. `bodygroup` groups without copies. `outliner` lists all of it as a tree: read it before you pick an instance.

## Limits

Cones, balls and free surfaces: use features. `viewscene` needs a camera (`position` and `target`), so scenes are easier for the person in the window. Photo matching and dragging belong to the window.
