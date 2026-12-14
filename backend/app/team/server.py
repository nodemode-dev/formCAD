import argparse
import copy
import hmac
import json
import os
import re
import secrets
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Optional

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel

MAX_EVENTS = 5000
MAX_WAIT = 20.0
NAME = re.compile(r"^[A-Za-z0-9 _.-]{1,60}$")


class Join(BaseModel):
    user: str


class Push(BaseModel):
    uid: str
    base: int
    elements: dict[str, Optional[dict[str, Any]]] = {}
    storeys: Optional[list[dict[str, Any]]] = None
    review: dict[str, Optional[dict[str, Any]]] = {}
    label: str = ""


class Ids(BaseModel):
    uid: str
    ids: list[str]


class Project:
    def __init__(self, path: Path):
        self.path = path
        self.lock = threading.Condition()
        self.data = {"rev": 0, "elements": {}, "storeys": None, "reservations": {}, "users": {}, "events": [], "review": {}}
        if path.is_file():
            self.data.update(json.loads(path.read_text(encoding="utf-8")))
        self.data.setdefault("review", {})

    def save(self) -> None:
        tmp = self.path.with_suffix(".part")
        tmp.write_text(json.dumps(self.data), encoding="utf-8")
        os.replace(tmp, self.path)

    def event(self, uid: str, kind: str, payload: dict) -> int:
        d = self.data
        d["rev"] += 1
        d["events"].append({"rev": d["rev"], "uid": uid, "user": d["users"].get(uid, {}).get("name", "?"), "kind": kind, "at": time.time(), **payload})
        del d["events"][:-MAX_EVENTS]
        self.save()
        self.lock.notify_all()
        return d["rev"]

    def user(self, uid: str) -> dict:
        u = self.data["users"].get(uid)
        if u is None:
            raise HTTPException(403, "Join the project first.")
        u["seen"] = time.time()
        return u


