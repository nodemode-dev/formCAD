# HASHOUT_LOG · scripts (setup/, the launchers and the check workflow)

Living record of decisions and removed context for the install, build and check scripts, newest first. Read before editing.

## The app card is checked · v1.5.0 (agents.py, ../apps/form-app.json, licence_texts/crate/)

`apps/form-app.json` had no `"format": "form-app"`. FormPortal keeps the file it finds inside an app in place of the release's own, so every FormCAD it installed was refused with "missing field `format`" and could not be connected to an agent program (#75). `agents check` runs in CI and now compares `format`, `format_version`, `id` and `version` and wants a program for the MCP server. Tried with FormPortal's own command line: the file of 1.4.0 gives the reported message, the new one is read.

`apps/formCAD.json` had fallen behind formcompiler's copy (Android build, rpm without compression, skills folder, MCP program, state). It is formcompiler's file again, with `updater.tauri` true.

Four crates of the updater carry no licence file in their packages; the texts come from their repositories at the published commits.

## Pictures of every area · v0.94.0 (make_pictures.py)

Fifteen scenes, each with an engine and an empty data folder of its own, so a picture never depends on the one before. Preferences are written only for the Guided scene: any key of `formCAD.` in the browser store makes the app look like an old install, and the named tools above the drawing are missing. On light, the floor plan gets darker layer colours, because its yellow and cyan are meant for a black screen. `--large` keeps 2880 x 1720 copies for a website; they are not committed.

## Collections of licence texts may grow · v0.91.3 (../release/formCAD-binaries/tools/preflight.py)

A record names the hash of every licence text in its archive. The files `*-LIBRARIES-LICENCES.txt` gain texts for the next build, such as Expat for the mesher after 6.2.2608-2, and the record of a published release cannot follow. They are not compared any more; single licences still are.

## Tests side by side, and only once · v0.91.3 (.github/workflows/ci.yml)

**Side by side.** One Linux job ran all layers one after the other and took over 30 minutes. It is twelve jobs now, balanced by measured times and split by first letters, none waiting for another. The engine parts install no worker and no frontend. macOS has two parts because only about five macOS machines run at a time.

**Only once.** The same files were tested on the pull request, on `main` and on `compile_v*`. The job `seen` compares the git tree of the pushed commit with the runs that passed. The tree, not the commit, because a merge commit is new even when no file changed. A pull request is always tested. When GitHub does not answer, everything is tested. The run still ends as passed, which is what formcompiler asks for.

**On `main` the light jobs stay**, because caches made on a pull request are not shared with others and the Rust cache is saved on `main` only.

**A step test must not depend on speed.** The IFC step test asked for more than one step of 5 ms, but the worker never makes one shorter than 0.1 s, and a fast machine was done in one. It reads 500 rings now.

## Parts lists, smaller packages, pictures · v0.91.0 (../release/sbom/, single_files.py, audit_packages.py, make_pictures.py, notices_kernel_web.py)

**Parts lists need no installed packages.** Licences and hashes of the Python packages stand in `python-packages.json`, made from PyPI by `pin_packages.py`; "BSD License" alone names no licence, so those were read in the package and stand in `READ`. Compiled libraries come from the release record. A gap fails the script. The rows under `earlier` in the library tables are works that published archives hold and new ones must not, such as GNU Readline.

**Links in the Linux engine.** PyInstaller puts a link beside the Python libraries for every file in a package folder, and the deb, rpm and AppImage bundlers copy what a link points to. `single_files.py` removes the links nobody needs: 80 MB less installed.

**Left out of the workers:** jedi and parso (5,500 files IPython asks for and does without), and on Linux Netgen's window and MPI libraries.

**Known advisories** may stand in `known_advisories.json` with a reason why they do not reach FormCAD. One that does reach it but does little harm may be marked `accepted` while no update exists. The first is zbus (RUSTSEC-2026-0724), until the single-instance plugin allows zbus 6.9. The audit is not part of `ci.yml`, so a new advisory never stops a pull request that has nothing to do with it.

**`ruff` finds faults, not taste.** The rules in `ruff.toml` are few on purpose.

**The kernel in a page** (browser edition, Android) carries OpenCascade that the OCP.wasm project patched and linked statically into one file with its bindings. FormCAD changes nothing in it, but law 8 asks for unpatched libraries, and in an APK the file cannot be exchanged without building and signing again. So `build_android` leaves it out unless `FORMCAD_ANDROID_3D=1` asks for a test build, and the app draws in 2D. The browser edition keeps it: the owner decided so on 26 December 2026, as the one named exception, because without it the page has no 3D. The notices name the patches and where the source is.

