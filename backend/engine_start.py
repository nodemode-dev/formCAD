"""The first step of a Form engine: no WMI question on Windows, one spelling for the MCP words, and a start that says where it hangs."""

from __future__ import annotations

import json
import logging
import os
import platform
import subprocess
import sys
import threading
import traceback
from pathlib import Path

MCP_WORDS = (["run", "mcp"], ["mcp"], ["--mcp"], ["--mcp-stdio"])
CHECK_LIMIT = 60


def machine() -> str:
    if sys.platform == "win32":
        return os.environ.get("PROCESSOR_ARCHITEW6432") or os.environ.get("PROCESSOR_ARCHITECTURE") or "AMD64"
    return platform.machine()


def system_name() -> str:
    return "Windows" if sys.platform == "win32" else platform.system()


def _not_asked(*_keys):
    raise OSError("WMI is not asked by the engine")


def no_wmi(on: str = sys.platform) -> bool:
    if on != "win32" or not hasattr(platform, "_wmi_query"):
        return False
    platform._wmi_query = _not_asked
    return True


def mcp_rest(args: list[str]) -> list[str] | None:
    for words in MCP_WORDS:
        if args[: len(words)] == words:
            return args[len(words):]
    return None


def own_stdin() -> bool:
    if sys.platform == "win32" and "GFORTRAN_STDIN_UNIT" not in os.environ:
        os.putenv("GFORTRAN_STDIN_UNIT", "-1")
    try:
        if sys.stdin.fileno() != 0 or sys.stdin.isatty():
            return False
        pipe = os.dup(0)
    except (AttributeError, OSError, ValueError):
        return False
    if pipe < 3:
        os.close(pipe)
        return False
    empty = os.open(os.devnull, os.O_RDONLY)
    os.dup2(empty, 0)
    os.close(empty)
    if sys.platform == "win32":
        import ctypes
        import msvcrt

        ctypes.windll.kernel32.SetStdHandle(-10, ctypes.c_void_p(msvcrt.get_osfhandle(0)))
    sys.stdin = open(pipe, encoding=sys.stdin.encoding, errors=sys.stdin.errors)
    return True


def prepare(own: list[str] | None = None) -> bool:
    no_wmi()
    own_stdin()
    rest = mcp_rest(sys.argv[1:])
    if rest is None:
        return False
    own = ["mcp"] if own is None else own
    if rest[:1] == ["--check"]:
        sys.exit(check(own))
    sys.argv[1:] = [*own, *rest]
    return True


def check(own: list[str]) -> int:
    program = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, sys.argv[0]]
    asked = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "check", "version": "1"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
    ]
    found: dict = {}
    child = subprocess.Popen([*program, *own], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8")
    stop = threading.Timer(CHECK_LIMIT, child.kill)
    stop.start()
    try:
        for message in asked:
            child.stdin.write(json.dumps(message) + "\n")
        child.stdin.flush()
        while 2 not in found:
            line = child.stdout.readline()
            if not line:
                break
            answer = json.loads(line)
            found[answer.get("id")] = answer.get("result")
        child.stdin.close()
    except (OSError, ValueError, AttributeError):
        pass
    finally:
        stop.cancel()
        child.kill()
        child.wait()
    server = (found.get(1) or {}).get("serverInfo") or {}
    tools = (found.get(2) or {}).get("tools") or []
    print(json.dumps({"app": server.get("name"), "version": server.get("version"), "tools": len(tools), "transports": ["stdio"]}), flush=True)
    return 0 if server and tools else 1


def watch_start(logger: str, seconds: float = 30) -> threading.Event:
    done, main = threading.Event(), threading.get_ident()

    def report() -> None:
        if done.wait(seconds):
            return
        frame = sys._current_frames().get(main)
        steps = traceback.extract_stack(frame)[-5:] if frame is not None else []
        where = " <- ".join(f"{Path(step.filename).name}:{step.lineno} {step.name}" for step in reversed(steps)) or "an unknown place"
        logging.getLogger(logger).warning("still starting after %d seconds, at %s", seconds, where)

    threading.Thread(target=report, name="engine-start-watch", daemon=True).start()
    return done
