---
name: bim
description: Drives the BIM studio of FormCAD through MCP to federate IFC models, read and edit their elements, check them against IDS and keep BCF issues. Use for IFC, IDS, BCF, georeferencing or building model coordination.
---

# BIM

A BIM project is a document made from the template `bim`. It holds the list of federated IFC files, their unsaved edits, the BCF topics and the last IDS runs; the IFC files stay where they are and are written only by `bim_save`.

## Before anything

1. `formcad_status`: `bim.state` must be `installed`. If it is not, tell the person to use Install BIM worker in the BIM studio; never try to install it yourself.
2. `formcad_new_document` with `template: "bim"`, or open an `.ifc` file with `formcad_open` (it makes a BIM project around it).
3. Every path (IFC, IDS, BCF) must lie in a granted folder.

## Tools

| Tool | Use |
| --- | --- |
| `bim_open` | add an `.ifc`, `.ifczip` or `.ifcxml` file; returns its model id (`M1`, `M2`) |
| `bim_query` | `what: summary` (models, unsaved edits, topics, IDS runs), `tree` (spatial tree of one model), `props` (up to 50 elements by GlobalId), `georef` |
| `bim_set_properties` | `op: pset` (values, `null` removes), `op: attr` (Name, Description, ObjectType, Tag, LongName), `op: delete` (by GlobalId); one undo step each |
| `bim_save` | write a model's edits to its file or a new `.ifc`/`.ifczip` path |
| `ids_check` | check models against an IDS file; `bcf_out` writes the failures as BCF |
| `bcf_list`, `bcf_add` | read and add BCF topics, optionally pointing at elements |

## Order of work

Query the tree, then the props of the elements you mean, then edit by GlobalId, then re-read the props to confirm, then save only when the person asked for the file to change. Quantity sets (`Qto_`) are computed and refused as edits. An element deleted and saved cannot come back by undo.

## Traps

- Model ids are per project; GlobalIds are per file and stable across saves. Use GlobalIds in edits.
- Georeferencing needs IFC4 or later; IFC2X3 answers with a message.
- `ids_check` returns failing elements per specification; report the counts and the reasons, not only pass or fail.
