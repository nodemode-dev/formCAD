import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SETUP = Path(__file__).resolve().parents[1]
CHECK = SETUP / "check_frozen.py"
LEFT_OUT = ["readline", "_gdbm", "_dbm", "dbm.gnu", "dbm.ndbm"]
WORKERS = {"kernel": "formcad-kernel", "mesher": "formcad-mesher", "bim": "formcad-bim", "backend": "formcad-engine"}
ELF = b"\x7fELF" + b"\0" * 60

PYTHON = """#!/usr/bin/env bash
case "$*" in
  *"import PyInstaller"*) exit 0 ;;
  *netgen-occt*) echo "$STAND_IN_OCCT" ;;
  *locked_packages.py*) set -o pipefail; "$REAL_PYTHON" "$@" | "$REAL_PYTHON" -c 'import os, sys; sys.stdout.buffer.write(sys.stdin.buffer.read().replace(b"\\n", os.environ["LINE_END"].encode()))' ;;
  *) exec "$REAL_PYTHON" "$@" ;;
esac
"""
PYINSTALLER = """#!/usr/bin/env python3
import os, sys
from pathlib import Path
args = sys.argv[1:]
if not os.path.isabs(args[-1]):
    sys.exit("no script to freeze")
name, dist = args[args.index("--name") + 1], args[args.index("--distpath") + 1]
left_out = [args[i + 1] for i, a in enumerate(args) if a == "--exclude-module"]
root = Path(dist) / name
modules = root / "_internal" / "python3.12" / "lib-dynload"
modules.mkdir(parents=True)
(root / "copied.txt").write_bytes("|".join(args[i + 1] for i, a in enumerate(args) if a == "--copy-metadata").encode())
elf = b"\\x7fELF" + bytes(60)
(root / "_internal" / "libgcc_s.so.1").write_bytes(elf)
if "readline" not in left_out:
    (root / "_internal" / "libreadline.so.8").write_bytes(elf)
    (modules / "readline.cpython-312-x86_64-linux-gnu.so").write_bytes(elf)
if "_gdbm" not in left_out:
    (root / "_internal" / "libgdbm.so.6").write_bytes(elf)
    (modules / "_gdbm.cpython-312-x86_64-linux-gnu.so").write_bytes(elf)
if os.environ.get("STRAY"):
    (root / "_internal" / os.environ["STRAY"]).write_bytes(elf)
program = root / name
program.write_text('#!/usr/bin/env bash\\n[ "$1" = --selfcheck ] || echo \\'{"id":1,"result":{}}\\'\\n')
program.chmod(0o755)
"""


def check(folder):
    return subprocess.run([sys.executable, "-I", str(CHECK), str(folder)], capture_output=True, text=True, timeout=60)


def freeze(tmp_path, area, stray="", line_end="\n"):
    repo = tmp_path / "repo"
    for folder in ("setup", "apps", "src-tauri", "frontend/dist", "occt", f"{area}/venv/bin"):
        (repo / folder).mkdir(parents=True)
    for source in (SETUP / "lib.sh", CHECK, SETUP / "notices_system.py", SETUP / "locked_packages.py", SETUP / "single_files.py", SETUP / f"freeze_{area}"):
        if source.exists():
            shutil.copy(source, repo / "setup" / source.name)
    (repo / "frontend" / "dist" / "index.html").write_text("x", encoding="utf-8")
    (repo / "apps" / "form-app.json").write_text("{}", encoding="utf-8")
    (repo / "bim" / "requirements_bim.lock").parent.mkdir(exist_ok=True)
    (repo / "bim" / "requirements_bim.lock").write_text("shapely==2.1.2\n", encoding="utf-8")
    if area in ("kernel", "mesher"):
        (repo / area / f"requirements_{area}.lock").write_text("# pins\npytest==9.1.1\nnot-installed-here==1.0\npluggy==1.6.0\n", encoding="utf-8")
    tools = repo / area / "venv" / "bin"
    (tools / "activate").write_text(f'export PATH="{tools}:$PATH"\n', encoding="utf-8")
    uname = '#!/usr/bin/env bash\necho Linux\n'
    for name, text in (("python", PYTHON), ("pyinstaller", PYINSTALLER.replace("/usr/bin/env python3", sys.executable)), ("uname", uname)):
        (tools / name).write_text(text, encoding="utf-8")
        (tools / name).chmod(0o755)
    env = {**os.environ, "REAL_PYTHON": sys.executable, "STAND_IN_OCCT": str(repo / "occt"), "STRAY": stray, "LINE_END": line_end}
    done = subprocess.run(["bash", str(repo / "setup" / f"freeze_{area}")], capture_output=True, text=True, env=env, timeout=60)
    return done, repo


