import hashlib
import json
import os
import subprocess
import sys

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
