# formCAD binaries

Binary releases of the worker programs that FormCAD downloads on first use: the geometry kernel and the mesher (LGPL), the BIM worker (GPL) and EnergyPlus. Each runs as a separate process. A fifth set, the DWG tools (GPL), is prepared here and has never been released; FormCAD reads and writes DWG itself. Git holds text only; every binary lives on a GitHub Release of `nodemode-dev/formai-binaries`, a repository shared by the form apps. This folder, `formcad/`, holds formCAD's files and nothing else in the repository depends on it. `release/formCAD-binaries/` in the FormCAD repository mirrors this folder; it is prepared there and pushed here by the owner.

| Program | Contains | Tag | Asset per platform |
| --- | --- | --- | --- |
| `formcad-kernel` | OpenCascade Technology 8.0.1 (LGPL-2.1 with the Open CASCADE exception), build123d, rhino3dm | `occt-<release>` | `occt-lgpl-<release>-<triple>.tar.gz` |
| `formcad-mesher` | Netgen 6.2.2608 and the OpenCascade build in netgen-occt (LGPL-2.1) | `mesher-<release>` | `mesher-lgpl-<release>-<triple>.tar.gz` |
| `formcad-bim` | IfcOpenShell 0.9.0 with ifctester, bcf-client, ifcdiff, ifcclash and ifccsv (GPL-3.0-or-later as a whole) | `bim-<release>` | `bim-gpl-<release>-<triple>.tar.gz` |
| `formcad-dwg-tools` | GNU LibreDWG 0.14, `dwg2dxf` and `dxf2dwg` (GPL-3.0-or-later); not released | `dwg-<release>` | `dwg-gpl-<release>-<triple>.tar.gz` |
| `energyplus` | EnergyPlus version 26.2.0, unmodified files of its official release archives (EnergyPlus licence, BSD-3-Clause terms with a name clause); see [EnergyPlus](#energyplus) | `energyplus-<release>` | `energyplus-<release>-<triple>.tar.gz` |

The GPL programs are never linked by FormCAD: the app starts them as separate processes and talks to them over standard input and output, the same way it talks to the LGPL workers. Their archives carry `GPL-OFFER.txt` in place of `LGPL-OFFER.txt`.

Triples: `aarch64-apple-darwin`, `x86_64-apple-darwin`, `x86_64-unknown-linux-gnu`, `x86_64-pc-windows-msvc`. FormCAD's workers are desktop only (see [Android](#android)). A published tag is never replaced; a rebuild gets a new number such as `8.0.1-2`.

A `bim-<release>` also has `bim-web-<release>.tar.gz`, the part FormCAD's browser build uses: the worker's Python files and IfcOpenShell's own wheels for Pyodide, unchanged, with their licences and addresses (LGPL-3.0-or-later; no GPL part is in it).

The tags `occt-<release>`, `mesher-<release>`, `bim-<release>`, `dwg-<release>` and `energyplus-<release>` are formCAD's. The ffmpeg builds of formcut use `ffmpeg-<release>`, so the prefixes never collide and a release of one app never touches another's.

## Layout

The paths below are relative to `formcad/`.

| Path | What it is |
| --- | --- |
| `records/` | `occt-licence.json`, `mesher-licence.json`, `bim-licence.json`, `dwg-licence.json` (schema 2; each describes the newest published release, and `dwg-licence.json` names no files because there is none) and `SCHEMA.md` |
| `notes/` | `<tag>.md`: what changed in a release, printed at the top of its release text |
| `licences/` | `LGPL-2.1.txt`, `OCCT-EXCEPTION.txt`, `NETGEN-LICENSE.txt`, `GPL-3.0.txt`, `LGPL-3.0.txt`, copied unedited from the upstream files, and `KERNEL-LIBRARIES-LICENCES.txt`, `MESHER-LIBRARIES-LICENCES.txt` and `BIM-LIBRARIES-LICENCES.txt`, the licences of the libraries in the archives, joined |
| `templates/` | the per-archive `THIRD-PARTY-NOTICES` and `README` texts; `libraries-kernel.json`, `libraries-mesher.json` and `libraries-bim.json`, every compiled file of the archives with licence and source (`stage_notices.py` reports a file that has no row; the rows under `earlier` are works that published archives hold and new ones must not, such as GNU Readline); `web-bim.json`, the pinned wheels of the browser part |
| `energyplus/` | the EnergyPlus set: its record `energyplus-licence.json` (filled in) and its `THIRD-PARTY-NOTICES` and `README` templates |
| `licences/EnergyPlus-LICENSE.txt` | the EnergyPlus licence, copied unedited from `LICENSE.txt` of the EnergyPlus repository at tag `v26.2.0` |
| `LGPL-OFFER.txt`, `GPL-OFFER.txt`, `SOURCES.md` | the written offers of source, and where each source lives |
| `tools/` | `stage_notices.py`, `update_record.py`, `pack_release.py`, `merge_records.py`, `component_list.py`, `preflight.py` (standard library only, Python 3.12) |
| `../.github/workflows/formcad-preflight.yml` | record checks, including equality with the copies inside the app; it runs only when `formcad/**` or the workflow itself changes, and it checks out `nodemode-dev/formCAD` to compare, which needs read access to that repository |
| `../.github/workflows/formcad-sign.yml` | started by hand for a tag: downloads the release, checks every file against `SHA256SUMS` and the record, and signs the list (see [Hashes and signatures](#hashes-and-signatures)) |

The build workflow lives in formcompiler (`.github/workflows/binaries.yml` there), where the family's signing values are; it checks the FormCAD repository out and freezes the programs from FormCAD's own source with FormCAD's own scripts. It builds one archive per triple on native runners (ubuntu-22.04 for a glibc 2.35 floor), signs, records, merges the records, writes `SHA256SUMS`, the source asset and `RELEASE_NOTES.md`, and creates a draft release in `nodemode-dev/formai-binaries`.

## An archive

```
occt-lgpl-<release>-<triple>/
  formcad-kernel[.exe]      the program, first in the record
  _internal/                the frozen Python runtime and the shared libraries, replaceable
  LGPL-2.1.txt  OCCT-EXCEPTION.txt  THIRD-PARTY-NOTICES.txt  LGPL-OFFER.txt  README.md
  KERNEL-LIBRARIES-LICENCES.txt  SHARED-LIBRARIES.txt
```

The schema 2 record is published as a release asset beside the archives, not inside them, because the app refuses any file that is not in its shipped record and a file cannot hold its own hash. A release carries: the archives, `occt-licence.json`, `app-occt-licence.json`, `requirements.lock`, `occt-source-<release>.tar.gz`, the CycloneDX parts list `formcad-kernel-<release>.cdx.json` and `SHA256SUMS`; `RELEASE_NOTES.md` is the text of the release page and no file of its own. `SOURCES.md` is inside the source asset. Releases made before 26 December 2026 have shorter hash lists, without the parts list and the `app-` record, and some have no parts list; `release/sbom/formcad_sbom.py` in the FormCAD repository writes one for them from their record.

## Hashes and signatures

`SHA256SUMS` names every file of a release, and `pack_release.py check` fails when one is missing from it, when a hash differs or when the parts list leaves a licence, a version or a hash open. The workflow `formcad-sign` signs that list with GitHub's keyless attestations, so no key is kept anywhere. It says that this repository checked the files of the tag; it does not say that it built them, because formcompiler does. After it has run, anyone can check a download by hand:

```
gh release download occt-<release> --repo nodemode-dev/formai-binaries --pattern SHA256SUMS --pattern 'occt-lgpl-*-x86_64-unknown-linux-gnu.tar.gz'
gh attestation verify SHA256SUMS --repo nodemode-dev/formai-binaries --predicate-type https://github.com/nodemode-dev/formai-binaries/formcad/checked-release/v1
sha256sum --ignore-missing -c SHA256SUMS
```

FormCAD does not need any of this: it carries the hash of every file and checks each one before it places anything.

## Local check

`release/dry_run` in the FormCAD repository builds the archive, the record and the checksums from `kernel/dist` without signing or fetching anything. See `docs/RELEASE.md` there.

## Check from the repository root

```
python3 formcad/tools/preflight.py --records formcad/records
python3 formcad/tools/preflight.py --records formcad/records --app-data path/to/formCAD/backend/app/data \
  --mirror path/to/formCAD/release/formCAD-binaries
```

`--mirror` compares this whole folder with its copy in FormCAD, file by file.

The tools find the licences, templates and records beside themselves, so they work from any directory.

## EnergyPlus

FormCAD's energy study runs EnergyPlus, which FormCAD never carries in its installer. FormCAD first looks for an EnergyPlus already on the computer; when there is none, its Perform panel offers to install EnergyPlus version 26.2.0 from the release `energyplus-<release>` here. It downloads the archive for its platform, checks every file against the record it ships (`backend/app/data/energyplus-licence.json`), refuses the whole archive if one file differs, and runs `energyplus` as a separate program from its tools folder.

Nothing is built for this set. Each archive holds unmodified files of the official EnergyPlus release archive of its platform, chosen so the simulation runs: the program, its libraries, `Energy+.idd`, `Energy+.schema.epJSON`, `ExpandObjects`, `PostProcess/ReadVarsESO`, the official `LICENSE.txt` and `PythonLicense.txt`, and the sample weather files of `WeatherData/`; the examples, documentation, graphical launchers and the Python plug-in library are left out. `EnergyPlus-LICENSE.txt`, `THIRD-PARTY-NOTICES.txt` and `README.md` are added, and on macOS `LGPL-2.1.txt` for libintl. The official archives are pinned by name, size and SHA-256 in the record's `source.upstream` and in `tools/fcbin.py` (`REPACKS`):

| Triple | Official archive (tag `v26.2.0` of NatLabRockies/EnergyPlus) |
| --- | --- |
| `aarch64-apple-darwin` | `EnergyPlus-26.2.0-4bd7a1f26f-Darwin-macOS14.0-arm64.tar.gz` |
| `x86_64-apple-darwin` | `EnergyPlus-26.2.0-4bd7a1f26f-Darwin-macOS13.3-x86_64.tar.gz` |
| `x86_64-unknown-linux-gnu` | `EnergyPlus-26.2.0-4bd7a1f26f-Linux-Ubuntu24.04-x86_64.tar.gz` (glibc 2.39 and libX11 needed) |
| `x86_64-pc-windows-msvc` | `EnergyPlus-26.2.0-4bd7a1f26f-Windows-x86_64.zip` |

Licence: the EnergyPlus licence is BSD-3-Clause in its first three clauses. Its fourth clause asks that a copy distributed without changes be called "EnergyPlus version X", and that the EnergyPlus name not be used to name or promote another product without the written consent of the U.S. Department of Energy, so every text here and in FormCAD calls it "EnergyPlus version 26.2.0". Binary redistribution keeps the copyright notice and the licence (`EnergyPlus-LICENSE.txt`, `THIRD-PARTY-NOTICES.txt`). The macOS archives carry libintl of GNU gettext 1.0 (LGPL-2.1-or-later), which the official Python library needs; its source is the release asset `energyplus-source-<release>.tar.gz`.

Making the release, from the repository root (the official archives download from GitHub, about 900 MB in all):

```
for t in aarch64-apple-darwin x86_64-apple-darwin x86_64-unknown-linux-gnu x86_64-pc-windows-msvc; do
  python3 formcad/tools/update_record.py --kind energyplus --record formcad/energyplus/energyplus-licence.json \
    --triple $t --release 26.2.0 --stage stage/energyplus-26.2.0-$t --fetch downloads
done
python3 formcad/tools/pack_release.py pack --kind energyplus --record formcad/energyplus/energyplus-licence.json \
  --out dist --stage-root stage --records-dir formcad/energyplus --fetch-sources
python3 formcad/tools/pack_release.py check --kind energyplus --record formcad/energyplus/energyplus-licence.json --out dist
python3 formcad/tools/pack_release.py app-record --kind energyplus --record formcad/energyplus/energyplus-licence.json \
  --out path/to/formCAD/backend/app/data/energyplus-licence.json
(cd dist && gh release create energyplus-26.2.0 SHA256SUMS $(cut -c67- SHA256SUMS) --title "EnergyPlus version 26.2.0 for FormCAD" --notes-file RELEASE_NOTES.md)
```

`update_record.py` refuses an official archive whose size or SHA-256 differs from its pin, and fills a pin that is still empty. The stage folders must be empty or absent. The files of the archives are pinned, not the archives, so packing again gives archives FormCAD accepts. A newer EnergyPlus gets new pins in `REPACKS` and a new tag; a published tag is never replaced.

## Android

Every set here is desktop only; FormCAD treats these features as desktop only on Android. Each set was judged on its own for `aarch64-linux-android` (Android 14, API level 34, arm64-v8a, NDK 28.2.13676358):

| Set | Android | Why |
| --- | --- | --- |
| `formcad-dwg-tools` | not built | LibreDWG would build with the NDK, but it is GPL, and no Form APK bundles a GPL program (FormSlot is the one exception), so there is no use for an Android build |
| `formcad-kernel` | not built | OpenCascade itself builds with the NDK, but the worker is a frozen Python program: PyInstaller has no Android target, and cadquery-ocp, build123d's OpenCascade binding, has no Android build. A port means building OCP's generated binding against an Android CPython, which is a project of its own |
| `formcad-mesher` | not built | the same: a frozen Python program over Netgen's and OpenCascade's Python bindings, with no Android build of either |
| `formcad-bim` | not built | a frozen Python program over IfcOpenShell's binding, with no Android build; it would also have to stay a separate GPL program |
| `energyplus` | not built | unmodified files of the official release archives, and EnergyPlus publishes none for Android |

## Licence

The files of this folder are Apache-2.0 (`LICENSE` in this folder, which carries its own copyright line and differs from the `LICENSE` at the repository root). The programs in the releases carry their own licences, listed in `THIRD-PARTY-NOTICES.txt` inside each archive.
