# Sources

Where the source of every LGPL part of a binary release lives. The pin of each upstream archive (its SHA-256) is written into the record's `source.upstream` list by `tools/pack_release.py pack --fetch-sources`, and the same archives are packed into the `*-source-<release>.tar.gz` asset on the release page, next to the binaries.

## formcad-kernel (tag `occt-<release>`)

| Part | Licence | Source | Notes |
| --- | --- | --- | --- |
| OpenCascade Technology 8.0.1 | LGPL-2.1-only with the Open CASCADE exception 1.0 | `https://github.com/Open-Cascade-SAS/OCCT/archive/refs/tags/V8_0_1.tar.gz` | built by the OCP project into the `cadquery-ocp-novtk` wheel; UNVERIFIED that the wheel is built from this tag without patches, check against the OCP build recipe before the first publication and record any patch |
| cadquery-ocp-novtk 8.0.1.1.0, build123d 0.13.0 | Apache-2.0 | PyPI sdist and wheel pages pinned in `requirements.lock` | not LGPL, listed for completeness |
| libquadmath, libgfortran, libgomp (inside the wheels, Linux) | LGPL-2.1-or-later (libquadmath), GPL-3.0-or-later with the GCC Runtime Library Exception | `https://vault.almalinux.org/8.10/BaseOS/Source/Packages/gcc-8.5.0-28.el8_10.alma.1.src.rpm`, `https://vault.almalinux.org/8.10/BaseOS/Source/Packages/gcc-8.5.0-29.el8_10.alma.1.src.rpm` | packed; the wheels put the first 8 digits of the original file's SHA-256 into the file name, and they match the files of these packages; `libquadmath-96973f99*` and `libgfortran-040039e1*` of scipy match none that was found |
| FreeImage 3.17.0 (Linux), 3.18.0 (macOS; the Windows file states no version), inside the OpenCascade wheel | FreeImage Public License 1.0 | Linux: `https://kojipkgs.fedoraproject.org/packages/freeimage/3.17.0/5.el8/src/freeimage-3.17.0-5.el8.src.rpm`; macOS and Windows: `https://downloads.sourceforge.net/project/freeimage/Source%20Distribution/3.18.0/FreeImage3180.zip` | packed; the owner chose the FreeImage Public License on 2026-12-24 out of the three licences FreeImage is offered under (GPL-2.0 and GPL-3.0 are the others); section 3.6 of it asks for the notice in `THIRD-PARTY-NOTICES.txt` and for the source, and both are there |
| LibRaw 0.19.5 (Linux), 0.22.2 (macOS, Windows), loaded by FreeImage | LGPL-2.1 or CDDL-1.0 | Linux: `https://vault.almalinux.org/8.10/AppStream/Source/Packages/LibRaw-0.19.5-6.el8_10.src.rpm`; macOS and Windows: `https://www.libraw.org/data/LibRaw-0.22.2.tar.gz` | packed; the Linux package matches the file as above |
| JasPer 2.0.14 (Linux), loaded by LibRaw | JasPer 2.0 | `https://github.com/jasper-software/jasper` at tag `version-2.0.14` | permissive, not packed |
| formcad-kernel worker | Apache-2.0 | `kernel/` of the FormCAD repository at the release commit, packed into the source asset under `worker/` | |

## formcad-mesher (tag `mesher-<release>`)

| Part | Licence | Source | Notes |
| --- | --- | --- | --- |
| Netgen 6.2.2608 | LGPL-2.1-only | `https://github.com/NGSolve/netgen/archive/refs/tags/v6.2.2608.tar.gz` | wheel `netgen-mesher`; the freeze script excludes the GUI modules |
| OpenCascade Technology 7.8.1 (build inside `netgen-occt`) | LGPL-2.1-only with the Open CASCADE exception 1.0 | `https://github.com/Open-Cascade-SAS/OCCT/archive/refs/tags/V7_8_1.tar.gz` | wheel `netgen-occt` ships `LICENSE_LGPL_21.txt` |
| libquadmath, libgfortran (inside the numpy wheel, Linux) | as for the kernel | GCC source package 8.5.0-28.el8_10.alma.1, the address above | packed |
| formcad-mesher worker | Apache-2.0 | `mesher/` of the FormCAD repository at the release commit | |

