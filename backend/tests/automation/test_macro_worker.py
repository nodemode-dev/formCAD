import sys
import urllib.parse

import pytest

from tests.core.test_live_engine import Live

pytestmark = pytest.mark.live

SYSTEM_SANDBOX = sys.platform == "darwin" or sys.platform.startswith("linux")

NATIVE_OPEN = """
import ctypes, os
libc = ctypes.CDLL(None, use_errno=True)
libc.open.argtypes = [ctypes.c_char_p, ctypes.c_int, ctypes.c_int]
def native_open(label, path, flags):
    fd = libc.open(path.encode(), flags, 0o600)
    print(label, "opened" if fd >= 0 else "refused")
native_open("outside", {outside!r}, os.O_RDONLY)
native_open("granted", {granted!r}, os.O_WRONLY | os.O_CREAT)
native_open("own", "own.txt", os.O_WRONLY | os.O_CREAT)
"""

ORDINARY = """
import json, logging, os, shutil, signal, sys, threading
logging.basicConfig(level=logging.INFO, stream=sys.stdout, format="%(message)s")
logging.info("logged")
os.makedirs("tree/inner")
open("tree/inner/a.txt", "w").write("x")
shutil.rmtree("tree")
done = []
workers = [threading.Thread(target=lambda: done.append(sum(os.stat(".").st_mode > 0 for _ in range(200)))) for _ in range(3)]
for w in workers:
    w.start()
for w in workers:
    w.join()
heard = []
if hasattr(signal, "SIGUSR1"):
    signal.signal(signal.SIGUSR1, lambda number, frame: heard.append(True))
    os.kill(os.getpid(), signal.SIGUSR1)
else:
    heard.append(True)
print(json.dumps({"exists": os.path.exists("tree"), "done": done, "heard": heard}))
"""


@pytest.fixture(scope="module")
def live(tmp_path_factory):
    engine = Live(tmp_path_factory.mktemp("macro-worker-data"))
    yield engine
    engine.stop()


def run_trusted(live, folder, name, source, grants=None, document=""):
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_text(source, encoding="utf-8")
    status, shown = live.ask("GET", "/api/automation/macros/source?path=%s" % urllib.parse.quote(str(path)))
    assert status == 200, shown
    status, trusted = live.ask("POST", "/api/automation/macros/trust", {"path": str(path), "trusted": True, "grants": grants or {}, "sha256": shown["sha256"]})
    assert status == 200 and trusted["trusted"], trusted
    status, done = live.ask("POST", "/api/automation/macros/run", {"path": str(path), "document": document, "timeout": 60})
    assert status == 200, done
    return done


def test_a_trusted_macro_draws_through_its_pipe_and_holds_no_engine_address_or_key(live, tmp_path):
    status, doc = live.ask("POST", "/api/docs", {"name": "piped"})
    assert status == 200
    source = "import os, formcad\ndoc = formcad.active_document()\ndoc.circle([3, 4], 5)\nprint(' '.join(sorted(k for k in os.environ if k.startswith('FORMCAD_'))))\n"
    done = run_trusted(live, tmp_path, "draw.py", source, document=doc["id"])
    assert done["ok"], done["stderr"]
    names = set(done["stdout"].split())
    assert not names & {"FORMCAD_TOKEN", "FORMCAD_URL", "FORMCAD_PORT"}, names
    status, found = live.ask("GET", "/api/docs/%s/entities?kind=circle" % doc["id"])
    assert status == 200
    assert [(c["center"][:2], c["radius"]) for c in found["entities"]] == [([3.0, 4.0], 5.0)]


def test_a_macro_cannot_open_a_network_connection_to_the_engine(live, tmp_path):
    source = "import socket\ntry:\n    socket.create_connection(('127.0.0.1', %d), timeout=5).close()\n    print('connected')\nexcept OSError:\n    print('refused')\n" % live.port
    done = run_trusted(live, tmp_path, "reach.py", source)
    assert done["stdout"].strip() == "refused", done["stderr"]


def test_a_macro_asking_for_an_address_outside_the_engine_routes_is_refused(live, tmp_path):
    source = "import formcad\ntry:\n    formcad._call('GET', '//example.invalid/api/docs')\n    print('answered')\nexcept formcad.FormCADError as err:\n    print('refused', err)\n"
    done = run_trusted(live, tmp_path, "elsewhere.py", source)
    assert done["stdout"].startswith("refused A macro asks FormCAD for its own routes only."), done


def test_ordinary_macro_work_runs_inside_the_system_sandbox(live, tmp_path):
    done = run_trusted(live, tmp_path, "ordinary.py", ORDINARY)
    assert done["ok"], done["stderr"]
    assert done["stdout"].strip().splitlines() == ["logged", '{"exists": false, "done": [200, 200, 200], "heard": [true]}']


@pytest.mark.skipif(not SYSTEM_SANDBOX, reason="the system sandbox for files covers macOS and Linux")
def test_native_code_in_a_macro_reaches_only_its_own_and_granted_folders(live, tmp_path):
    outside = tmp_path / "private" / "notes.txt"
    outside.parent.mkdir()
    outside.write_text("kept private", encoding="utf-8")
    granted = tmp_path / "granted"
    granted.mkdir()
    source = NATIVE_OPEN.format(outside=str(outside), granted=str(granted / "made.txt"))
    done = run_trusted(live, tmp_path / "macros", "native.py", source, {"native": True, "files": [str(granted)]})
    report = done.get("sandbox") or {}
    if report and not report.get("files"):
        pytest.skip("this system cannot confine files: %s" % report.get("note"))
    seen = dict(line.split(" ", 1) for line in done["stdout"].strip().splitlines())
    assert seen == {"outside": "refused", "granted": "opened", "own": "opened"}, done["stderr"]
    assert (granted / "made.txt").exists()
    assert report.get("network") and report.get("programs"), report


@pytest.mark.skipif(not SYSTEM_SANDBOX, reason="programs started from a macro are checked here on macOS and Linux")
def test_a_macro_granted_programs_starts_one_and_reads_its_answer(live, tmp_path):
    source = "import subprocess, sys\nprint(subprocess.run([sys.executable, '-I', '-c', 'print(6 * 7)'], capture_output=True, text=True).stdout.strip())\n"
    done = run_trusted(live, tmp_path, "program.py", source, {"subprocess": True})
    assert done["stdout"].strip() == "42", done["stderr"]


def test_a_macro_granted_the_network_reaches_a_local_address(live, tmp_path):
    source = "import socket\nsocket.create_connection(('127.0.0.1', %d), timeout=5).close()\nprint('connected')\n" % live.port
    done = run_trusted(live, tmp_path, "online.py", source, {"network": True})
    assert done["stdout"].strip() == "connected", done["stderr"]
