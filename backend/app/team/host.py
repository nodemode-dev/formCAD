import ipaddress
import re
import secrets
import threading
from pathlib import Path

_state = {"server": None, "thread": None, "info": None}
_lock = threading.Lock()


def start(project: str, host: str = "127.0.0.1", port: int = 8295, tls=None) -> dict:
    import uvicorn

    from app.core import config
    from app.team.server import Project, make_app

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
        token = secrets.token_urlsafe(24)
        secure = (host not in ("127.0.0.1", "::1")) if tls is None else bool(tls)
        extra, fp = {}, ""
        if secure:
            from app.team import tls as T

            got = T.ensure(folder / "tls", host)
            extra = {"ssl_certfile": got["cert"], "ssl_keyfile": got["key"]}
            fp = got["fingerprint"]
        server = uvicorn.Server(uvicorn.Config(make_app(Project(folder / ("%s.json" % project)), token), host=host, port=int(port), log_level="warning", **extra))
        t = threading.Thread(target=server.run, name="team-host", daemon=True)
        t.start()
        scheme = "https" if secure else "http"
        shown = "[%s]" % host if ":" in host else host
        info = {"project": project, "url": "%s://%s:%d" % (scheme, shown, int(port)), "local": "%s://127.0.0.1:%d" % (scheme, int(port)) if host in ("0.0.0.0", "::") else "%s://%s:%d" % (scheme, shown, int(port)),
                "secure": secure, "fingerprint": fp}
        _state.update(server=server, thread=t, info=info)
        return {**info, "token": token}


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
