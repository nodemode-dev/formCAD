"""Programs the packaged engine starts must load the system's libraries, not the engine's."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from app.core import child_programs
from app.perform import energy, energy_tools, thermal
from app.services import agent_lookup

linux = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="the library path of Linux")
posix = pytest.mark.skipif(os.name == "nt", reason="shell scripts and colon lists")
ENGINE = "/opt/formcad/engine/_internal"


def script(path: Path, body: str) -> str:
    path.write_text("#!/bin/sh\n" + body, encoding="utf-8")
    path.chmod(0o755)
    return str(path)


@posix
def test_the_engine_folder_leaves_and_the_persons_own_folder_stays():
    alone = child_programs.cleaned({"LD_LIBRARY_PATH": ENGINE, "PATH": "/usr/bin"}, ENGINE)
    assert alone == {"PATH": "/usr/bin"}
    own = child_programs.cleaned({"LD_LIBRARY_PATH": ENGINE + ":/home/me/lib", "LD_LIBRARY_PATH_ORIG": "/home/me/lib"}, ENGINE)
    assert own == {"LD_LIBRARY_PATH": "/home/me/lib", "LD_LIBRARY_PATH_ORIG": "/home/me/lib"}
    near = child_programs.cleaned({"DYLD_LIBRARY_PATH": ENGINE + "/mujoco:" + ENGINE + "-other"}, ENGINE)
    assert near == {"DYLD_LIBRARY_PATH": ENGINE + "-other"}


@posix
def test_the_engine_started_again_sets_its_library_path_itself():
    env = {"_PYI_ARCHIVE_FILE": "/opt/formcad/engine/formcad-engine", "_PYI_PARENT_PROCESS_LEVEL": "1", "HOME": "/home/me"}
    assert child_programs.cleaned(env, ENGINE) == {"HOME": "/home/me"}


@posix
def test_the_folders_of_an_appimage_leave_every_variable():
    app = "/tmp/.mount_FormCAx1"
    engine = app + "/usr/lib/FormCAD/engine/_internal"
    env = {
        "APPDIR": app, "APPIMAGE": "/home/me/FormCAD.AppImage", "HOME": "/home/me",
        "LD_LIBRARY_PATH": "%s:%s/usr/lib:%s/usr/lib/x86_64-linux-gnu:/home/me/lib:" % (engine, app, app),
        "LD_LIBRARY_PATH_ORIG": "%s/usr/lib:%s/usr/lib/x86_64-linux-gnu:/home/me/lib:" % (app, app),
        "LD_PRELOAD": "/usr/lib/libwayland-client.so.0:%s/usr/lib/hook.so" % app,
        "PATH": app + "/usr/bin:/usr/local/bin:/usr/bin", "PYTHONHOME": app + "/usr", "GDK_PIXBUF_MODULE_FILE": app + "/usr/lib/loaders.cache",
        "GTK_PATH": app + "/usr/lib/gtk-3.0:/usr/lib/gtk-3.0", "XDG_DATA_DIRS": app + "/usr/share:/usr/share", "GDK_BACKEND": "x11",
        "OPENSSL_MODULES": engine + "/ossl-modules", "FORMCAD_DIST": app + "/dist", "WEB": "http://127.0.0.1:1",
    }
    assert child_programs.cleaned(env, engine) == {
        "APPDIR": app, "APPIMAGE": "/home/me/FormCAD.AppImage", "HOME": "/home/me",
        "LD_LIBRARY_PATH": "/home/me/lib", "LD_LIBRARY_PATH_ORIG": "/home/me/lib", "LD_PRELOAD": "/usr/lib/libwayland-client.so.0",
        "PATH": "/usr/local/bin:/usr/bin", "GTK_PATH": "/usr/lib/gtk-3.0", "XDG_DATA_DIRS": "/usr/share", "GDK_BACKEND": "x11",
        "OPENSSL_MODULES": engine + "/ossl-modules", "FORMCAD_DIST": app + "/dist", "WEB": "http://127.0.0.1:1",
    }


@posix
@pytest.mark.parametrize("appdir", ["/", "", "relative", "/tmp/.mount_Other"])
def test_an_appdir_that_does_not_hold_the_engine_changes_nothing(appdir):
    env = {"APPDIR": appdir, "PATH": "/tmp/.mount_Other/bin:/usr/bin", "LD_LIBRARY_PATH": "/home/me/lib"}
    assert child_programs.cleaned(env, ENGINE) == env


def test_an_engine_run_from_source_keeps_its_environment(monkeypatch):
    monkeypatch.setenv("LD_LIBRARY_PATH", "/home/me/lib")
    before = dict(os.environ)
    child_programs.restore()
    assert dict(os.environ) == before


@posix
def test_restore_changes_what_children_and_agent_programs_inherit(monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", ENGINE, raising=False)
    monkeypatch.setattr(os, "environ", os.environ.copy())
    monkeypatch.setenv("LD_LIBRARY_PATH", ENGINE + ":/home/me/lib")
    monkeypatch.setenv("LD_LIBRARY_PATH_ORIG", "/home/me/lib")
    monkeypatch.setenv("_PYI_PARENT_PROCESS_LEVEL", "1")
    child_programs.restore()
    said = subprocess.run(["/bin/sh", "-c", 'echo "$LD_LIBRARY_PATH|$_PYI_PARENT_PROCESS_LEVEL"'], capture_output=True, text=True, env=dict(os.environ)).stdout.strip()
    assert said == "/home/me/lib|"
    assert agent_lookup.child_env("/usr/bin/true", shell_timeout=0.1)["LD_LIBRARY_PATH"] == "/home/me/lib"


@linux
@pytest.mark.skipif(not shutil.which("cc"), reason="needs a C compiler")
def test_a_program_loads_the_system_library_and_not_the_engines(tmp_path):
    source = tmp_path / "say.c"
    source.write_text("int which(void) { return WHICH; }\n", encoding="utf-8")
    main = tmp_path / "main.c"
    main.write_text('#include <stdio.h>\nint which(void);\nint main(void) { printf("%d", which()); return 0; }\n', encoding="utf-8")
    system, engine = tmp_path / "system", tmp_path / "engine"
    for number, folder in ((1, system), (2, engine)):
        folder.mkdir()
        subprocess.run(["cc", "-shared", "-fPIC", "-DWHICH=%d" % number, str(source), "-o", str(folder / "libwhich.so")], check=True)
    program = tmp_path / "program"
    subprocess.run(["cc", str(main), "-L" + str(system), "-lwhich", "-Wl,--enable-new-dtags,-rpath," + str(system), "-o", str(program)], check=True)
    env = {"PATH": "/usr/bin:/bin", "LD_LIBRARY_PATH": str(engine)}
    assert subprocess.run([str(program)], env=env, capture_output=True, text=True).stdout == "2"
    assert subprocess.run([str(program)], env=child_programs.cleaned(env, str(engine)), capture_output=True, text=True).stdout == "1"


@posix
def test_energyplus_that_does_not_start_says_why(tmp_path, monkeypatch):
    why = "libstdc++.so.6: version `GLIBCXX_3.4.32' not found"
    broken = script(tmp_path / "energyplus", 'echo "%s" >&2\nexit 1\n' % why.replace("`", "\\`"))
    monkeypatch.setattr(energy, "_search", lambda: [])
    found = energy.find(broken)
    assert found["path"] is None
    assert found["failed"] == "EnergyPlus at %s does not start: %s" % (broken, why)
    monkeypatch.setattr(energy, "_search", lambda: [broken])
    state = energy_tools.status()
    assert state["found"] is False and why in state["message"]
    works = script(tmp_path / "working", "echo 'EnergyPlus, Version 26.2.0-4bd7a1f26f'\n")
    monkeypatch.setattr(energy, "_search", lambda: [broken, works])
    assert energy.find("")["path"] == works


@posix
def test_a_run_that_ends_without_a_word_gives_its_code(tmp_path):
    weather = tmp_path / "site.epw"
    weather.write_text("", encoding="utf-8")
    silent = script(tmp_path / "energyplus", "exit 7\n")
    with pytest.raises(thermal.PerformError, match="ended with code 7"):
        energy.run(silent, "", str(weather), str(tmp_path / "a"))
    with pytest.raises(thermal.PerformError, match="could not be started: No such file"):
        energy.run(str(tmp_path / "gone"), "", str(weather), str(tmp_path / "b"))
