# Drafting and output

<picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/nodemode-dev/formCAD/main/docs/images/formCAD-drafting-dark.webp"><img src="https://raw.githubusercontent.com/nodemode-dev/formCAD/main/docs/images/formCAD-drafting-light.webp" alt="A dimensioned floor plan in the drafting workspace"></picture>

**Drafting.** The full 2D floor: draw, modify, arrays, hatch, text, dimensions with associativity, leaders and tables. Start with `line`, `circle`, `pline`; edit with `move`, `trim`, `offset`, `fillet`; annotate with `dimlinear`, `mtext`, `table`. Copy and paste between drawings (`copyclip`, `pasteclip`, `pasteblock`), change what lies on top (`draworder`), hide the rest (`isolateobjects`), pick what looks alike (`selectsimilar`), and remove duplicates (`overkill`). A sketch of 3,000 lines with 9,000 constraints changes in about a second.

**Your own axes and filters.** `ucs` moves and turns the coordinate system that typed points use, `filter` picks by several conditions, `spell` checks texts, `laytrans` moves objects to the layers of another standard, `help` explains a command.

**Blocks and layouts.** Dynamic blocks change with cyan grips or in Properties. `block` and `insert`, attributes (`attdef`, `attedit`), the Block Editor (`bedit`), external references (`xattach`), paper space (`layout`, `mview`, `pagesetup`).

**Plotting.** `plot` to PDF with layers and searchable text, PNG (`pngout`) and SVG (`svgout`); plot styles through `stylesmanager`, which reads and writes .ctb and .stb files. `etransmit` packs a drawing with everything it uses. `filelosses` says what each kind of file would leave out. Sheet sets (`sheetset`, `sheetlist`, `sheetpublish`, `sheetpackage`) number, publish and pack the layouts of many drawings.

**Underlays and standards.** Attach pictures and PDF pages (`imageattach`, `pdfattach`), snap to a PDF's lines, or turn a page into objects (`pdfimport`). Check drawings against your office's layers and styles (`standards`, `standardsbatch`).

**Interchange.** DXF R12 to R2018, SVG in, STEP AP203, AP214 and AP242 with semantic product manufacturing information, IGES and 3DM through the kernel, meshes STL, OBJ, PLY, 3MF, GLB and glTF. DWG opens from release 2 to 2018 and saves from 2000 to 2018. SolidWorks, SketchUp, Revit, JT, Grasshopper, Parasolid and ACIS files open; [[Manual-Files-and-Output]] says what comes over. Use `import`, `export`, `open`, `saveas`.

**Limits.** What a DWG save leaves out is listed in the save notes; a DWG 2000 file does not keep the draw order, from 2004 on it is kept. The clipboard is FormCAD's own, not the operating system's. Mesh formats without units get a warning. A trimmed 3DM face is kept better by STEP. Details in the manual, chapters 2 to 4.
