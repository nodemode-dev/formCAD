# Releasing FormCAD

Everything here is prepared in the repository. Nothing is pushed or published by these files; the owner pushes, and a person publishes each draft release.

## The pieces

| Piece | Where | Who runs it |
| --- | --- | --- |
| Application release (dmg, app tar, msi, setup exe, AppImage, deb, rpm, `SHA256SUMS.txt`) | formcompiler, from `apps/formCAD.json` | formcompiler, after `ci.yml` is green on a `compile_vX.Y.Z` branch |
| Kernel, mesher and BIM worker archives | formcompiler's `binaries` workflow, which checks this repository out and runs its scripts; published to `nodemode-dev/formai-binaries` | the owner, by hand (`workflow_dispatch` in formcompiler) |
| SBOMs | `.github/workflows/sbom.yml` or `release/sbom/formcad_sbom.py` | a maintainer, attached to the application release |
| Registry entries | `apps/formCAD.json` (formcompiler), `apps/products-row.json` and `apps/form-app.json` (formportal) | copied by hand into those repositories |
| Signing scripts | `release/sign/` | the workflows, with secrets from the environment only |

## Application release

1. Bump `version` in `src-tauri/tauri.conf.json`, `apps/form-app.json` (`version`) and `CHANGELOG.md`, and the version in the README's version badge and its Live status badge (`status-Live%20--%20vX.Y.Z`). They must agree. The wiki page Releasing lists every version site.
2. Land it on main through a pull request merged with a merge commit; `ci.yml` must pass.
3. The owner starts the release with `formai-build` after the merge. It creates `compile_vX.Y.Z` at the `main` commit, or moves it there fast-forward only; nobody creates or pushes that branch by hand. formcompiler gates it and runs the contract on each runner: `./formCAD install --lite`, `./formCAD install-desktop`, `./formCAD desktop build --config <file>` (the same scripts in Git Bash on Windows; `windows_shell: "cmd"` in the registry file switches to `formCAD.bat`). It then leaves a draft release tagged `vX.Y.Z` on this repository. formCAD never holds a signing secret for the application; formcompiler does. With `updater.tauri` true in formcompiler's `apps/formCAD.json` the build also carries the updater key, and the release gets signed update files and `latest.json`, which the feed copies to `https://dl.formai.studio/formCAD/updates/latest.json`. An app built without that key offers the download page instead of Update, so merge that change in formcompiler before the build.
4. While the repository is private, keep the release a draft and use a plain version. A `-beta.N` version is always published, and a published release is copied to the public download store. A private tester gets the installer file from the draft.
5. Attach the SBOM files and `docs/DATA_PROVENANCE.md` to the release. Publish when the repository is public.

## Kernel, mesher and BIM worker

These are the general steps. The next section has the exact commands for the two releases that are due.

1. Run `release/dry_run` first (below).
2. Run the `binaries` workflow in formcompiler (`gh workflow run binaries.yml --repo nodemode-dev/formcompiler -f kind=kernel -f release=8.0.1 -f publish=true`) with the kind and release number (`8.0.1`, `8.0.1-2`, `6.2.2608`). Four native runners install the worker from its committed lock (`kernel/requirements_kernel.lock`, `mesher/requirements_mesher.lock`) on Python 3.12, build and sign, the assemble job merges the records, pins the upstream sources, writes `SHA256SUMS`, `RELEASE_NOTES.md` and the source asset, and with `publish` checked creates a draft release `occt-<release>` or `mesher-<release>`. An existing tag stops the run; a published tag is never replaced.
3. Copy `dist/app-<record>.json` over `backend/app/data/kernel-licence.json` (or `mesher-licence.json`) in FormCAD, and the merged record over `release/formCAD-binaries/records/` (and over `formcad/records/` in formai-binaries). `tools/preflight.py --app-data backend/app/data --published` must pass in both repositories; while only one of the two workers has been released, add `--kind kernel` or `--kind mesher`.
4. Read the `needs_review` list in the record's `licence_gates` and settle every entry before publishing (see Open decisions).
5. Keep the source asset on the release for at least three years after the last distribution.
6. Someone who has an older release is offered the new one by the next application release: a dot on the kernel badge, Preferences, the Simulation panel and the BIM models panel. Nothing is downloaded until the person agrees, and the old release stays until the new one has started.

