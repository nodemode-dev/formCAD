# Assemblies, drawings and the vault

<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/nodemode-dev/formCAD/main/docs/images/formCAD-assembly-dark.webp"><img src="https://raw.githubusercontent.com/nodemode-dev/formCAD/main/docs/images/formCAD-assembly-light.webp" alt="A crank and slider with its mates in the assembly workspace"></picture>

**Assemblies.** Components by safe file reference (`asminsert`), 18 mate kinds with degree-of-freedom counts (`mate`, `matestatus`), explode (`explodeview`), interference (`interfere`), bill of materials (`asmbom`). Contract: `docs/ASSEMBLY_SCHEMA.md`.

Model, Assembly also makes a mate by dragging a face or edge onto another component, explodes the assembly by dragging parts away, mirrors components, and brings linked parts up to date. A part edited in its assembly can follow a face or the holes of a neighbour. Sub-assemblies can be flexible at every level, in mixed units.

**Joints and motion.** `joint`, `motionstudy`, `contactset`, `dynamics`. Dynamics is unavailable on Intel Macs.

**Drawings.** Views from 3D (`viewbase`, `viewprojected`, `viewsection`, `viewdetail`), model dimensions (`viewdim`), tolerance frames (`gdtframe`), balloons (`balloon`), tables (`bomtable`, `holetable`), title blocks (`titleblock`). Broken-out sections (`viewcutout`), hole callouts (`holecallouts`), ordinate and baseline sets (`viewordinate`, `viewbaseline`), weld symbols (`weldsymbol`), or the usual annotation in one step (`drawdetail`). All follow the model.

**Inspection.** `inspection`, `inspectionexport`, `mbdview` for numbered characteristics and model-based views.

**The vault.** A local content-addressed store: `vaultcheckin`, `vaultbranch`, `vaultmerge`, `vaultlock`, `vaultrevise`, `vaultwhereused`. It stays on this computer until you connect it to a team server, which exchanges versions and locks files for everyone (see [[Manual-Teamwork]]). Macros and agents cannot create or administer a vault.

See manual chapters 10 to 12, 14, 23 and 27.
