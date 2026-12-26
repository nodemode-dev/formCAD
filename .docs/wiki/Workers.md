# Workers

FormCAD keeps every library that is LGPL or GPL, or that carries its own OpenCascade, out of the engine's process. Each runs as its own program, started by the engine as a child process and spoken to in JSON lines over standard input and output: `{"id", "method", "params"}` goes in, `{"id", "result"}` or `{"id", "error": {"message"}}` comes back, one object per line. The desktop app downloads each worker from the formai-binaries releases only when the user asks, and checks every file against a licence record that ships with the engine. This page covers the kernel, the mesher, the BIM worker and the DWG tools.

## Layout

| Path | What lives there |
| --- | --- |
| `kernel/formcad_kernel.py` | the kernel worker's protocol loop; `kernel/kernel_*.py` hold the methods (features, curves, surfaces, sheet metal, 3DM, STEP with PMI, meshes and more) |
| `kernel/README.md` | the full method table |
| `kernel/requirements_kernel.txt`, `kernel/requirements_kernel.lock` | OCP 8.0.1 (OpenCascade without VTK), build123d, rhino3dm |
| `mesher/formcad_mesher.py`, `mesher/README.md` | the Netgen tetrahedral mesher (`hello`, `faces`, `mesh`) |
| `mesher/requirements_mesher.txt` | netgen-mesher and its pinned netgen-occt 7.8.1 |
| `bim/formcad_bim.py`, `bim/bim_*.py`, `bim/README.md` | the IfcOpenShell worker: open, edit and save IFC, geometry, IDS checks, BCF |
| `bim/requirements_bim.txt` | ifcopenshell, ifctester, bcf-client, ifcdiff, ifcclash |
| `dwg/README.md`, `dwg/NOTICE.md`, `dwg/GPL-OFFER.txt` | the LibreDWG 0.14 `dwg2dxf` and `dxf2dwg` archive |
| `backend/app/services/kernel.py`, `backend/app/services/mesher.py`, `backend/app/services/bim.py`, `backend/app/services/dwgtools.py` | the engine side: find, start, talk to, restart and install each worker |
| `backend/app/services/fetch.py` | the one download routine, with resume and per-program size caps |
| `backend/app/data/kernel-licence.json`, `backend/app/data/mesher-licence.json`, `backend/app/data/bim-licence.json`, `backend/app/data/dwg-licence.json` | the record every downloaded file is checked against |
| `setup/install_kernel`, `setup/install_mesher`, `setup/install_bim` | development venvs (a venv folder inside each worker's folder, not committed) |
| `setup/freeze_kernel`, `setup/freeze_mesher`, `setup/freeze_bim`, `setup/build_dwg` | the frozen programs and the DWG build, for formai-binaries |
| `kernel/HASHOUT_LOG.md`, `mesher/HASHOUT_LOG.md`, `bim/HASHOUT_LOG.md`, `dwg/HASHOUT_LOG.md` | each worker's decision log |

## How it works

The engine finds the kernel in this order (`resolve` in `backend/app/services/kernel.py`): `FORMCAD_KERNEL` (a frozen program, a `.py` script run with its folder's venv, or `inprocess:` for the browser build), then the newest installed release under the data folder's `kernel/` folder (or `FORMCAD_KERNEL_RELEASE`), then `kernel/formcad_kernel.py` with the kernel's development venv in a checkout. The mesher and the BIM worker follow the same pattern with `FORMCAD_MESHER` and `FORMCAD_BIM`.

The kernel works in millimetres; the engine converts document units at its boundary. Shapes live in the worker under ids (`s1`, `s2`, ...); the engine keeps their BREP text in the .fcad container and reloads them after a worker restart. OpenCascade's console output goes to standard error so standard output carries only protocol lines.

The mesher is a separate program from the kernel because netgen-mesher pulls netgen-occt 7.8.1 and the kernel carries OpenCascade 8.0.1: two OpenCascade builds must not share a process. The BIM worker carries IfcOpenShell with CGAL-based plugins and bcf-client, so its archive is GPL-3.0-or-later as a whole. The DWG tools are GPL too; they have never been released, and the app hides them because it reads and writes DWG itself. Where they are built from source, the engine runs them as separate processes through a temporary folder (`backend/app/interchange/dwg.py`), and a converter the user installed and turned on takes precedence.

Freezing a worker (`./formCAD freeze-kernel`, `freeze-mesher`, `freeze-bim`) writes a PyInstaller onedir under the worker's dist folder and checks that the frozen program answers `hello`. That output is never bundled into the app: formcompiler's `binaries` workflow builds it on four runners and drafts a release in formai-binaries (see [[Releasing]]).

**In the browser build** there are no child processes. `backend/app/web/kernel_inproc.py` runs the kernel's own code in the page beside a WebAssembly OpenCascade, and `backend/app/web/bim_inproc.py` runs `bim/*.py` beside IfcOpenShell's own browser wheels: the parser, three schemas, three mappings and the OpenCascade geometry kernel, without the CGAL kernels and without `bcf-client`. `setup/build_web.py` takes those wheels from the BIM worker's release when one is on record, else from the project's own page, and checks their SHA-256 (`IFC_WHEELS`, `IFC_BASE`). The IFC reader must mesh one box before the page's other wheels are installed, or it gives empty shapes; `bim_inproc.warm` does that. IDS checks, BCF files and model comparison need the desktop worker.

**An older worker with a newer engine.** Worker releases do not move with the app, so parameters added to a method are optional on both sides. With a BIM worker older than v0.79.0, services export under a plainer class, and clash checks and Make editable fail on links that are not origin on origin. Vertical curves, pavement and the map place reach IFC files only with a worker that has them.

**What a worker can do.** `hello` of the kernel answers `does`, the list of abilities a newer engine may rely on. When the record that ships with the app names a newer release than the installed one, the app offers it; the old one stays until the new one has started. `--selfcheck` of the BIM worker makes, meshes and clashes geometry, so a missing plugin shows at once. The libraries inside the BIM archives are listed in `release/formCAD-binaries/templates/libraries-bim.json` and `web-bim.json`.

## The contract

1. The engine never imports OCP, build123d, netgen, ifcopenshell or LibreDWG. A new capability that needs them is a new worker method, documented in that worker's README table.
2. A method answers in one line and never writes anything else to standard output.
3. Units at the protocol boundary are millimetres; IFC files keep their own units.
4. Every downloaded file is checked against its licence record in `backend/app/data/`. A new worker release updates that record in the same change (`docs/RELEASE.md`, Kernel, mesher and BIM worker).
5. A new worker dependency goes into the worker's requirements file and lock, and gets a row in the worker's `NOTICE.md`, never into `backend/requirements.txt`.
6. Worker programs are desktop only. On Android none is probed or installed, and each says so.
7. `bim/bim_types.py` and the rest of `bim/*.py` also run in the browser, so they may import only what the browser build carries, or must say what is missing.

## Gotchas

- Without the kernel you still have 2D, meshes and the graph's non-solid nodes. `formcad_status` over MCP says which workers are installed.
- The worker tests (`./formCAD test workers`) are skipped with a line saying so when a worker is not installed; CI sets `FORMCAD_TEST_WORKERS=required` so they cannot be skipped there.
- `setup/build_dwg` on Windows runs only inside an MSYS2 MINGW64 shell.
- Downloads resume after a dropped connection from a partial file beside the target (v0.66.0).

## Related

[[Architecture]] · [[Engine]] · [[Licensing-and-Data-Provenance]] · [[Releasing]]
