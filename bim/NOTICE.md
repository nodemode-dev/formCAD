# BIM worker notices

The `formcad-bim` worker is a separate program shipped only from the `formai-binaries` releases (tag `bim-<release>`), never inside the FormCAD app or its installers, and never imported by the engine. Everything below was read from the installed wheels of the release pins (`bim/requirements_bim.txt`) on Linux x86_64, CPython 3.13. The release archive carries the full licence texts named here and the written offer `GPL-OFFER.txt`.

| Work | Version | Licence | Read from |
| --- | --- | --- | --- |
| ifcopenshell (IFC parser, API, geometry iterator) | 0.9.0.post1 | LGPL-3.0-or-later (wheel `License-Expression`) | `ifcopenshell-0.9.0.post1.dist-info/METADATA` |
| geometry kernel plugins built on CGAL, inside the ifcopenshell wheel | as bundled | GPL-3.0-or-later (CGAL's GPL packages); GMP and MPFR where bundled are LGPL-3.0-or-later | the wheel's shared libraries; to be listed one by one in the archive's `THIRD-PARTY-NOTICES.txt` before the first release |
| OpenCascade Technology inside the ifcopenshell wheel | 7.8 | LGPL-2.1-only with the Open CASCADE exception 1.0 | the wheel's shared libraries |
| ifctester, ifcdiff, ifcclash, ifccsv | 0.9.0 | LGPL-3.0-or-later (classifier LGPLv3+) | each `dist-info/METADATA` |
| bcf-client | 0.9.0 | GPL-3.0 (classifier GPLv3) | `bcf_client-0.9.0.dist-info/METADATA` |
| numpy | 2.5.4 | BSD-3-Clause | the engine's NOTICE row |
| shapely, lark, xmlschema, elementpath, xsdata, deepdiff, orderly-set, pystache, flask, werkzeug, jinja2, markupsafe, itsdangerous, blinker, click, requests, urllib3, idna, certifi, charset-normalizer, isodate, python-dateutil, tzdata, typing-extensions, defusedxml, pyparsing | `requirements_bim.lock` | permissive (BSD, MIT, Apache-2.0, MPL-2.0 for certifi, PSF) | each `dist-info/METADATA` |
| odfpy | 1.4.1 | Apache-2.0, GPL-2.0 or LGPL-2.1 at the recipient's choice | `odfpy-1.4.1.dist-info/METADATA` |

The archive as a whole is GPL-3.0-or-later. That is allowed because FormCAD never links it: the engine runs it as its own process over stdin and stdout, the same separation the DWG tools use.

Open items before the first BIM worker release:

- List every shared library of the frozen folder with its licence in the archive's `THIRD-PARTY-NOTICES.txt` (the GMP, MPFR and Boost pieces of the CGAL plugins in particular).
- Record the exact IfcOpenShell source tag of the 0.9.0 wheels in `release/formCAD-binaries/SOURCES.md`.
