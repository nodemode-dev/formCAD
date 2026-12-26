# Record layout (schema 2)

One record per program: `occt-licence.json` for `formcad-kernel`, `mesher-licence.json` for `formcad-mesher`, `bim-licence.json` for `formcad-bim`, `dwg-licence.json` for `formcad-dwg-tools` (whose first file is `dwg2dxf`). Each file here describes the newest published release of its program; only the one for `formcad-dwg-tools` names no files, because that program has never been released. `tools/update_record.py` fills one `targets` entry per platform triple from a staged build, and `tools/pack_release.py` verifies every pin before it writes an archive.

The EnergyPlus set has the same layout in `../energyplus/energyplus-licence.json`, kept apart from this folder because it is not built here but taken from official archives. Its `source.upstream` items carry `role` (`binary` for an official archive, with `triple`, `top`, the folder inside it, and `bytes`; `source` for an LGPL source packed into the source asset), `lock` has no file, and the app's flat copy adds `bytes` and, for symbolic links, `link` to each file row.

| Key | Meaning |
| --- | --- |
| `schema` | `2` |
| `program` | `formcad-kernel` or `formcad-mesher` |
| `release` | the release number, which is also the tag suffix (`occt-8.0.1`, `occt-8.0.1-2`, `mesher-6.2.2608`) |
| `licence` | SPDX expression of the program's LGPL core |
| `documents` | notice file name to its sha256 (`LGPL-2.1.txt`, `OCCT-EXCEPTION.txt`, `NETGEN-LICENSE.txt`, the program's `*-LIBRARIES-LICENCES.txt`, `THIRD-PARTY-NOTICES.txt`) |
| `source.upstream` | list of `{name, version, licence, url, sha256}`; the sha256 is filled and pinned by `pack --fetch-sources` and a later mismatch stops the pack |
| `source.asset` | name of the source asset on the same release page |
| `source.lock` | `{path, sha256}` of `requirements.lock` |
| `targets[triple]` | one entry per triple below |
| `web` | `formcad-bim` only: the browser part, `{asset, folder, sha256, bytes, licence, wheels}`; `wheels` lists `{path, file, url, sha256, licence, source}` of each unchanged wheel |
| `licence_gates` | name patterns that must not appear (`forbidden_names`; `update_record.py` and `preflight.py` stop when a file or a needed system library matches one) and patterns that need a person's review (`needs_review`) |

Triples: `aarch64-apple-darwin`, `x86_64-apple-darwin`, `x86_64-unknown-linux-gnu`, `x86_64-pc-windows-msvc`.

A `targets[triple]` entry holds `protocol` (engine to worker wire version, 2 for the kernel and 1 for the mesher at this release), `archive` and `folder` (names), `programs` (the executable first), `library_dir` (the folder beside the program that holds the shared libraries), `libraries_found_by`, `minimum_os`, `toolchain`, `verification` (what was run on the built files), `system_libraries_needed` (shared libraries the files import that are not in the archive; Linux and macOS only) and `files`, a list of `{path, sha256, bytes}` with the program first and a `link` field on symbolic links (the hash is of the file the link points to).

## The record inside the app

The app ships a flat schema 1 record (`backend/app/data/kernel-licence.json`, `mesher-licence.json`) with `files: [{triple, path, sha256}]`, which `pack_release.py app-record` derives from this one. `bim-licence.json` also has `web` (`url`, `folder`, `sha256`, `bytes`, `licence`), which `setup/build_web.py` reads. It checks that the extracted folder holds exactly the listed files. For that reason the schema 2 record is published as a release asset next to the archives and is not placed inside them.
