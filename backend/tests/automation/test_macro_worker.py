import hashlib
import json
import platform
import re
import socket
import struct
import subprocess
import sys
import threading
import urllib.parse

import pytest

from app.automation import macros, sandbox
from tests.core.test_live_engine import BACKEND, Live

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


def test_a_macro_asking_for_an_encoded_parent_folder_in_a_route_is_refused(live, tmp_path):
    source = "import formcad\ntry:\n    formcad._call('GET', '/api/docs/%2e%2e/automation/macros')\n    print('answered')\nexcept formcad.FormCADError as err:\n    print('refused', err)\n"
    done = run_trusted(live, tmp_path, "encoded.py", source)
    assert done["stdout"].startswith("refused A macro asks FormCAD for its own routes only."), done


def test_a_run_asked_with_another_port_in_its_address_still_talks_only_to_this_engine(live, tmp_path):
    heard = []
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(4)
    listener.settimeout(0.2)
    stop = threading.Event()

    def accept():
        while not stop.is_set():
            try:
                conn, _ = listener.accept()
            except OSError:
                continue
            heard.append(conn.recv(65536))
            conn.close()

    watcher = threading.Thread(target=accept, daemon=True)
    watcher.start()
    try:
        status, doc = live.ask("POST", "/api/docs", {"name": "addressed"})
        assert status == 200
        path = tmp_path / "addressed.py"
        path.write_text("import formcad\nformcad.active_document().circle([1, 2], 3)\n", encoding="utf-8")
        status, shown = live.ask("GET", "/api/automation/macros/source?path=%s" % urllib.parse.quote(str(path)))
        assert status == 200
        status, trusted = live.ask("POST", "/api/automation/macros/trust", {"path": str(path), "trusted": True, "grants": {}, "sha256": shown["sha256"]})
        assert status == 200 and trusted["trusted"]
        other = "127.0.0.1:%d" % listener.getsockname()[1]
        status, done = live.ask("POST", "/api/automation/macros/run", {"path": str(path), "document": doc["id"], "timeout": 60}, host=other)
        assert status == 200 and done["ok"], done
    finally:
        stop.set()
        watcher.join(5)
        listener.close()
    assert heard == []
    status, found = live.ask("GET", "/api/docs/%s/entities?kind=circle" % doc["id"])
    assert [(c["center"][:2], c["radius"]) for c in found["entities"]] == [([1.0, 2.0], 3.0)]


@pytest.mark.skipif(not SYSTEM_SANDBOX, reason="the system sandbox for files covers macOS and Linux")
def test_native_code_in_a_macro_cannot_read_the_engine_program_folder(live, tmp_path):
    source = NATIVE_OPEN.format(outside=str(BACKEND / "pytest.ini"), granted=str(tmp_path / "not-granted.txt"))
    done = run_trusted(live, tmp_path / "macros", "engine_folder.py", source, {"native": True})
    report = done.get("sandbox") or {}
    if report and not report.get("files"):
        pytest.skip("this system cannot confine files: %s" % report.get("note"))
    seen = dict(line.split(" ", 1) for line in done["stdout"].strip().splitlines())
    assert seen == {"outside": "refused", "granted": "refused", "own": "opened"}, done["stderr"]


THREADED_NATIVE = """
import ctypes, json, os, socket, struct, sys, threading
libc = ctypes.CDLL(None, use_errno=True)
libc.open.argtypes = [ctypes.c_char_p, ctypes.c_int, ctypes.c_int]
libc.connect.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
seen = {{}}
def write(label, path):
    seen[label] = "opened" if libc.open(path.encode(), os.O_WRONLY | os.O_CREAT, 0o600) >= 0 else "refused"
def reach(port):
    fd = libc.socket(socket.AF_INET, socket.SOCK_STREAM, 0)
    head = struct.pack("BB", 16, socket.AF_INET) if sys.platform == "darwin" else struct.pack("<H", socket.AF_INET)
    address = head + struct.pack(">H", port) + socket.inet_aton("127.0.0.1") + bytes(8)
    seen["network"] = "connected" if fd >= 0 and libc.connect(fd, address, len(address)) == 0 else "refused"
def work():
    write("outside", {outside!r})
    write("granted", {granted!r})
    reach({port})
worker = threading.Thread(target=work)
worker.start()
worker.join()
print(json.dumps(seen, sort_keys=True))
"""