**The BIM worker** follows the same path with `-f kind=bim`: tag `bim-<release>`, assets `bim-gpl-<release>-<triple>.tar.gz` and `bim-web-<release>.tar.gz` for the browser build, record `bim-licence.json`, lock `bim/requirements_bim.lock`. Its number follows IfcOpenShell's; the first release, 0.9.0, came out on 2026-12-24. Its archive is GPL-3.0-or-later as a whole and carries `GPL-OFFER.txt`, the licence texts and `SHARED-LIBRARIES.txt`, which names the work, licence and source of every library file; the app only ever runs it as a separate process.

### Commands for a kernel and a BIM worker

Kernel 8.0.1-2 and BIM worker 0.9.0 came out on 2026-12-24 with the commands below. They are the pattern for the next ones; use the next release number.

The two do not depend on each other. Publish both before the application release that carries their records: an app whose record names an unpublished release cannot install that worker.

**Before both**

1. Merge the pull request with the worker changes to `main`; the workflow builds from `main`.
2. Copy `release/formCAD-binaries/` over `formcad/` in formai-binaries, without its `.github` folder, and merge that there:
   ```
   rsync -a --exclude .github --exclude __pycache__ release/formCAD-binaries/ ../formai-binaries/formcad/
   ```

**Kernel 8.0.1-2** (needs no change in formcompiler)

```
gh workflow run binaries.yml --repo nodemode-dev/formcompiler -f kind=kernel -f release=8.0.1-2 -f publish=true
gh run list --repo nodemode-dev/formcompiler --workflow binaries.yml --limit 1
gh run watch RUN_ID --repo nodemode-dev/formcompiler --exit-status
gh run download RUN_ID --repo nodemode-dev/formcompiler -n binaries-release-kernel-8.0.1-2 -D /tmp/kernel-release
(cd /tmp/kernel-release && sha256sum -c SHA256SUMS)
gh release edit occt-8.0.1-2 --repo nodemode-dev/formai-binaries --draft=false --latest=false
```

Then in this repository, on a branch:

```
cp /tmp/kernel-release/app-occt-licence.json backend/app/data/kernel-licence.json
cp /tmp/kernel-release/occt-licence.json release/formCAD-binaries/records/occt-licence.json
python3 setup/notices.py
python3 release/formCAD-binaries/tools/preflight.py --app-data backend/app/data --published --kind kernel
```

**BIM worker 0.9.0** (needs the change in formcompiler below first)

```
gh workflow run binaries.yml --repo nodemode-dev/formcompiler -f kind=bim -f release=0.9.0 -f publish=true
gh run list --repo nodemode-dev/formcompiler --workflow binaries.yml --limit 1
gh run watch RUN_ID --repo nodemode-dev/formcompiler --exit-status
gh run download RUN_ID --repo nodemode-dev/formcompiler -n binaries-release-bim-0.9.0 -D /tmp/bim-release
(cd /tmp/bim-release && sha256sum -c SHA256SUMS)
```

Look for `::warning::` lines of "Notices, lock, record and archive" in the run: a library they name needs a row in `release/formCAD-binaries/templates/libraries-bim.json` and a new run (delete the draft first). Then:

```
gh release edit bim-0.9.0 --repo nodemode-dev/formai-binaries --draft=false --latest=false
cp /tmp/bim-release/app-bim-licence.json backend/app/data/bim-licence.json
cp /tmp/bim-release/bim-licence.json release/formCAD-binaries/records/bim-licence.json
python3 setup/notices.py
python3 release/formCAD-binaries/tools/preflight.py --app-data backend/app/data --published --kind bim
python3 setup/build_web.py
```

