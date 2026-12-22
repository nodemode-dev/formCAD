---
name: assemblies-and-motion
description: Builds assemblies, mates, joints, motion studies and vault history in FormCAD. Use for inserting components, solving mates, flexible sub-assemblies, interference, exploded views, BOM and kinematics.
---

# Assemblies and motion

Commands run through `formcad_execute` as `{"command": id, "args": {...}}` when your tool list has no `cmd_` tool for them.

## Verified recipe: a pin in a plate

1. Save each part as `.fcad` in a granted folder first. Then `formcad_new_document` with template `assembly`.
2. `asminsert` with `path` and `position` [x, y, z] returns a component id (`C1`, `C2`).
3. `asmflags` with `component` C1 and `fixed` true. One part must stand still.
4. `mate` with `kind` concentric, `first` `{"comp": "C2", "origin": "z"}` and `second` `{"comp": "C1", "geom": {"kind": "axis", "p": [10,20,0], "d": [0,0,1]}}`. Then `kind` coincident with `{"comp": "C2", "origin": "xy"}` and `{"comp": "C1", "origin": "xy"}`.
5. Each answer gives `state` and `dof`. `matestatus` lists the freedoms left per component; a pin that can only turn has 1.
6. `interfere` gives `count` and `groups`. Zero overlaps is the check that the fit is right.
7. `explodeview` with `action` auto and `save_as` a name suggests all the steps and keeps them.
8. `asmbom` with `action` show, or export with `path` and `columns`.

A mate reference names a component and one of: `origin` (`xy`, `yz`, `xz`, `x`, `y`, `z`, `origin`), `geom` in the part's own coordinates (`plane`, `axis` or `point`), or `face`, `edge`, `vertex` by index. Prefer `origin` and `geom`: they do not depend on an order of faces.

Mate kinds: coincident, concentric, distance, angle, parallel, perpendicular, tangent, lock, gear, rackpinion, screw, limitdistance, limitangle, symmetric, width, path, slot, cam. Distance, angle and the limits take `value`. Then `mateedit`, `matedelete`, `matesolve`, `matedrive`, `matedrag`.

## Parts lists

Columns are `find`, `level`, `name`, `part_number`, `description`, `material`, `qty`, `ext_qty`, `revision`, `file`, `status`, `type`, `config` (the configuration) and `prop:NAME` for a property of the part, such as `prop:vendor`. `asmbom` `action` renumber and assign set the find numbers. On a sheet use `bomtable` (`sub-skills/drawings-and-output/SUB-SKILL.md`).

## Sub-assemblies and other changes

`asmflags` with `component` and `flexible` true lets the parts of a sub-assembly move; name an inner one by its path, `C2/C3`, after the outer one is flexible. It works in mixed units. Others: `asmmove asmpattern asmconfig asmreplace asmreload`.

No command and no tool does these, so ask the person to use Model, Assembly in the window: Mate by Dragging, Explode by Dragging, Mirror Components, Update Linked Parts, and the links of a part to its neighbours (Follow a face, Follow its holes).

## Joints and motion

`joint` (rigid, revolute, slider, cylindrical, pin-slot, planar, ball), `jointdrive`, `jointlink`, `contactset`, `motionstudy` (`action`), `dynamics`; `formcad_motion_study` drives distance and angle mates over time. Fixtures: `fixtures/mechanism.fcad`, `fixtures/linkage.fcad`.

Versions of files: `sub-skills/vault/SUB-SKILL.md`.
