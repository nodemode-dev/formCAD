import json
import os
import queue
import re
import secrets
import socket
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request

TOKEN_FILE = "session.token"
PORT_FILE = "engine.port"
USUAL_PORT = 8290
TIMEOUT = 300.0
KEY_ENV = "FORMCAD_AGENT_KEY"
CONNECTION = secrets.token_urlsafe(24)
DATED = re.compile(r"[\w.-]{1,40}")


def _plain_streams():
    """The protocol is UTF-8 on every computer; Windows would read and write a pipe in its own code page. A byte that is none does not end the server.
    Gives the way out to the client; everything else that prints goes to the log."""
    for stream in (sys.stdin, sys.stdout):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    out, sys.stdout = sys.stdout, sys.stderr
    return out


def _emit(out, text: str) -> None:
    out.write(text + "\n")
    out.flush()


class Incoming:
    """The lines of the client in order. A cancellation does not wait its turn: it is handed on while an earlier call still works."""

    def __init__(self, source, cancel):
        self.source = source
        self.cancel = cancel
        self.lines: queue.Queue = queue.Queue()
        self.dropped: set = set()
        threading.Thread(target=self._read, name="formcad-stdin", daemon=True).start()

    def _read(self) -> None:
        try:
            for line in self.source:
                line = line.strip()
                if not line:
                    continue
                if "notifications/cancelled" in line:
                    try:
                        msg = json.loads(line)
                    except (ValueError, RecursionError):
                        msg = None
                    if isinstance(msg, dict) and msg.get("method") == "notifications/cancelled":
                        params = msg.get("params")
                        self.dropped.add(str(params.get("requestId") if isinstance(params, dict) else None))
                        self.cancel(line)
                        continue
                self.lines.put(line)
        finally:
            self.lines.put(None)

    def __iter__(self):
        while True:
            line = self.lines.get()
            if line is None:
                return
            yield line

    def off(self, rid) -> bool:
        return rid is not None and str(rid) in self.dropped


def serve_headless(mode: str = "all", profile: str | None = None) -> int:
    from app.automation import agents
    from app.automation.mcp import Server
    from app.interchange import hooks

    hooks.install()
    out = _plain_streams()
    agents.HEADLESS["on"] = True
    server = Server(mode, profile)
    lines = Incoming(sys.stdin, server.handle_text)
    for line in lines:
        rid = None
        try:
            msg = json.loads(line)
            server.client = client_name(msg) or server.client
            rid = msg.get("id") if isinstance(msg, dict) else None
        except (ValueError, RecursionError):
            pass
        if lines.off(rid):
            continue
        try:
            reply = server.handle_text(line)
        except Exception as err:
            reply = _error(rid if isinstance(rid, (str, int)) else None, -32603, "%s: %s" % (type(err).__name__, err))
        if reply is not None and not lines.off(rid):
            _emit(out, reply)
    return 0


def is_engine(url: str, patience: float = 2.0) -> bool:
    """Whether a FormCAD engine answers at this address; asked without the token."""
    try:
        with urllib.request.urlopen(url + "/api/health", timeout=patience) as res:
            seen = json.loads(res.read(4096).decode("utf-8"))
        return isinstance(seen, dict) and seen.get("ok") is True and "version" in seen
    except (OSError, ValueError):
        return False


def running_engine(data) -> str:
    """The address of the engine that uses this data folder: the one that wrote its port, or one started from a checkout on its usual port."""
    ports = []
    try:
        ports.append(int(json.loads((data / PORT_FILE).read_text(encoding="utf-8"))["port"]))
    except (OSError, ValueError, KeyError, TypeError):
        pass
    if ports and is_engine("http://127.0.0.1:%d" % ports[0]):
        return "http://127.0.0.1:%d" % ports[0]
    given = os.environ.get("FORMCAD_PORT", "").strip()
    for port in [int(given)] if given.isdigit() and int(given) else [USUAL_PORT]:
        if port not in ports and is_engine("http://127.0.0.1:%d" % port):
            return "http://127.0.0.1:%d" % port
    if ports:
        return "http://127.0.0.1:%d" % ports[0]
    raise RuntimeError("FormCAD is not running: there is no engine.port file in %s, and no engine answers on port %d. If it runs on another port, use --connect 127.0.0.1:PORT." % (data, USUAL_PORT))