The last line must end in "BIM part from release bim-0.9.0".

**What comes back**

| File here | From the run | Also |
| --- | --- | --- |
| `backend/app/data/kernel-licence.json` | `app-occt-licence.json` | |
| `release/formCAD-binaries/records/occt-licence.json` | `occt-licence.json` | `formcad/records/` in formai-binaries |
| `backend/app/data/bim-licence.json` | `app-bim-licence.json`; its `web` entry is the browser part | |
| `release/formCAD-binaries/records/bim-licence.json` | `bim-licence.json` | `formcad/records/` in formai-binaries |
| `THIRD-PARTY-NOTICES.txt` | written by `setup/notices.py` | |

After a BIM worker, change its release number in the paragraph "The BIM worker in this version" in `docs/MANUAL.md`, chapter 25.1. Commit the five files and the manual together, then copy the two records to formai-binaries. Its preflight compares them with this repository's `main`, so merge here first.

**The change formcompiler needs for `kind=bim`** comes with formcompiler 0.37.2; an older one refuses the kind. It is all in `.github/workflows/binaries.yml`:

1. `inputs.kind.options`: add `bim`.
2. "The tag is free and a release can be created" and "Create the draft release": in the `case` that sets `tag`, add `bim) tag="bim-$RELEASE" ;;`.
3. "Stage the archive folder": add `bim) tag=bim; prog=formcad-bim ;;`, and name the folder `bim-gpl-$RELEASE-$TRIPLE` for it; the other two keep `$tag-lgpl-$RELEASE-$TRIPLE`.
4. "The staged worker still answers": add `bim) prog=formcad-bim ;;`. For this kind also run the program with `--selfcheck`; it writes, meshes and clashes two boxes, and on macOS that proves the signed plugins load.
5. "Notices, lock, record and archive" and "Merge, check and write the release files": in the `case` that sets `rec`, add `bim) rec=bim-licence.json ;;`.

Nothing else: `finalize --fetch-sources --worker-src` already makes the source asset and the browser part, and both end in `.tar.gz`, which the publish step uploads. The assemble job downloads about 700 MB of sources and needs about 3 GB of disk.

### Secrets (names only, read from the environment)

| Platform | Variables |
| --- | --- |
| macOS | `APPLE_SIGNING_IDENTITY`, `APPLE_CERTIFICATE`, `APPLE_CERTIFICATE_PASSWORD`, `APPLE_API_KEY`, `APPLE_API_ISSUER`, `APPLE_API_PRIVATE_KEY` (base64 of the .p8 on one line, written to `APPLE_API_KEY_PATH` by the workflow), or `APPLE_ID`, `APPLE_PASSWORD`, `APPLE_TEAM_ID` |
| Windows | Azure Artifact Signing: `AZURE_TENANT_ID`, `AZURE_CLIENT_ID`, `AZURE_CLIENT_SECRET`, `ARTIFACT_SIGNING_ENDPOINT`, `ARTIFACT_SIGNING_ACCOUNT`, `ARTIFACT_SIGNING_PROFILE`; or `WINDOWS_CERTIFICATE`, `WINDOWS_CERTIFICATE_PASSWORD` |
| Linux AppImage | `APPIMAGE_GPG_PRIVATE_KEY`, `APPIMAGE_GPG_KEY_ID`, `APPIMAGETOOL_SIGN_PASSPHRASE` |
| Publishing | none here: formcompiler's release credential creates the draft in formai-binaries |

This repository holds none of these values and must not be given any: signing identities and keys are formcompiler's only. The table lists what the scripts in `release/sign/` read from the environment when formcompiler runs them. formcompiler's `binaries` workflow runs in its `signing` environment, makes the keychain and the notary key file itself, signs the Windows program with its own tool, and calls `macos_sign.sh sign` and `notarize-folder` here with `APPLE_SIGNING_IDENTITY`, `APPLE_API_KEY`, `APPLE_API_ISSUER` and `APPLE_API_KEY_PATH` set. Its first two jobs check every value and the release credential in seconds, before any macOS or Windows runner starts.

