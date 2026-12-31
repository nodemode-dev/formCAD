# Desktop shell

The desktop shell is the Tauri 2 program in `src-tauri/`. It shows a splash, starts the frozen engine from the app's `engine` resource folder on a free loopback port, hands the window its keys, and shows the interface the engine serves. The engine is not a Tauri sidecar: it ships as a resource folder and runs as `formcad-engine` (`formcad-engine.exe` on Windows). The shell keeps one running copy per login, opens files handed to it, and ends the engine when it exits.

## Layout

| Path | What lives there |
| --- | --- |
| `src-tauri/src/main.rs` | start-up: single instance, splash, engine spawn, the initialization script with the keys, navigation guard, exit gate |
| `src-tauri/src/packaged.rs` | where a release build looks for the frozen engine inside each bundle layout; the development engine lookup is compiled into debug builds only |
| `src-tauri/src/win_job.rs` | a Windows job object that ends the engine when the shell ends |
| `src-tauri/src/window_state.rs` | saved window state and the renderer choice |
| `src-tauri/src/ui_scale.rs` | Interface size as the window's page zoom (`ui_scale_get`, `ui_scale_set`) |
| `src-tauri/src/desktop_entry.rs` | the AppImage's applications menu entry on Linux |
| `src-tauri/src/system_wayland.rs` | prefers the system's Wayland libraries for the AppImage |
| `src-tauri/src/traffic_lights.rs`, `src-tauri/src/text_edit.rs` | macOS window buttons and edit menu actions |
| `src-tauri/src/reveal.rs` | splash and first-paint reveal |
| `src-tauri/src/updates.rs` | how this copy gets a new version (`update_way`), the signed download (`update_download`) and the install (`update_install`) |
| `src-tauri/tauri.conf.json` | identifier `ai.nodemode.formcad`, version (a version site), bundle targets `all`, resources `engine` and `THIRD-PARTY-NOTICES.txt` |
| `src-tauri/Cargo.toml`, `src-tauri/Cargo.lock` | crate version (version sites) and dependencies |
| `src-tauri/capabilities/default.json` | the window's permissions |
| `src-tauri/tauri.windows.conf.json`, `src-tauri/linux/`, `src-tauri/src/open_with.rs` | FormCAD under Open with for the files it reads; only `.fcad` is its own type |
| `src-tauri/windows/hooks.nsh` | the Windows installer ends a running engine before install and uninstall, and registers Open with |
| `src-tauri/HASHOUT_LOG.md` | the shell's decision log |
| `rust-toolchain.toml` | the pinned Rust toolchain |

## How it works

1. `main()` installs the single-instance plugin. A second launch hands its paths to the first copy; if that copy has lost its window, it restarts itself (issue #44, v0.63.1).
2. The shell spawns the engine with `FORMCAD_PORT=0`, `FORMCAD_DESKTOP=1`, `FORMCAD_WINDOW_KEY_STDOUT=1` and its own process id, plus `FORMCAD_DATA_DIR` when a data folder is given or the app runs portable (`--portable`, `FORMCAD_PORTABLE=1`, or `portable.txt` beside the program or AppImage); shell and engine then use the same `FormCADData` folder. On Windows the engine joins the shell's job object.
3. The engine prints its port, the session token and the window key before it listens. The shell reads them and adds an initialization script that sets `window.__FORMCAD_TOKEN` and `window.__FORMCAD_WINDOW_KEY` only when the page's origin is the engine's.
4. The navigation guard (`stays_home`) refuses any address that is not the engine's, so no other loopback page gets the window's capabilities.
5. If the spawn fails or the port never comes, the shell closes the splash, says "The FormCAD engine failed to start. Please relaunch the app." and exits.
6. On exit the shell asks the page whether it may quit (unsaved work), then ends the engine.

## Updates

The engine finds out whether there is a newer version: `POST /api/updates/check` reads `form-app.json` of the newest GitHub release and compares its number (`backend/app/services/updates.py`). `GET /api/updates` repeats the last answer and never goes online. The page asks only from Help, Check for Updates, or at the start when the person turned that on (`frontend/src/ui/updates.ts`).

`update_way` then says how this copy gets it:

| Answer | When | What the person gets |
| --- | --- | --- |
| `portal` | FormPortal's record `<version>.files.json` lies beside a folder above the program | the advice to update in FormPortal |
| `self` | the build carries the updater key, and this is a Windows install with its uninstaller, a Mac app outside a disk image, or an AppImage; not a portable copy | Update, then Restart and update |
| `page` | everything else | a button that opens the release page |

The key in `tauri.conf.json` is empty. formcompiler fills it in and signs the update files when `updater.tauri` is true in its `apps/formCAD.json`; without that every copy answers `page`. The signed feed is `https://dl.formai.studio/formCAD/updates/latest.json`.

`./formCAD freeze` (`setup/freeze_backend`) builds the engine resource with PyInstaller and runs its selfcheck; `./formCAD desktop build` or `./build_app` then bundles. `./formCAD desktop dev` runs the shell against the development engine.

## The contract

1. Never make the engine a sidecar or give the window a capability that a non-engine loopback page could use. The capability lists `http://127.0.0.1:*` because the port is known only at run time, which is why `stays_home` exists.
2. Keys go to the page through the origin-checked initialization script only. The shell never writes the engine's output to a log.
3. A new Tauri command gets an allow permission in `src-tauri/capabilities/default.json` in the same change.
4. Shared family modules (`desktop_entry.rs`, `ui_scale.rs`, `system_wayland.rs`) are copied whole from the family; change them there first.
5. A new dependency in `src-tauri/Cargo.toml` gets a `NOTICE.md` row first and keeps `cargo check --locked` passing (CI runs it on macOS and Windows).

## Gotchas

- `cargo check` needs `frontend/dist` and the engine resource folder to exist; CI creates stand-ins before it checks the shell.
- The macOS build is not checked on Linux (an Objective-C compiler is needed); CI's `shell` job checks it on a Mac.
- WebKitGTK in the AppImage once stopped at start on newer Wayland systems with `EGL_BAD_PARAMETER`; `system_wayland.rs` switches to the system's libraries (v0.33.0).
- On Linux and Windows the app's own title bar with the menus is the default since v0.67.0; on Linux, Preferences, Workspace can use the desktop's title bar instead. On macOS the menus are only in the menu bar.

## Related

[[Architecture]] · [[Engine]] · [[Interface]] · [[Releasing]]
