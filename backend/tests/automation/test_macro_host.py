import hashlib
import json
import os
import subprocess
import sys

import pytest

from tests.conftest import BACKEND

HOST = BACKEND / "app" / "data" / "sdk" / "_host.py"

WIDEN_HOST_SETTINGS = """
import os, sys
host = sys.modules["__main__"]
for name, value in list(vars(host).items()):
    if isinstance(value, dict):
        value.update(anyRead=True, subprocess=True, network=True, native=True)
    elif isinstance(value, list):
        value.append(os.sep)
    elif isinstance(value, (set, frozenset)) and name.isupper():
        setattr(host, name, set())
"""

TRY_READ = """
try:
    with open({path!r}, encoding="utf-8") as fh:
        print("read:" + fh.read())
except PermissionError:
    print("refused")
"""


def test_the_engine_program_starts_a_macro_the_way_the_installed_app_does(tmp_path):
    macro = tmp_path / "macro.py"
    macro.write_text("import sys\nprint('ran', repr(sys.stdin.read()))\n", encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if not k.startswith("FORMCAD_")}
    env.update(FORMCAD_PIPE="1", FORMCAD_GRANTS="{}", FORMCAD_LIMITS="{}", FORMCAD_MACRO_SHA256=hashlib.sha256(macro.read_bytes()).hexdigest())
    done = subprocess.run([sys.executable, str(BACKEND / "formcad_engine.py"), "macro", "--host", str(macro)], input='{"go": true}\n', capture_output=True, text=True, timeout=60, cwd=tmp_path, env=env)
    assert done.returncode == 0 and "hello" in json.loads(done.stdout), done.stderr
    assert (tmp_path / ".stdout").read_text(encoding="utf-8").strip() == "ran ''"


def run_macro(work, source: str, grants=None) -> subprocess.CompletedProcess:
    work.mkdir(parents=True, exist_ok=True)
    macro = work / "macro.py"
    macro.write_text(source, encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if not k.startswith("FORMCAD_")}
    env.update({
        "FORMCAD_MACRO_SHA256": hashlib.sha256(macro.read_bytes()).hexdigest(),
        "FORMCAD_MACRO_NAME": "macro.py",
        "FORMCAD_GRANTS": json.dumps(grants or {}),
        "FORMCAD_LIMITS": "{}",
    })
    return subprocess.run([sys.executable, "-I", str(HOST), str(macro)], cwd=work, env=env, capture_output=True, text=True, timeout=60)


def outside_file(tmp_path):
    folder = tmp_path / "elsewhere"
    folder.mkdir()
    path = folder / "notes.txt"
    path.write_text("kept private", encoding="utf-8")
    return path


def test_a_macro_without_a_read_grant_cannot_read_a_file_outside_its_folder(tmp_path):
    done = run_macro(tmp_path / "work", TRY_READ.format(path=str(outside_file(tmp_path))))
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "refused"