**Pictures** are taken with a fresh engine each: a second window of the same engine did not follow the document that was opened.

## Package names on Windows · after v0.85.3 (lib.sh `fc_lock_notes`, .github/workflows/ci.yml)

The first kernel and mesher builds with licence files stopped on Windows: a line ending of Python's output stayed on the package name, and PyInstaller wrote a spec file with a broken string. Cutting one carriage return off each line did not help in the bash of Git for Windows. Everything that cannot be part of a package name is a separator now. The old test compared words after `split()`, which hides line endings; it compares bytes now, with three kinds of line ending, and the macOS and Windows jobs run the function itself.
## Two halves for the long test steps · v0.86.0 (.github/workflows/ci.yml)

With 2,148 engine tests and 94 browser tests a single step came to 8 minutes on two cores, and no step may take more than 7. Both layers run in two steps now, split by the first letter of the folder or file, so a new test needs no entry anywhere. On two cores the halves take 4:27 and 2:46, and 3:54 and 4:08.

## Libraries that must stay out of a frozen folder · v0.85.3 (check_frozen.py, notices_system.py, lib.sh)

`pdb`, `code` and `cmd` of the standard library try to import `readline`, so PyInstaller packed it with GNU Readline (GPL-3.0) wherever the Python in use links it, as in the Linux builds. `readline`, GNU dbm and, in the kernel, Tk are left out by name, and `check_frozen.py` looks through every frozen folder and stops the build when such a library is there, also when it is compiled into another file. `notices_system.py` holds the system libraries a Python runtime can bring; which of them are in a build depends on the system it was built on.

## Engine tests on macOS and Windows, and a frozen engine that is used · v0.83.0 (.github/workflows/ci.yml, smoke_engine.py)

`engine-systems` runs the engine layer on macOS and Windows in two steps of about the same length, each with a limit of 7 minutes; on two Linux cores they take 1:25 and 1:05. The workers' layer stays on Linux, where they are installed.

`smoke_engine.py` starts the engine from `src-tauri/engine` with an empty data folder and does what a person does first: page, line, circle, text, DWG saved and opened again, PDF. Standard library only, because the frozen engine is checked on machines without the test tools. Under 5 s on Linux. It runs in `engine-freeze` on all four systems.

## Lists of texts to translate · v0.82.0 (messages.py, ui_texts.mjs, ui_texts_left_out.txt, tests/test_messages.py)

`messages.py build` reads `backend/app` with Python's `ast` and writes the lists in `frontend/src/ui/i18n/messages/`: options, prompts (with command names, labels and descriptions), common (refusals and notes a person is likely to meet, chosen by the files in `COMMON`) and rest. It follows a text through helper functions to the prompt or the exception, opens choices such as "" or "es" into one text each, and turns every other inserted value into {1}, {2}. `unread` names the places it cannot read (64, mostly errors passed on from another place). **After any change to a message in the engine run `build` and commit the lists**; `check` fails otherwise, and `tests/test_messages.py` runs it in CI (about 30 seconds).

`ui_texts.mjs` lists the English texts of the interface without a key, with the parser that comes with Vite. `messages.py add-ui FILE` adds its output (`plain`) to the list `ui`. What is no text for people stands in `ui_texts_left_out.txt`. This one is not run in CI.

`out FOLDER` writes `number|English` for the translators, `take FOLDER ENGLISH_FOLDER` turns `<file>.<lang>.txt` into tables. Numbers hold only for the English files they came from, so keep those until the translation is back. A row is left out when its placeholders or its words in square brackets differ from the English, or when it has an em dash.

The messages of the kernel, mesher and BIM workers are not in the lists.

## Worker releases · v0.82.0 (../release/, freeze_bim, freeze_bim.bat, build_web.py, tests/test_release_tools.py)

**A second release of a worker could not be put together.** Each build job starts from the record in the tree. After 8.0.1 that record lists all four platforms, `update_record.py` replaced one of them, and `merge_records.py` then stopped with "appears twice". A record of another release number now starts empty; the pins of the upstream sources stay.

