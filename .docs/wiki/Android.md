# Android

FormCAD for Android (since v0.67.0) is the same window and the same engine as the desktop app, packaged as one APK for Android 14 or later on 64-bit Arm. Chaquopy runs the unchanged engine inside the app's own process on 127.0.0.1, and an Android WebView shows the interface the engine serves. It is a 2D drafting app: the worker programs do not run on Android. formcompiler builds it as an experimental extra, so a failed APK does not fail a desktop release.

## Layout

| Path | What lives there |
| --- | --- |
| `android/settings.gradle.kts`, `android/build.gradle.kts` | one app module; AGP, Kotlin and the Chaquopy plugin |
| `android/app/build.gradle.kts` | version from `src-tauri/tauri.conf.json` (or `-PformcadVersion`), `minSdk` 34, `targetSdk` 35, `arm64-v8a` only, signing, Chaquopy with Python 3.13 |
| `android/app/src/main/AndroidManifest.xml` | one activity, VIEW and SEND filters for CAD files (a second filter offers the other programs' files; those that need the kernel do not open on Android), a FileProvider, loopback-only cleartext |
| `android/app/src/main/java/ai/nodemode/formcad/MainActivity.kt` | the WebView, opening files, and the bridge behind File, Save a Copy to the Device and Share |
| `android/app/src/main/java/ai/nodemode/formcad/Engine.kt` | starts Python once per process and waits for the engine |
| `android/app/src/main/java/ai/nodemode/formcad/EngineProvider.kt` | the family's shared engine provider, answering only apps signed with the same key |
| `android/app/src/main/java/ai/nodemode/formcad/Files.kt` | the app's private files and the inbox for opened files |
| `android/app/src/main/java/ai/nodemode/formcad/Termux.kt` | the family's shared Termux bridge |
| `backend/formcad_android.py` | starts the engine, returns address, window key and session token; stands in for packages with no Android build |
| `backend/requirements_android.txt` | the package set the APK carries |
| `setup/build_android`, `setup/android_wheels.py`, `setup/notices_android.py` | the build, the wheels no index publishes, and the APK's notices |
| `frontend/src/io/android.ts`, `frontend/src/ui/platform.ts` | Save a Copy and Share in the menu; desktop, tablet and phone layouts |
| `android/README.md`, `android/HASHOUT_LOG.md` | the shell's notes and decision log |

## How the APK is built

```sh
setup/build_android 0.68.0
```

The version defaults to the one in `src-tauri/tauri.conf.json`. The script needs Java 17, the Android SDK (`ANDROID_SDK_ROOT` or `ANDROID_HOME`), Node 22, Python 3.13 as `python3.13` (Chaquopy builds with the app's Python version) and Rust with the `aarch64-linux-android` target. It installs NDK 28.2 unless `NDK_HOME` names one. Five steps: build the interface, build the Android wheels that no index publishes (pydantic-core and blake3, with maturin), stage the engine and the built interface for Chaquopy, write the notices for what the APK carries, then `./gradlew assembleRelease`. The result is formCAD-<version>-android-arm64.apk in a release-dist folder at the repository root (build output, not in the repository).

The APK is signed with the family's release key when `FORMAI_ANDROID_KEYSTORE`, `FORMAI_ANDROID_KEYSTORE_PASSWORD`, `FORMAI_ANDROID_KEY_ALIAS` and `FORMAI_ANDROID_KEY_PASSWORD` are set, and with Android's debug key otherwise. In a release, formcompiler runs the same script from its `android` extra in formcompiler's own registry file for FormCAD: `ubuntu-24.04`, `experimental` true, Node 22, Python 3.13, Java 17, Rust with `aarch64-linux-android`, and the APK from release-dist as its artifact. It signs with the four `FORMAI_ANDROID_*` secrets, so every Form APK installs over the one before.

## What works and what does not

| Works | Desktop only | Not available on Android |
| --- | --- | --- |
| 2D drafting and editing, dimensions, text, hatches, blocks, layers, layouts, DXF open and save, .fcad files, plotting, the command line, Preferences, the Assistant panel | the modeling kernel (parts, solids, surfaces, STEP, IGES), the mesher and simulation studies, the BIM worker, the DWG tools, EnergyPlus; their buttons and commands say so | the agent dock's terminals; features that need scipy, scikit-fem, pyclipper, manifold3d, uharfbuzz, fast-simplification or mujoco, which have no Android build for Python 3.13 |

`FORMCAD_ANDROID_3D=1 setup/build_android` makes a build for tests that also carries a WebAssembly kernel run by the window (`backend/app/web/kernel_page.py`, `setup/build_kernel_web.py`). It is off by default and must not be published yet; `docs/RELEASE.md` says why.

Wide windows with a mouse or touchpad (at least 1024 dp) get the desktop layout, tablets (at least 600 dp) touch-sized controls, phones one column. The 3D view needs WebGL2; with neither WebGPU nor WebGL2 the 2D canvas still works.

## Saving and sharing

Every save to the device goes through Android's `ACTION_CREATE_DOCUMENT`: File, Save a Copy to the Device calls the bridge's `save`, which opens the system's create-document picker with the file's name and type, and the app writes the bytes to the place the person picks. Share sends the file through `ACTION_SEND` with a FileProvider address. Files opened from Files, mail or other apps are copied into the app's inbox and opened in the window.

## Agents through Termux

Claude Code, Codex, OpenCode and Grok Build can be started through Termux. Termux must grant FormCAD its Run commands in Termux permission and have `allow-external-apps=true` in `~/.termux/termux.properties`; the app lists only the agents Termux reports. Cursor and Antigravity never appear on Android.

## Gotchas

- `./formCAD test` has no Android layer and CI does not build the APK: the Android build is checked only when formcompiler's experimental extra builds it, and that extra may fail without failing the release.
- An app targeting API 29 or newer cannot execute files from its writable storage, which is why the workers cannot be downloaded on Android (android log, entry 2).
- Python on the build machine must be exactly 3.13; another version stops the script before it starts.

## Related

[[Architecture]] · [[Engine]] · [[Getting-Started]] · [[Releasing]]
