# Sources

Where the source of every LGPL part of a binary release lives. The pin of each upstream archive (its SHA-256) is written into the record's `source.upstream` list by `tools/pack_release.py pack --fetch-sources`, and the same archives are packed into the `*-source-<release>.tar.gz` asset on the release page, next to the binaries.

## formcad-kernel (tag `occt-<release>`)

| Part | Licence | Source | Notes |
| --- | --- | --- | --- |
| OpenCascade Technology 8.0.1 | LGPL-2.1-only with the Open CASCADE exception 1.0 | `https://github.com/Open-Cascade-SAS/OCCT/archive/refs/tags/V8_0_1.tar.gz` | built by the OCP project into the `cadquery-ocp-novtk` wheel; UNVERIFIED that the wheel is built from this tag without patches, check against the OCP build recipe before the first publication and record any patch |
| cadquery-ocp-novtk 8.0.1.1.0, build123d 0.13.0 | Apache-2.0 | PyPI sdist and wheel pages pinned in `requirements.lock` | not LGPL, listed for completeness |
| libquadmath (inside numpy.libs and scipy.libs) | LGPL-2.1 | GCC source of the version named in the wheel | separate shared file in `_internal` |
| libraw, libfreeimage, libjasper (inside the OpenCascade wheel libs) | LGPL-2.1 or CDDL (LibRaw), GPL-2.0 or GPL-3.0 or FIPL (FreeImage), JasPer 2.0 | upstream releases of the versions the wheel names | flagged in the record's `licence_gates.needs_review`; the owner decides before publication whether these stay, see `docs/RELEASE.md` |
| formcad-kernel worker | Apache-2.0 | `kernel/` of the FormCAD repository at the release commit, packed into the source asset under `worker/` | |

## formcad-mesher (tag `mesher-<release>`)

| Part | Licence | Source | Notes |
| --- | --- | --- | --- |
| Netgen 6.2.2608 | LGPL-2.1-only | `https://github.com/NGSolve/netgen/archive/refs/tags/v6.2.2608.tar.gz` | wheel `netgen-mesher`; the freeze script excludes the GUI modules |
| OpenCascade Technology 7.8.1 (build inside `netgen-occt`) | LGPL-2.1-only with the Open CASCADE exception 1.0 | `https://github.com/Open-Cascade-SAS/OCCT/archive/refs/tags/V7_8_1.tar.gz` | wheel `netgen-occt` ships `LICENSE_LGPL_21.txt` |
| formcad-mesher worker | Apache-2.0 | `mesher/` of the FormCAD repository at the release commit | |

## formcad-bim (tag `bim-<release>`)

| Part | Licence | Source | Notes |
| --- | --- | --- | --- |
| IfcOpenShell 0.9.0 (`ifcopenshell`, `ifctester`, `ifcdiff`, `ifcclash`, `ifccsv`) | LGPL-3.0-or-later | `https://github.com/IfcOpenShell/IfcOpenShell` at the 0.9.0 release, packed into the source asset | the wheel bundles geometry kernel plugins built on CGAL (GPL-3.0-or-later), OpenCascade 7.8 and OpenCOLLADA |
| bcf-client 0.9.0 | GPL-3.0 | the same repository, folder `src/bcf` | decides, with the CGAL plugins, that the archive is GPL-3.0-or-later as a whole |
| OpenCascade Technology 7.8 (inside the ifcopenshell wheel) | LGPL-2.1-only with the Open CASCADE exception 1.0 | `https://github.com/Open-Cascade-SAS/OCCT` at the version the wheel names | |
| formcad-bim worker | Apache-2.0 | `bim/` of the FormCAD repository at the release commit | |

## formcad-dwg-tools (tag `dwg-<release>`)

| Part | Licence | Source | Notes |
| --- | --- | --- | --- |
| GNU LibreDWG 0.14 | GPL-3.0-or-later | `https://ftp.gnu.org/gnu/libredwg/libredwg-0.14.tar.xz` (SHA-256 `62ebb73b984f865960f20ed26619ea5f8789d5e3fd088fa40a2598384da81275`) | `dwg2dxf` and `dxf2dwg` only; the app's record `dwg-licence.json` names the same archive |

## energyplus (tag `energyplus-<release>`)

Nothing is built: the archives hold unmodified files of the official release archives, pinned by size and SHA-256 in `energyplus/energyplus-licence.json` and `tools/fcbin.py`.

| Part | Licence | Source | Notes |
| --- | --- | --- | --- |
| EnergyPlus version 26.2.0 | EnergyPlus licence (BSD-3-Clause terms with a fourth clause on the EnergyPlus name), `licences/EnergyPlus-LICENSE.txt` | `https://github.com/NatLabRockies/EnergyPlus` at tag `v26.2.0` (commit `4bd7a1f26f`); binaries from the release assets of that tag | permissive, no source obligation; the repository was NREL/EnergyPlus before |
| Python 3.12 runtime library (`libpython3.12`, `python312.dll`) | PSF-2.0, `PythonLicense.txt` of the official archive | `https://www.python.org/downloads/source/` | as built into the official EnergyPlus release |
| GNU gettext 1.0, `libintl.8.dylib` (macOS archives only) | LGPL-2.1-or-later | `https://ftp.gnu.org/gnu/gettext/gettext-1.0.tar.gz` (SHA-256 `85d99b79c981a404874c02e0342176cf75c7698e2b51fe41031cf6526d974f1a`) | needed by the Python library; packed into `energyplus-source-<release>.tar.gz` on the release page |
| Microsoft Visual C++ and Universal C runtime DLLs (Windows archive only) | Microsoft Visual Studio redistribution terms | not applicable | shipped by the EnergyPlus publishers in their official archive |

## Written offer

`LGPL-OFFER.txt` is the written offer for the LGPL workers and `GPL-OFFER.txt` the one for the GPL programs. It is copied into each archive as part of `THIRD-PARTY-NOTICES.txt`, into the archive's `README.md`, and into the About dialog text of the app, and every copy names the release page that hosts the binary and the source.

## Retention

The source asset of a release stays on that release for at least three years after the last distribution of the binary built from it. No published tag is replaced; a rebuild gets a new release number (`8.0.1-2`).
