import json
import re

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


async def _send(method: str, path: str, params: dict | None, body) -> httpx.Response:
    transport = httpx.ASGITransport(app=_app())
    async with httpx.AsyncClient(transport=transport, base_url=HOST, timeout=300.0) as client:
        return await client.request(method, path, params=params or None, json=body, headers={"X-FormCAD-Token": _token()})


def call(method: str, path: str, params: dict | None = None, body=None) -> httpx.Response:
    return anyio.run(_send, method, path, params, body)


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
