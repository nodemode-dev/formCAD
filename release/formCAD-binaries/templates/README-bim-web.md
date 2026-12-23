# formcad-bim {release}, browser part

What formCAD's browser build needs to read and write IFC. `setup/build_web.py` of formCAD downloads this archive from the release page `bim-{release}`, checks its SHA-256 against the record in `backend/app/data/bim-licence.json`, and puts the files into the page.

- `bim/` holds the Python files of the worker, the same as in the desktop archives of this release (Apache-2.0).
- `wheels/` holds IfcOpenShell {version} for Pyodide, the files as its project publishes them, byte for byte (LGPL-3.0-or-later, with OpenCascade Technology under LGPL-2.1 with its exception compiled in). They hold no CGAL and no bcf-client, so nothing here is under the GPL alone. `wheels.json` names each file with its SHA-256 and address.
- Source: {source}, in `bim-source-{release}.tar.gz` on the same release page. `GPL-OFFER.txt` is the written offer, which covers the LGPL parts too.
- Licence texts: `LGPL-3.0.txt` with `GPL-3.0.txt`, which it refers to, `LGPL-2.1.txt`, `OCCT-EXCEPTION.txt` and `BIM-LIBRARIES-LICENCES.txt`.
- To use your own build of IfcOpenShell, replace the files in `wheels/` of a built page by yours under the same names.
