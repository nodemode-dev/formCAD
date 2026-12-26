import argparse
import json
import os
import re
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException

from app.team import livehost, vaulthost

WS = {"ws_max_size": livehost.MAX_MESSAGE, "ws_ping_interval": 5.0, "ws_ping_timeout": 10.0}
MOVED = "This team server runs a newer FormCAD. Install the same version on this computer, then join again."


def tokens(project: str, renew: bool = False) -> dict:
    from app.services import secrets as store

    name = "team-host-" + project
    raw = None if renew else store.get(name)
    try:
        got = json.loads(raw) if raw else {}
    except ValueError:
        got = {}
    if not all(isinstance(got.get(k), str) and len(got[k]) >= 24 for k in ("editor", "viewer")):
        got = {"editor": secrets.token_urlsafe(24), "viewer": secrets.token_urlsafe(24)}
        store.put(name, json.dumps(got))
    return got


def make_app(folder: Path, name: str, token: str, viewer: str = "") -> FastAPI:
    try:
        os.chmod(folder, 0o700)
    except OSError:
        pass
    project = livehost.LiveProject(folder / (name + ".live"), folder / (name + ".json"))

    @asynccontextmanager
    async def lifespan(_app):
        yield
        project.close()

    app = FastAPI(title="FormCAD team server", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    member, writer = livehost.mount(app, project, token, viewer)
    vaulthost.mount(app, folder / (name + ".vault"), member, writer)

    @app.post("/join")
    def older() -> dict:
        raise HTTPException(426, MOVED)

    return app


def main() -> int:
    p = argparse.ArgumentParser(description="Share FormCAD drawings, parts and projects with other FormCAD windows on your own network.")
    p.add_argument("project", help="project name (letters, digits, dots, dashes, underscores)")
    p.add_argument("--host", default="127.0.0.1", help="address to listen on; use this computer's network address to let other computers join")
    p.add_argument("--port", type=int, default=8295)
    p.add_argument("--plain", action="store_true", help="serve without TLS even on a network address (not recommended)")
    p.add_argument("--new-tokens", action="store_true", help="make new tokens; people who joined before must join again")
    p.add_argument("--folder", default="", help="folder for the project file (default: the FormCAD data folder)")
    a = p.parse_args()
    if not re.match(r"^[A-Za-z0-9_.-]{1,60}$", a.project):
        p.error("a project name is letters, digits, dots, dashes or underscores")
    if a.folder:
        folder = Path(a.folder)
    else:
        from app.core import config

        folder = Path(str(config.data_dir())) / "team"
    folder.mkdir(parents=True, exist_ok=True)
    own = os.environ.get("FORMCAD_TEAM_TOKEN")
    if own and any(t and len(t) < 16 for t in (own, os.environ.get("FORMCAD_TEAM_VIEWER_TOKEN", ""))):
        p.error("a token given in the environment has at least 16 characters")
    both = {"editor": own, "viewer": os.environ.get("FORMCAD_TEAM_VIEWER_TOKEN", "")} if own else tokens(a.project, a.new_tokens)
    extra, scheme = {}, "http"
    if a.host not in ("127.0.0.1", "::1") and not a.plain:
        from app.team import tls

        got = tls.ensure(folder / "tls", a.host)
        extra, scheme = {"ssl_certfile": got["cert"], "ssl_keyfile": got["key"]}, "https"
    print("FormCAD team server for %s on %s://%s:%d" % (a.project, scheme, a.host, a.port), flush=True)
    if extra:
        print("Certificate fingerprint (joiners type it to check they reached this server): %s" % got["fingerprint"], flush=True)
    if own:
        print("The tokens are the ones given in the environment.", flush=True)
    else:
        print("Editor token (give it only to people who may change things): %s" % both["editor"], flush=True)
        print("Viewer token (for people who may only look): %s" % both["viewer"], flush=True)
        from app.team import invite

        reached = next(iter(invite.addresses()), "127.0.0.1") if a.host in ("0.0.0.0", "::") else a.host
        url, fp = "%s://%s:%d" % (scheme, "[%s]" % reached if ":" in reached else reached, a.port), got["fingerprint"] if extra else ""
        if extra or a.host in ("127.0.0.1", "::1"):
            for label, key in (("edit", "editor"), ("look", "viewer")):
                print("Invitation to %s: %s" % (label, invite.make(url, fp, both[key], a.project)), flush=True)
    import uvicorn

    uvicorn.run(make_app(folder, a.project, both["editor"], both["viewer"]), host=a.host, port=a.port, log_level="warning", access_log=False, **WS, **extra)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
