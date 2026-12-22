# BIM worker notices

The `formcad-bim` worker is a separate program shipped only from the `formai-binaries` releases (tag `bim-<release>`), never inside the FormCAD app or its installers, and never imported by the engine. Everything below was read from the installed wheels of the release pins (`bim/requirements_bim.txt`) on Linux x86_64, macOS arm64 and x86_64 and Windows x64, CPython 3.12. The release archive carries the full licence texts named here and the written offer `GPL-OFFER.txt`.

| Work | Version | Licence | Read from |
| --- | --- | --- | --- |
| ifcopenshell (IFC parser, API, geometry iterator) | 0.9.0.post1 | LGPL-3.0-or-later (wheel `License-Expression`) | `ifcopenshell-0.9.0.post1.dist-info/METADATA` |
| plugins with CGAL compiled in, inside the ifcopenshell wheel: `geometry_kernel_cgal`, `geometry_kernel_cgalsimple`, `geometry_svgfill` | CGAL 5.6.3 on Linux and macOS, 5.5.5 on Windows | GPL-3.0-or-later (CGAL's GPL packages) | build paths inside the files |
| GMP and MPFR, separate files on Linux and macOS | 6.3.0 and 3.1.6 | LGPL-3.0-or-later (GMP also GPL-2.0-or-later) | version texts inside the files; the Windows plugins hold MPIR and MPFR compiled in, without saying which versions |
| OpenCascade Technology inside the ifcopenshell wheel | 7.8.1 | LGPL-2.1-only with the Open CASCADE exception 1.0 | file version of the Windows libraries and texts in the macOS ones |
| GEOS inside the shapely wheel | 3.14.1 | LGPL-2.1-or-later | the wheel's `licenses/LICENSE_GEOS` and file names |
| the other libraries inside the wheels, the Python runtime and the system libraries PyInstaller adds | see the table | permissive, or the GCC runtime exception; GNU Readline is GPL-3.0-or-later | `release/formCAD-binaries/templates/libraries-bim.json`, which names every file, its licence and its source |
| ifctester, ifcdiff, ifcclash, ifccsv | 0.9.0 | LGPL-3.0-or-later (classifier LGPLv3+) | each `dist-info/METADATA` |
| bcf-client | 0.9.0 | GPL-3.0 (classifier GPLv3) | `bcf_client-0.9.0.dist-info/METADATA` |
| numpy | 2.5.4 | BSD-3-Clause | the engine's NOTICE row |
| shapely, lark, xmlschema, elementpath, xsdata, deepdiff, orderly-set, pystache, flask, werkzeug, jinja2, markupsafe, itsdangerous, blinker, click, requests, urllib3, idna, certifi, charset-normalizer, isodate, python-dateutil, tzdata, typing-extensions, defusedxml, pyparsing | `requirements_bim.lock` | permissive (BSD, MIT, Apache-2.0, MPL-2.0 for certifi, PSF) | each `dist-info/METADATA` |
| odfpy | 1.4.1 | Apache-2.0, GPL-2.0 or LGPL-2.1 at the recipient's choice | `odfpy-1.4.1.dist-info/METADATA` |

The archive as a whole is GPL-3.0-or-later. That is allowed because FormCAD never links it: the engine runs it as its own process over stdin and stdout, the same separation the DWG tools use.

Every archive names its own library files one by one, with work, licence and source, in `SHARED-LIBRARIES.txt`; `THIRD-PARTY-NOTICES.txt` has the table for all platforms. `stage_notices.py` warns about a file that no row covers, and `release/dry_run` stops on one. The Python packages bring their licence files in their `*.dist-info` folders. Two things of the wheels are left out when freezing because the worker never uses them: the web page inside `ifctester` with a Pyodide of its own, and `libwgpu_native`, which no other library asks for.

The wheels come from the tags `ifcopenshell-python-0.9.0post1` (ifcopenshell) and `ifcopenshell-python-0.9.0` (the other five packages) of the IfcOpenShell repository; `release/formCAD-binaries/SOURCES.md` lists these and every other source that goes into the source asset.

The browser part of a release, `bim-web-<release>.tar.gz`, holds the worker's Python files and IfcOpenShell's own nine wheels for Pyodide (0.9.1 at commit a963c38), unchanged. It has neither CGAL nor bcf-client in it and is LGPL-3.0-or-later with OpenCascade under its LGPL-2.1.

Still open, for the owner or counsel:

- The Windows wheel does not say which MPIR and MPFR versions its CGAL plugins hold. The source asset has MPIR 3.0.0, its last release, and MPFR 3.1.6. Ask the IfcOpenShell project, or leave the three files out of the Windows archive; the worker uses the OpenCascade kernel, not these.
- No wheel says which OpenCOLLADA or Manifold version it was built with. Both are permissive; the source asset has OpenCOLLADA 1.6.68.
