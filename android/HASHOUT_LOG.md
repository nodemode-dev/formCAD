# android HASHOUT_LOG

Living log for the Android shell, newest first. The Kotlin carries no comments; the reasons live here, anchored by file and symbol.

## Org navi map

```
settings.gradle.kts, build.gradle.kts   one app module; AGP 8.13.2, Kotlin 2.2.21, Chaquopy 17.2.0, Gradle 8.14.3
app/build.gradle.kts                    version from src-tauri/tauri.conf.json or -PformcadVersion, arm64-v8a, signing, chaquopy, staged/jniLibs
app/src/main/AndroidManifest.xml        one activity, CAD file VIEW and SEND filters, FileProvider, loopback-only cleartext, extractNativeLibs
app/src/main/java/ai/nodemode/formcad/  FormcadApp, Engine, MainActivity, Files, Termux (shared)
staged/                                 written by setup/build_android, never committed: python, wheels, venv, site, jniLibs
```

## 1. FormPDF's shell, renamed · v0.67.0 (the whole folder)

Copied from FormPDF's Android shell per sprint contract C5, changing only names, the engine entry and file types. The engine hands back three lines (address, window key, session token) because FormCAD's page also needs `__FORMCAD_TOKEN`: in key-on-stdout mode the engine withholds the token's meta tag. Incoming files are copied to `files/FormCAD/Inbox` keeping their extension and opened through `window.__formcadOpen`, which `onOpenPaths` sets when `FormcadAndroid` is present. PDF printing is not carried over.

## 2. No workers on Android · v0.67.0 (app/build.gradle.kts, backend/app/services/kernel.py, mesher.py, bim.py, dwgtools.py)

Android stops an app targeting API 29 or newer from executing files in its writable storage, so the desktop's download-on-first-use cannot run a worker there. A first version fetched the kernel and mesher into `jniLibs` at build time; the orchestrator then decided formai-binaries will not ship Android builds of the kernel, mesher or BIM worker (frozen Python programs that cannot run on Android) and that GPL DWG tools are not bundled in Form APKs, so that fetch step and `setup/android_binaries.py` were removed and none of the four is probed or installed on Android: each says it runs on the desktop only. `extractNativeLibs`, legacy packaging and the `staged/jniLibs` source folder stay, empty, for any program the shell carries later; `Engine` still passes `nativeLibraryDir` to `formcad_android.start` for the same reason.

## 3. Packages with no Android build · v0.67.0 (backend/formcad_android.py _Stand, NotOnAndroid)

Chaquopy publishes numpy 1.26.2 for Python 3.13 and no scipy for it; pyclipper, manifold3d, uharfbuzz, fast-simplification and mujoco have no Android wheels. Thirty-odd engine modules import them at the top, so a meta-path finder at the end of `sys.meta_path` stands in for those packages only when they are absent: imports succeed, and the first call raises `NotOnAndroid`, which the app answers with 501 and "Not available on Android". `available(name)` tells real packages from stand-ins.

## 5. Engine provider · v0.67.0 (EngineProvider.kt, Engine.whenReady, AndroidManifest)

Contract C9: `EngineProvider.kt` and its manifest lines are the family's shared reference, copied unchanged but for the package line. `Engine.whenReady` publishes the address, window key and `/mcp` once the engine serves and calls `clear()` when it fails to start; the engine runs in the app's own process, so it cannot outlive or die apart from the provider. Following the shared CHANGES.md, the manifest declares no custom permission (two apps declaring the same one made the second install fail); the provider itself answers only callers signed with the same key.

## 4. Termux · v0.67.0 (Termux.kt, MainActivity.Bridge)

`Termux.kt` is the family's one shared file, copied unchanged but for its package line; the bridge only forwards `termuxAllow`, `termuxCheck` and `termuxRun` to it.
