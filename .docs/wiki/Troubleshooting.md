# Troubleshooting

Real failure modes, taken from the CHANGELOG, the HASHOUT logs and the scripts' own messages, each with its fix.

## Installing and booting from source

| Symptom | Cause | Fix |
| --- | --- | --- |
| `backend venv missing, run ./formCAD install` from `./formCAD test`, `mcp` or `agents` | the engine venv was never created | run `./formCAD_oc_install` (`formCAD_oc_install.bat` on Windows) |
| the frontend install or Vite refuses the Node version | the pinned Vite needs Node 22.12 or newer on the 22 line | install Node 22.12 or newer (`.nvmrc` says 22); `./formCAD doctor` checks it |
| the dev server stops at once | port 5290 is taken and the port is strict | free the port; `./formCAD doctor` lists busy ports. The engine's port moves with `FORMCAD_PORT` (the dev server then needs `FORMCAD_BACKEND_PORT` set to the same value) |
| the window in the browser gets refused by the engine | the dev server reads `session.token` from the engine's data folder; with `FORMCAD_DATA_DIR` set in only one shell they read different folders | set `FORMCAD_DATA_DIR` the same for both, or use `./formCAD`, which boots both |
| a browser tab says that FormCAD is open in another one | one tab of a browser holds the window key at a time | close the other tab; the new one takes over by itself, usually within ten seconds. Another browser does not take over: restart the engine for that |
| 3D commands, STEP, IGES or 3DM do nothing useful | the kernel worker is not installed | `./formCAD install-kernel` from source, or Install kernel in the status bar of the app; `formcad_status` over MCP says which workers are present |
| simulation studies cannot mesh | the mesher is not installed | `./formCAD install-mesher`, or Install mesher in the Studies panel |
| `the frozen kernel did not answer hello` from `./formCAD freeze-kernel` | the PyInstaller output is missing OCP or build123d pieces | recreate the kernel's development venv (`./formCAD install-kernel`), rerun and read the PyInstaller output above the message |

## The desktop app

| Symptom | Cause | Fix |
| --- | --- | --- |
| FormCAD does not open again after it was closed (#44, seen on Windows 11) | a lock left by the engine made the next start think FormCAD was still running | fixed in v0.63.1: the engine checks that the holder answers and clears its lock when the window goes away. Update to v0.63.1 or later |
| "FormCAD is already running on ..." | another FormCAD really uses the same data folder | close the other copy, or start this one with a different `FORMCAD_DATA_DIR` |
| "The FormCAD engine failed to start. Please relaunch the app." | the frozen engine could not be spawned or never printed its port | relaunch; if it repeats, reinstall so the `engine` resource folder is complete |
| the AppImage stops at start with `EGL_BAD_PARAMETER` on a Wayland desktop | the bundled Wayland libraries are older than the system's EGL driver needs | fixed in v0.33.0 (`src-tauri/src/system_wayland.rs` uses the system's libraries) |
| a Windows update or uninstall fails on locked files | the engine was still running from the install folder | fixed in v0.33.0: `src-tauri/windows/hooks.nsh` ends `formcad-engine.exe` before install and uninstall |
| "Check for Updates...: Unknown command: CHECKUPDATES" (#75) | versions up to 0.75 had the menu item and nothing behind it; 0.76 to 1.4.0 had no update check at all | install 1.5.0 or newer once, from the release page or in FormPortal. From then on Help, Check for Updates works |
| FormPortal says that FormCAD's `form-app.json` is not valid, "missing field `format`" (#75) | the file inside FormCAD up to 1.4.0 lacked the field that names its format, so FormPortal could not connect FormCAD to agent programs | update FormCAD to 1.5.0 or newer in FormPortal; the message does not keep an update from being installed |
| a worker download breaks off | a dropped connection | since v0.66.0 downloads resume from the partial file; press Install again |

## Files and features

| Symptom | Cause | Fix |
| --- | --- | --- |
| solids larger than 256 KB lost after reopening a DWG 2013 or 2018 file written by FormCAD | a writer bug | fixed in v0.66.0 |
| solids stored as text in DWG 2004 and later dropped on opening | a reader bug | fixed in v0.65.0 |
| printing to a physical printer, from Windows or macOS, or to an ipps:// server misbehaves | untested paths (v0.68.0 known issue); only CUPS and IPP on Linux with a PDF printer were tested | plot to PDF and print that file; report the printer and system in an issue |
| a file is refused with a line that names its kind | FormCAD has no reader for it | follow the line: it says which format to save it as in the program that made it |
| an assembly or part of another program opens empty or says it holds only a sketch | the file stores no solid data | save it again with its solids, or as STEP |
| "This copy of FormCAD was built without the LAZ reader" | `lazrs` is not installed in the engine's environment | run `./formCAD install` in a checkout, or save the cloud as LAS or E57 |
| clash checks fail on a linked model that was moved, or IFC services come out under a plain class | the BIM worker is older than the engine | install the newer BIM worker when the app offers it; until then link models origin on origin |
| "No BIM worker build is published yet" | this version of FormCAD is older than 0.85.0, or the computer is not one the worker is built for (macOS, Windows and Linux on 64-bit Intel or AMD, macOS on Apple silicon) | update FormCAD; manual chapter 25.1, "The BIM worker in this version", says what works without it; in a checkout run `./formCAD install-bim` |
| site sheets are gone after Make sheet set | before v0.81.0 making the building's set again removed them | update; make the lost sheets again from Site, Sheets |
| a team server cannot be joined: the fingerprint does not match | the address leads to another server, or the host made a new certificate | ask the host for the fingerprint shown in the Team panel now |
| panels stand in one long column | an arrangement from before v0.72.0 is kept | Window, Reset Panel Layout |
| a Preferences section does not scroll into view, or the list's collapse button does nothing (#49) | a grid sizing bug | fixed in v0.67.0 |
| a feature says "Not available on Android" | its Python package has no Android build (scipy, pyclipper, manifold3d and others); the engine answers 501 | use the desktop app for that feature (see [[Android]]) |

## Agents and CI

| Symptom | Cause | Fix |
| --- | --- | --- |
| an agent is refused on an `/api` route | every `/api` route needs the window key, which only the window holds | connect the agent through MCP (`./formCAD mcp` or `POST /mcp`); see [[Agents-and-MCP]] |
| an agent cannot read or write a file | the path is outside the granted folders | grant the folder in Preferences, Agents; `formcad_status` lists the granted ones |
| an agent that was always allowed is asked about again | since v0.82.0 writing files is a permission of its own; or the agent has no key, or the list was changed outside FormCAD | answer the question, or connect the agent with the line in Preferences, Agents, which brings a key |
| `./formCAD agents check` reports a dock file that does not match `MANIFEST.json` | `frontend/src/dock/` was edited | restore the shared module; app changes go in `frontend/src/agent-dock.ts` |
| formcompiler's spec build warns that `agents/manifest.json` does not follow the schema (app is `formcad`, registry name `formCAD`) | the manifest's `app` field differs from the registry name (seen at v0.68.0) | a code change to the manifest writer in `setup/agents.py`; FormCAD's counts are left out of the family index until then |
| CI's `scripts` job fails on markdown | an em dash or an emoji in a tracked file | replace it with an interpunct, a comma, a colon or parentheses |
| CI's `engine-freeze` licence scan fails | a GPL or AGPL file reached the frozen engine | remove the dependency or move it into a worker; see [[Licensing-and-Data-Provenance]] |

## Related

[[Getting-Started]] · [[Workers]] · [[Desktop-Shell]] · [[Development-Workflow]]