@pytest.mark.skipif(os.name == "nt", reason="the .bat scripts are checked below")
@pytest.mark.parametrize("area", WORKERS)
def test_a_freeze_leaves_the_gpl_modules_out(tmp_path, area):
    done, repo = freeze(tmp_path, area)
    assert done.returncode == 0, done.stdout + done.stderr
    frozen = repo / ("src-tauri/engine" if area == "backend" else f"{area}/dist/{WORKERS[area]}")
    names = {p.name for p in frozen.rglob("*") if p.is_file()}
    assert "libgcc_s.so.1" in names and WORKERS[area] in names
    assert not [n for n in names if "readline" in n or "gdbm" in n]


@pytest.mark.skipif(os.name == "nt", reason="the .bat scripts are checked below")
@pytest.mark.parametrize("area", WORKERS)
def test_a_freeze_stops_when_a_gpl_library_is_in_the_folder(tmp_path, area):
    done, repo = freeze(tmp_path, area, stray="libreadline.so.8")
    assert done.returncode != 0
    assert "_internal/libreadline.so.8 (GNU Readline)" in done.stderr and "folder ready" not in done.stdout
    assert not (repo / "src-tauri" / "engine").exists()


@pytest.mark.parametrize("area", WORKERS)
def test_the_windows_scripts_leave_out_the_same_modules_and_run_the_check(area):
    raw = (SETUP / f"freeze_{area}.bat").read_bytes()
    assert raw.count(b"\n") == raw.count(b"\r\n")
    lines = raw.decode("ascii").splitlines()
    at = next(i for i, line in enumerate(lines) if line.startswith("pyinstaller "))
    words = lines[at].split()
    left_out = {words[i + 1] for i, word in enumerate(words) if word == "--exclude-module"}
    assert set(LEFT_OUT) <= left_out
    checks = [i for i, line in enumerate(lines) if "check_frozen.py" in line]
    ready = next(i for i, line in enumerate(lines) if "folder ready" in line)
    assert len(checks) == 1 and at < checks[0] < ready
    assert WORKERS[area] in lines[checks[0]] and lines[checks[0]].endswith("|| exit /b 1")


@pytest.mark.skipif(os.name == "nt", reason="the .bat scripts are checked below")
@pytest.mark.parametrize("line_end", ["\n", "\r\n", "\r"], ids=["unix", "windows", "return only"])
@pytest.mark.parametrize("area", ["kernel", "mesher"])
def test_a_worker_freeze_copies_the_licence_files_of_every_locked_package(tmp_path, area, line_end):
    done, repo = freeze(tmp_path, area, line_end=line_end)
    assert done.returncode == 0, done.stdout + done.stderr
    assert (repo / area / "dist" / WORKERS[area] / "copied.txt").read_bytes() == b"pytest|pluggy"
    assert "not-installed-here is in the lock file but not installed here" in done.stderr
    (repo / area / f"requirements_{area}.lock").unlink()
    env = {**os.environ, "REAL_PYTHON": sys.executable, "STAND_IN_OCCT": str(repo / "occt"), "LINE_END": line_end}
    again = subprocess.run(["bash", str(repo / "setup" / f"freeze_{area}")], capture_output=True, text=True, env=env, timeout=60)
    assert again.returncode != 0 and f"the packages of requirements_{area}.lock could not be listed" in again.stderr


