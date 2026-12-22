# formcad-bim

The BIM worker of FormCAD, a separate program like the kernel and mesher workers: the engine starts it as a child process and talks to it in JSON lines over stdin and stdout, one object per line (`{"id", "method", "params"}` in, `{"id", "result"}` or `{"id", "error": {"message"}}` out). It carries IfcOpenShell, whose wheel bundles geometry kernel plugins built on CGAL (GPL-3.0-or-later), and bcf-client (GPL-3.0); so the worker is distributed as a GPL program from formai-binaries and is never imported by the engine. Lengths it hands back are millimetres; IFC files keep their own units.

| Method | Params | Result |
| --- | --- | --- |
| `hello` | | versions of every package, `units`, `methods`, `protocol`, `schemas` |
| `open` | `path` (`.ifc`, `.ifczip`, `.ifcxml`) | `model` (a handle), `schema`, `counts` by class, `storeys`, `project` |
| `create` | `schema` (`IFC2X3`, `IFC4`, `IFC4X3`), `name`, `site`, `building`, `storey` | the same summary, millimetre length unit |
| `close` | `model` | |
| `summary`, `tree` | `model` | spatial decomposition with contained elements and the unplaced elements |
| `props` | `model`, `ids` (step ids or GlobalIds, up to 200) | attributes, property sets, quantity sets, type and container per element |
| `set_props` | `model`, `id`, `pset`, `values` (a value of `null` removes the property) | the property set after the edit |
| `set_attr` | `model`, `id`, `name` (`Name`, `Description`, `ObjectType`, `Tag`, `LongName`), `value` | |
| `delete`, `copy` | `model`, `ids` | the elements removed or made |
| `save` | `model`, `path` (`.ifc` or `.ifczip`, written through a `.part` file) | `path`, `bytes` |
| `geometry` | `model`, `out` (an `.npz` path), `ids` (optional) | counts and `bbox`; the file holds `verts` (float64, mm, world), `tris`, `vstart`, `tstart`, `ids`, `guids`, `classes`, `colours` |
| `add_proxy` | `model`, `name`, `mesh` (`verts` in mm, `tris`), `psets`, `storey`, `ifc_class` (default `IfcBuildingElementProxy`) | the new element |
| `build_ifc` | `out`, `schema`, `mvd` (`reference` or `design`), `mapping` (`classes`, `predefined`, `rename`), `project`, `storeys`, `elements` (each with its `geometry`: `wall`, `extrude`, `profile` or `mesh`, in mm) | `path`, `bytes`, `counts`, `elements`, `openings`, `mvd` |
| `placement` | `model`, `id` | the element's placement matrix |
| `georef_read`, `georef_write` | `model`, `crs`, `map_conversion` | map conversion and projected coordinate system (IFC4 and later) |
| `ids_check` | `model`, `ids_path`, `bcf_out` (optional), `author` | per specification: applicable, passed, failed, failing elements; a BCF of the failures when asked |
| `bcf_read` | `path` | topics with comments and viewpoints (camera in metres as written) |
| `bcf_write` | `path`, `version` (`3.0` or `2.1`), `project`, `topics` | `topics`, `bytes` |

`formcad_bim.py --selfcheck` imports every package, writes two boxes in each schema, meshes them, finds their clash and prints the versions; it ends with an error when any of that fails. Development: `./formCAD install-bim`; frozen: `./formCAD freeze-bim` into `bim/dist` (shipped from formai-binaries, never inside the app). The engine finds it through `FORMCAD_BIM`, then `<data>/bim/<release>/formcad-bim`, then `bim/formcad_bim.py` beside the repo with its venv.
