# FormCAD for Android

FormCAD on Android tablets, Samsung DeX, Chromebooks and other large-screen Android devices, and on phones. It is the same window and the same engine as the desktop app.

## How it works

| Part | What it is |
| --- | --- |
| Engine | `backend/` unchanged, run inside the app by Chaquopy (Python 3.13). `backend/formcad_android.py` starts it on `127.0.0.1` at a free port, in a thread of the app's own process, with its data in the app's private `files/FormCAD`. |
| Window | `frontend/dist`, served by the engine and shown in an Android WebView. |
| Keys | The engine hands its window key and session token to the app, which gives them only to pages from the engine's own address (a document-start script limited to that origin). |
| Shell | `app/src/main/java/ai/nodemode/formcad/`: `MainActivity` (the WebView, opening files, and the `save` and `share` bridge behind File, Save a Copy to the Device and Share), `Engine` (starts Python once per process), `Files`, and `Termux` (the family's shared Termux bridge, copied unchanged but for its package line). |
| Workers | None. The modeling kernel (OCCT), the mesher and the BIM worker are frozen Python programs that cannot run on Android, and the DWG tools are GPL programs that Form APKs do not carry; on Android each says it runs on the desktop only. |
| Packages | `backend/requirements_android.txt`: numpy, cryptography and cffi from Chaquopy's index, pypdfium2 from PyPI, pydantic-core and blake3 built by `setup/android_wheels.py`, the rest pure Python. |

## What works and what does not

- Works: 2D drafting and editing, dimensions, text, hatches, blocks, layers, layouts, DXF open and save, the native `.fcad` file, plotting, the command line, Preferences, the Assistant panel and every panel that needs only the engine.
- Sketches with their relations also work; what is made from them needs the kernel.
- Desktop only: the modeling kernel (parts, solids, push and pull, surfaces, STEP and IGES), the mesher (meshing and the simulation studies), the BIM worker, the DWG tools and EnergyPlus. Their install buttons and commands say so instead of downloading.
- Not available on Android: the agent dock's terminals, and features that need scipy, scikit-fem, pyclipper, manifold3d, uharfbuzz, fast-simplification or mujoco, which have no Android build for Python 3.13. Each says "Not available on Android" instead of failing.
- Rendering: the 3D view uses WebGL2. The window records whether the device offers WebGPU, WebGL2 or neither (`data-render` on the page); with neither, the 2D drawing canvas still works.

## Layouts

Before the first script runs, the app sets `window.__FORM_PLATFORM__ = {os: "android", form, keyboard}`, where form is `desktop` (at least 1024 dp wide with a mouse or touchpad), `tablet` (at least 600 dp) or `phone`, and fires `form-platform` when that changes. Desktop is the desktop layout; tablet gets touch-sized controls and a bar of touch buttons at the bottom; phone also turns the side dock into a sheet that the Panels button slides up, and narrows Preferences. The browser edition sets the same value by itself (`frontend/src/touch/form.ts`) from the width of the window and the kind of pointer.

One finger moves the drawing or turns the model, two fingers zoom and move, three fingers turn the model while a tool is on. A tap selects or gives a point, a drag while a command asks for a point aims above the fingertip, a held finger opens the menu or adds to the selection, a tap with two fingers undoes and with three fingers does it again. A pen works like a mouse, and fingers then only move the view in 3D.

## Agents through Termux

Claude Code, Codex, OpenCode and Grok Build run inside [Termux](https://termux.dev). The app needs Termux's Run commands in Termux permission and `allow-external-apps=true` in `~/.termux/termux.properties`; it lists only the agents Termux reports. Cursor and Antigravity never appear.

## Build

```bash
setup/build_android 0.67.0
```

It needs Java 17, the Android SDK (`ANDROID_SDK_ROOT`), Node 22, Python 3.13 as `python3.13` and Rust with the `aarch64-linux-android` target; it installs NDK 28.2 unless `NDK_HOME` names one. It fetches no programs from formai-binaries. The result is `release-dist/formCAD-<version>-android-arm64.apk`, signed with the family's release key when `FORMAI_ANDROID_KEYSTORE`, `FORMAI_ANDROID_KEYSTORE_PASSWORD`, `FORMAI_ANDROID_KEY_ALIAS` and `FORMAI_ANDROID_KEY_PASSWORD` are set, and with Android's debug key otherwise.

### A test build with solids

`FORMCAD_ANDROID_3D=1 setup/build_android 0.67.0` also packs a WebAssembly build of OCCT, about 56 MB with Pyodide, numpy and scipy, as the folder `kernel-web` beside the window. The window runs it in a worker of the page (`frontend/src/web/kernel-worker.ts`) and the engine asks it over one socket (`backend/app/web/kernel_page.py`). It loads at the first sketch or solid of a part, never before; if it cannot start, the app says so and goes on in 2D. Without the folder all of this stays off.

This build is for tests only and off by default: the OCP.wasm project patches OCCT, and FormCAD ships LGPL libraries only unpatched. `docs/RELEASE.md` says what has to be settled first. It has been tested with a desktop browser that plays the phone, not on a device.

## Requirements

Android 14 (API 34) or newer, 64-bit Arm (`arm64-v8a`), and an Android System WebView that runs start-of-document scripts.