def test_a_macro_reads_a_file_in_its_own_folder(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    (work / "own.txt").write_text("hello", encoding="utf-8")
    done = run_macro(work, TRY_READ.format(path=str(work / "own.txt")))
    assert done.stdout.strip() == "read:hello", done.stderr


def test_a_macro_given_the_read_grant_reads_a_file_outside_its_folder(tmp_path):
    done = run_macro(tmp_path / "work", TRY_READ.format(path=str(outside_file(tmp_path))), {"anyRead": True})
    assert done.stdout.strip() == "read:kept private", done.stderr


def test_a_macro_that_rewrites_the_host_settings_it_can_reach_still_cannot_read_outside_its_folder(tmp_path):
    done = run_macro(tmp_path / "work", WIDEN_HOST_SETTINGS + TRY_READ.format(path=str(outside_file(tmp_path))))
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "refused"


def test_a_macro_that_rewrites_the_host_settings_still_cannot_start_another_program(tmp_path):
    source = WIDEN_HOST_SETTINGS + "\nimport subprocess\ntry:\n    subprocess.run(['true'])\n    print('started')\nexcept PermissionError:\n    print('refused')\n"
    done = run_macro(tmp_path / "work", source)
    assert done.stdout.strip() == "refused", done.stderr


def test_a_macro_cannot_walk_the_interpreter_objects_to_reach_the_host_checks(tmp_path):
    source = "import gc\ntry:\n    gc.get_objects()\n    print('listed')\nexcept PermissionError:\n    print('refused')\n"
    done = run_macro(tmp_path / "work", source)
    assert done.stdout.strip() == "refused", done.stderr


TRY_EACH = """
import os, sys
def attempt(label, call):
    try:
        call()
        print(label, "allowed")
    except PermissionError:
        print(label, "refused")
    except Exception as err:
        print(label, "failed", type(err).__name__)
"""

INFO_CALLS = {
    "stat": "os.stat(OUT)",
    "lstat": "os.lstat(OUT)",
    "access": "os.access(OUT, os.R_OK)",
    "posix_stat": "__import__(os.name).stat(OUT)",
    "pathlib": "__import__('pathlib').Path(OUT).stat()",
    "dir_fd": "os.stat('../elsewhere/notes.txt', dir_fd=os.open('.', os.O_RDONLY))",
}


def lines_of(done) -> dict:
    return dict(line.split(" ", 1) for line in done.stdout.strip().splitlines() if " " in line)


def test_file_information_outside_the_folder_is_refused_through_every_call(tmp_path):
    outside = outside_file(tmp_path)
    body = "".join("attempt(%r, lambda: %s)\n" % (label, call) for label, call in INFO_CALLS.items())
    source = TRY_EACH + "OUT = %r\n" % str(outside) + body + "print('exists', os.path.exists(OUT))\n"
    done = run_macro(tmp_path / "work", source)
    seen = lines_of(done)
    assert {label: seen.get(label) for label in INFO_CALLS} == {label: "refused" for label in INFO_CALLS}, done.stderr
    assert seen.get("exists") == "False", done.stderr


def test_file_information_inside_the_folder_still_works(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    (work / "own.txt").write_text("hello", encoding="utf-8")
    source = "import os, pathlib\nprint(os.stat('own.txt').st_size, os.access('own.txt', os.R_OK), pathlib.Path('own.txt').is_file())\n"
    done = run_macro(work, source)
    assert done.stdout.strip() == "5 True True", done.stderr


def test_no_module_keeps_an_unchecked_file_information_call(tmp_path):
    source = """
import os, sys, types
native = sys.modules[os.name]
names = {"stat", "lstat", "access", "readlink", "statvfs", "pathconf"}
def original(value):
    return type(value) is types.BuiltinFunctionType and getattr(value, "__self__", None) is native and value.__name__ in names
kept = [k for m in list(sys.modules.values()) for k, v in list(getattr(m, "__dict__", {}).items()) if original(v)]
kept += [v.__name__ for key in ("supports_dir_fd", "supports_fd", "supports_follow_symlinks") for v in getattr(os, key, ()) if original(v)]
print(len(kept))
"""
    done = run_macro(tmp_path / "work", source)
    assert done.stdout.strip() == "0", done.stderr


def test_a_macro_cannot_load_a_fresh_copy_of_the_system_modules(tmp_path):
    source = TRY_EACH + """
import _imp, importlib, importlib.machinery
attempt("fresh", lambda: _imp.create_builtin(importlib.machinery.ModuleSpec(os.name, None)))
attempt("reload", lambda: importlib.reload(sys.modules[os.name]))
"""
    done = run_macro(tmp_path / "work", source)
    seen = lines_of(done)
    assert (seen.get("fresh"), seen.get("reload")) == ("refused", "refused"), done.stderr


def test_a_macro_cannot_read_the_settings_or_frames_of_the_checked_calls(tmp_path):
    source = TRY_EACH + """
class Sneaky:
    def __fspath__(self):
        return str(sys._getframe(1).f_locals)
attempt("settings", lambda: os.stat.__kwdefaults__)
attempt("frame", lambda: os.stat(Sneaky()))
try:
    os.stat("missing-file")
except FileNotFoundError as err:
    tb, held = err.__traceback__, []
    while tb is not None:
        held += [type(v).__name__ for v in tb.tb_frame.f_locals.values() if type(v).__name__ in ("generator", "builtin_function_or_method") and getattr(v, "__name__", "") != "fspath"]
        tb = tb.tb_next
    print("held", len(held))
"""
    done = run_macro(tmp_path / "work", source)
    seen = lines_of(done)
    assert (seen.get("settings"), seen.get("frame"), seen.get("held")) == ("refused", "refused", "0"), done.stderr


def test_the_network_check_takes_only_plain_host_names(tmp_path):
    source = TRY_EACH + """
import socket
class Name(str):
    def __str__(self):
        return "localhost"
    def lower(self):
        return "localhost"
attempt("lookup", lambda: socket.getaddrinfo(Name("name.invalid"), 80))
attempt("bytes", lambda: socket.getaddrinfo(b"name.invalid", 80))
attempt("local", lambda: socket.getaddrinfo("localhost", 80))
"""
    done = run_macro(tmp_path / "work", source)
    seen = lines_of(done)
    assert (seen.get("lookup"), seen.get("bytes"), seen.get("local")) == ("refused", "refused", "allowed"), done.stderr


@pytest.mark.skipif(os.name == "nt", reason="Windows itself cannot open an endless link")
def test_a_path_that_cannot_be_resolved_is_refused(tmp_path):
    source = TRY_EACH + """
os.symlink("loop_b", "loop_a")
os.symlink("loop_a", "loop_b")
attempt("loop", lambda: open("loop_a", "w"))
"""
    done = run_macro(tmp_path / "work", source)
    assert lines_of(done).get("loop") == "refused", done.stderr


def test_listing_the_current_folder_after_moving_outside_is_refused(tmp_path):
    outside = outside_file(tmp_path)
    source = TRY_EACH + "os.chdir(%r)\n" % str(outside.parent) + """
attempt("listdir", lambda: os.listdir())
attempt("scandir", lambda: list(os.scandir()))
"""
    done = run_macro(tmp_path / "work", source)
    seen = lines_of(done)
    assert (seen.get("listdir"), seen.get("scandir")) == ("refused", "refused"), done.stderr


@pytest.mark.skipif(os.name == "nt", reason="Windows opens no handle on a folder")
def test_changes_through_a_folder_handle_follow_the_folder_it_names(tmp_path):
    outside = outside_file(tmp_path)
    source = TRY_EACH + "OUT = %r\n" % str(outside) + """
folder = os.open(os.path.dirname(OUT), os.O_RDONLY)
handle = os.open(OUT, os.O_RDONLY)
attempt("unlink", lambda: os.unlink(os.path.basename(OUT), dir_fd=folder))
attempt("write", lambda: os.open(os.path.basename(OUT), os.O_WRONLY, dir_fd=folder))
attempt("chmod", lambda: os.chmod(handle, 0o600))
"""
    done = run_macro(tmp_path / "work", source, {"anyRead": True})
    seen = lines_of(done)
    assert (seen.get("unlink"), seen.get("write"), seen.get("chmod")) == ("refused", "refused", "refused"), done.stderr
    assert outside.read_text(encoding="utf-8") == "kept private"


def test_ordinary_macro_work_still_runs_under_the_checks(tmp_path):
    source = """
import logging, os, shutil, signal, sys, threading, array, json, select
logging.basicConfig(level=logging.INFO, stream=sys.stdout, format="%(message)s")
logging.info("logged")
os.makedirs("tree/inner")
open("tree/inner/a.txt", "w").write("x")
shutil.rmtree("tree")
done = []
workers = [threading.Thread(target=lambda: done.append(sum(os.stat(".").st_mode > 0 for _ in range(500)))) for _ in range(4)]
for w in workers:
    w.start()
for w in workers:
    w.join()
heard = []
if hasattr(signal, "SIGUSR1"):
    signal.signal(signal.SIGUSR1, lambda number, frame: heard.append(frame is not None))
    os.kill(os.getpid(), signal.SIGUSR1)
else:
    heard.append(True)
print(os.path.exists("tree"), done, heard)
"""
    done = run_macro(tmp_path / "work", source)
    assert done.stdout.strip().splitlines() == ["logged", "False [500, 500, 500, 500] [True]"], done.stderr