What formcompiler calls in this repository, by path, so a rename here is a change there too: `setup/install_kernel`, `setup/install_mesher`, `setup/install_bim` (with `FORMCAD_LOCKED=1`), `setup/freeze_kernel`, `setup/freeze_mesher`, `setup/freeze_bim`, `release/sign/macos_sign.sh`, `release/formCAD-binaries/tools/` (`stage_notices.py`, `update_record.py`, `pack_release.py`, `merge_records.py`, `preflight.py`), `release/sbom/formcad_sbom.py`, the two lock files and `release/formCAD-binaries/records/`.

Without the Apple identity the macOS files are signed ad hoc. Signing happens before hashing, so the recorded hashes are of the signed bytes.

### Scripts

- `release/sign/macos_sign.sh sign DIR` signs every Mach-O innermost first with the hardened runtime and a timestamp, then verifies each. `notarize-folder DIR` zips with `ditto` and submits; `notarize FILE` and `staple FILE` handle a dmg.
- `release/sign/windows_sign.ps1 -Path DIR` signs `.exe .dll .pyd .msi .sys` with a pfx (`WINDOWS_CERTIFICATE`), and stops when it is not present. Azure Artifact Signing is done by the workflow itself with Microsoft's `azure/artifact-signing-action`.
- `release/sign/linux_appimage_sign.sh sign FILE` writes a detached `.asc` and, when `appimagetool` exists, an embedded signature. Publish the key id and fingerprint in the release notes; `SHA256SUMS` stays the primary check.

## Dry run

```
release/dry_run [--kind kernel|mesher|bim] [--out DIR] [--release R] [--repro] [--freeze] [--web]
```

It copies the existing `kernel/dist/formcad-kernel` (or `mesher/dist`, `bim/dist`), writes the notices, takes a lock from the program's venv, records every file, packs a reproducible archive, re-extracts it and checks every file against the record, writes `SHA256SUMS`, the app-shaped record and the SBOM. It writes outside the repository, signs nothing and fetches nothing unless `--web` asks for the browser part of the BIM release. `--freeze` runs the freeze script when the frozen folder is missing.

## SBOMs

`release/sbom/formcad_sbom.py --out DIR` writes one CycloneDX 1.6 file per part: engine, frontend and shell with the version of the app, and kernel, mesher, BIM worker and EnergyPlus with the number and licence of their own release (`formcad-kernel-8.0.1-2.cdx.json`). It needs no installed packages and no network:

- Python packages come from the four lock files; their licences, needs and file hashes stand in `release/sbom/python-packages.json`. After a lock changes, run `python3 release/sbom/pin_packages.py`, which reads PyPI and stops when a package names no single licence. Read its files then and add it to `READ`.
- Rust licences come from `THIRD-PARTY-NOTICES.txt`, hashes from `Cargo.lock`.
- The compiled libraries of a worker (CGAL, GMP, FreeImage, the Python runtime and so on) come from its release record and `release/formCAD-binaries/templates/libraries-*.json`, each with licence, source and the hash of every file on every system.

It fails when any part has no licence or version, a package has no hash, a library file has no row, or a lock is not the one of the release. `sbom.yml` checks each file against the official CycloneDX 1.6 JSON schema. There is no list for the DWG tools, because they have never been released.

## Hashes and signatures

`SHA256SUMS` of a worker release names every file of it, the parts list included; `pack_release.py check` fails on a file that is missing from it. What a release changes stands in `release/formCAD-binaries/notes/<tag>.md` and is printed at the top of the release text, so write that file before the build. After publishing, run the workflow `formcad-sign` in formai-binaries with the tag: it downloads the release, checks all of it and signs `SHA256SUMS` with a GitHub attestation. formcompiler attests `SHA256SUMS.txt` of the app's installers itself.

