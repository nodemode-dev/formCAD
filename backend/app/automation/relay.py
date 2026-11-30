import base64
import json
import threading
import urllib.error
import urllib.parse
import urllib.request

MAX_REQUEST = 16 << 20
MAX_REPLY = 64 << 20
METHODS = frozenset({"GET", "POST", "PUT", "PATCH", "DELETE"})
HEADER = "X-FormCAD-Token"


def refusal(path) -> str:
    if not isinstance(path, str) or not path.startswith("/api/") or len(path) > 4096:
        return "A macro asks FormCAD for its own routes only."
    if any(ord(c) <= 32 or ord(c) == 127 for c in path) or "#" in path or "\\" in path:
        return "A macro asks FormCAD for its own routes only."
    head = path.split("?", 1)[0]
    for form in (head, urllib.parse.unquote(head)):
        if any(part in (".", "..") for part in form.split("/")) or "//" in form or "\\" in form:
            return "A macro asks FormCAD for its own routes only."
    return ""


def _detail(raw: bytes) -> str:
    text = raw.decode("utf-8", "replace")
    try:
        found = json.loads(text)
        if isinstance(found, dict) and "detail" in found:
            return str(found["detail"])
    except ValueError:
        pass
    return text[:4096]


def forward(base_url: str, token: str, request, timeout: float) -> dict:
    if not isinstance(request, dict):
        return {"status": 400, "detail": "The macro sent a request FormCAD could not read."}
    ident = request.get("id")
    method, path = request.get("method"), request.get("path")
    why = refusal(path)
    if method not in METHODS:
        why = why or "A macro asks with GET, POST, PUT, PATCH or DELETE."
    if why:
        return {"id": ident, "status": 400, "detail": why}
    body = request.get("body")
    data = None if body is None else json.dumps(body).encode("utf-8")
    req = urllib.request.Request(base_url.rstrip("/") + path, data=data, method=method)
    req.add_header(HEADER, token)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as res:
            payload = res.read(MAX_REPLY + 1)
            status = res.status
    except urllib.error.HTTPError as err:
        return {"id": ident, "status": err.code, "detail": _detail(err.read(65536))}
    except (OSError, ValueError) as err:
        return {"id": ident, "status": 0, "detail": str(err)}
    if len(payload) > MAX_REPLY:
        return {"id": ident, "status": 413, "detail": "The answer is larger than a macro can take."}
    return {"id": ident, "status": status, "data": base64.b64encode(payload).decode("ascii")}


class Relay(threading.Thread):
    def __init__(self, proc, base_url: str, token: str, timeout: float, stop=None):
        super().__init__(name="formcad-macro-relay", daemon=True)
        self.proc = proc
        self.stop = stop
        self.base_url = base_url
        self.token = token
        self.timeout = timeout
        self.hello: dict = {}
        self.calls = 0
        self.broken = ""

    def _lines(self):
        source = self.proc.stdout
        while True:
            line = source.readline(MAX_REQUEST + 1)
            if not line:
                return
            if len(line) > MAX_REQUEST and not line.endswith(b"\n"):
                while True:
                    rest = source.readline(MAX_REQUEST)
                    if not rest or rest.endswith(b"\n"):
                        break
                yield None
                continue
            yield line

    def _send(self, reply: dict) -> bool:
        try:
            self.proc.stdin.write(json.dumps(reply).encode("utf-8") + b"\n")
            self.proc.stdin.flush()
            return True
        except (OSError, ValueError):
            return False

    def run(self) -> None:
        first = True
        try:
            for line in self._lines():
                try:
                    message = json.loads(line) if line is not None else None
                except ValueError:
                    message = None
                if first:
                    first = False
                    if isinstance(message, dict) and isinstance(message.get("hello"), dict):
                        self.hello = message["hello"]
                        if not self._send({"go": True}):
                            return
                        continue
                    self.broken = "The macro process did not start the way FormCAD starts it."
                    if self.stop is not None:
                        self.stop(self.proc)
                    return
                if line is None:
                    reply = {"status": 413, "detail": "The request is larger than a macro can send."}
                else:
                    reply = forward(self.base_url, self.token, message, self.timeout)
                self.calls += 1
                if not self._send(reply):
                    return
        except (OSError, ValueError):
            return
        finally:
            try:
                self.proc.stdin.close()
            except (OSError, ValueError):
                pass
