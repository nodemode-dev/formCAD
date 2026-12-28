# Releasing

FormCAD builds nothing for release in its own repository. formcompiler (nodemode-dev/formcompiler) builds, signs and drafts every release from its registry entry for FormCAD; this repository holds the source, the scripts formcompiler calls and the version sites.

## The dispatcher

`./formCAD` is a shell script that routes to the scripts in `setup/`: `boot`, `install`, `install-desktop`, `install-kernel`, `install-mesher`, `install-bim`, `backend`, `frontend`, `build`, `serve`, `freeze`, `freeze-kernel`, `freeze-mesher`, `freeze-bim`, `desktop dev|build`, `doctor`, `test`, `mcp`, `agents`, `clean`, `version`. `formCAD.bat` routes the same words on Windows, and most scripts in `setup/` have a `.bat` twin.

## The freezes

| Freeze | Script | Output (build output, not in the repository) | Shipped how |
| --- | --- | --- | --- |
| Engine | `setup/freeze_backend` | src-tauri/engine (PyInstaller onedir) | inside the app bundle, as the `engine` resource |
| Kernel | `setup/freeze_kernel` | kernel/dist | never inside the app; downloaded from the formai-binaries releases and verified against `backend/app/data/kernel-licence.json` |
| Mesher | `setup/freeze_mesher` | mesher/dist | the same pattern, verified against `backend/app/data/mesher-licence.json` |
| BIM worker | `setup/freeze_bim` | bim/dist | the same pattern, a GPL archive, verified against `backend/app/data/bim-licence.json` |

A new dependency that must be bundled is added to the requirements file and to the freeze script in the same change, with a row in `NOTICE.md` first.

## The release folder

`release/` holds what the owner needs to publish: `release/formCAD-binaries/` (a mirror of the formcad folder of nodemode-dev/formai-binaries: notices, licences, source offer, records and tools), `release/dry_run`, `release/sbom/` (a CycloneDX generator, also run by `.github/workflows/sbom.yml`) and `release/sign/` (signing scripts that read secrets from the environment only). `docs/RELEASE.md` is the step list.

## Version sites

The last release commit (`chore(release): 0.68.0`) bumped these together, by hand:

| File | What changes |
| --- | --- |
| `frontend/src/version.ts` | `VERSION` (the dispatcher's `version` command reads it) |
| `frontend/package.json`, `frontend/package-lock.json` | the package version |
| `backend/app/__init__.py` | the engine's version |
| `src-tauri/tauri.conf.json`, `src-tauri/Cargo.toml`, `src-tauri/Cargo.lock` | the shell's version (the Android build reads `src-tauri/tauri.conf.json`) |
| `apps/form-app.json` | the formportal record's version |
| `README.md` | the version badge and the Live status badge |
| `docs/MANUAL.md` | the manual's version line |
| `skills/formcad-driving/SKILL.md`, `skills/formcad-harness/SKILL.md` and their mirrors in `.claude/skills/` and `.agents/skills/` | the skills' version |
| `.docs/wiki/Home.md` | the **Current version** line |
| `CHANGELOG.md` | the new release's section, dated in US Eastern time |

## Releasing the app

1. Bump every version site above in one `chore(release)` commit, last on the branch, with the release's `CHANGELOG.md` section. They must agree.
2. Land it on main through a pull request merged with a merge commit (never squash), with CI green. `fpush` signs the commits, opens the pull request and merges it with a merge commit when the checks pass.
3. The owner starts the release with `formai-build`, which creates `compile_vX.Y.Z` at main's head (or moves it there, fast-forward only) and starts formcompiler's release. Nobody creates or pushes that branch by hand.
4. formcompiler gates the commit on this repository's CI, builds the desktop targets on each runner (dmg, app tar, msi, setup exe, AppImage, deb, rpm and a SHA256SUMS.txt), signs them, and drafts the release. Its experimental `android` extra runs `setup/build_android` and attaches the APK when it builds; a failed extra does not fail the release (see [[Android]]).
5. Attach the SBOM files and `docs/DATA_PROVENANCE.md`. A person reviews the draft and publishes it.

## Releasing the kernel, mesher and BIM worker

Kernel 8.0.1-4, mesher 6.2.2608-3 and BIM worker 0.9.0-4 are published and on record. The commands for the next ones are in `docs/RELEASE.md`, "Commands for a kernel and a BIM worker". Publish a worker before the application release that carries its record.

Run `release/dry_run`, then the `binaries` workflow in formcompiler by hand with the release number (it checks this repository out, builds and signs the worker on four runners and opens a draft release in formai-binaries). Copy the resulting record over the licence data file in FormCAD. Settle every entry in the record's `needs_review` list before publishing. Keep the source asset on the release for at least three years after the last distribution.

Nothing is pushed or published by the repository's files; the owner does that.