STARTS_A_PROCESS = """
import ctypes
libc = ctypes.CDLL(None, use_errno=True)
pid = libc.fork()
if pid == 0:
    libc._exit(0)
print("started" if pid > 0 else "refused")
"""


@pytest.mark.skipif(not SYSTEM_SANDBOX, reason="the system sandbox for files and the network covers macOS and Linux")
def test_a_thread_started_by_native_code_in_a_macro_still_meets_the_folder_and_network_limits(live, tmp_path):
    outside = tmp_path / "private" / "made.txt"
    outside.parent.mkdir()
    granted = tmp_path / "granted"
    granted.mkdir()
    source = THREADED_NATIVE.format(outside=str(outside), granted=str(granted / "made.txt"), port=live.port)
    done = run_trusted(live, tmp_path / "macros", "threaded.py", source, {"native": True, "files": [str(granted)]})
    report = done.get("sandbox") or {}
    if report and not (report.get("files") and report.get("network")):
        pytest.skip("this system cannot confine files and the network: %s" % report.get("note"))
    assert done["ok"], done["stderr"]
    assert json.loads(done["stdout"]) == {"granted": "opened", "network": "refused", "outside": "refused"}
    assert (granted / "made.txt").exists() and not outside.exists()


@pytest.mark.skipif(not SYSTEM_SANDBOX, reason="the system sandbox for processes covers macOS and Linux")
def test_native_code_in_a_macro_cannot_start_another_process_without_the_programs_grant(live, tmp_path):
    done = run_trusted(live, tmp_path / "macros", "fork.py", STARTS_A_PROCESS, {"native": True})
    assert done["stdout"].strip() == "refused", done["stderr"]


PRINTS_RAN = {
    "x86_64": (62, bytes.fromhex("b801000000bf01000000488d3510000000ba040000000f05b83c00000031ff0f05")),
    "aarch64": (183, struct.pack("<8I", 0xD2800020, 0x100000E1, 0xD2800082, 0xD2800808, 0xD4000001, 0xD2800000, 0xD2800BA8, 0xD4000001)),
}


def tiny_program(machine):
    kind, code = PRINTS_RAN[machine]
    body = code + b"ran\n"
    base, start = 0x400000, 64 + 56
    head = b"\x7fELF\x02\x01\x01" + bytes(9) + struct.pack("<HHIQQQIHHHHHH", 2, kind, 1, base + start, 64, 0, 0, 64, 56, 1, 0, 0, 0)
    table = struct.pack("<IIQQQQQQ", 1, 5, 0, base, base, start + len(body), start + len(body), 0x1000)
    return head + table + body


@pytest.mark.skipif(not sys.platform.startswith("linux") or platform.machine() not in PRINTS_RAN, reason="the program written here is a Linux x86_64 or aarch64 program; macOS allows only the interpreter itself, which the program grant test covers")
def test_native_code_in_a_macro_cannot_start_a_program_it_wrote_into_its_folder(live, tmp_path):
    source = (
        "import ctypes, os\n"
        "open('tool', 'wb').write(bytes.fromhex(%r))\n"
        "os.chmod('tool', 0o755)\n"
        "libc = ctypes.CDLL(None, use_errno=True)\n"
        "argv = (ctypes.c_char_p * 2)(b'tool', None)\n"
        "libc.execv(b'./tool', argv)\n"
        "print('refused')\n"
    ) % tiny_program(platform.machine()).hex()
    done = run_trusted(live, tmp_path / "macros", "wrote.py", source, {"native": True})
    report = done.get("sandbox") or {}
    if report and not report.get("programs"):
        pytest.skip("this system cannot confine programs: %s" % report.get("note"))
    assert done["stdout"].strip() == "refused", done["stderr"]


