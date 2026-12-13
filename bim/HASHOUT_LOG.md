# HASHOUT_LOG · BIM worker (bim/)

Living record of decisions and removed context for the `formcad-bim` worker, newest first. Read before editing.

## BW1 v0.35.0 the worker exists

- A fourth program beside the engine, the kernel and the mesher. IfcOpenShell's wheel bundles GPL geometry plugins and bcf-client is GPL-3.0, so the worker is a GPL program run as a separate process and published from formai-binaries as `bim-gpl-<release>-<triple>`; the engine never imports it.
- Geometry comes from IfcOpenShell's iterator with the OpenCascade geometry library and world coordinates. It returns metres; the worker writes millimetres as float64 so the engine can subtract the project origin before it narrows to float32 for the interface (large georeferenced coordinates lose precision otherwise).
- `add_proxy` gives `add_mesh_representation` metres (it scales to the file's unit itself); scaling millimetres to the file unit first made a 100 mm body come back as 100 m.
- IFC2X3 needs an owner history on every rooted entity. The worker creates one person, organisation and application for the file and points IfcOpenShell's owner settings at them whenever it opens or creates an IFC2X3 file.
- `BcfXml.add_comment` does nothing in bcf-client 0.9; comments are written into `topic.comments` (BCF 3.0) or `markup.comment` (2.1) directly.
- `ifcopenshell.file.write` derives the inner file name of an `.ifczip` from the path's suffix, so the temporary file keeps the real suffix (`name.part.ifczip`) and the format is given as `.ifc`.
- An element is addressed by step id or by GlobalId (22 characters); the engine journals edits by GlobalId so a reopened file still finds them.
