# FormCAD for Android

FormCAD on Android tablets, Samsung DeX, Chromebooks and other large-screen Android devices, and on phones. It is the same window and the same engine as the desktop app.

## How it works

| Part | What it is |
| --- | --- |
| Engine | `backend/` unchanged, run inside the app by Chaquopy (Python 3.13). `backend/formcad_android.py` starts it on `127.0.0.1` at a free port, in a thread of the app's own process, with its data in the app's private `files/FormCAD`. |
| Window | `frontend/dist`, served by the engine and shown in an Android WebView. |
| Keys | The engine hands its window key and session token to the app, which gives them only to pages from the engine's own address (a document-start script limited to that origin). |
| Shell | `app/src/main/java/ai/nodemode/formcad/`: `MainActivity` (the WebView, opening files, and the `save` and `share` bridge behind File, Save a Copy to the Device and Share), `Engine` (starts Python once per process), `Files`, and `Termux` (the family's shared Termux bridge, copied unchanged but for its package line). |
| Workers | The modeling kernel (OCCT) and the mesher come from formai-binaries with the triple `aarch64-linux-android`, fetched when the APK is built and packed as `jniLibs/arm64-v8a/libformcad_kernel.so` and `libformcad_mesher.so`. Android does not let an app run programs it downloads, so they are never fetched on the device. |
| Packages | `backend/requirements_android.txt`: numpy, cryptography and cffi from Chaquopy's index, pypdfium2 from PyPI, pydantic-core and blake3 built by `setup/android_wheels.py`, the rest pure Python. |

## What works and what does not

- 2D drafting, editing, DXF, the drawing database, the command line, Preferences and every panel that needs only the engine.
- 3D modeling and meshing when the APK carries the Android kernel and mesher (from the first formai-binaries release that has them).
- Not available on Android: the BIM worker, the DWG tools, EnergyPlus and the agent dock's terminals (desktop programs), and features that need scipy, scikit-fem, pyclipper, manifold3d, uharfbuzz, fast-simplification or mujoco, which have no Android build for Python 3.13. Each says "Not available on Android" instead of failing.
- Rendering: the 3D view uses WebGL2. The window records whether the device offers WebGPU, WebGL2 or neither (`data-render` on the page); with neither, the 2D drawing canvas still works.

## Layouts

Before the first script runs, the app sets `window.__FORM_PLATFORM__ = {os: "android", form, keyboard}`, where form is `desktop` (at least 1024 dp wide with a mouse or touchpad), `tablet` (at least 600 dp) or `phone`, and fires `form-platform` when that changes. Desktop is the desktop layout; tablet gets touch-sized controls; phone also hides the side dock and narrows Preferences.

## Agents through Termux

Claude Code, Codex, OpenCode and Grok Build run inside [Termux](https://termux.dev). The app needs Termux's Run commands in Termux permission and `allow-external-apps=true` in `~/.termux/termux.properties`; it lists only the agents Termux reports. Cursor and Antigravity never appear.

## Build

```bash
setup/build_android 0.67.0
```

It needs Java 17, the Android SDK (`ANDROID_SDK_ROOT`), Node 22, Python 3.13 as `python3.13` and Rust with the `aarch64-linux-android` target; it installs NDK 28.2 unless `NDK_HOME` names one. It stops when formai-binaries has no `aarch64-linux-android` kernel or mesher yet, unless `FORMAI_ANDROID_ALLOW_MISSING_BINARIES=1`. The result is `release-dist/formCAD-<version>-android-arm64.apk`, signed with the family's release key when `FORMAI_ANDROID_KEYSTORE`, `FORMAI_ANDROID_KEYSTORE_PASSWORD`, `FORMAI_ANDROID_KEY_ALIAS` and `FORMAI_ANDROID_KEY_PASSWORD` are set, and with Android's debug key otherwise.

## Requirements

Android 14 (API 34) or newer, 64-bit Arm (`arm64-v8a`), and an Android System WebView that runs start-of-document scripts.