def make_app(project: Project, token: str) -> FastAPI:
    app = FastAPI(title="FormCAD team server", docs_url=None, redoc_url=None, openapi_url=None)

    def auth(authorization: str = Header(default="")) -> None:
        given = authorization[7:] if authorization.startswith("Bearer ") else ""
        if not given or not hmac.compare_digest(given.encode(), token.encode()):
            raise HTTPException(401, "The project token is wrong.")

    @app.post("/join", dependencies=[Depends(auth)])
    def join(body: Join) -> dict:
        if not NAME.match(body.user):
            raise HTTPException(400, "A user name is 1 to 60 letters, digits, spaces, dots, dashes or underscores.")
        with project.lock:
            for uid, u in project.data["users"].items():
                if u["name"] == body.user:
                    u["seen"] = time.time()
                    return {"uid": uid, "rev": project.data["rev"], "index": u["index"]}
            uid = uuid.uuid4().hex[:12]
            index = len(project.data["users"]) + 1
            project.data["users"][uid] = {"name": body.user, "seen": time.time(), "index": index}
            project.event(uid, "join", {"ids": []})
            return {"uid": uid, "rev": project.data["rev"], "index": index}

    @app.get("/state", dependencies=[Depends(auth)])
    def state() -> dict:
        with project.lock:
            d = project.data
            return {"rev": d["rev"], "elements": d["elements"], "storeys": d["storeys"], "reservations": d["reservations"], "review": d["review"],
                    "users": {k: {"name": v["name"], "seen": v["seen"]} for k, v in d["users"].items()}}

    @app.post("/push", dependencies=[Depends(auth)])
    def push(body: Push) -> dict:
        with project.lock:
            project.user(body.uid)
            d = project.data
            held = sorted(i for i in body.elements if d["reservations"].get(i, body.uid) != body.uid)
            if held:
                who = sorted({d["users"].get(d["reservations"][i], {}).get("name", "?") for i in held})
                raise HTTPException(409, {"reserved": held, "by": who, "message": "%s reserved by %s." % (", ".join(held), ", ".join(who))})
            for i, e in body.elements.items():
                if e is None:
                    d["elements"].pop(i, None)
                    d["reservations"].pop(i, None)
                else:
                    d["elements"][i] = copy.deepcopy(e)
            if body.storeys is not None:
                d["storeys"] = copy.deepcopy(body.storeys)
            for k, v in list(body.review.items())[:5000]:
                if v is None:
                    d["review"].pop(k, None)
                else:
                    d["review"][k] = copy.deepcopy(v)
            rev = project.event(body.uid, "edit", {"label": body.label[:40], "elements": body.elements, "storeys": body.storeys, "review": body.review})
            return {"rev": rev}

    @app.post("/reserve", dependencies=[Depends(auth)])
    def reserve(body: Ids) -> dict:
        with project.lock:
            project.user(body.uid)
            d = project.data
            taken = sorted(i for i in body.ids if d["reservations"].get(i, body.uid) != body.uid)
            if taken:
                who = sorted({d["users"].get(d["reservations"][i], {}).get("name", "?") for i in taken})
                raise HTTPException(409, {"reserved": taken, "by": who, "message": "%s already reserved by %s." % (", ".join(taken), ", ".join(who))})
            for i in body.ids[:5000]:
                d["reservations"][i] = body.uid
            return {"rev": project.event(body.uid, "reserve", {"ids": body.ids[:5000]}), "reserved": body.ids[:5000]}

    @app.post("/release", dependencies=[Depends(auth)])
    def release(body: Ids) -> dict:
        with project.lock:
            project.user(body.uid)
            d = project.data
            mine = [i for i in body.ids if d["reservations"].get(i) == body.uid] if body.ids else [i for i, u in d["reservations"].items() if u == body.uid]
            for i in mine:
                d["reservations"].pop(i, None)
            return {"rev": project.event(body.uid, "release", {"ids": mine}), "released": mine}

    @app.get("/events", dependencies=[Depends(auth)])
    def events(since: int = 0, wait: float = 0.0) -> dict:
        end = time.time() + max(0.0, min(wait, MAX_WAIT))
        with project.lock:
            while project.data["rev"] <= since and time.time() < end:
                project.lock.wait(timeout=max(0.05, end - time.time()))
            evs = [e for e in project.data["events"] if e["rev"] > since]
            first = project.data["events"][0]["rev"] if project.data["events"] else 0
            return {"rev": project.data["rev"], "events": evs, "complete": since >= first - 1}

    return app


def main() -> int:
    p = argparse.ArgumentParser(description="Share one FormCAD BIM project with other FormCAD windows on your own network.")
    p.add_argument("project", help="project name (letters, digits, dots, dashes, underscores)")
    p.add_argument("--host", default="127.0.0.1", help="address to listen on; use this computer's network address to let other computers join")
    p.add_argument("--port", type=int, default=8295)
    p.add_argument("--plain", action="store_true", help="serve without TLS even on a network address (not recommended)")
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
    token = os.environ.get("FORMCAD_TEAM_TOKEN") or secrets.token_urlsafe(24)
    project = Project(folder / ("%s.json" % a.project))
    extra, scheme = {}, "http"
    if a.host not in ("127.0.0.1", "::1") and not a.plain:
        from app.team import tls

        got = tls.ensure(folder / "tls", a.host)
        extra, scheme = {"ssl_certfile": got["cert"], "ssl_keyfile": got["key"]}, "https"
    print("FormCAD team server for %s on %s://%s:%d" % (a.project, scheme, a.host, a.port), flush=True)
    if extra:
        print("Certificate fingerprint (joiners type it to check they reached this server): %s" % got["fingerprint"], flush=True)
    print("Project token (give it only to the people who should join): %s" % token, flush=True)
    import uvicorn

    uvicorn.run(make_app(project, token), host=a.host, port=a.port, log_level="warning", **extra)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
