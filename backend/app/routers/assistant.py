from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException, Request

from app.automation import mcp as protocol
from app.services import providers

router = APIRouter(tags=["assistant"])
STEPS = 12
CLIENT = "FormCAD Assistant"
SYSTEM = ("You are the assistant inside FormCAD, a drafting and modelling app. Change the open drawing only through the tools you are given; "
          "each one runs one of FormCAD's own commands, and every change can be undone. State the units you use. Answer in short, plain "
          "sentences and say what you changed.")


def _view(data: dict, assistant: dict) -> dict:
    return {"providers": data, "assistant": assistant, "keys": providers.key_views(data),
            "presets": [{"id": p.id, "name": p.name, "base_url": p.base_url, "local": p.local} for p in providers.PRESETS]}


@router.get("/providers")
async def read() -> dict:
    data, assistant = await asyncio.to_thread(providers.stored)
    return await asyncio.to_thread(_view, data, assistant)


@router.put("/providers")
async def write(request: Request) -> dict:
    body = await request.json()
    data, assistant = await asyncio.to_thread(providers.stored)
    if "providers" in body:
        data = providers.normalised(body["providers"])
        try:
            providers.check(data)
        except providers.ProviderError as exc:
            raise HTTPException(400, str(exc)) from None
    if isinstance(body.get("assistant"), dict):
        assistant = {"enabled": bool(body["assistant"].get("enabled"))}
    await asyncio.to_thread(providers.store, data, assistant)
    return await asyncio.to_thread(_view, data, assistant)


@router.post("/providers/key")
async def set_key(request: Request) -> dict:
    body = await request.json()
    data, assistant = await asyncio.to_thread(providers.stored)
    if not providers.find(data, str(body.get("id") or "")):
        raise HTTPException(404, "no such provider")
    try:
        if body.get("key"):
            await asyncio.to_thread(providers.key_set, str(body["id"]), str(body["key"]))
        else:
            await asyncio.to_thread(providers.key_clear, str(body["id"]))
    except providers.ProviderError as exc:
        raise HTTPException(400, str(exc)) from None
    return await asyncio.to_thread(_view, data, assistant)


@router.get("/providers/models")
async def list_models(id: str) -> dict:
    data, _ = await asyncio.to_thread(providers.stored)
    p = providers.find(data, id)
    if p is None:
        raise HTTPException(404, "no such provider")
    try:
        return {"models": await asyncio.to_thread(providers.models, p)}
    except providers.ProviderError as exc:
        raise HTTPException(502, str(exc)) from None


def _text(result: dict) -> str:
    parts = [c.get("text", "") if c.get("type") == "text" else f"[{c.get('type')}]" for c in result.get("content") or [] if isinstance(c, dict)]
    return ("Error: " if result.get("isError") else "") + "\n".join(parts)[:20000]


def _call(server: protocol.Server, name: str, args: dict) -> dict:
    try:
        return server.call_tool({"name": name, "arguments": args})
    except protocol.RpcError as err:
        return {"isError": True, "content": [{"type": "text", "text": str(err)}]}


@router.post("/assistant")
async def ask(request: Request) -> dict:
    body = await request.json()
    question = str(body.get("question") or "").strip()[:20000]
    if not question:
        raise HTTPException(400, "Ask a question.")
    data, assistant = await asyncio.to_thread(providers.stored)
    if not assistant["enabled"]:
        raise HTTPException(409, "The assistant is off. Turn it on in Preferences, Assistant.")
    p = providers.find(data)
    server = protocol.Server("core", "standard", CLIENT, True)
    specs = [{"name": t["name"], "description": str(t.get("description") or "")[:1024], "schema": t.get("inputSchema") or {"type": "object"}}
             for t in server.tools("core")]
    done: list[dict] = []
    try:
        talk = providers.Conversation(p, SYSTEM, question, specs)
        for _ in range(STEPS):
            text, calls = await asyncio.to_thread(talk.step)
            if not calls:
                return {"text": text, "steps": done, "provider": p["name"], "model": p["model"]}
            results = []
            for call in calls:
                result = await asyncio.to_thread(_call, server, call["name"], call["args"])
                done.append({"tool": call["name"], "ok": not result.get("isError")})
                results.append((call, _text(result)))
            talk.answer(results)
    except providers.ProviderError as exc:
        raise HTTPException(502, str(exc)) from None
    return {"text": "Stopped after the most steps one question may take; ask again to go on.", "steps": done, "provider": p["name"], "model": p["model"]}
