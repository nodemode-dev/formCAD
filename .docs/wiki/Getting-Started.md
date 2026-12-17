# Getting started

## Requirements

Node 22.12 or newer (`frontend/package.json` engines, `.nvmrc`), Python 3.12 or newer. Desktop builds also need Rust; `rust-toolchain.toml` pins the toolchain. `./formCAD doctor` (`formCAD.bat doctor` on Windows) checks them, the installs and the ports.

## Download the desktop app

Users do not need any of this page's tooling. The README's Download table links the installers for macOS, Windows and Linux on formai.tools, and every build is compiled and released by formcompiler; the draft releases are listed on formcompiler's releases page under `formCAD-v`.

The Android APK, `formCAD-<version>-android-arm64.apk`, is attached to the same release when formcompiler's experimental Android extra builds it. It needs Android 14 or later on 64-bit Arm (`arm64-v8a`). See [[Android]].

## Install and boot (macOS and Linux)

```shell
chmod +x formCAD_oc_install formCAD build_app
./formCAD_oc_install
./formCAD install-kernel
./formCAD install-mesher
./formCAD
```

- `./formCAD_oc_install` runs `setup/install_all`: the engine venv, the interface packages and, unless you pass `--lite`, the kernel development venv. With `--lite` 2D still works.
- `install-kernel` gives you 3D solids, STEP, IGES and 3DM; `install-mesher` gives you simulation meshing; `./formCAD install-bim` creates the BIM worker's development venv. All three are optional.
- `./formCAD` boots the engine (127.0.0.1:8290) and the interface (127.0.0.1:5290) together. `./formCAD backend` and `./formCAD frontend` boot one of them.
- `./formCAD desktop dev` runs the desktop shell around the same engine; `./formCAD install-desktop` installs PyInstaller and checks the Rust and Tauri toolchain first.

## Windows

The same commands exist as batch files: `formCAD_oc_install.bat`, then `formCAD.bat`, `formCAD.bat install-kernel`, `formCAD.bat desktop dev` and so on. Each script in `setup/` has a `.bat` twin beside it (for example `setup/boot_all.bat`). Only `setup/build_android`, `setup/build_dwg` and `setup/build_web_wheels` have no batch twin (`setup/build_dwg` runs on Windows inside an MSYS2 MINGW64 shell, as `dwg/README.md` says).

## Build

| Goal | Command | Result |
| --- | --- | --- |
| Production interface | `./formCAD build` (`setup/build_frontend`) | the built interface in frontend/dist |
| Serve the built interface from the engine | `./formCAD serve` | one process on 127.0.0.1:8290 |
| Desktop app, start to finish | `./build_app` (`build_app.bat` on Windows) | frozen engine plus Tauri bundle; `--open`, `--clean`, `--install` (Linux) and `--no-install` (macOS) |
| Desktop bundle only | `./formCAD desktop build` (`setup/desktop_build`) | bundles under src-tauri/target/release/bundle |
| Static browser build | `python3 setup/build_web.py`, then `npx vite build -c vite.web.config.ts` in `frontend/` | frontend/dist-web, engine and kernel in WebAssembly |
| Android APK | `setup/build_android <version>` | see [[Android]] |

`./build_app` writes every step's output to `build_app.log` beside it. The folders named in plain text above are build output and are not in the repository.

## Tests

`./formCAD test` runs every layer; `./formCAD test unit`, `engine`, `workers`, `browser` or `scripts` runs one. `docs/TESTING.md` explains each layer and the rules a test must follow.

## Your first drawing

1. Start a new drawing (`new`).
2. Type `line`, click two points, press Enter.
3. Type `circle`, then `dimdiameter` to dimension it.
4. `save` writes a `.fcad` file.

## Your first part

1. `partworkspace`, then `partsketch` on a plane.
2. Draw a rectangle, `partsketchdone`.
3. `featextrude`. The feature tree shows it; `featrollback` walks back through history.

## Where your data lives

The engine keeps settings, sessions, autosaves and the downloaded kernel under the platform's app data folder, or the folder named by `FORMCAD_DATA_DIR`. `FORMCAD_PORTABLE=1` keeps everything beside the app. The full variable list is in the README.

## Next

Read [[Workspaces]] for what is available, and `docs/MANUAL.md` for commands and limits.