**The library table.** `templates/libraries-bim.json` names every compiled file a BIM archive can hold. `THIRD-PARTY-NOTICES.txt` is the same on every platform, because the merge requires it, so it carries the whole table; the files of one archive are in its `SHARED-LIBRARIES.txt`. A file without a row is a warning in the release workflow and an error in `dry_run`: an unknown system library of a runner should not throw away an hour of signing, and the release is a draft until a person publishes it.

**The browser part.** `pack_release.py` makes `bim-web-<release>.tar.gz` when it fetches the sources (`finalize --fetch-sources`, which the workflow already calls) or with `--web`. Its name ends in `.tar.gz`, so the workflow uploads it without a change. The app record gets a `web` entry with address and SHA-256. `build_web.py` takes wheels and `bim/*.py` from there when the entry exists, and until then does what it did; the pins moved to `templates/web-bim.json` so both read one list. With a release on record the page holds the released Python files, so a change in `bim/` reaches the browser build with the next BIM release, as on the desktop.

**No CGAL in the Windows BIM archive.** The Windows wheel compiles MPIR and MPFR into its three CGAL plugins without saying which versions, so their source could not be offered. The worker never loads them: `ldd` shows no other file asking for them, and the selfcheck passes with the three taken away (run on Linux). Both freeze scripts delete them on Windows before the selfcheck, so a Windows build that did need them stops there. The rows of `libraries-bim.json` name only the `.so` and `.dylib` files, so a DLL that slips back in is reported as unknown. CGAL 5.5.5 and MPIR left the source list. Linux and macOS keep theirs, whose versions are known.

**Source asset.** `.tar.xz` addresses are packed too, the GPL programs carry `GPL-OFFER.txt` in it, and `build/` has the install and freeze scripts and the pins.

## Test steps have a time limit, and the browser tests load the built interface · v0.81.0 (../.github/workflows/ci.yml, ../e2e/, ../frontend/src/dev-hooks.ts, test, test.bat)

No test step may take more than seven minutes, so each step of the `test` job has a limit. The browser suite loaded the dev server, which sends several hundred modules for each fresh page. It now builds the interface once (under two seconds, not minified, in development mode so the hooks for tests are there) and serves it with Vite's preview: 329 to 199 seconds for the suite. The bundle is also what users get, so a fault that only the build has shows here. Tests cannot import source files from a bundle; `dev-hooks.ts` puts the few modules they need on `window.formcadShell`, in development mode only.

Two browser tests went because others prove the same: an unknown command (`tests/drawing/test_command_line.py`) and undo from the menu, now part of the undo test.

## One command for MCP, faster Linux jobs and caches · v0.69.0 (agents.py, ../formCAD, ../formCAD.bat, ../.github/workflows/ci.yml)

The family's command is `[program] run mcp`; `mcp` and `--mcp` stay for registrations people already have. The launchers match only the pair `run mcp`, because the engine's own `run` command executes drawings and scripts. `agents.py` now writes `run mcp` into Claude Code, Codex, Cursor, Antigravity and Grok, and `ours` accepts the old arguments too, so a second `agents install` moves an older entry over instead of calling it someone else's. `agents/manifest.json` has `mcp.launch`, read from the engine name in `packaged.rs`, the `engine` resource in `tauri.conf.json` and the entry file; when one of them moves, the sync stops with a message, so FormPortal and FormMCP never get a wrong program.

CI: the test job orders apt's mirrors by measured speed and keeps Playwright's browser through formcompiler's `linux-packages` action, pip downloads are kept by lock file, and the shell check keeps its compiled crates (saved from main only, so pull requests do not push each other's caches out).

## Browser build scripts and the MCP launcher · v0.46.0 (build_web.py, build_web_wheels, web-wheels/, mcp)

`build_web.py` assembles `frontend/web-public/`: Pyodide's core from the pinned npm package, the package builds the engine needs (the dependency closure from `pyodide-lock.json`, names normalised because the lock mixes `_` and `-`) fetched from jsdelivr with their SHA-256 checked, the pure-Python wheels the Pyodide distribution lacks (ezdxf, scikit-fem) from PyPI as platform-independent wheels, the two built wheels in `web-wheels/`, the kernel's OCP.wasm wheel (pinned by SHA-256) and `engine.zip` with `backend/app` and `kernel/*.py`. Everything the tab loads is then served from the same site, so the running app contacts no other host. `build_web_wheels` records exactly how the two wheels were made: manifold3d single-threaded, with its Python bindings kept under Emscripten and no JavaScript bindings or stubs (build options only, the sources are unchanged), and blake3 with WebAssembly exceptions, which Pyodide 0.29 requires of Rust extensions. Pyodide 0.29.5 (Python 3.13) and not 314 because the only WebAssembly build of the kernel bindings targets it.