## formcad-bim (tag `bim-<release>`)

| Part | Licence | Source | Notes |
| --- | --- | --- | --- |
| IfcOpenShell 0.9.0.post1 (`ifcopenshell`) | LGPL-3.0-or-later | `https://github.com/IfcOpenShell/IfcOpenShell/archive/refs/tags/ifcopenshell-python-0.9.0post1.tar.gz` (commit `2744f8426bdef98a486406628a121298a5479690`) | the wheel holds the libraries below; three plugins have CGAL compiled in and are GPL-3.0-or-later, and the Windows archive leaves them out |
| `ifctester`, `ifcdiff`, `ifcclash`, `ifccsv`, `bcf-client` 0.9.0 | LGPL-3.0-or-later; bcf-client GPL-3.0 | `https://github.com/IfcOpenShell/IfcOpenShell/archive/refs/tags/ifcopenshell-python-0.9.0.tar.gz` (commit `7ba701972f7182322e0a00db8f0e1f3de5f69840`) | bcf-client, and on Linux and macOS the CGAL plugins, decide that the archive is GPL-3.0-or-later as a whole |
| IfcOpenShell 0.9.1+a963c38 for the browser | LGPL-3.0-or-later | `https://github.com/IfcOpenShell/IfcOpenShell/archive/a963c382789a188734c5a334a2ee59f77586081f.tar.gz` | nine wheels of `https://ifcopenshell.github.io/wasm-wheels/`, unchanged, in `bim-web-<release>.tar.gz`; pins in `templates/web-bim.json` |
| OpenCascade Technology 7.8.1 (inside the ifcopenshell wheel) | LGPL-2.1-only with the Open CASCADE exception 1.0 | `https://github.com/Open-Cascade-SAS/OCCT/archive/refs/tags/V7_8_1.tar.gz` | |
| CGAL 5.6.3 (Linux, macOS) | GPL-3.0-or-later and LGPL-3.0-or-later by package | `https://github.com/CGAL/cgal/archive/refs/tags/v5.6.3.tar.gz` | compiled in; not in the Windows archive |
| GMP 6.3.0, MPFR 3.1.6 | LGPL-3.0-or-later | `https://ftp.gnu.org/gnu/gmp/gmp-6.3.0.tar.xz`, `https://ftp.gnu.org/gnu/mpfr/mpfr-3.1.6.tar.xz` | separate files on Linux and macOS |
| GEOS 3.14.1 (inside the shapely wheel) | LGPL-2.1-or-later | `https://github.com/libgeos/geos/archive/refs/tags/3.14.1.tar.gz` | |
| OpenCOLLADA, libxml2 2.13.8, RocksDB, Boost 1.86.0 and 1.92.0 | permissive | addresses in the record's `source.upstream` | compiled into, or linked by, the plugins with CGAL; the OpenCOLLADA version is UNVERIFIED |
| libquadmath, libgfortran (inside the numpy wheel, Linux) | as for the kernel | GCC source package 8.5.0-28.el8_10.alma.1, the address above | packed |
| PCRE, Manifold, PROJ, Zstandard, Eigen, JSON for Modern C++, SVG++, libgcc_s and libstdc++, Python and system libraries | permissive, MPL-2.0 (Eigen), or the GCC runtime exception | addresses in `templates/libraries-bim.json` | not packed |
| formcad-bim worker | Apache-2.0 | `bim/` of the FormCAD repository at the release commit, in the source asset under `worker/`, with the scripts that build it under `build/` | |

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