@pytest.mark.parametrize("area", ["kernel", "mesher"])
def test_the_windows_worker_scripts_copy_them_too(area):
    lines = (SETUP / f"freeze_{area}.bat").read_text(encoding="ascii").splitlines()
    loop = next(i for i, line in enumerate(lines) if f"locked_packages.py requirements_{area}.lock" in line)
    build = next(i for i, line in enumerate(lines) if line.startswith("pyinstaller "))
    assert "setlocal enabledelayedexpansion" in lines[:loop] and "--copy-metadata %%p" in lines[loop]
    assert loop < build and " !notes! " in lines[build]


@pytest.mark.parametrize("area", ["kernel", "mesher", "bim"])
def test_every_worker_freeze_leaves_tk_out(area):
    for script in (f"freeze_{area}", f"freeze_{area}.bat"):
        assert "--exclude-module tkinter" in (SETUP / script).read_text(encoding="utf-8"), script


@pytest.mark.parametrize("name", [
    "libreadline.so.8", "libreadline-1a2b3c4d.so.8.2", "libreadline.8.dylib", "libreadline8.dll", "libhistory.so.8",
    "readline.cpython-312-darwin.so", "readline.pyd", "_gdbm.cpython-312-x86_64-linux-gnu.so", "libgdbm.6.dylib",
    "libgdbm_compat.so.4", "libgdbm-6.dll", "libdb-6.2.so", "libgsl.so.27", "libfftw3.so.3", "libfftw3-3.dll", "libfftw3f_omp.so.3",
    "libx264.so.164", "libpoppler-cpp.so.0", "libpostproc.so.57", "libbfd-2.42-system.so"])
def test_a_gpl_library_is_named_on_every_system(tmp_path, name):
    (tmp_path / "_internal").mkdir()
    (tmp_path / "_internal" / name).write_bytes(ELF)
    out = check(tmp_path)
    assert out.returncode == 1 and name in out.stderr


def test_libraries_that_may_ship_pass(tmp_path):
    for name in ("libstdc++.so.6", "libgcc_s.so.1", "libgomp-e985bcbb.so.1.0.0", "libgfortran-83c28eba.so.5.0.0", "libquadmath-2284e583.so.0.0.0",
                 "libedit.so.2", "libgmp.so.10", "libmpfr.so.4", "libsqlite3.so.0", "libdb-5.3.so", "libtinfo.so.6", "libncursesw.so.6", "readline.pyi",
                 "readline.py", "history.js", "ifcopenshell_geometry_kernel_cgal.so", "libfreeimage-3-69ba4c2d.17.0.so", "libgslide.so"):
        (tmp_path / name).write_bytes(ELF)
    out = check(tmp_path)
    assert out.returncode == 0, out.stderr


def test_a_copy_of_readline_linked_into_another_file_is_found(tmp_path):
    (tmp_path / "libpython3.12.so.1.0").write_bytes(ELF + b"/.editrc\0EditLine wrapper\0")
    assert check(tmp_path).returncode == 0
    (tmp_path / "libpython3.12.so.1.0").write_bytes(ELF + b"~/.inputrc\0/etc/inputrc\0")
    out = check(tmp_path)
    assert out.returncode == 1 and "libpython3.12.so.1.0 (GNU Readline, linked into this file)" in out.stderr


def test_a_missing_folder_is_an_error(tmp_path):
    out = check(tmp_path / "nothing")
    assert out.returncode == 1 and "missing" in out.stderr


def test_the_standard_shells_import_without_the_left_out_modules():
    block = "import sys\nfor n in %r: sys.modules[n] = None\n" % LEFT_OUT
    use = ("import cmd, code, dbm, os, pdb, rlcompleter, shelve, tempfile\n"
           "path = os.path.join(tempfile.mkdtemp(), 'x')\n"
           "with dbm.open(path, 'c') as d: d['a'] = 'b'\n"
           "with dbm.open(path, 'r') as d: print(d['a'])\n"
           "code.interact(banner='', exitmsg='', local={'q': 41})\n")
    out = subprocess.run([sys.executable, "-I", "-c", block + use], input="print(q + 1)\n", capture_output=True, text=True, timeout=60)
    assert out.returncode == 0 and "b'b'" in out.stdout and "42" in out.stdout, out.stderr