`setup/mcp` used to stop when `backend/venv` was missing, so the stdio MCP tests failed whenever they were run from another environment. It now uses the `python3` on the path when there is no project venv and that interpreter has the engine's packages, and otherwise behaves as before.

## Grok Build in agents install · v0.34.0 (agents.py, ../formCAD)

`./formCAD agents install` has a fifth target, `grok`, in `CLIENTS` beside claude, codex, cursor and antigravity, and is the default with the other four. Grok Build's user MCP file is `~/.grok/config.toml` (`$GROK_HOME/config.toml` when that is set, `%USERPROFILE%\.grok\config.toml` on Windows through `HOME` or `Path.home()`), one `[mcp_servers.<name>]` table per server, as the Grok Build user guide's MCP Servers page (Apache-2.0) says. The entry is `command` (the launcher), `args = ["mcp"]`, `startup_timeout_sec = 90`, `tool_timeout_sec = 1800`, the same timeouts Codex gets, and `enabled`.

Merge rules. The file is read with `tomllib` (standard library, no new dependency). A `formcad` server that does not run the launcher with `mcp` is left alone, as for the other four. A `formcad` server written inside `[mcp_servers]` as an inline table or dotted keys is left alone too, since replacing it would mean rewriting a table that holds other servers. Otherwise `grok_tables` finds the `[mcp_servers.formcad]` table and its sub-tables (`.env` and such) by their header lines, cuts each one up to its last key line, so blank lines and comments that lead into the next table stay, and the new table goes where the first one was, or at the end of the file. The rest of the file keeps its bytes and its line endings. `enabled` keeps the person's choice when the old entry was ours (`grok mcp disable formcad` sets it false). Before writing, the new text is parsed again and must equal the old file in every key except `mcp_servers.formcad`; if it does not, nothing is written and the line says so. The write is a backup (`config.toml.bak-<time>`, as for the others) and then a `.part-<pid>` file moved into place. Skills go to `~/.agents/skills`, which Grok Build scans at user level.

Not added: uninstall and status. None of the five targets has them; `agents install` is idempotent and `agents check` reads only the repository's own files. Grok Build also reads `~/.claude.json`, so a Claude Code user registration already reached it at a lower priority; the `~/.grok/config.toml` entry is what Grok shows as its own and wins over it.

## Third-party notices (notices.py, notices_python.py, notices_crates.py, notices_records.py, freeze_backend, freeze_backend.bat, ci.yml)

`THIRD-PARTY-NOTICES.txt` at the root holds the full licence texts of what the app ships, modelled on FormDAM's generator. Python: every package in `backend/requirements.lock`, so all three platforms, not only what is installed here; texts come from the installed distribution, else from its wheel (`--fetch-wheels` downloads, without dependencies, the wheels of packages not installed here, such as pywinpty and cryptography, and keeps one only when its SHA-256 is in the lock), else from the previous file. A wheel with no licence file (pyopengl) takes the text from its source archive of the same version, fetched from PyPI, checked against the lock hash and read, never built. The interpreter's `LICENSE.txt` is the runtime section. npm: the production packages of `frontend/package-lock.json`, texts from `node_modules`. Crates: everything reachable from `formcad` in `src-tauri/Cargo.lock`, texts from the cargo registry source folder (read only; `cargo metadata` is called only when a source is missing there), and a crate with no licence file keeps its SPDX id and repository with a note saying so. The kernel, mesher and DWG tool records in `backend/app/data` become binary sections that point at their release page and name the licence, LGPL or GPL, and offer files each archive carries; nothing of theirs is bundled. The three bundled Poly Haven HDRIs are one CC0 asset section. Identical texts are printed once at the end. Line endings are normalised so a regeneration without the fetch gives the same bytes. `--check` needs no installs: it compares the file with the three lock files and the records, both ways, and fails on a Python or npm section without text. The CI test job runs it. The freeze scripts add the file at the engine's root, `--selfcheck` of a frozen engine fails without it, and `tauri.conf.json` copies it into the app's resources.

## ST2 v0.24.0 language table check (i18n.py)