def discover_engine(connect: str = "") -> tuple[str, str]:
    url = os.environ.get("FORMCAD_URL", "").rstrip("/")
    token = os.environ.get("FORMCAD_TOKEN", "")
    if connect and connect != "auto":
        url = "http://" + connect if "://" not in connect else connect
    if not (url and token):
        from app.core import config

        data = config.data_dir()
        if not url:
            url = running_engine(data)
        if not token:
            try:
                token = (data / TOKEN_FILE).read_text(encoding="utf-8").strip()
            except OSError:
                raise RuntimeError("Cannot read the session token file in %s." % data)
    if not url or not token:
        raise RuntimeError("Set FORMCAD_URL and FORMCAD_TOKEN, or use --connect auto.")
    if (urllib.parse.urlsplit(url).hostname or "").lower() not in ("127.0.0.1", "localhost", "::1"):
        raise RuntimeError("The engine address must be 127.0.0.1 or localhost; the session token is never sent elsewhere.")
    url = url.rstrip("/")
    if url not in KNOWN:
        if is_engine(url, 30.0):
            KNOWN.add(url)
        elif _listens(url):
            raise RuntimeError("What answers at %s is not FormCAD, so the key was not sent there." % url)
    return url, token


KNOWN: set = set()


def _listens(url: str) -> bool:
    try:
        at = urllib.parse.urlsplit(url)
        with socket.create_connection((at.hostname, at.port or 80), timeout=2):
            return True
    except (OSError, ValueError):
        return False


def _error(rid, code: int, message: str) -> str:
    return json.dumps({"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message}})


def client_name(msg) -> str:
    params = msg.get("params") if isinstance(msg, dict) and msg.get("method") == "initialize" else None
    info = params.get("clientInfo") if isinstance(params, dict) else None
    name = info.get("name") if isinstance(info, dict) else None
    return "".join(c for c in name if c.isprintable())[:80].strip() if isinstance(name, str) else ""


def forward(url: str, token: str, text: str, version: str = "", agent: str = "", profile: str = "", tools: str = "core") -> tuple[str | None, bool]:
    req = urllib.request.Request(url + "/mcp" + ("?tools=" + tools if tools != "core" else ""),data=text.encode("utf-8"), method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("Accept", "application/json")
    req.add_header("X-FormCAD-Token", token)
    if version:
        req.add_header("MCP-Protocol-Version", version)
    if agent and agent.isascii():
        req.add_header("X-FormCAD-Agent", agent)
    if profile:
        req.add_header("X-FormCAD-MCP-Profile", profile)
    req.add_header("X-FormCAD-Agent-Connection", CONNECTION)
    key = os.environ.get(KEY_ENV, "").strip()
    if key and key.isascii() and key.isprintable():
        req.add_header("X-FormCAD-Agent-Key", key)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as res:
            body = res.read().decode("utf-8")
            return (body or None), True
    except urllib.error.HTTPError as err:
        detail = err.read().decode("utf-8", "replace")
        if err.code == 202:
            return None, True
        return "HTTP %d: %s" % (err.code, detail[:300]), False
    except urllib.error.URLError as err:
        KNOWN.discard(url)
        reason = getattr(err, "reason", err)
        refused = isinstance(reason, ConnectionRefusedError)
        return ("refused" if refused else "lost: %s" % reason), False
    except OSError as err:
        return "lost: %s" % err, False


def serve_bridge(connect: str = "", profile: str = "", tools: str = "core") -> int:
    out = _plain_streams()
    version = ""
    agent = ""

    def cancel(line: str) -> None:
        try:
            url, token = discover_engine(connect)
        except RuntimeError:
            return
        forward(url, token, line, version, agent, profile)

    lines = Incoming(sys.stdin, cancel)
    for line in lines:
        try:
            msg = json.loads(line)
        except (ValueError, RecursionError):
            _emit(out, _error(None, -32700, "Parse error."))
            continue
        rid = msg.get("id") if isinstance(msg, dict) else None
        method = msg.get("method") if isinstance(msg, dict) else None
        if lines.off(rid):
            continue
        try:
            url, token = discover_engine(connect)
        except RuntimeError as err:
            if rid is not None:
                _emit(out, _error(rid, -32603, "%s Start FormCAD, then retry." % err))
            continue
        if method == "initialize" and isinstance(msg.get("params"), dict):
            said = msg["params"].get("protocolVersion", "")
            version = said if isinstance(said, str) and DATED.fullmatch(said) else ""
            agent = client_name(msg) or agent
        try:
            body, ok = forward(url, token, line, version, agent, profile, tools)
        except Exception as err:
            body, ok = "%s: %s" % (type(err).__name__, err), False
        if rid is None or lines.off(rid):
            continue
        if ok:
            if body:
                _emit(out, body)
            continue
        if body == "refused":
            _emit(out, _error(rid, -32603, "FormCAD is not accepting connections at %s. Start the app, then retry; this call did not run." % url))
        elif body and body.startswith("lost"):
            note = "The reply was lost, so this call may have run. Inspect the drawing before sending it again." if method == "tools/call" else "The reply was lost."
            _emit(out, _error(rid, -32603, "%s (%s)" % (note, body)))
        else:
            _emit(out, _error(rid, -32603, body or "FormCAD refused the call."))
    return 0
