import ipaddress
import re
import threading
import time
from pathlib import Path

_state = {"server": None, "thread": None, "info": None}
_lock = threading.Lock()


def _run(server) -> None:
    try:
        server.run()
    except SystemExit:
        pass


def start(project: str, host: str = "127.0.0.1", port: int = 8295, tls=None, renew: bool = False) -> dict:
    import uvicorn

    from app.core import config
    from app.team.server import WS, make_app, tokens

    if not re.match(r"^[A-Za-z0-9_.-]{1,60}$", project):
        raise ValueError("A project name is letters, digits, dots, dashes or underscores.")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        raise ValueError("Listen on an IP address, such as 127.0.0.1 or this computer's network address.")
    if not 1024 <= int(port) <= 65535:
        raise ValueError("A port is 1024 to 65535.")
    with _lock:
        if _state["server"] is not None:
            raise ValueError("This engine already hosts %s; stop it first." % _state["info"]["project"])
        folder = Path(str(config.data_dir())) / "team"
        folder.mkdir(parents=True, exist_ok=True)
        both = tokens(project, renew)
        secure = (host not in ("127.0.0.1", "::1")) if tls is None else bool(tls)
        extra, fp = {}, ""
        if secure:
            from app.team import tls as T

            got = T.ensure(folder / "tls", host)
            extra = {"ssl_certfile": got["cert"], "ssl_keyfile": got["key"]}
            fp = got["fingerprint"]
        server = uvicorn.Server(uvicorn.Config(make_app(folder, project, both["editor"], both["viewer"]), host=host, port=int(port), log_level="warning", access_log=False, timeout_graceful_shutdown=2, **WS, **extra))
        t = threading.Thread(target=_run, args=(server,), name="team-host", daemon=True)
        t.start()
        end = time.monotonic() + 10.0
        while not server.started and t.is_alive() and time.monotonic() < end:
            time.sleep(0.02)
        if not server.started:
            raise ValueError("The team server could not listen on %s port %d; another program may use it." % (host, int(port)))
        scheme = "https" if secure else "http"
        shown = "[%s]" % host if ":" in host else host
        info = {"project": project, "url": "%s://%s:%d" % (scheme, shown, int(port)), "local": "%s://127.0.0.1:%d" % (scheme, int(port)) if host in ("0.0.0.0", "::") else "%s://%s:%d" % (scheme, shown, int(port)),
                "secure": secure, "fingerprint": fp}
        _state.update(server=server, thread=t, info=info)
        return {**info, "token": both["editor"], "viewer_token": both["viewer"]}


def stop() -> dict:
    with _lock:
        s = _state["server"]
        if s is None:
            return {"hosting": False}
        s.should_exit = True
        _state["thread"].join(timeout=5)
        _state.update(server=None, thread=None, info=None)
        return {"hosting": False}


def status() -> dict:
    info = _state["info"]
    return {"hosting": bool(info), **(info or {})}