`python3 setup/i18n.py check` reads `frontend/src/ui/i18n/keys.ts` and every table under `frontend/src/ui/i18n/tables/`, prints how many rows each language has, and lists problems: a part file missing, a line that is not a table row, a row outside its part or repeated, a full language missing rows, an empty row, placeholders such as `{n}` that differ from the English, an em dash. es-MX and fr-CA are override tables and may be short. It exits 1 on any problem. It changes no file and needs only the standard library. Since 0.81.0 it also reads `keys-more.ts` and the fifth parts, `<lang>.e.ts`. The part ranges (a 0 to 548, b 549 to 1060, c 1061 to 1572, d 1573 to 2466, e from 2467) live in `PARTS` and must match `LOADERS` in `frontend/src/ui/i18n.ts`.

## ST1 v0.20.1 pinned tools, a hashed engine lock, the Windows agents command and one Node minimum (lib.sh, install_backend, install_kernel, install_mesher, install_frontend, doctor, agents.bat, freeze_backend, their .bat twins, ../formCAD.bat, ../rust-toolchain.toml, ../.nvmrc, ../.github/workflows/ci.yml)

Engine lock. `backend/requirements.txt` pins the packages the engine names, not what they pull in, so the same commit could install different files on different days. `backend/requirements.lock` is made by `uv pip compile requirements.txt --universal --generate-hashes --python-version 3.12 -o requirements.lock` (uv 0.13.9), run in `backend/`; the command is the file's first lines. It is one file for every platform, with markers. `install_backend` and its twin install it with `--require-hashes`. To change a dependency: edit `requirements.txt`, run that command again, commit both. Read from PyPI for the 53 locked packages: every one that is not pure Python has a ready wheel for Python 3.12 on Intel Mac, Apple silicon and Windows, except glfw and mujoco on Intel Mac and uvloop on Windows, which their markers leave out there. formcompiler's Intel Mac build puts family-built wheels on `PIP_FIND_LINKS`; the only one that touched this engine was cryptography, which the lock installs on Linux alone, so the hash check does not meet a family-built wheel. Seen: the hash-checked install and `--selfcheck` on Linux. Not seen: macOS and Windows.

Removed: `backend/requirements_macos.txt`. No script read it and most of its lines had no version.

pip. `python -m pip install --upgrade pip` took whatever was newest. All six installers pin pip 26.3.

Rust. `rust-toolchain.toml` pins 1.97.0 with the two Apple targets, so a cross build on a Mac finds its standard library. `fc_rust_env` used to export `RUSTUP_TOOLCHAIN=stable`, and that variable wins over a toolchain file, so the pin would have been ignored by every build script. It now exports the variable only when `FORMCAD_RUST_TOOLCHAIN` is set, clears it when the toolchain file exists, and keeps the old stable default only for a checkout without the file. formcompiler installs stable before it calls `./formCAD desktop build`; with the file, rustup then fetches 1.97.0 on first use. That first formcompiler build after this change is the proof and has not happened yet. If it fails on the toolchain, setting `FORMCAD_RUST_TOOLCHAIN=stable` in the build restores the old behaviour without a code change.

Node. The README said 20.19 or 22.12, `package.json` said 20.19, the scripts said 22, and the pinned Vite needs 22.12 on the 22 line. Everything says 22.12 now. `fc_node_ok` compares major and minor; `install_frontend.bat` used to pass any Node on PATH and now runs the same comparison and prints the same sentence as the bash twin.

Windows agents command. `formCAD.bat agents ...` calls the new `setup\agents.bat`, which activates the engine venv and runs `setup\agents.py` with the arguments. `agents install` runs the real `claude mcp add`; never run it in an automated job without the stand-ins.

form-app.json. Both freeze scripts copy `apps/form-app.json` into `src-tauri/engine/` after the frozen folder, so it ships beside `formcad-engine` in the engine resource. On macOS the copy happens before the signing pass, which signs Mach-O files only.

Check workflow. New `shell` job: `cargo check --locked` in `src-tauri` on macos-latest and windows-latest, with stand-in `frontend/dist` and `src-tauri/engine` folders because Tauri's build script refuses to run without them. `engine-freeze` gained `macos-15-intel` and a `./formCAD agents check` step after the engine install. The handoff named `macos-13`; formcompiler's `scripts/plan.py` builds `macos-x64` on `macos-15-intel`, so the check uses the runner the release uses. pip-licenses is pinned to 5.5.5. None of the workflow changes has run: there is no pull request yet.