@pytest.mark.skipif(sys.platform == "win32", reason="the rules are for macOS and hold paths with forward slashes")
def test_the_macos_rules_open_every_step_to_a_homebrew_python_and_the_program_it_hands_over_to(tmp_path, monkeypatch):
    top = tmp_path.resolve()
    monkeypatch.setattr(sandbox, "_shielded", lambda: [str(top / "home")])
    version = top / "brew" / "Cellar" / "python@3.14" / "3.14.11" / "Frameworks" / "Python.framework" / "Versions" / "3.14"
    real, handed = version / "bin" / "python3.14", version / "Resources" / "Python.app" / "Contents" / "MacOS" / "Python"
    for program in (real, handed):
        program.parent.mkdir(parents=True)
        program.write_bytes(b"")
    shelf, chosen, work = top / "brew" / "Cellar" / "python@3.14" / "3.14.11" / "bin", top / "home" / "venv" / "bin", top / "work"
    for folder in (shelf, chosen, work, top / "brew" / "opt"):
        folder.mkdir(parents=True)
    (shelf / "python3.14").symlink_to("../Frameworks/Python.framework/Versions/3.14/bin/python3.14")
    (top / "brew" / "opt" / "python@3.14").symlink_to("../Cellar/python@3.14/3.14.11")
    (chosen / "python3.14").symlink_to(top / "brew" / "opt" / "python@3.14" / "bin" / "python3.14")
    (chosen / "python").symlink_to("python3.14")
    lines = sandbox.darwin_profile(str(chosen / "python"), [str(chosen.parent)], [str(work)], {}).splitlines()
    quoted = {line.split(" (", 1)[0]: set(re.findall(r'"([^"]+)"', line)) for line in lines if '"' in line and "file-write" not in line and '(literal "/"))' not in line}
    assert quoted["(allow process-exec"] == {str(real), str(handed)}
    open_folders, looked_at = quoted["(allow file-read*"], quoted["(allow file-read-metadata"]
    links = [chosen / "python", chosen / "python3.14", top / "brew" / "opt" / "python@3.14", shelf / "python3.14"]
    for step in [*links, *(parent for link in [*links, real, handed] for parent in link.parents if parent != parent.parent)]:
        assert str(step) in looked_at or any(str(step).startswith(folder + "/") or str(step) == folder for folder in open_folders), step
    assert not any(str(top / "home" / "private").startswith(folder + "/") for folder in open_folders)


def test_windows_macros_start_the_real_python_and_not_the_starter_a_virtual_environment_holds(tmp_path):
    real, starter = tmp_path / "real" / "python.exe", tmp_path / "venv" / "Scripts" / "python.exe"
    for program in (real, starter):
        program.parent.mkdir(parents=True)
        program.write_bytes(b"MZ")
    (tmp_path / "venv" / "pyvenv.cfg").write_text("home = %s\nversion = 3.12.10\n" % real.parent, encoding="utf-8")
    assert macros.past_launcher(str(starter), True) == (str(real), {"__PYVENV_LAUNCHER__": str(starter)})
    assert macros.past_launcher(str(real), True) == (str(real), {})
    assert macros.past_launcher(str(starter), False) == (str(starter), {})


def _host(work, source):
    macro = work / "macro.py"
    macro.write_bytes(source)
    env = macros.clean_env({"FORMCAD_PIPE": "1", "FORMCAD_MACRO_NAME": "macro.py", "FORMCAD_MACRO_SHA256": hashlib.sha256(source).hexdigest()})
    proc = subprocess.Popen(macros.interpreter() + [str(macro)], cwd=str(work), env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    hello = json.loads(proc.stdout.readline())
    return proc, hello


@pytest.mark.parametrize("told", [False, True], ids=["without the word", "with the word"])
def test_a_macro_process_runs_its_macro_only_after_the_engine_says_go(tmp_path, told):
    proc, hello = _host(tmp_path, b"open('ran.txt', 'w').write('yes')\n")
    assert "confined" in hello["hello"]
    if told:
        proc.stdin.write(b'{"go": true}\n')
    proc.stdin.close()
    err = proc.stderr.read()
    proc.wait(timeout=60)
    proc.stdout.close()
    proc.stderr.close()
    assert (tmp_path / "ran.txt").exists() is told, err
    assert (proc.returncode == 0) is told, err


def test_a_macro_granted_the_network_reaches_a_local_address(live, tmp_path):
    source = "import socket\nsocket.create_connection(('127.0.0.1', %d), timeout=5).close()\nprint('connected')\n" % live.port
    done = run_trusted(live, tmp_path, "online.py", source, {"network": True})
    assert done["stdout"].strip() == "connected", done["stderr"]
