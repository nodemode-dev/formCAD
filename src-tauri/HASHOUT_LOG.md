# HASHOUT_LOG · shell (src-tauri/)

Living record of decisions and removed context for the desktop shell, newest first. Read before editing.

## The app updates itself · v1.5.0 (src/updates.rs, src/main.rs, build.rs, capabilities/default.json, Cargo.toml, tauri.conf.json)

S17 left the updater out and 0.76.0 took the dead menu item away, so no version could update itself (#75). The shell now has `tauri-plugin-updater` and three commands. `update_way` says how this copy gets a new version, `update_download` fetches the signed file and checks it, `update_install` puts it in place and starts it. Download and install are two steps, so that nobody waits for a hundred megabytes in front of a question about unsaved work.

**Who may replace itself.** Never a copy that FormPortal installed: FormPortal keeps a hash of every file and goes back to earlier versions, and a file changed under it breaks both. Its record `<version>.files.json` beside the version's folder is part of its documented contract, so that name is looked for in every folder above the program. On Windows only an install with the uninstaller of the setup program beside it: an msi or an unpacked zip would get a second FormCAD. On a Mac not from a disk image or a translocated folder. On Linux only the AppImage.

**The key.** `pubkey` is empty here and formcompiler fills it in. Without it the answer is `page`, so a build from this tree never replaces itself.

**Windows** ends the engine before the installer runs and the plugin ends the process itself. When the installer cannot be started, a dialog says why and the old version starts again; elsewhere the page says it and nothing has been stopped.

**Crates.** The feed is JSON from the net, so the reasons that kept old `serde_json`, `url` and `cookie` versions on `setup/known_advisories.json` no longer held. They and `zbus`, `zvariant` are on versions with the fix, and six rows are gone.

Checked: `cargo check --locked` for Linux and for Windows (`x86_64-pc-windows-gnu`), and a debug build on Linux whose engine said it was 1.3.9: it asked, found 1.4.0 on GitHub, offered the download page, opened it, and in a folder with FormPortal's record it named FormPortal. Not checked: the macOS target, which CI's `shell` job compiles, and a real update on any system. That needs two signed releases; the steps are in `TEST_PLAN.md`.

## An engine that dies under an open window · v0.86.0 (src/main.rs `engine_lost`, src/engine_start.rs)

The shell listened to its engine only until the window was built, so a window whose engine had died stayed open and did nothing. It listens on now and offers Start again, which leads to Recover Drawings, or Quit. An engine that the app ends itself has left the `Backend` slot before, so a normal quit asks nothing. Tried on Linux: engine killed, started again, drawing offered. Not tried on macOS and Windows.

## Quit on a Mac asks like the close button · v0.84.1 (src/main.rs, ../frontend/src/ui/native-menu.ts, ../frontend/src/ui/exit-guard.ts)

The exit handshake was meant for close and quit, but the system's own Quit item sends `terminate:`, which ends the app with neither a close request nor `ExitRequested`, so Cmd+Q lost an unpinned voice note and unsaved drawings without a question. The app menu has an item of its own in that place, `app-quit`, with the same words and key, as in FormMorpheus and FormCut. The shell hears it, not the page, and calls `exit(0)`, which goes through `ask_page_to_quit` as before.

A page that hangs must not keep Quit from working. The page answers every request at once with `confirm_exit` and `cancel` true, which clears `QuitAsked`; a Quit more than 8 seconds after one that got no answer ends the app. With that first answer the page also says whether it has something to ask, and only then the window comes forward, because Quit can reach a minimised window.

Quit in the Dock's menu and logging out still end the app without asking. Compiled for macOS and Linux, not tried on a Mac.

## A content security policy for the splash page · v0.83.0 (tauri.conf.json)

`csp` covers the pages the shell serves itself, which is the splash page. Tauri adds the hashes of its inline script and style at build time. The main window loads the engine's address and gets the engine's own header (backend/app/core/pagepolicy.py).

## "Open with" for the files of other programs · v0.82.0 (tauri.conf.json, tauri.windows.conf.json, windows/hooks.nsh, linux/, src/open_with.rs, src/main.rs, android/app/src/main/AndroidManifest.xml)

Only `.fcad` belongs to FormCAD. Everything else is offered and never taken.

- **macOS:** `rank: Alternate` for other types, `Owner` and an exported type for `.fcad`.
- **Windows:** the bundler's `fileAssociations` makes the app the default of every type listed (its `APP_ASSOCIATE` writes the default value of the extension). `tauri.windows.conf.json` therefore replaces the list with `.fcad`, and `windows/hooks.nsh` adds the others under `OpenWithProgids` and `Applications\...\SupportedTypes`. It also gives `.dxf`, `.ifc` and `.ifczip` back, which older versions took, from the backup the bundler wrote. The MSI has no such hook: it registers `.fcad` only.
- **Linux deb and rpm:** `linux/formcad.desktop` replaces the bundler's entry, because that one ends without `%F`. `linux/formcad-mime.xml` tells the system the types it does not know. A desktop entry cannot say "not by default": when no other program knows a type and the person has chosen none, the desktop may take FormCAD.
- **AppImage:** `desktop_entry.rs` is shared with the family and names no types. `open_with.rs` writes a second entry with `NoDisplay=true` beside it and removes it when the first one is turned off.
- **Android:** a second filter goes by the end of the file name (`pathSuffix`, Android 12 and later) for apps that show it in the address; files without it already matched as `application/octet-stream`.

Checked: the shell compiles, a deb was bundled round a stand-in program and its entry validated, `open_with.rs` was run and `gio` found the types, the installer hooks compile with makensis. Not run on macOS, Windows or Android.

## The window gives up on a silent engine and says why · v0.69.0 (src/engine_start.rs, src/main.rs)

The shell waited for ever for the engine's address, so an engine held by antivirus or stuck in its start left only the splash. FormWav's pattern: 90 seconds for the address, 10 more for the window key and the session token (stdout and stderr are separate pipes, so the address can arrive first), and one second after the engine ends for its last output. Every failure ends in one dialog with the cause, the engine's last 12 lines (never a key or a token line), or the lines its log got since this start, and the log's path. The dialog runs off the main thread and the splash is hidden first. `data_folder()` now answers on all three platforms, since the log's path needs it; Windows skips `canonicalize`, which would print a `\\?\` path. A main window that cannot be built also ends in the dialog; it used to leave the app running with no window.

## The window's frame and its settings are the shell's · v0.69.0 (src/titlebar.rs, src/window_store.rs, src/main.rs, build.rs, capabilities/default.json)

`titlebar.rs` is FormVis's idea with one state more. Windows and Linux windows are built without the system frame and macOS keeps its own; on Linux `titlebar.json` in the config folder says whether the person wants the desktop's frame, read before the window exists, so no frame comes and goes. The page is told through `window.__FORMCAD_TITLEBAR` (`own`, `desktop`, or `unset` when no file was ever written, which lets the page hand over the older choice). `start-resize-dragging` is in the capability for the page's resize edges.

`window_store.rs` is FormPath's module. The engine takes a free port at every start and web storage belongs to an address with its port, so themes, panel sizes, preferences and the dock tour's flag started empty each time. An initialization script puts the saved entries back before any page script and sends changes to `window-store.json` in the config folder (at most 8 MB, 250 ms after the last change). It holds no key or token: those are in the engine's key store.

## A relaunch reaches a working window · v0.63.1 (src/main.rs)

Issue #44. The single-instance callback used to only open paths and show the main window, so a relaunch handed to an instance that had lost its main window (and was not starting, no splash) showed nothing. That instance now opens the exit gate, ends its engine and restarts itself. When the engine exits because another engine holds the data folder, the shell reads the engine's "FormCAD is already running on ..." line and shows it, with what to do, in place of the generic failed-to-start message.

## The window gets the window key · v0.35.0 (src/main.rs)

The engine now prints two lines before it listens: `formcad-session-token: ...` (which used to come as `formcad-window-key: ...`) and `formcad-window-key: ...`, the key every `/api` route needs. The shell reads both and its initialization script sets `window.__FORMCAD_TOKEN` and `window.__FORMCAD_WINDOW_KEY` for its own origin only. The shell never writes the engine's output to a log, so neither line is kept anywhere.

## Interface size is the window's page zoom · v0.33.0 (src/ui_scale.rs, src/main.rs, build.rs, capabilities/default.json)

`ui_scale.rs` is the family's module. The scale lives in `ui-scale.json` in the app's config folder and is set on the main window's web view from `on_page_load`, ahead of the existing traffic-light handler, so a reload paints at the saved size. `ui_scale_get` and `ui_scale_set` are app commands with allow permissions, and `core:webview:allow-set-webview-zoom` is listed. Page zoom keeps text sharp, and each monitor's system scaling still applies on top.

## The AppImage in the applications menu · v0.33.0 (src/desktop_entry.rs, src/main.rs, build.rs, capabilities/default.json)

`desktop_entry.rs` is the family's module, copied whole. `DESKTOP` names `ai.nodemode.formcad` (the bundle identifier), FormCAD, the catalogue summary and `Graphics;Engineering;`. `sync` runs first in `setup` on Linux, after the Wayland restart in `main()` has happened: from an AppImage (`APPIMAGE` set) it writes `~/.local/share/applications/ai.nodemode.formcad.desktop` with the icons, refreshes it when the file moved, and does nothing when the person turned it off (a `desktop-entry-off` file in the config folder) or outside an AppImage. `desktop_entry_status` and `desktop_entry_set(on)` are app commands with allow permissions; off Linux they answer `{outcome: none, appimage: false, enabled: false, path: ""}`.

## The AppImage on Wayland desktops · v0.33.0 (src/system_wayland.rs, src/main.rs)

`system_wayland.rs` is the family's module (FormVis 2.10.1) with `FORMCAD_BUNDLED_WAYLAND` and `formcad:` in its message. The AppImage carries libwayland-client, -cursor, -egl and -server from the build machine; the system's Mesa EGL driver loads libwayland-client too and on a newer system needs its own newer copy, so WebKitGTK stopped at start with EGL_BAD_PARAMETER. `use_system_wayland()` runs first in `main()` on Linux, before `reveal::mark_launch`, and starts the window once more with the system's copies in `LD_PRELOAD` when `APPDIR` is set and the bundle carries them. `FORMCAD_BUNDLED_WAYLAND=1` keeps the bundled copies. deb, rpm and Flatpak have no `APPDIR` and are untouched.

## The Windows installer ends the engine first · v0.33.0 (windows/hooks.nsh, tauri.conf.json)

The engine is not a Tauri sidecar here: it ships as the `engine` resource folder and runs as `formcad-engine.exe` from the install folder, so an update or uninstall while it ran left locked files and a stray installer error. `windows/hooks.nsh` (the family's, from formpdf) runs `taskkill /F /T /IM formcad-engine.exe` before install and before uninstall, discards the exit code (none running is fine), and waits 800 ms for the files to unlock; `bundle.windows.nsis.installerHooks` points at it. `/T` also ends the kernel and mesher workers the engine started; those live in the data folder, not the install folder.

## SH2 v0.21.0 the window stays on the engine and receives the session key from the shell (src/main.rs, capabilities/default.json)

Navigation. The capability must list `http://127.0.0.1:*`: the engine takes port 0 and the real port is known only at run time, and a capability file cannot be written then. So any loopback page loaded into the `main` window would have had `core:window:allow-create`, `core:webview:allow-create-webview-window` and `shell:allow-open`. `stays_home` in the navigation handler refuses every address whose origin is not `http://127.0.0.1:<the engine's port>`. Two schemes pass besides: `data:`, because the shell itself navigates to a `data:` page when the web view stops twice (`window_state::on_renderer_stopped`), and `about:`. The `formcad-shell:` choices of that page are handled before the check, as before. Windows the page opens itself (the render window, `render-<job>`) have labels the capability does not name, so they hold no permissions. The page has no frames and never navigates itself (searched: no iframe, no `location.href =`).

Key. The shell sets `FORMCAD_WINDOW_KEY_STDOUT=1`, reads `formcad-window-key: ...` from the engine's output in the loop that already waits for the port, and gives the value to the main window as an initialization script that sets `window.__FORMCAD_TOKEN` only when the page's origin is the engine's. The script runs on every load of that window, so a reload keeps working. The shell reads the engine's output and does nothing else with it, so the key is written nowhere. If the line never comes (an older engine), no script is set and the page falls back to whatever the engine serves.

Checked: `cargo check --locked` for the Windows target. Not checked: any of it in a window; see `TEST_PLAN.md`, milestone 2.

## SH1 v0.20.1 the engine cannot outlive the shell on Windows, a failed spawn speaks, and a release build runs only its own engine (src/win_job.rs, src/main.rs, src/packaged.rs, Cargo.toml, tauri.conf.json)

Job object. `backend/formcad_engine.py` `watch_parent` returns at once where there is no POSIX parent to poll, so on Windows a shell that crashed or was ended in Task Manager left `formcad-engine.exe` running, and the next start made a second one. `win_job.rs` creates one job object with `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`; the shell holds its only handle, so Windows ends every process in the job when the shell goes, however it goes. The pattern is formtools's `win_job.rs` (Apache-2.0, same family). One difference: formtools spawns with `std::process` and passes the child's own handle, while formCAD spawns through `tauri-plugin-shell`, whose `CommandChild` gives only a process id, so `hold` opens the process by id with `PROCESS_SET_QUOTA | PROCESS_TERMINATE` (the two rights `AssignProcessToJobObject` asks for), assigns it and closes that handle. `kill_backend` calls `win_job::end()` before the plain kill, so a quit also ends anything the engine started. The engine is assigned right after the spawn; a process it starts in the few milliseconds before that would be outside the job. Nothing the engine starts that early is known.

Dependency: `windows-sys` 0.61.2 (MIT OR Apache-2.0), Windows only, already in `Cargo.lock` under Tauri; the lock gained one line. Features `Win32_Foundation`, `Win32_Security`, `Win32_System_JobObjects`, `Win32_System_Threading`.

Spawn. `engine.spawn().expect(...)` with `panic = "abort"` ended the process with no window and no word. A spawn error now takes the path the port wait already had: close the splash, show "The FormCAD engine failed to start. Please relaunch the app.", exit 1.

Development engine. `packaged::dev_backend` walks up to six parent folders for `backend/formcad_engine.py` and falls back to the system Python. That is right for `./formCAD desktop dev` and wrong for an installed app, where any such script in a parent folder would have been run. It is compiled only into debug builds now; a release build has a stub that answers `None`, so a missing engine folder reaches "The FormCAD engine is missing. Reinstall the app."

Bundle text. `longDescription` said "in the NodeMode design system" and `copyright` said "nodemode-ai"; `LICENSE` names NodeAgentc, Inc. Both follow it.

Checked here: `cargo check --locked` for `x86_64-pc-windows-msvc`, debug and release profiles, on Linux with Rust 1.97.0. Not checked: the macOS targets (a build script of `objc2-exception-helper` needs an Objective-C compiler this machine lacks; the new `shell` job in `ci.yml` does it on a Mac), the Linux target (no WebKitGTK development files here), and every behaviour on a real Windows machine. Those steps are in `TEST_PLAN.md` in the planning sidecar.
