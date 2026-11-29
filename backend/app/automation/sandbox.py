import json
import os
import subprocess
import sys
import sysconfig
import threading

SANDBOX_EXEC = "/usr/bin/sandbox-exec"
MAC_READS = ("/System", "/usr/lib", "/usr/share", "/private/var/db/timezone", "/private/etc/localtime", "/dev")
MAC_PROGRAM_READS = ("/bin", "/sbin", "/usr/bin", "/usr/sbin", "/usr/libexec", "/usr/local", "/opt/homebrew", "/private/etc", "/Library/Developer/CommandLineTools")
MAC_NETWORK_READS = ("/private/etc", "/private/var/run")
MAC_WRITES = ("/dev/null", "/dev/tty")
PROBE = ("import json, os, sys, sysconfig\n"
         "print(json.dumps([sys.prefix, sys.base_prefix, sys.exec_prefix, os.path.dirname(os.path.realpath(sys.executable))]"
         " + list(sysconfig.get_paths().values()) + [p for p in sys.path if p]))\n")
_probed: dict = {}
_lock = threading.Lock()


def _real(path: str) -> str:
    try:
        return os.path.realpath(os.path.expanduser(str(path)))
    except (OSError, ValueError):
        return ""


def _shielded() -> list:
    found = []
    for value in (os.path.expanduser("~"), os.environ.get("FORMCAD_DATA_DIR", "")):
        full = _real(value) if value and value != "~" else ""
        if full:
            found.append(full)
    try:
        from app.core import config

        found.append(_real(str(config.data_dir())))
    except Exception:
        pass
    return [f for f in found if f]


def _too_wide(full: str, shielded: list) -> bool:
    if not full or full == os.sep:
        return True
    for kept in shielded:
        if kept == full or kept.startswith(full.rstrip(os.sep) + os.sep):
            return True
    return False


def _own_paths() -> list:
    if getattr(sys, "frozen", False):
        return [os.path.dirname(_real(sys.executable)), getattr(sys, "_MEIPASS", "")]
    return [sys.prefix, sys.base_prefix, sys.exec_prefix, os.path.dirname(_real(sys.executable))] + list(sysconfig.get_paths().values()) + [p for p in sys.path if p]


def _probe(exe: str, env: dict) -> list:
    try:
        key = (exe, os.stat(exe).st_mtime_ns)
    except OSError:
        return []
    with _lock:
        if key in _probed:
            return list(_probed[key])
    try:
        done = subprocess.run([exe, "-I", "-c", PROBE], capture_output=True, text=True, timeout=15, env=env, stdin=subprocess.DEVNULL)
        found = json.loads(done.stdout) if done.returncode == 0 else []
    except (OSError, subprocess.SubprocessError, ValueError):
        found = []
    found = [p for p in found if isinstance(p, str)]
    with _lock:
        _probed[key] = tuple(found)
    return found


def interpreter_paths(cmd: list, env: dict) -> list:
    exe = cmd[0]
    if _real(exe) == _real(sys.executable):
        found = _own_paths()
    else:
        found = _probe(exe, env)
    return [p for p in found if p]


def link_chain(path: str) -> list:
    chain = []
    here = os.path.abspath(path)
    for _ in range(40):
        chain.append(here)
        if not os.path.islink(here):
            break
        try:
            target = os.readlink(here)
        except OSError:
            break
        here = os.path.normpath(os.path.join(os.path.dirname(here), target))
    return chain


def _ancestors(path: str) -> list:
    out = []
    here = os.path.dirname(path)
    while here and here != os.path.dirname(here):
        out.append(here)
        here = os.path.dirname(here)
    return out


def _quoted(path: str) -> str:
    if not path or any(ord(c) < 32 or ord(c) == 127 for c in path):
        return ""
    return '"' + path.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _roots(values, shielded: list) -> list:
    found = []
    for value in values:
        full = _real(value) if value else ""
        if full and not _too_wide(full, shielded) and full not in found:
            found.append(full)
    return found


def _rule(action: str, kind: str, paths) -> str:
    items = [q for q in (_quoted(p) for p in paths) if q]
    if not items:
        return ""
    return "(allow %s %s)" % (action, " ".join("(%s %s)" % (kind, q) for q in items))


def darwin_profile(exe: str, reads: list, writes: list, grants: dict) -> str:
    programs = bool(grants.get("subprocess"))
    network = bool(grants.get("network"))
    shielded = _shielded()
    read_roots = _roots(list(MAC_READS) + list(reads) + (list(MAC_PROGRAM_READS) if programs else []) + (list(MAC_NETWORK_READS) if network else []), shielded)
    write_roots = _roots(writes, [])
    chain = link_chain(exe)
    seen = set()
    for item in chain + read_roots + write_roots + list(MAC_WRITES):
        seen.update(_ancestors(item))
    metadata = sorted(seen) + chain
    rules = ["(version 1)", "(deny default)", "(allow sysctl-read)", "(allow signal (target self))"]
    if programs:
        rules += ["(allow process-fork)", "(allow process-exec)", "(allow signal (target children))"]
    else:
        rules.append(_rule("process-exec", "literal", [_real(exe)]))
    if grants.get("anyRead"):
        rules.append("(allow file-read*)")
    else:
        rules.append(_rule("file-read*", "literal", ["/"]))
        rules.append(_rule("file-read*", "subpath", read_roots + write_roots))
        rules.append(_rule("file-read-metadata", "literal", metadata))
    rules.append(_rule("file-read* file-write*", "subpath", write_roots))
    rules.append(_rule("file-read* file-write*", "literal", list(MAC_WRITES)))
    if network:
        rules += ["(allow network*)", "(allow system-socket)", "(allow mach-lookup)"]
    return "\n".join(r for r in rules if r) + "\n"


def _report(system: str, files: bool, network: bool, programs: bool, note: str = "") -> dict:
    return {"system": system, "files": files, "network": network, "programs": programs, "note": note}


def confine(cmd: list, work: str, grants: dict, env: dict) -> tuple:
    if sys.platform == "darwin":
        if not os.path.isfile(SANDBOX_EXEC):
            return cmd, _report("none", False, False, False, "This Mac has no sandbox-exec; the macro runs as a separate process with the in-process checks only.")
        reads = interpreter_paths(cmd, env) + [os.path.dirname(p) for p in cmd[1:] if os.path.isabs(p)]
        writes = [work] + list(grants.get("files", []))
        profile = darwin_profile(cmd[0], reads, writes, grants)
        return [SANDBOX_EXEC, "-p", profile] + list(cmd), _report("sandbox-exec", True, not grants.get("network"), not grants.get("subprocess"))
    if os.name == "nt":
        return cmd, _report("job object", False, False, not grants.get("subprocess"), "Windows runs the macro in a job object that limits memory, processor time, other programs and the desktop; files and the network are checked inside the macro process only.")
    return cmd, _report("none", False, False, False, "The macro process confines itself where the system allows it.")
