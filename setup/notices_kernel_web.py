"""Notices for the 3D kernel that runs inside a page: the browser edition and the Android app. Used by setup/build_web.py and
setup/notices_android.py; the texts the wheels do not carry are kept in setup/licence_texts/kernel-web/."""
import os
import re
import sys
import zipfile
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import notices  # noqa: E402

KEPT = Path(__file__).resolve().parent / "licence_texts" / "kernel-web"
NAME = "THIRD-PARTY-NOTICES-KERNEL.txt"
LICENCE_FILE = re.compile(r"(^|/)(licen[cs]e|copying|notice|copyright)[^/]*$", re.IGNORECASE)
REPLACE = ("To use your own build, make the wheel with the OCP.wasm project from changed sources, put it in the place of the one in "
           "the folder wheels/ and name it in the manifest beside it (setup/build_web.py and setup/build_kernel_web.py do both). "
           "In the Android app the file lies inside the signed package, so there you build the app again with setup/build_android "
           "and sign it yourself. FormCAD's own source is at https://github.com/nodemode-dev/formCAD.")
INTRO = """Third-party notices of FormCAD's 3D kernel for a page

The kernel in this folder runs inside a page, in the browser edition of FormCAD and
in its Android app. FormCAD is Apache-2.0. The parts below are the work of others.
"""


def kept(folder):
    return [(p.name, p.read_text(encoding="utf-8")) for p in sorted((KEPT / folder).iterdir())]


def in_wheel(folder, name):
    for path in sorted(Path(folder).rglob("%s-*.whl" % name)):
        with zipfile.ZipFile(path) as wheel:
            files = [(n, wheel.read(n).decode("utf-8", "replace")) for n in sorted(wheel.namelist()) if LICENCE_FILE.search(n) and not n.endswith((".py", ".so"))]
        if files:
            return path.name.split("-")[1], files
    raise SystemExit("no wheel of %s with licence texts in %s" % (name, folder))


def sections(folder):
    numpy, numpy_files = in_wheel(folder, "numpy")
    scipy, scipy_files = in_wheel(folder, "scipy")
    make = notices.Section
    return [
        make("binary", "opencascade-wasm", "7.9.3", "LGPL-2.1-only WITH OCCT-exception-1.0", "https://github.com/Open-Cascade-SAS/OCCT/tree/V7_9_3",
             kept("opencascade"), "Compiled into the file of cadquery-ocp-novtk-wasm; its builder changed a few lines, see CHANGES.txt. " + REPLACE),
        make("binary", "cadquery-ocp-novtk-wasm", "7.9.3.0", "Apache-2.0 (OCP), MIT (OCP.wasm, RapidJSON, fmt), BSD-3-Clause (pybind11), FTL (FreeType)",
             "https://github.com/yeicor/OCP.wasm", kept("ocp-wasm"), "The bindings of OpenCascade as one WebAssembly file. Portions of this software are copyright The FreeType Project (www.freetype.org)."),
        make("binary", "pyodide", "0.29.5", "MPL-2.0; Emscripten MIT OR NCSA; musl MIT; CPython 3.13 PSF-2.0", "https://github.com/pyodide/pyodide/tree/0.29.5",
             kept("pyodide"), "Used unedited."),
        make("binary", "numpy-wasm", numpy, "BSD-3-Clause", "https://github.com/numpy/numpy", numpy_files),
        make("binary", "scipy-wasm", scipy, "BSD-3-Clause, with OpenBLAS (BSD-3-Clause)", "https://github.com/scipy/scipy", scipy_files + kept("openblas")),
    ]


def write(folder, out):
    text = notices.render(sections(folder))
    if not text.startswith(notices.INTRO.rstrip("\n")):
        raise SystemExit("setup/notices.py changed the start of its text; setup/notices_kernel_web.py has to follow")
    Path(out).write_text(INTRO + text[len(notices.INTRO.rstrip("\n")):], encoding="utf-8", newline="\n")
