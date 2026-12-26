import json
import re
from urllib.parse import parse_qsl, urlsplit

import anyio
import httpx

from app.automation.ops import OpError

HOST = "http://127.0.0.1"
DOC_ROUTE = re.compile(r"^/api/docs/\{doc_id\}(/.*)?$")


def _app():
    from app.main import app

    return app


def _token() -> str:
    from app.core import guard

    return guard.TOKEN


def _as_caller(app, caller: str, files: tuple):
    async def run(scope, receive, send):
        if scope.get("type") == "http":
            scope = dict(scope, formcad_caller=caller, formcad_files=files)
        await app(scope, receive, send)

    return run


async def _send(method: str, path: str, params: dict | None, body) -> httpx.Response:
    from app.core import guard, window_key

    transport = httpx.ASGITransport(app=_as_caller(_app(), guard.CALLER.get(), guard.FILES.get()))
    async with httpx.AsyncClient(transport=transport, base_url=HOST, timeout=300.0) as client:
        return await client.request(method, path, params=params or None, json=body, headers={"X-FormCAD-Token": _token(), window_key.INTERNAL_HEADER: window_key.INTERNAL})


AGENT_DENIED = frozenset({"open", "recovery", "autosave", "vault", "xrefs", "library-profile", "renderjobs", "macro", "video", "export", "import", "link", "materiallib", "save", "saveas", "save-check", "plot", "3dm"})
AGENT_FILES = re.compile(r"^/api/(?:docs/[^/]+/(?:building/export|building/(?:schedules|designer)/[^/]+/export|building/steel/(?:(?:schedule|lists)/export|nc1/import)|bim/models/[^/]+/save|bim/bcf/(?:open|save)|review/(?:punch|takeoff|marks|compare-sets)/export|site/landxml/(?:import|export))|rebar/shape-tables/import)\Z")
PATHLIKE =re.compile(r"(^|_)(path|file|folder|dir|out|dest|target)s?($|_)", re.IGNORECASE)


def permitted(method: str, path: str, params: dict | None = None) -> bool:
    from app.core import guard

    who = guard.CALLER.get()
    if who and any(PATHLIKE.search(str(k)) for k in (params or {})):
        return False
    if who == "macro":
        return guard._macro_route_ok(path, method)
    if who == "agent":
        parts = [p for p in path.split("/") if p]
        return method == "POST" and bool(AGENT_FILES.match(path)) or not any(p in AGENT_DENIED for p in parts[3:])
    return True


def call(method: str, path: str, params: dict | None = None, body=None) -> httpx.Response:
    if AGENT_FILES.match(path) and isinstance(body, dict) and body.get("path"):
        from app.core import reach

        reach.need(str(body["path"]), OpError)
    asked = {**dict(parse_qsl(urlsplit(path).query, keep_blank_values=True)), **(params or {})}
    if not permitted(method, path, None) or not permitted(method, path, asked):
        if permitted(method, path, None):
            raise OpError("A query parameter that names a file or folder is not open to agents or macros.")
        raise OpError("%s names files or folders, so it is not open to agents or macros; a person can read it in the window." % path.split("/", 4)[-1])
    from app.automation import calls
    from app.automation.views import names

    why = names.refusal(_app(), method, path, body) if guarded_names() else ""
    if why:
        raise OpError(why)
    call = calls.CURRENT.get()
    if call is None:
        return anyio.run(_send, method, path, params, body)
    calls.check()
    call.path = path.split("?", 1)[0]
    try:
        return anyio.run(_send, method, path, params, body)
    finally:
        call.path = ""


def guarded_names() -> bool:
    from app.core import guard

    return guard.CALLER.get() == "agent"


def detail(res: httpx.Response) -> str:
    try:
        found = res.json()
        if isinstance(found, dict) and "detail" in found:
            return str(found["detail"])
    except ValueError:
        pass
    return res.text[:2000] or "The engine answered %d." % res.status_code


def json_of(method: str, path: str, params: dict | None = None, body=None):
    res = call(method, path, params, body)
    if res.status_code >= 400:
        raise OpError(detail(res))
    if not res.headers.get("content-type", "").startswith("application/json"):
        raise OpError("The route answered %s, not JSON." % (res.headers.get("content-type") or "no content type"))
    return res.json()


def doc_routes() -> list:
    out = []
    for path, methods in (_app().openapi().get("paths") or {}).items():
        if "get" not in methods:
            continue
        m = DOC_ROUTE.match(path)
        if m:
            out.append((m.group(1) or "/").lstrip("/"))
    return sorted(set(out))


def pretty(value) -> str:
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)