`python3 release/formCAD-binaries/tools/preflight.py --app-data backend/app/data --mirror ../formai-binaries/formcad` compares the records, the app's copies of them and the two copies of the release folder; the workflow of formai-binaries does the same.

## The kernel in a page: browser edition and Android

The browser edition, and an Android test build made with `FORMCAD_ANDROID_3D=1`, carry one WebAssembly file with OpenCascade 7.9.3 (LGPL-2.1 with the exception) from the OCP.wasm project. `setup/notices_kernel_web.py` puts the licence texts beside it and into the APK's notices. Before an APK or a web build with it is published, the owner decides two things:

- **Law 8 asks for LGPL libraries that are separate, replaceable and unpatched.** This file is separate from FormCAD's code. It is patched by the OCP.wasm project (`setup/licence_texts/kernel-web/opencascade/CHANGES.txt`) and linked into one file with its bindings. On a web server it can be exchanged; in an APK only by building and signing the app again.
- **The source has to be offered from the same place.** Attach the source of OpenCascade at tag `V7_9_3` and of the OCP.wasm project, with its patches, to the release that carries the APK, and keep them there for three years. No workflow does this yet.

For Android this is decided: the package leaves the kernel out, and the app draws in 2D. `FORMCAD_ANDROID_3D=1 setup/build_android` packs it for tests on your own devices; never publish that APK while the two points above are open. For the browser edition the owner decided on 26 December 2026 to keep the file, named in `NOTICE.md` as the one exception to law 8. The second point stays: attach that source to the release that carries the web build.

## Vulnerable packages

`setup/audit_packages.py` looks up the packages of the four lock files (through pip-audit) and the Rust crates in the public advisory databases. `audit.yml` runs it, and `npm audit` for the interface, every Monday and whenever a lock changes. An advisory that does not reach FormCAD gets a row with its reason in `setup/known_advisories.json`. One that does reach it, does little harm and has no usable update yet gets a row marked `accepted`; everything else needs a newer package.

## Registry files

- `apps/formCAD.json`: the formcompiler file, kept byte for byte equal to formcompiler's `apps/formCAD.json`. After a change, copy it there and run `python3 scripts/registry.py check` in formcompiler.
- `apps/products-row.json`: the row for formai_dev `catalog/products.json`, then formportal's copy (`FAM3` item 1).
- `apps/form-app.json`: format_version 2 manifest. It needs `"format": "form-app"`; FormPortal refuses the file without it, and `./formCAD agents check` (a step of `ci.yml`) fails when a field is missing. `setup/freeze_backend` copies it into `src-tauri/engine/`, beside `formcad-engine`, so every bundle carries it in the engine folder. The registry's `mcp_launch` is resolved relative to that folder: `{"command": "formcad-engine", "args": ["mcp"]}` (`formcad-engine.exe` on Windows is the same name with the system's suffix).

## Open decisions

- Counsel review of the written offer and of relinking for a frozen onedir (FAM4).

Settled: FreeImage, LibRaw and JasPer stay in the kernel archive, FreeImage under the FreeImage Public License 1.0 (the owner's choice of 2026-12-24); their notices and, where the licence asks for it, their sources are in the release. OpenCascade's sources are pinned by hash; the wheel does not say whether its builder changed them, and the notices say so. Netgen's window and MPI libraries leave the Linux archive with release 6.2.2608-3. Signing is formcompiler's; the hash lists are signed without a key.

Still to be done:

- Kernel 8.0.1-4 and mesher 6.2.2608-3 are on record since 0.92.0, built from the code of 0.91.3, and BIM worker 0.9.0-4 since 0.96.1, built from the code of 0.96.0. The Linux archives before 8.0.1-3, 6.2.2608-2 and 0.9.0-2 hold GNU Readline (GPL-3.0); the ones since then do not.
- The BIM worker is built and self-checked on all four systems by the workflow; installed from its release and used in the app it has been on Linux only.
